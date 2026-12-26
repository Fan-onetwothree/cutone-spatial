"""CUT ONE · reusable decision functions and command-line reports (Python 3.10+)."""
from __future__ import annotations

import argparse
import csv
import json
import mmap
import os
import re
import sys
import unicodedata
from pathlib import Path

from app.amap_clients import GlobalQpsGovernor, LiveAmapMcpClient, LiveAmapWebClient
from app.spatial_math import (
    ALL_SLOTS, AUDIENCE_PRESETS, COST_PRESETS, analyze_demographics,
    compute_commercial_roi, evaluate_cut_one, evaluate_social_equity, run_celf_scaling_benchmark,
)

ROOT = Path(__file__).resolve().parent
BASE = ROOT / "data/hangzhou_cutone_bundle.json"
EXPANSION = ROOT / "data/v3_expansion_bundle.json"
NO_EXPANSION = "未找到 data/v3_expansion_bundle.json，扩展证据不可用。"
TOKENS = re.compile(rb'"[^"\\]*(?:\\.[^"\\]*)*"|[][{}]')


class InputError(ValueError):
    """Safe, user-facing message. Never interpolate upstream exceptions or keys."""


def sections(path: Path, *keys: str) -> dict:
    """Decode only named object/array sections with unique keys in the bundle."""
    result = {}
    with path.open("rb") as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
        for key in keys:
            start = re.search(rb'"' + re.escape(key.encode()) + rb'"\s*:\s*(?=[{\[])', data)
            if not start:
                raise InputError(f"数据包缺少 {key}，请核对采集版本。")
            depth = 0
            for token in TOKENS.finditer(data, start.end()):
                char = data[token.start()]
                if char == 34:  # Skip JSON strings, including escaped quotes and brackets.
                    continue
                depth += 1 if char in b"[{" else -1
                if depth == 0:
                    result[key] = json.loads(data[start.end():token.end()])
                    break
            else:
                raise InputError(f"数据段 {key} 尚未写完。")
    return result


def load_base(bundle_path: Path | None = None) -> dict:
    src = bundle_path or BASE
    if not src.is_file():
        raise InputError(f"未找到数据包：{src.name}")
    bundle = sections(src, "meta", "sites", "coalitions_isochrone", "corridor_probes")
    bundle["personal_maps"] = {}  # No app deep links or share tokens in machine output.
    return bundle


def check_walk(minutes: float | None) -> None:
    if minutes is not None and not 0 < minutes <= 1440:
        raise InputError("地铁步行红线应在 0 至 1440 分钟之间且大于 0。")


def solve(k=2, audience="all", max_walk=None, rent_cost=False, optimize="coverage",
          disable=(), require=(), bundle=None) -> dict:
    check_walk(max_walk)
    if set(disable) & set(require) or len(set(require)) > k:
        raise InputError("禁用与必选站不能重叠，必选站数不能超过 k。")
    data_bundle = load_base(bundle)
    preset = COST_PRESETS["commercial_rent" if rent_cost else "uniform"]
    ev = evaluate_cut_one(
        data_bundle, budget_k=k, disabled_slots=list(disable), required_slots=list(require),
        audience_id=audience, site_costs=preset["costs"], optimize_by=optimize,
        max_walk_min=max_walk, corridor_reach_min=15.0,
    )
    if max_walk is not None and any(s["metro_walk_sec"] is None for s in ev["slot_status"].values()):
        raise InputError("地铁步行证据缺失，无法核验硬红线。")
    demo = analyze_demographics(data_bundle)
    pick = ev["best"] or ev["fallback_best"]
    actions = []
    for site in data_bundle["sites"]:
        slot = site["slot"]
        status = ev["slot_status"][slot]
        action = "优先踏勘" if pick and slot in pick["slots"] else "备选"
        if not status["feasible"]:
            action = "排除"
        elif not pick:
            action = "无可行方案"
        actions.append({
            "slot": slot, "site": status["name"], "action": action,
            "location": site["location"], "metro": status["metro_name"],
            "walk_s": status["metro_walk_sec"], "cost": status["cost"],
            "reason": "；".join(status["reasons"]) or ("现场核验出入口和场地" if action == "优先踏勘" else ""),
        })
    return {
        **{key: ev[key] for key in (
            "budget_k", "audience", "max_walk_min", "corridor_reach_min", "optimize_by",
            "site_costs", "slot_status", "abc_total", "abc_target_metric", "exclusive_loss",
            "exclusive_loss_err", "exclusive_clamped", "evaluations", "pareto_keys",
            "best", "fallback_best",
        )},
        "window": data_bundle["meta"]["window"], "cost_preset": preset["name"],
        "required_slots": list(require), "disabled_slots": list(disable),
        "coalition_devices": {key: row["devices"] for key, row in data_bundle["coalitions_isochrone"].items()},
        "demographics": {key: demo[key] for key in ("js_divergence", "occ_js_ratio_ac_vs_ab")},
        "metric_note": "全量为联盟去重设备数，细分为联盟画像占比估算。ROI 表示每单位成本触达。",
        "actions": actions,
    }


