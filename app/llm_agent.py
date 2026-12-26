#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
True Multi-Step OpenAI-Compatible Function-Calling Spatial AI Agent + Live Telemetry Ring
for "少摆一站 · CUT ONE" v3.0 (Zero external dependencies, Python 3.10+ stdlib).

Design principles:
1. Genuine Agentic ReAct Tool-Calling when an OpenAI-compatible LLM key is available
   (env `LLM_API_KEY` or optional session-scoped request header/body override, never logged or saved).
2. Exposes 6 real, verifiable tools backed by Amap Qianyu Open API data, Amap Official MCP,
   Amap Web Service API, and CutOne's certified mathematical kernel.
3. Transparent honest mode reporting (`llm_tool_calling` vs `deterministic_spatial_engine`):
   never pretends regex is an LLM, and never crashes when no LLM key is configured.
4. Thread-safe `ApiTelemetryRing` capturing live sanitized Amap/Qianyu/MCP/LLM calls with
   parameters, latency_ms, credits, and traceId for the judge-facing Audit Console.
"""
from __future__ import annotations

import ipaddress
import json
import re
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
from datetime import datetime, timezone
from typing import Any, Callable


class ApiTelemetryRing:
    """Thread-safe bounded ring buffer logging real Amap/Qianyu/MCP/Agent calls (zero secrets)."""

    def __init__(self, maxlen: int = 150):
        self._lock = threading.Lock()
        self._events: deque[dict[str, Any]] = deque(maxlen=maxlen)
        self._seq = 0
        self._counts_by_provider: dict[str, int] = {}

    def record(
        self,
        provider: str,
        tool: str,
        params: dict[str, Any] | None = None,
        ok: bool = True,
        latency_ms: float = 0.0,
        credits: int = 0,
        trace_id: str = "",
        summary: str = "",
    ) -> dict[str, Any]:
        safe_params: dict[str, Any] = {}
        for k, v in (params or {}).items():
            kl = str(k).lower()
            if any(s in kl for s in ("key", "secret", "token", "auth", "password")):
                continue
            sv = str(v)
            safe_params[str(k)] = sv[:120] + ("…" if len(sv) > 120 else "")
        with self._lock:
            self._seq += 1
            ev = {
                "seq": self._seq,
                "ts": datetime.now(timezone.utc).strftime("%H:%M:%S"),
                "provider": provider,
                "tool": tool,
                "params": safe_params,
                "ok": bool(ok),
                "latency_ms": round(float(latency_ms), 1),
                "credits": int(credits),
                "trace_id": str(trace_id or "")[:64],
                "summary": str(summary or "")[:220],
            }
            self._events.appendleft(ev)
            self._counts_by_provider[provider] = self._counts_by_provider.get(provider, 0) + 1
            return ev

    def snapshot(self, limit: int = 60) -> dict[str, Any]:
        with self._lock:
            items = list(self._events)[: max(1, min(150, int(limit)))]
            return {
                "total_recorded": self._seq,
                "counts_by_provider": dict(self._counts_by_provider),
                "events": items,
            }


SPATIAL_AGENT_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "solve_hangzhou_coalition",
            "description": "使用高德千舆实采7联盟精确去重数据集求解杭州西湖走廊(A湖滨银泰/B嘉里中心/C武林广场)最优组合，支持预算站数k、目标客群、地铁步行红线、必选/禁用站点与差异租金ROI优化。",
            "parameters": {
                "type": "object",
                "properties": {
                    "budget_k": {"type": "integer", "enum": [1, 2, 3], "description": "保留站点数"},
                    "audience_id": {
                        "type": "string",
                        "enum": ["all", "gen_z", "prime_office", "mature_family", "female_core", "silver_60"],
                    },
                    "max_walk_min": {"type": ["number", "null"], "description": "站到地铁口步行红线(分钟)，null表示不限"},
                    "disabled_slots": {"type": "array", "items": {"type": "string", "enum": ["A", "B", "C"]}},
                    "required_slots": {"type": "array", "items": {"type": "string", "enum": ["A", "B", "C"]}},
                    "use_rent_cost": {"type": "boolean", "description": "是否启用差异租金权重(A 1.8 / B 1.3 / C 1.0)"},
                    "optimize_by": {"type": "string", "enum": ["coverage", "roi"]},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "evaluate_social_equity",
            "description": "运行「城市便民·15分钟银发服务驿站（康养/助餐/便民志愿）」社会价值求解器，基于千舆实测60+银发人群覆盖、12处公共入口可达率、最坏步行时间Min-Max公平保障与少建1站减少重复基建测算。",
            "parameters": {
                "type": "object",
                "properties": {
                    "budget_k": {"type": "integer", "enum": [1, 2, 3]},
                    "max_walk_min": {"type": ["number", "null"]},
                    "disabled_slots": {"type": "array", "items": {"type": "string", "enum": ["A", "B", "C"]}},
                    "required_slots": {"type": "array", "items": {"type": "string", "enum": ["A", "B", "C"]}},
                    "facility_type": {"type": "string", "description": "公共服务类型，如 15分钟银发便民服务驿站 / 社区康养助餐点 / 应急物资集散点"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "inspect_5site_celf_and_barriers",
            "description": "查询杭州5站(A湖滨/B嘉里/C武林/D钱江新城万象城/E吴山广场)真实在线CELF懒惰贪心剪枝实跑结果与上海黄浦江跨江硬水域断层(外滩×陆家嘴)实测对比证据。",
            "parameters": {
                "type": "object",
                "properties": {
                    "focus": {"type": "string", "enum": ["all", "celf_5site", "shanghai_barrier"]},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "compute_commercial_roi",
            "description": "基于真实精确去重人数测算『少摆一站』的线下实效CPM（元/万真实去重设备）、增开第3站的边际获客溢价倍数与反推保本所需日均单量及腹地渗透率。",
            "parameters": {
                "type": "object",
                "properties": {
                    "coalition_key": {"type": "string", "enum": ["A", "B", "C", "AB", "AC", "BC", "ABC"]},
                    "unit_cost_wan": {"type": "number", "description": "单站单期综合成本(万元)，默认12"},
                    "gross_margin_pct": {"type": "number", "description": "毛利率(%)，默认65"},
                    "aov_rmb": {"type": "number", "description": "客单价(元)，默认68"},
                    "use_rent_cost": {"type": "boolean", "description": "是否按商圈差异租金加权分配成本"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "query_amap_poi_and_weather",
            "description": "实时调用高德开放平台Web API/MCP查询杭州三站500米范围内指定业态或公共设施密度(如咖啡/茶饮/新能源/药店/医院/充电站)及杭州实时天气。",
            "parameters": {
                "type": "object",
                "properties": {
                    "category": {"type": "string", "description": "业态或设施关键词，如 咖啡 / 新能源汽车 / 药店 / 医院"},
                    "city": {"type": "string", "description": "城市名，默认 杭州"},
                },
                "required": ["category"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "explore_any_city_sites",
            "description": "实时调用高德官方MCP与Web API对中国任意城市的2至6个候选地点进行地理消歧、地铁步行核验、500m竞品雷达与硬红线选址排序。",
            "parameters": {
                "type": "object",
                "properties": {
                    "city": {"type": "string", "description": "目标城市，如 上海 / 北京 / 深圳 / 成都"},
                    "sites": {"type": "array", "items": {"type": "string"}, "minItems": 2, "maxItems": 6},
                    "budget_k": {"type": "integer", "minimum": 1, "maximum": 5},
                    "category": {"type": "string", "description": "业态关键词，如 咖啡 / 新能源 / 社区医疗"},
                    "max_walk_min": {"type": ["number", "null"], "description": "地铁步行红线(分钟)"},
                },
                "required": ["city", "sites"],
            },
        },
    },
]

_SYSTEM_PROMPT = """你是「少摆一站 · CUT ONE v3.2」空间选址分析助手（依托高德千舆 Open API、高德官方 MCP Server 与精确容斥内核）。
严格纪律：
1. 所有涉及具体人数、面积、步行时长、覆盖率、CELF 节省积分、上海黄浦江水障面积的数字，必须先调用工具获取真实返回再引用，严禁编造任何数字。
2. 针对用户问题主动组合调用 1–3 个最相关工具（商业选址联动 `solve_hangzhou_coalition` + `compute_commercial_roi` + `query_amap_poi_and_weather`；15 分钟银发便民驿站调用 `evaluate_social_equity`；5 站 CELF 或上海水障调用 `inspect_5site_celf_and_barriers`；全国其他城市调用 `explore_any_city_sites`）。
3. 回答克制、平实、结论先行、避免夸张营销感叹号与过路客流虚构 GMV，严格区分腹地曝光 CPM 与门店实际转化。"""


def _sanitize_err(msg: Any) -> str:
    s = str(msg or "")
    s = re.sub(r"(?i)(key|token|secret|authorization)[=:\s]+[^\s&\"']+", r"\1=***", s)
    s = re.sub(r"\bsk-[A-Za-z0-9_-]{10,}\b", "sk-***", s)
    s = re.sub(r"[A-Za-z]:\\[^\s\"']+", "<path>", s)
    return s[:180]


def _validate_https_public_url(base_url: str) -> tuple[bool, str]:
    """Strict SSRF guard: allow public HTTPS hosts only, reject loopback/private/link-local/reserved IPs."""
    try:
        parsed = urllib.parse.urlparse(base_url.strip())
    except Exception:
        return False, "模型接口 URL 格式无效"
    if parsed.scheme.lower() != "https":
        return False, "安全策略仅允许 https:// 公网模型接口"
    host = (parsed.hostname or "").strip().lower()
    if not host or host in ("localhost", "127.0.0.1", "0.0.0.0", "::1") or host.endswith(".local") or host.endswith(".internal"):
        return False, "安全策略拒绝内网或回环地址"
    try:
        infos = socket.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)
    except Exception:
        return False, "模型接口域名解析失败"
    if not infos:
        return False, "模型接口无可用公网解析记录"
    for _, _, _, _, sockaddr in infos:
        ip = ipaddress.ip_address(sockaddr[0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
            return False, "安全策略拒绝解析至私有或保留网段的地址"
    return True, "ok"


def _post_openai_chat(
    base_url: str,
    api_key: str,
    model: str,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]],
    timeout: int = 35,
) -> dict[str, Any]:
    ok_u, reason = _validate_https_public_url(base_url)
    if not ok_u:
        raise ValueError(reason)
    url = base_url.rstrip("/")
    if not url.endswith("/chat/completions"):
        url = url + "/chat/completions"
    payload = {
        "model": model,
        "messages": messages,
        "tools": tools,
        "tool_choice": "auto",
        "temperature": 0.2,
        "max_tokens": 900,
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "CutOne-Spatial-Agent/3.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def run_llm_tool_loop(
    query: str,
    history: list[dict[str, str]],
    llm_cfg: dict[str, str],
    tool_executor: Callable[[str, dict[str, Any]], dict[str, Any]],
    telemetry: ApiTelemetryRing | None = None,
    max_rounds: int = 4,
) -> dict[str, Any]:
    """
    Executes a genuine multi-step OpenAI-compatible Function-Calling loop.
    Returns {ok, answer, steps, tool_outputs, model, llm_rounds, error}.
    """
    api_key = (llm_cfg.get("api_key") or "").strip()
    base_url = (llm_cfg.get("base_url") or "https://api.openai.com/v1").strip()
    model = (llm_cfg.get("model") or "gpt-4o-mini").strip()
    if not api_key:
        return {"ok": False, "error": "no_llm_key"}

    messages: list[dict[str, Any]] = [{"role": "system", "content": _SYSTEM_PROMPT}]
    for h in (history or [])[-6:]:
        role = h.get("role")
        content = str(h.get("content") or "").strip()
        if role in ("user", "assistant") and content:
            messages.append({"role": role, "content": content[:1200]})
    messages.append({"role": "user", "content": query})

    steps: list[dict[str, Any]] = []
    tool_outputs: dict[str, Any] = {}

    for rnd in range(1, max_rounds + 1):
        t0 = time.perf_counter()
        try:
            resp = _post_openai_chat(base_url, api_key, model, messages, SPATIAL_AGENT_TOOLS, timeout=35)
        except urllib.error.HTTPError as e:
            err_body = ""
            try:
                err_body = _sanitize_err(e.read().decode("utf-8", errors="ignore")[:240])
            except Exception:
                pass
            if telemetry:
                telemetry.record("llm_agent", f"chat/{model}", {"round": rnd}, ok=False, latency_ms=(time.perf_counter() - t0) * 1000, summary=f"HTTP {e.code}")
            return {"ok": False, "error": f"LLM HTTP {e.code}: {err_body}"}
        except Exception as e:
            clean_e = _sanitize_err(e)
            if telemetry:
                telemetry.record("llm_agent", f"chat/{model}", {"round": rnd}, ok=False, latency_ms=(time.perf_counter() - t0) * 1000, summary=clean_e)
            return {"ok": False, "error": f"LLM 请求失败: {clean_e}"}

        lat_ms = round((time.perf_counter() - t0) * 1000, 1)
        choices = resp.get("choices") or []
        if not choices:
            return {"ok": False, "error": "LLM 返回空 choices"}
        msg = choices[0].get("message") or {}
        tool_calls = msg.get("tool_calls") or []
        if telemetry:
            telemetry.record(
                "llm_agent",
                f"chat/{model}",
                {"round": rnd, "tool_calls": len(tool_calls)},
                ok=True,
                latency_ms=lat_ms,
                trace_id=str(resp.get("id", ""))[:40],
                summary=f"Round {rnd} ({len(tool_calls)} tool calls)",
            )

        if not tool_calls:
            answer = str(msg.get("content") or "").strip()
            steps.append({
                "stage": f"LLM Synthesis · {model} (第 {rnd} 轮)",
                "tool": f"openai_compatible:{model}",
                "detail": f"综合 {len(tool_outputs)} 项实测工具证据生成最终决策（耗时 {lat_ms}ms）",
            })
            return {
                "ok": True,
                "answer": answer,
                "steps": steps,
                "tool_outputs": tool_outputs,
                "model": model,
                "llm_rounds": rnd,
            }

        # Append assistant tool-call message
        messages.append({
            "role": "assistant",
            "content": msg.get("content") or "",
            "tool_calls": tool_calls,
        })

        for idx_tc, tc in enumerate(tool_calls):
            tc_id = tc.get("id") or f"call_{rnd}_{idx_tc}"
            fn = tc.get("function") or {}
            fn_name = str(fn.get("name") or "")
            if idx_tc >= 5:
                # OpenAI protocol requires a matching tool message for EVERY tool_call_id!
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc_id,
                    "name": fn_name,
                    "content": json.dumps({"ok": False, "error": "本轮最多执行 5 次工具调用，已跳过超限调用"}, ensure_ascii=False),
                })
                continue
            raw_args = fn.get("arguments") or "{}"
            try:
                args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
            except Exception:
                args = {}

            et0 = time.perf_counter()
            try:
                out = tool_executor(fn_name, args)
            except Exception as ex:
                out = {"ok": False, "error": _sanitize_err(ex)}
            ems = round((time.perf_counter() - et0) * 1000, 1)
            tool_outputs[fn_name] = out
            steps.append({
                "stage": f"LLM Tool Call · {fn_name}",
                "tool": f"{fn_name}({json.dumps(args, ensure_ascii=False)[:110]})",
                "detail": _sanitize_err(out.get("summary") or json.dumps(out, ensure_ascii=False)[:180]) + f"（{ems}ms）",
                "args": args,
                "latency_ms": ems,
            })
            # Send compact grounded JSON back to LLM (avoid bloating context with giant polygons)
            compact_for_llm = out.get("llm_view", out)
            messages.append({
                "role": "tool",
                "tool_call_id": tc_id,
                "name": fn_name,
                "content": json.dumps(compact_for_llm, ensure_ascii=False)[:3200],
            })

    return {"ok": False, "error": "达到最大工具轮次未收敛"}
