#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Live Amap Official MCP Client + Amap Web Service API Client + Amap Qianyu Open API Client
with shared QPS pacing, session auto-recovery, honest error checking, async Qianyu isochrone
submit/poll, and credit budget guardrails for "少摆一站 · CUT ONE" v2.1.
"""
from __future__ import annotations

import hashlib
import json
import math
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any


class GlobalQpsGovernor:
    """Thread-safe shared QPS pacer across both Amap Official MCP and Amap Web API v3 (personal key = 3 QPS)."""

    def __init__(self, min_interval: float = 0.38):
        self.min_interval = min_interval
        self._lock = threading.Lock()
        self._last_ts = 0.0

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            gap = self.min_interval - (now - self._last_ts)
            if gap > 0:
                time.sleep(gap)
            self._last_ts = time.monotonic()


class TokenBucketLimiter:
    """Thread-safe per-IP & global sliding-window rate limiter with bounded IP table."""

    def __init__(self, max_per_min: int = 30, global_daily_cap: int = 500):
        self.max_per_min = max_per_min
        self.global_daily_cap = global_daily_cap
        self._lock = threading.Lock()
        self._ip_hits: dict[str, list[float]] = {}
        self._day_str = time.strftime("%Y-%m-%d")
        self._day_count = 0

    def allow(self, ip: str, cost: int = 1) -> tuple[bool, str]:
        now = time.time()
        today = time.strftime("%Y-%m-%d")
        with self._lock:
            if today != self._day_str:
                self._day_str = today
                self._day_count = 0
                self._ip_hits.clear()
            if self._day_count + cost > self.global_daily_cap:
                return False, f"今日演示调用池已达安全上限 ({self.global_daily_cap})，已保护账户额度"
            if len(self._ip_hits) > 2000:
                # Prune stale IPs to stay strictly bounded in memory
                self._ip_hits = {k: [t for t in v if now - t < 60.0] for k, v in self._ip_hits.items() if any(now - t < 60.0 for t in v)}
            hits = [t for t in self._ip_hits.get(ip, []) if now - t < 60.0]
            if len(hits) >= self.max_per_min:
                return False, f"单 IP 每分钟最多 {self.max_per_min} 次实时调用，请稍后再试"
            hits.append(now)
            self._ip_hits[ip] = hits
            self._day_count += cost
            return True, "ok"

    def stats(self) -> dict[str, Any]:
        with self._lock:
            return {"day": self._day_str, "used": self._day_count, "daily_cap": self.global_daily_cap}


class LiveAmapMcpClient:
    """Real JSON-RPC 2.0 client talking to Amap Official MCP Server (`https://mcp.amap.com/mcp`) with session auto-recovery."""

    def __init__(self, web_key: str, governor: GlobalQpsGovernor | None = None):
        self.web_key = web_key
        self.url = f"https://mcp.amap.com/mcp?key={web_key}"
        self._governor = governor or GlobalQpsGovernor(0.38)
        self._lock = threading.Lock()
        self._init_lock = threading.Lock()
        self._sid: str | None = None
        self._id = 0
        self._initialized = False

    def _reset_session(self) -> None:
        with self._lock:
            self._sid = None
            self._initialized = False

    def _post_rpc(self, method: str, params: dict[str, Any] | None = None, timeout: int = 8) -> dict[str, Any]:
        self._governor.wait()
        with self._lock:
            self._id += 1
            req_id = self._id
            sid = self._sid
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        if sid:
            headers["Mcp-Session-Id"] = sid
        payload = {"jsonrpc": "2.0", "id": req_id, "method": method, "params": params or {}}
        req = urllib.request.Request(
            self.url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            new_sid = resp.headers.get("Mcp-Session-Id") or resp.headers.get("mcp-session-id")
            if new_sid:
                with self._lock:
                    self._sid = new_sid
            raw = resp.read().decode("utf-8", errors="replace").strip()
            if raw.startswith("data:") or "\ndata:" in raw:
                for line in raw.splitlines():
                    if line.startswith("data:"):
                        cand = line[5:].strip()
                        if cand.startswith("{"):
                            return json.loads(cand)
            return json.loads(raw)

    def ensure_initialized(self) -> dict[str, Any]:
        if self._initialized:
            return {"ok": True, "cached_session": True}
        with self._init_lock:
            if self._initialized:
                return {"ok": True, "cached_session": True}
            res = self._post_rpc(
                "initialize",
                {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {"name": "cutone-live-agent", "version": "2.1.0"},
                },
            )
            with self._lock:
                self._initialized = True
            return res

    def call_tool(self, tool_name: str, arguments: dict[str, Any], retries: int = 2) -> dict[str, Any]:
        self.ensure_initialized()
        reinit_done = False
        for attempt in range(retries + 1):
            t0 = time.perf_counter()
            try:
                raw = self._post_rpc("tools/call", {"name": tool_name, "arguments": arguments})
            except urllib.error.HTTPError as e:
                if e.code in (400, 404) and not reinit_done:
                    reinit_done = True
                    self._reset_session()
                    self.ensure_initialized()
                    continue
                raise
            latency_ms = round((time.perf_counter() - t0) * 1000, 1)

            # Handle top-level JSON-RPC protocol error (e.g. expired session)
            if "error" in raw and raw["error"]:
                err_msg = str(raw["error"])
                if not reinit_done and any(k in err_msg.lower() for k in ("session", "not initialized", "invalid")):
                    reinit_done = True
                    self._reset_session()
                    self.ensure_initialized()
                    continue
                return {
                    "source": "Amap Official MCP Server (amap-sse-server 1.0.0)",
                    "endpoint": "https://mcp.amap.com/mcp",
                    "tool": tool_name,
                    "arguments": arguments,
                    "latency_ms": latency_ms,
                    "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "is_error": True,
                    "parsed": {"error": raw["error"]},
                }

            parsed = None
            is_error = bool(raw.get("result", {}).get("isError"))
            content = raw.get("result", {}).get("content", [])
            text_joined = ""
            for item in content:
                if item.get("type") == "text" and item.get("text"):
                    text_joined = item["text"]
                    try:
                        parsed = json.loads(text_joined)
                    except Exception:
                        parsed = {"text": text_joined}
                    break
            if is_error and "CUQPS" in text_joined and attempt < retries:
                time.sleep(0.75 * (attempt + 1))
                continue
            return {
                "source": "Amap Official MCP Server (amap-sse-server 1.0.0)",
                "endpoint": "https://mcp.amap.com/mcp",
                "tool": tool_name,
                "arguments": arguments,
                "latency_ms": latency_ms,
                "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
                "is_error": is_error,
                "parsed": parsed,
            }
        raise RuntimeError(f"MCP call_tool exhausted retries for {tool_name}")


# Official Amap POI typecodes for clean zero-noise 500m radar queries
AMAP_CATEGORY_TYPES: dict[str, str] = {
    "咖啡": "050500",
    "奶茶": "050600|050500",
    "茶饮": "050600|050500",
    "写字楼": "120201",
    "住宅小区": "120302",
    "餐厅": "050100|050200|050300",
    "火锅": "050117",
    "充电站": "011100",
    "书店": "061300",
    "药店": "090601",
    "商场": "060100",
}


class LiveAmapWebClient:
    """Direct Amap Web API v3 helper with shared QPS governor, status verification & retry on 10021."""

    def __init__(self, web_key: str, governor: GlobalQpsGovernor | None = None):
        self.web_key = web_key
        self._governor = governor or GlobalQpsGovernor(0.38)

    def _get(self, path: str, params: dict[str, Any], timeout: int = 8, retries: int = 2) -> tuple[dict[str, Any], float]:
        for attempt in range(retries + 1):
            self._governor.wait()
            t0 = time.perf_counter()
            q = {**params, "key": self.web_key}
            qs = urllib.parse.urlencode(q)
            with urllib.request.urlopen(f"https://restapi.amap.com/v3/{path}?{qs}", timeout=timeout) as r:
                data = json.loads(r.read().decode("utf-8"))
            ms = round((time.perf_counter() - t0) * 1000, 1)
            if str(data.get("status")) == "0" and str(data.get("infocode")) in ("10021", "10019", "10020") and attempt < retries:
                time.sleep(0.65 * (attempt + 1))
                continue
            return data, ms
        return {"status": "0", "info": "RETRY_EXHAUSTED"}, 0.0

    def walking_route(self, origin: str, destination: str) -> dict[str, Any]:
        data, ms = self._get("direction/walking", {"origin": origin, "destination": destination})
        if str(data.get("status")) != "1":
            return {"ok": False, "latency_ms": ms, "error": data.get("info", "API_ERROR")}
        paths = data.get("route", {}).get("paths", [])
        if not paths:
            return {"ok": False, "latency_ms": ms, "raw": data}
        p0 = paths[0]
        coords: list[list[float]] = []
        for step in p0.get("steps", []):
            poly = step.get("polyline", "")
            for pair in poly.split(";"):
                if "," in pair:
                    lon, lat = pair.split(",", 1)
                    coords.append([float(lon), float(lat)])
        return {
            "ok": True,
            "latency_ms": ms,
            "distance_m": int(p0.get("distance", 0)),
            "duration_s": int(p0.get("duration", 0)),
            "polyline": coords,
            "source": "Amap Web API v3/direction/walking",
        }

    def driving_route(self, origin: str, destination: str) -> dict[str, Any]:
        data, ms = self._get("direction/driving", {"origin": origin, "destination": destination, "extensions": "base"})
        if str(data.get("status")) != "1":
            return {"ok": False, "latency_ms": ms}
        paths = data.get("route", {}).get("paths", [])
        if not paths:
            return {"ok": False, "latency_ms": ms}
        p0 = paths[0]
        coords: list[list[float]] = []
        for step in p0.get("steps", []):
            poly = step.get("polyline", "")
            for pair in poly.split(";"):
                if "," in pair:
                    lon, lat = pair.split(",", 1)
                    coords.append([float(lon), float(lat)])
        if len(coords) > 120:
            step_n = max(1, len(coords) // 100)
            coords = coords[::step_n] + ([coords[-1]] if coords else [])
        return {
            "ok": True,
            "latency_ms": ms,
            "distance_m": int(p0.get("distance", 0)),
            "duration_s": int(p0.get("duration", 0)),
            "polyline": coords,
            "source": "Amap Web API v3/direction/driving",
        }

    def text_search(self, keywords: str, city: str) -> tuple[dict[str, Any] | None, float]:
        data, ms = self._get("place/text", {"keywords": keywords, "city": city, "citylimit": "true", "offset": 3})
        if str(data.get("status")) != "1":
            return None, ms
        pois = data.get("pois") or []
        if not pois:
            return None, ms
        p = pois[0]
        loc = str(p.get("location") or "")
        if "," not in loc:
            return None, ms
        lon, lat = map(float, loc.split(",", 1))
        return {
            "poiId": p.get("id", ""),
            "name": p.get("name", ""),
            "address": p.get("address", "") if isinstance(p.get("address"), str) else "",
            "location": loc,
            "lon": lon,
            "lat": lat,
            "typecode": p.get("typecode", ""),
        }, ms

    def around_search(self, location: str, keywords: str, radius: int = 1200) -> tuple[dict[str, Any] | None, float]:
        data, ms = self._get("place/around", {"location": location, "keywords": keywords, "radius": radius, "offset": 3})
        if str(data.get("status")) != "1":
            return None, ms
        pois = data.get("pois") or []
        if not pois:
            return None, ms
        p = pois[0]
        loc = str(p.get("location") or "")
        if "," not in loc:
            return None, ms
        lon, lat = map(float, loc.split(",", 1))
        return {
            "poiId": p.get("id", ""),
            "name": p.get("name", ""),
            "address": p.get("address", "") if isinstance(p.get("address"), str) else "",
            "location": loc,
            "lon": lon,
            "lat": lat,
            "typecode": p.get("typecode", ""),
        }, ms

    def weather(self, city: str) -> tuple[dict[str, Any], float]:
        return self._get("weather/weatherInfo", {"city": city, "extensions": "all"})

    def around_count(self, location: str, keywords: str, radius: int = 500) -> tuple[int | None, list[str], float]:
        """Returns (count_or_None_on_error, sample_names, latency_ms) — never returns fake 0 on QPS error."""
        params: dict[str, Any] = {"location": location, "radius": radius, "offset": 10, "page": 1}
        typecode = AMAP_CATEGORY_TYPES.get(keywords)
        if typecode:
            params["types"] = typecode
            # Keep keyword for narrow specialty categories like 奶茶/火锅 so sub-brands filter sharply
            if keywords in ("奶茶", "茶饮", "火锅", "潮玩"):
                params["keywords"] = keywords
        else:
            params["keywords"] = keywords
        data, ms = self._get("place/around", params)
        if str(data.get("status")) != "1":
            return None, [], ms
        pois = data.get("pois") or []
        try:
            cnt = int(data.get("count", len(pois)))
        except (TypeError, ValueError):
            cnt = len(pois)
        names = [str(p.get("name", "")) for p in pois[:5] if p.get("name")]
        return cnt, names, ms


class LiveQianyuClient:
    """Rate-limited Qianyu Open API client supporting 1-credit `personal_map` & async submit/poll `isochrone`."""

    def __init__(self, qianyu_key: str):
        self.qianyu_key = qianyu_key
        self.base = "https://aicloud.amap.com/rest/api/qianyu"

    def submit_isochrone(
        self,
        lon: float,
        lat: float,
        origin_name: str,
        minutes: int = 15,
        exclude_water: bool = True,
    ) -> dict[str, Any]:
        """Fast non-blocking submit (<2s) returning taskId + taskType so frontend polls without Nginx timeout."""
        t0 = time.perf_counter()
        salt = hashlib.md5(f"{lon:.5f},{lat:.5f},{minutes},{int(exclude_water)},{time.time_ns()}".encode()).hexdigest()[:10]
        req_id = f"cutone-iso-{salt}"
        body = {
            "requestId": req_id,
            "request": {
                "location": f"{lon:.6f},{lat:.6f}",
                "travelTimeMinutes": int(minutes),
                "transportModeCode": 2,
                "calculateMethod": 2,
                "smooth": True,
                "excludeWater": bool(exclude_water),
                "originName": str(origin_name)[:40],
            },
        }
        req = urllib.request.Request(
            f"{self.base}/task/submit/isochrone",
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers={"key": self.qianyu_key, "Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            sub = json.loads(resp.read().decode("utf-8"))
        if sub.get("code") != 0:
            raise RuntimeError(f"千舆等时圈提交失败: {sub.get('message') or sub}")
        return {
            "ok": True,
            "status": "pending",
            "taskId": sub["data"]["taskId"],
            "taskType": sub["data"]["taskType"],
            "submit_traceId": sub.get("traceId", ""),
            "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
            "minutes": minutes,
            "excludeWater": exclude_water,
            "cost_credits": 250,
        }

    def poll_isochrone_once(self, task_id: str, task_type: str, minutes: int = 15, exclude_water: bool = True) -> dict[str, Any]:
        """0-credit single status check; fetches & parses all MultiPolygon rings when status == 2."""
        qs = urllib.parse.urlencode({"taskId": task_id, "taskType": task_type})
        sreq = urllib.request.Request(f"{self.base}/task/status?{qs}", headers={"key": self.qianyu_key})
        with urllib.request.urlopen(sreq, timeout=10) as sr:
            st = json.loads(sr.read().decode("utf-8"))
        d = st.get("data", {})
        status = d.get("status")
        if status == 2:
            rreq = urllib.request.Request(f"{self.base}/task/result?{qs}", headers={"key": self.qianyu_key})
            with urllib.request.urlopen(rreq, timeout=12) as rr:
                res = json.loads(rr.read().decode("utf-8"))
            result = (res.get("data") or {}).get("result") or {}
            poly_str = str(result.get("polygon") or "")
            rings: list[list[list[float]]] = []
            for part in poly_str.split("|"):
                ring: list[list[float]] = []
                for pt in part.split(";"):
                    if "," in pt:
                        a, b = pt.split(",", 1)
                        try:
                            ring.append([float(a), float(b)])
                        except ValueError:
                            pass
                if len(ring) >= 3:
                    rings.append(ring)
            main_ring = max(rings, key=len) if rings else []
            area_km2 = round(sum(_ring_area_km2(rg) for rg in rings), 3)
            return {
                "ok": True,
                "status": "done",
                "taskId": task_id,
                "traceId": res.get("traceId", ""),
                "executionTime": d.get("executionTime"),
                "excludeWater": exclude_water,
                "minutes": minutes,
                "polygon": main_ring,
                "polygons": rings,
                "area_km2": area_km2,
                "cost_credits": 250,
                "provider": "Amap Qianyu Open API (isochrone)",
            }
        if status == 3:
            return {"ok": False, "status": "failed", "taskId": task_id, "error": f"千舆任务失败: {d}"}
        return {"ok": True, "status": "running", "taskId": task_id, "statusName": d.get("statusName", "计算中")}

    def create_personal_map(self, org_name: str, title: str, points: list[dict[str, Any]]) -> dict[str, Any]:
        clean_pts = []
        seen = set()
        for p in points:
            pid = str(p.get("poiId") or "").strip()
            if not pid or pid in seen:
                continue
            seen.add(pid)
            clean_pts.append({
                "name": str(p.get("name", ""))[:60],
                "poiId": pid,
                "lon": float(p["lon"]),
                "lat": float(p["lat"]),
            })
        if not clean_pts:
            raise ValueError("个人地图需要至少 1 个带真实高德 poiId 的地点")
        body = {
            "request": {
                "orgName": org_name[:120],
                "sceneType": 2,
                "lineList": [{"title": title[:80], "pointInfoList": clean_pts}],
            }
        }
        t0 = time.perf_counter()
        req = urllib.request.Request(
            f"{self.base}/lbs/personal-map",
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers={"key": self.qianyu_key, "Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            out = json.loads(resp.read().decode("utf-8"))
        out["latency_ms"] = round((time.perf_counter() - t0) * 1000, 1)
        return out


def _ring_area_km2(ring: list[list[float]]) -> float:
    if len(ring) < 3:
        return 0.0
    lat0 = sum(p[1] for p in ring) / len(ring)
    kx = 111.320 * math.cos(math.radians(lat0))
    ky = 110.574
    area = 0.0
    for i in range(len(ring)):
        x1, y1 = ring[i][0] * kx, ring[i][1] * ky
        x2, y2 = ring[(i + 1) % len(ring)][0] * kx, ring[(i + 1) % len(ring)][1] * ky
        area += x1 * y2 - x2 * y1
    return round(abs(area) * 0.5, 3)