def social(k=2, max_walk=4.5, disable=(), require=(), bundle=None) -> dict:
    check_walk(max_walk)
    data_bundle = load_base(bundle)
    data_bundle["math_audit"] = sections(bundle or BASE, "math_audit")["math_audit"]
    res = evaluate_social_equity(
        data_bundle,
        budget_k=k,
        max_walk_min=max_walk,
        disabled_slots=list(disable),
        required_slots=list(require),
    )
    probes = data_bundle["corridor_probes"]
    for row in res.get("ranking") or []:
        walks = {i: min(p["walk_sec"][s] for s in row["slots"]) for i, p in enumerate(probes)}
        row["worst_walk_sec"] = max(walks.values())
        row["worst_entrances"] = [probes[i].get("name", str(i + 1)) for i, sec in walks.items() if sec == row["worst_walk_sec"]]
    res["window"] = data_bundle["meta"]["window"]
    res["method"] = "同 k 可行组内极差归一化：60+ 银发估算 50% + 15 分钟入口可达率 30% + 最坏步行反向 20%（同步列纯 Min-Max）。"
    return res


def roi_cmd(coalition="AC", unit_cost=12.0, gross_margin=65.0, aov=68.0, rent_cost=False, bundle=None) -> dict:
    src = bundle or BASE
    data_bundle = sections(src, "meta", "math_audit")
    return compute_commercial_roi(
        data_bundle,
        coalition_key=coalition,
        unit_cost_wan=unit_cost,
        gross_margin_pct=gross_margin,
        aov_rmb=aov,
        use_rent_cost=rent_cost,
    )


def celf() -> dict:
    result = {"celf_real": None, "synthetic": run_celf_scaling_benchmark()}
    if not EXPANSION.is_file():
        return {**result, "note": NO_EXPANSION}
    data = sections(EXPANSION, "celf_real", "meta")
    real = data["celf_real"]
    # A skipped coalition that already exists in the base cache saves no new credits.
    cached = set(sections(BASE, "coalitions_isochrone")["coalitions_isochrone"])
    paid = set()
    for row in real["winners"]:
        skipped = ["".join(sorted(row["coalition_key"].replace(row["added_slot"], "") + s))
                   for s in row["pruned_candidates"]]
        row["skipped_coalitions"] = skipped
        row["avoided_new_credits"] = len(set(skipped) - cached - paid) * 500
        paid.update(skipped)
    return {
        **result, "celf_real": real, "avoided_new_credits": len(paid - cached) * 500,
        "window": data["meta"]["window"],
        "note": "回放杭州五站在线账本。每次画像查询 500 分。原账本按冷启动折算，"
                "新增节省按朴素贪心同路径扣除既有七联盟缓存，非账户退款。合成基准不计积分。",
    }


def barrier() -> dict:
    hz = sections(BASE, "water_exclusion_audit_A")["water_exclusion_audit_A"]
    result = {
        "water_exclusion_audit_A": {k: v for k, v in hz.items() if not k.startswith("polygon")},
        "shanghai_huangpu_barrier": None,
        "method": "杭州比较同站剔水前后面积，上海比较双站 1 km 圆与 15 分钟剔水步行圈交集。"
                  "几何重叠不能换算为重复设备数。",
    }
    if not EXPANSION.is_file():
        return {**result, "note": NO_EXPANSION}
    sh = sections(EXPANSION, "shanghai_huangpu_barrier")["shanghai_huangpu_barrier"]
    sh.pop("personal_map", None)
    sh["cross_river_walking"].pop("polyline", None)
    sh["sites"] = [{k: site[k] for k in (
        "short_name", "raw_area_km2", "water_excluded_area_km2", "water_removed_km2",
        "water_taskId", "raw_taskId",
    )} for site in sh["sites"]]
    return {**result, "shanghai_huangpu_barrier": sh}


def web_key() -> str:
    key = os.environ.get("AMAP_WEB_KEY", "").strip()
    path = ROOT / ".env.local"
    if not key and path.is_file():
        with path.open(encoding="utf-8-sig") as stream:
            for line in stream:
                name, sep, value = line.partition("=")
                if sep and name.strip() == "AMAP_WEB_KEY":
                    key = value.strip().strip("'\"")
                    break
    if not key:
        raise InputError("请设置环境变量 AMAP_WEB_KEY，或在项目根目录 .env.local 中填写 "
                         "AMAP_WEB_KEY=<高德 Web 服务 Key>。请勿提交该文件。")
    return key


class LiveSurvey:
    """Share a QPS governor across both transports. Record successful source per step."""

    def __init__(self, key):
        throttle = GlobalQpsGovernor(min_interval=0.38)
        self.mcp = LiveAmapMcpClient(key, governor=throttle)
        self.web = LiveAmapWebClient(key, governor=throttle)
        self.traces = []

    def attempt(self, name, call):
        try:
            value = call()
        except (OSError, ValueError, KeyError, TypeError, IndexError, RuntimeError):
            value = None  # Do not echo URLs, response bodies or credentials.
        self.traces.append({"tool": name, "ok": value is not None})
        return value

    def poi(self, tool, args, fallback):
        from app.server import enrich_poi_via_mcp_detail, parse_first_poi

        def lookup():
            response = self.mcp.call_tool(tool, args)
            item = None if response.get("is_error") else parse_first_poi(response)
            if item:
                return enrich_poi_via_mcp_detail(self.mcp, item, self.traces)
            return None

        return self.attempt(tool, lookup) or self.attempt("Web/" + tool, lambda: fallback()[0])

    def walk(self, origin, destination):
        from app.server import parse_mcp_walk

        def route():
            response = self.mcp.call_tool("maps_direction_walking", {
                "origin": origin, "destination": destination,
            })
            return {} if response.get("is_error") else parse_mcp_walk(response)

        for name, call in (("maps_direction_walking", route),
                           ("Web/direction/walking", lambda: self.web.walking_route(origin, destination))):
            result = self.attempt(name, call)
            if result and result.get("ok") and (result.get("duration_s") or 0) > 0:
                return {"duration_s": result["duration_s"], "distance_m": result.get("distance_m"),
                        "source": name}
            self.traces[-1]["ok"] = False
        return None

    def site(self, city, query, category, max_walk):
        from app.server import _score_national_site

        poi = self.poi("maps_text_search", {"keywords": query, "city": city, "citylimit": "true"},
                       lambda: self.web.text_search(query, city))
        if not poi or not poi.get("location"):
            return {"query": query, "metro_status": "unresolved"}
        loc = poi["location"]
        metro = self.poi("maps_around_search", {"keywords": "地铁站", "location": loc, "radius": "1200"},
                         lambda: self.web.around_search(loc, "地铁站", 1200))
        walk = self.walk(loc, metro["location"]) if metro and metro.get("location") else None
        status = "unknown"
        if walk:
            status = "pass" if walk["duration_s"] <= round(max_walk * 60) else "fail"
        radar = {"radius_m": 500, "category": category}
        for field, keyword in (("competitor", category), ("office", "写字楼"), ("residential", "住宅小区")):
            radar[field + "_count"] = self.attempt(
                "Web/place/around/" + field, lambda kw=keyword: self.web.around_count(loc, kw, 500)[0])
        record = {**poi, "query": query, "metro": (metro or {}).get("name"), "nearest_metro": walk,
                  "metro_status": status, "poi_radar": radar}
        record["opportunity_score"] = _score_national_site(record)
        return record


def explore(city, sites, k=2, category="咖啡", max_walk=10.0) -> dict:
    check_walk(max_walk)
    city, category = city.strip(), category.strip()
    sites = [s.strip() for s in sites]
    if not 1 <= len(city) <= 24 or not 1 <= len(category) <= 16:
        raise InputError("城市需 1–24 字，业态需 1–16 字。")
    if not 2 <= len(sites) <= 6 or k > len(sites) or len(set(sites)) != len(sites):
        raise InputError("请提供 2–6 个不同候选点，k 不得超过点位数。")
    if any(not 1 <= len(s) <= 40 for s in sites) or any(
            not s.isprintable() for s in [city, category, *sites]):
        raise InputError("候选点限 1–40 字，查询条件不得包含控制字符。")
    client = LiveSurvey(web_key())
    rows, seen = [], set()
    for slot, query in zip("ABCDEF", sites):
        row = client.site(city, query, category, max_walk)
        row["slot"] = slot
        identity = row.get("poiId") or row.get("location")
        if identity and identity in seen:
            row["metro_status"] = "duplicate"
        if identity:
            seen.add(identity)
        rows.append(row)
    if not seen:
        raise InputError("未解析到任何点位，请检查城市和关键词、网络、Web 服务 Key 与配额。")
    ranking = sorted((r for r in rows if r["metro_status"] == "pass"),
                     key=lambda r: (-r["opportunity_score"], r["slot"]))
    return {
        "city": city, "category": category, "max_walk_min": max_walk, "budget_k": k,
        "sites": rows, "ranking": [r["slot"] for r in ranking],
        "recommended_k_sites": [r["slot"] for r in ranking[:k]] if len(ranking) >= k else [],
        "traces": client.traces,
        "method": "城市限定首个 POI，1.2 km 内地铁检索首项。仅步行通过且不重复的站参与排名。"
                  "按单站机会分排序，500 m 雷达缺测为 null，评分使用中性先验。无千舆联盟去重。",
    }


def display(value):
    if value is None:
        return "—"
    return " ".join(str(value).splitlines())


def width(text):
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)


def grid(headers, records, fmt):
    rows = [[display(x) for x in row] for row in [headers, *records]]
    if fmt == "csv":
        writer = csv.writer(sys.stdout)
        for row in rows:
            writer.writerow(["'" + cell if cell.lstrip().startswith(("=", "+", "-", "@")) else cell
                             for cell in row])
    elif fmt == "md":
        rows.insert(1, ["---"] * len(headers))
        for row in rows:
            print("| " + " | ".join(cell.replace("|", r"\|") for cell in row) + " |")
    else:
        widths = [max(map(width, column)) for column in zip(*rows)]
        for i, row in enumerate(rows):
            print("  ".join(cell + " " * (w - width(cell)) for cell, w in zip(row, widths)).rstrip())
            if i == 0:
                print("  ".join("─" * w for w in widths))
    if fmt != "csv":
        print()


def show_solve(data, fmt):
    pick = data["best"] or data["fallback_best"]
    result = "推荐" if data["best"] else "不足 k 站，降级" if pick else "无可行方案"
    key = pick["key"] if pick else "—"
    metric = data["audience"]["short"] + ("估算" if data["audience"]["id"] != "all" else "")
    walk = data["max_walk_min"]
    limit = f"{walk:g} 分钟" if walk is not None else "不限"
    if fmt != "csv":
        print(f"## 杭州踏勘行动单 · {result} {key} · k={data['budget_k']} · 地铁 {limit}\n")
        print(f"{data['window']['label']} · {metric} · {data['optimize_by']} · {data['cost_preset']}\n")
        print(data["metric_note"], "\n")
        grid(["组合", "去重设备", "目标覆盖", "成本", "触达/成本", "15分入口", "最坏秒", "状态"],
             [(r["key"], r["devices"], r["target_metric"], r["total_cost"], r["reach_per_cost"],
               f"{r['reachable_entrances']}/{r['total_entrances']}", r["worst_walk_sec"],
               "；".join(r["infeasible_reasons"]) or "可行") for r in data["evaluations"]], fmt)
    headers = ["站", "地点", "行动", "GCJ-02", "地铁口", "步行秒", "成本", "备注"]
    rows = [[r[x] for x in ("slot", "site", "action", "location", "metro", "walk_s", "cost", "reason")]
            for r in data["actions"]]
    if fmt == "csv":
        headers.extend(["结论", "组合", "客群", "组合目标覆盖", "地铁红线", "目标", "成本口径", "统计期"])
        for row in rows:
            row.extend([result, key, metric, pick["target_metric"] if pick else None, limit,
                        data["optimize_by"], data["cost_preset"], data["window"]["label"]])
    grid(headers, rows, fmt)


def show_social(data, fmt):
    print(f"## {data['facility_type']} · k={data['budget_k']} · 地铁 ≤ {data['max_walk_min']:g} 分钟\n")
    print(data["method"], "\n")
    if not data["best"]:
        print("此红线下没有足够的可行站点，无建设节约估算。")
        return
    grid(["组合", "站点", "银发设备估算", "15分入口", "可达率", "最坏秒", "最远入口", "公平分"],
         [(r["key"], "、".join(r["names"]), r["silver_60_est"],
           f"{r['reachable_entrances']}/{r['total_entrances']}", f"{r['reach_ratio']:.1%}",
           r["worst_walk_sec"], "、".join(r["worst_entrances"]), r["equity_score"])
          for r in data["ranking"]], fmt)
    green = data.get("green_impact")
    if data.get("best") and green:
        print(f"综合推荐 {data['best']['key']}，纯 Min-Max 推荐 {data['minimax_best']['key']}。"
              f"避免重复建站 {green['stations_avoided']} 站（−{green['capex_reduction_pct']}%），"
              f"估算节约财政基建 {green['est_public_capex_saved_wan']} 万元。\n\n{green['assumption_note']}")
    else:
        print("当前约束下无可行便民驿站组合，请放宽步行红线或禁用站限制。")


def show_celf(data, fmt):
    print(data["note"], "\n")
    real = data["celf_real"]
    if real:
        print(f"杭州五站 · CELF {real['celf_total_queries']} / 朴素贪心 {real['naive_greedy_queries']} "
              f"/ 枚举 {real['brute_force_queries_k1_to_k3']} 次，跳过 {real['pruned_marginal_evals']} 次。"
              f"相对朴素贪心冷启动省 {real['saved_vs_naive_greedy_credits']} 分，"
              f"计入缓存省 {data['avoided_new_credits']} 分。")
        grid(["轮", "优胜", "设备", "边际", "跳过次数", "省新增分", "taskId", "traceId"],
             [(r["k"], r["coalition_key"], r["devices"], r["marginal_gain"], len(r["pruned_candidates"]),
               r["avoided_new_credits"], r["taskId"], r["traceId"]) for r in real["winners"]], fmt)
    print("合成规模实验 · 固定随机种子")
    grid(["N", "k", "朴素贪心", "CELF", "减少"],
         [(r["n_candidates"], r["budget_k"], r["naive_greedy_calls"], r["celf_calls"],
           f"{r['reduction_pct']}%") for r in data["synthetic"]], fmt)


def show_barrier(data, fmt):
    print(data["method"], "\n")
    h = data["water_exclusion_audit_A"]
    rows = [("西湖 " + h["site"], h["area_raw_with_water_km2"], h["area_exclude_water_km2"],
             h["water_removed_km2"], h["taskId_raw"], h["taskId_water"])]
    sh = data["shanghai_huangpu_barrier"]
    if sh:
        rows.extend((s["short_name"], s["raw_area_km2"], s["water_excluded_area_km2"],
                     s["water_removed_km2"], s["raw_taskId"], s["water_taskId"]) for s in sh["sites"])
    grid(["站点", "原始km²", "剔水km²", "移除km²", "原始taskId", "剔水taskId"], rows, fmt)
    if sh:
        print(sh["conclusion"])
        walk = sh["cross_river_walking"]
        if walk["ok"]:
            print(f"跨江步行 {walk['distance_m']} 米，{walk['duration_s']} 秒。")
    else:
        print(data["note"])


def show_explore(data, fmt):
    print(f"{data['city']} · {data['category']} · 地铁 ≤ {data['max_walk_min']:g} 分钟")
    print(data["method"], "\n")
    rows = []
    for r in data["sites"]:
        radar = r.get("poi_radar", {})
        rows.append((r["slot"], r["query"], r.get("name"), r.get("metro"),
                     (r.get("nearest_metro") or {}).get("duration_s"), r["metro_status"],
                     radar.get("competitor_count"), radar.get("office_count"),
                     radar.get("residential_count"), r.get("opportunity_score")))
    grid(["站", "查询", "命中", "地铁", "步行秒", "红线", "同业", "办公", "住宅", "机会分"], rows, fmt)
    print("合格排序", " > ".join(data["ranking"]) or "无")
    print("推荐", "、".join(data["recommended_k_sites"]) or "未达 k 站，请核实地名或红线。")


def show_roi(data, fmt):
    be = data["breakeven"]
    print(f"## 商业实效 CPM 与保本门槛 · 组合 {data['coalition_key']} (k={data['k']})\n")
    rows = [
        ("有效去重覆盖设备", f"{data['dedup_devices']:,} 台 (保留 {data['retain_vs_abc_pct']}%)"),
        ("单期投入 / 对比三站立省", f"¥{data['total_cost_wan']}万 / 立省 ¥{data['saved_budget_wan']}万 (−{data['saved_budget_pct']}%)"),
        ("线下实效 CPM (元/万去重)", f"¥{data['cost_per_10k_reach_rmb']} (三站 ¥{data['cost_per_10k_abc_rmb']}, 降 {data['cpm_reduction_vs_abc_pct']}%)"),
        ("加开被撤站边际成本溢价", f"¥{data['marginal_cpm_10k_rmb']}/万 ({data['marginal_premium_x']}× 溢价)"),
        ("反推单站日均保本单量", f"{be['per_site_daily_orders']} 单/天 (仅需腹地 {be['required_catchment_penetration_pct']}% 渗透率)"),
    ]
    grid(["指标", "实测 / 推演值"], rows, fmt)
    print(data["disclaimer"])


COMMANDS = {
    "solve": (solve, show_solve, "七联盟去重与踏勘行动单（支持 --bundle 自定义数据包）"),
    "social": (social, show_social, "15分钟银发便民服务驿站公平布点"),
    "roi": (roi_cmd, show_roi, "商业实效 CPM、加站边际溢价与反推保本门槛"),
    "celf": (celf, show_celf, "杭州五站实跑与合成规模实验"),
    "barrier": (barrier, show_barrier, "西湖与黄浦江水障证据"),
    "explore": (explore, show_explore, "实时多城市候选点核验（需 AMAP_WEB_KEY）"),
}


def parser():
    root = argparse.ArgumentParser(description="少摆一站 · CUT ONE 3.1")
    commands = root.add_subparsers(dest="command", required=True)
    for name, (_, _, title) in COMMANDS.items():
        sub = commands.add_parser(name, help=title, description=title, allow_abbrev=False)
        formats = ["table", "json"]
        if name in ("solve", "social", "roi"):
            formats.append("md")
            sub.add_argument("--bundle", type=Path, default=None, help="自定义数据包 JSON 路径（默认杭州实采包）")
        if name in ("solve", "social", "explore"):
            sub.add_argument("--k", type=int, default=2, choices=range(1, 7 if name == "explore" else 4))
            sub.add_argument("--max-walk", type=float, default={"social": 4.5, "explore": 10.0}.get(name),
                             help="地铁步行红线（分钟），与 15 分钟入口阈值分开")
        if name == "solve":
            formats.append("csv")
            sub.add_argument("--audience", choices=tuple(AUDIENCE_PRESETS), default="all")
            sub.add_argument("--rent-cost", action="store_true", help="差异租金模拟，万元/周")
            sub.add_argument("--optimize", choices=["coverage", "roi"], default="coverage")
            for option in ("--disable", "--require"):
                sub.add_argument(option, nargs="+", action="extend", type=str.upper,
                                 choices=ALL_SLOTS, default=[])
        if name == "social":
            for option in ("--disable", "--require"):
                sub.add_argument(option, nargs="+", action="extend", type=str.upper,
                                 choices=ALL_SLOTS, default=[])
        if name == "roi":
            sub.add_argument("--coalition", default="AC", choices=["AB", "AC", "BC", "ABC"])
            sub.add_argument("--unit-cost", type=float, default=12.0)
            sub.add_argument("--gross-margin", type=float, default=65.0)
            sub.add_argument("--aov", type=float, default=68.0)
            sub.add_argument("--rent-cost", action="store_true")
        if name == "explore":
            sub.add_argument("--city", required=True)
            sub.add_argument("--category", default="咖啡")
            group = sub.add_mutually_exclusive_group(required=True)
            group.add_argument("--sites", nargs="+", metavar="POI")
            group.add_argument("--sites-csv", type=Path, help="UTF-8 CSV，必含 site 列")
        sub.add_argument("--format", choices=formats, default="table")
    audit = commands.add_parser("audit", help="源码静态体检并写入 JSON")
    audit.add_argument("--out", type=Path, help="报告路径，默认 data/code_audit_report.json")
    return root


def read_sites(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if "site" not in (reader.fieldnames or []):
            raise InputError("CSV 表头缺少 site 列。")
        sites = []
        for row in reader:
            if len(sites) >= 6:
                raise InputError("CSV 最多允许 6 个候选点。")
            sites.append(row["site"] or "")
    return sites


def main():
    args = vars(parser().parse_args())
    name = args.pop("command")
    try:
        if name == "audit":
            from scripts.security_quality_audit import DEFAULT_OUT, run_audit

            out_p = Path(args["out"]) if args.get("out") else DEFAULT_OUT
            rep = run_audit(out_p)
            s = rep["summary"]
            print(
                f"[AUDIT {rep['overall_status']}] files={s['files_scanned']} lines={s['total_lines']} "
                f"leaks={s['secret_or_pii_leaks']} unsafe_ast={s['unsafe_ast_calls']} "
                f"3p_deps={len(s['third_party_dependencies'])} amap_stack={s['amap_stack_verified_count']}/{s['amap_stack_total']}"
            )
            return 0 if rep["overall_status"] == "PASS" else 1
        fmt = args.pop("format")
        path = args.pop("sites_csv", None)
        if path:
            args["sites"] = read_sites(path)
        execute, render, _ = COMMANDS[name]
        data = execute(**args)
        if fmt == "json":
            print(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False))
        else:
            render(data, fmt)
        return 0
    except InputError as exc:
        print(f"输入错误 · {exc}", file=sys.stderr)
    except (OSError, ValueError, KeyError, TypeError, csv.Error, ImportError) as exc:
        print(f"执行失败 · {type(exc).__name__}。请检查数据包版本、文件权限和运行环境。", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    sys.stderr.reconfigure(encoding="utf-8")
    raise SystemExit(main())
