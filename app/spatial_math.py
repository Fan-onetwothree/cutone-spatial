#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Exact spatial-set computation, demographic structural delta, rent-weighted ROI Pareto,
unified Mulberry32 Dirichlet sensitivity, and hardened NL spatial intent kernel
for "少摆一站 · CUT ONE" v2.1.

Key mathematical & engineering guarantees:
1. Strictly separates `max_walk_min` (site-to-nearest-metro operational redline)
   from `corridor_reach_min` (12-entrance pedestrian catchment threshold, default 15 min).
2. Full audience synchronization across site_metrics, exclusive_loss, coalitions, and formulas,
   with normalized profile buckets and analytical rounding-error bounds (±delta).
3. Optional Site Cost / Rent weights (`site_costs`, 万元/期) unlocking real commercial ROI
   (`reach_per_cost`, 万元触达效率) and non-trivial 4-axis Pareto + Monte Carlo sensitivity.
4. Bit-consistent Mulberry32 + Marsaglia-Tsang Dirichlet sampler shared with `web/worker_mc.js`.
5. Zero-crash input validation + generalized fallback to size min(k, |feasible|) when constraints bind.
"""
from __future__ import annotations

import itertools
import json
import math
import re
from typing import Any

ALL_SLOTS = ("A", "B", "C")
PAIR_KEYS = ("AB", "AC", "BC")
ALL_COALITIONS = ("A", "B", "C", "AB", "AC", "BC", "ABC")

# Realistic reference pop-up / flagship weekly cost presets (万元/周, transparent user-adjustable!)
COST_PRESETS: dict[str, dict[str, Any]] = {
    "uniform": {
        "id": "uniform",
        "name": "等成本基准（每站 1.0 单位）",
        "costs": {"A": 1.0, "B": 1.0, "C": 1.0},
        "note": "不区分场地租金差异，纯比拼真实去重客流与可达性",
    },
    "commercial_rent": {
        "id": "commercial_rent",
        "name": "商圈差异租金模拟（湖滨 1.8 / 嘉里 1.3 / 武林 1.0 万）",
        "costs": {"A": 1.8, "B": 1.3, "C": 1.0},
        "note": "假设景区顶流铺位租金溢价（参数可自由拖动），对比『最大总覆』vs『每万元触达 ROI』",
    },
}

AUDIENCE_PRESETS: dict[str, dict[str, Any]] = {
    "all": {
        "id": "all",
        "name": "全量去重客群",
        "short": "全量客群",
        "desc": "不区分年龄/职业，最大化真实去重总覆盖设备数（精确集合计数）",
        "group": None,
        "keys": [],
    },
    "gen_z": {
        "id": "gen_z",
        "name": "Z世代与新锐青年 (19–29岁)",
        "short": "Z世代19-29",
        "desc": "高德千舆实测 19-24岁 + 25-29岁 占比估算，适配潮流快闪/精品咖啡/新消费首店",
        "group": "年龄",
        "keys": ["19-24岁占比", "25-29岁占比"],
    },
    "prime_office": {
        "id": "prime_office",
        "name": "核心职场白领与专业人才",
        "short": "职场白领",
        "desc": "公司职员(员工/管理层/综合白领) + 科研/医疗/教职专业技术人员",
        "group": "职业",
        "keys": [
            "公司职员-员工占比",
            "公司职员-管理层占比",
            "公司职员-其他占比",
            "专业技术职员-科研人员占比",
            "专业技术职员-医疗人员占比",
            "专业技术职员-教职工占比",
        ],
    },
    "mature_family": {
        "id": "mature_family",
        "name": "品质家庭客群 (30–49岁)",
        "short": "品质家庭30-49",
        "desc": "30-34岁 + 35-39岁 + 40-44岁 + 45-49岁 黄金消费力人群",
        "group": "年龄",
        "keys": ["30-34岁占比", "35-39岁占比", "40-44岁占比", "45-49岁占比"],
    },
    "female_core": {
        "id": "female_core",
        "name": "女性消费主力",
        "short": "女性客群",
        "desc": "按高德千舆性别维度女占比估算（标注为占比估算值，非独立去重计数）",
        "group": "性别",
        "keys": ["女占比"],
    },
    "silver_60": {
        "id": "silver_60",
        "name": "银发康养群体 (60岁+)",
        "short": "银发60+",
        "desc": "60-64岁 + 65岁以上，适用于城市无障碍/康养/社区便民服务布点",
        "group": "年龄",
        "keys": ["60-64岁占比", "65岁以上占比"],
    },
}

_OCC_CLEAN_MAP = {
    "公司职员-其他占比": "企业综合白领",
    "公司职员-员工占比": "企业普通职员",
    "公司职员-管理层占比": "企业管理层",
    "其他-其他占比": "其他/自由职业",
    "学生-大学生占比": "在校大学生",
    "学生-中小学生占比": "中小学生",
    "专业技术职员-医疗人员占比": "医疗从业人员",
    "专业技术职员-教职工占比": "教育/教职人员",
    "专业技术职员-科研人员占比": "科研技术人员",
    "商业服务职员-购物中心/百货/酒店/生活服务占比": "商旅/生活服务",
    "商业服务职员-餐饮服务人员占比": "餐饮服务人员",
    "生产运输职员-普通工人占比": "制造/产线工人",
    "生产运输职员-货运司机占比": "货运/物流司机",
    "生产运输职员-网约车司机占比": "网约车/出行司机",
    "生产运输职员-外卖骑手占比": "即时配送骑手",
    "生产运输职员-快递员占比": "快递从业人员",
}


def clean_occ_label(raw_key: str) -> str:
    if raw_key in _OCC_CLEAN_MAP:
        return _OCC_CLEAN_MAP[raw_key]
    return (
        raw_key.replace("占比", "")
        .replace("专业技术职员-", "")
        .replace("生产运输职员-", "")
        .replace("商业服务职员-", "")
    )


def sum_profile_share(profile: dict[str, Any] | None, group: str | None, keys: list[str]) -> float:
    """Re-normalizes Qianyu profile bucket sums before aggregating target keys so shares stay coherent."""
    if not profile or not group or not keys:
        return 1.0
    bucket = profile.get(group, {})
    if not isinstance(bucket, dict) or not bucket:
        return 1.0
    bucket_sum = 0.0
    for v in bucket.values():
        try:
            bucket_sum += max(0.0, float(v))
        except (TypeError, ValueError):
            pass
    norm = bucket_sum if bucket_sum > 0.5 else 1.0
    total = 0.0
    for k in keys:
        v = bucket.get(k)
        if v is not None:
            try:
                total += max(0.0, float(v))
            except (TypeError, ValueError):
                pass
    return min(1.0, max(0.0, round(total / norm, 6)))


def jensen_shannon_divergence(p: dict[str, Any], q: dict[str, Any]) -> float:
    keys = sorted(set(p.keys()) | set(q.keys()))
    if not keys:
        return 0.0
    pv = [max(0.0, float(p.get(k, 0) or 0)) for k in keys]
    qv = [max(0.0, float(q.get(k, 0) or 0)) for k in keys]
    sp, sq = sum(pv), sum(qv)
    if sp <= 0 or sq <= 0:
        return 0.0
    pv = [x / sp for x in pv]
    qv = [x / sq for x in qv]
    mv = [0.5 * (x + y) for x, y in zip(pv, qv)]
    js = 0.0
    for x, y, m in zip(pv, qv, mv):
        if x > 0 and m > 0:
            js += 0.5 * x * math.log2(x / m)
        if y > 0 and m > 0:
            js += 0.5 * y * math.log2(y / m)
    return round(js, 5)


def analyze_demographics(bundle: dict[str, Any]) -> dict[str, Any]:
    """
    Build structured 10-bin age, gender, Top-8 cleaned occupation, pairwise JS divergence,
    AND honest diverging structural deltas (C·Wulin minus A·Hubin in pp & est. headcount).
    """
    age_order = [
        "19-24岁占比", "25-29岁占比", "30-34岁占比", "35-39岁占比", "40-44岁占比",
        "45-49岁占比", "50-54岁占比", "55-59岁占比", "60-64岁占比", "65岁以上占比",
    ]
    sites_out = []
    occ_union: dict[str, float] = {}
    for s in bundle["sites"]:
        prof = s.get("profile_isochrone", {})
        occ = prof.get("职业", {})
        for k, v in occ.items():
            occ_union[k] = max(occ_union.get(k, 0.0), float(v or 0))
    top_occ_keys = [k for k, _ in sorted(occ_union.items(), key=lambda x: -x[1])[:8]]

    for s in bundle["sites"]:
        prof = s.get("profile_isochrone", {})
        age = prof.get("年龄", {})
        sex = prof.get("性别", {})
        occ = prof.get("职业", {})
        sites_out.append({
            "slot": s["slot"],
            "name": s["short_name"],
            "devices": int(s.get("isochrone_15m_devices", 0)),
            "female": round(float(sex.get("女占比", 0)), 4),
            "male": round(float(sex.get("男占比", 0)), 4),
            "age_bins": [{"label": k.replace("占比", ""), "value": round(float(age.get(k, 0)), 4)} for k in age_order],
            "top_occupations": [
                {"label": clean_occ_label(k), "raw_key": k, "value": round(float(occ.get(k, 0)), 4)}
                for k in top_occ_keys
            ],
        })

    profs = {s["slot"]: s.get("profile_isochrone", {}) for s in bundle["sites"]}
    js_pairs = {}
    for pair in ("AB", "AC", "BC"):
        s1, s2 = pair[0], pair[1]
        js_pairs[pair] = {
            "age_js": jensen_shannon_divergence(profs[s1].get("年龄", {}), profs[s2].get("年龄", {})),
            "occ_js": jensen_shannon_divergence(profs[s1].get("职业", {}), profs[s2].get("职业", {})),
        }

    # Compute exact structural deltas (C·Wulin minus A·Hubin) across all occupations + gender
    occ_a = profs["A"].get("职业", {})
    occ_c = profs["C"].get("职业", {})
    avg_dev = 0.5 * (int(bundle["sites"][0]["isochrone_15m_devices"]) + int(bundle["sites"][2]["isochrone_15m_devices"]))
    all_occ_keys = sorted(set(occ_a.keys()) | set(occ_c.keys()))
    deltas = []
    for k in all_occ_keys:
        va = float(occ_a.get(k, 0) or 0)
        vc = float(occ_c.get(k, 0) or 0)
        diff_pp = round((vc - va) * 100.0, 2)
        if abs(diff_pp) >= 0.15:
            deltas.append({
                "label": clean_occ_label(k),
                "raw_key": k,
                "a_pct": round(va * 100.0, 2),
                "c_pct": round(vc * 100.0, 2),
                "delta_pp": diff_pp,
                "est_headcount_shift": int(round((vc - va) * avg_dev)),
            })
    deltas.sort(key=lambda x: -abs(x["delta_pp"]))

    occ_ratio_ac_vs_ab = round(
        js_pairs["AC"]["occ_js"] / max(js_pairs["AB"]["occ_js"], 1e-6), 1
    )
    return {
        "age_labels": [k.replace("占比", "") for k in age_order],
        "occupation_labels": [clean_occ_label(k) for k in top_occ_keys],
        "sites": sites_out,
        "js_divergence": js_pairs,
        "occ_js_ratio_ac_vs_ab": occ_ratio_ac_vs_ab,
        "structural_deltas_c_minus_a": deltas[:8],
    }


def evaluate_cut_one(
    bundle: dict[str, Any],
    cut_slot: str | None = None,
    budget_k: int = 2,
    disabled_slots: list[str] | None = None,
    required_slots: list[str] | None = None,
    max_walk_min: float | None = None,
    corridor_reach_min: float = 15.0,
    audience_id: str = "all",
    site_costs: dict[str, float] | None = None,
    optimize_by: str = "coverage",
    live_metro_walk_sec: dict[str, int] | None = None,
) -> dict[str, Any]:
    """
    Deterministic decision engine for CUT ONE v2.1.
    - Strictly validates budget_k ∈ {1,2,3} and slot lists ⊆ {'A','B','C'}.
    - Decouples `max_walk_min` (site-to-metro redline) from `corridor_reach_min` (default 15 min).
    - Supports optional `site_costs` (万元/期) for real commercial ROI & 4-axis Pareto frontiers.
    - Generalizes fallback to optimal subset of size min(budget_k, len(feasible_slots)).
    """
    budget_k = max(1, min(3, int(budget_k)))
    disabled = {s for s in (disabled_slots or []) if s in ALL_SLOTS}
    required = {s for s in (required_slots or []) if s in ALL_SLOTS}
    corridor_reach_min = max(3.0, min(60.0, float(corridor_reach_min)))

    costs = {"A": 1.0, "B": 1.0, "C": 1.0}
    if isinstance(site_costs, dict):
        for sl in ALL_SLOTS:
            if sl in site_costs:
                try:
                    costs[sl] = max(0.2, min(20.0, round(float(site_costs[sl]), 2)))
                except (TypeError, ValueError):
                    pass
    has_cost_diff = len(set(costs.values())) > 1

    coalitions = bundle["coalitions_isochrone"]
    sites_by_slot = {s["slot"]: s for s in bundle["sites"]}
    aud = AUDIENCE_PRESETS.get(audience_id, AUDIENCE_PRESETS["all"])
    is_est = aud["id"] != "all"

    def coalition_metric(key: str) -> tuple[int, float, int]:
        entry = coalitions[key]
        raw_dev = int(entry["devices"])
        share = sum_profile_share(entry.get("profile"), aud["group"], aud["keys"])
        metric = int(round(raw_dev * share)) if is_est else raw_dev
        return metric, share, raw_dev

    abc_metric, abc_share, abc_raw = coalition_metric("ABC")
    site_metrics: dict[str, int] = {}
    site_shares: dict[str, float] = {}
    for sl in ALL_SLOTS:
        m, sh, _ = coalition_metric(sl)
        site_metrics[sl] = m
        site_shares[sl] = sh

    # Exact for 'all'; audience-synced marginal delta with explicit analytical rounding error bound
    exclusive_loss: dict[str, int] = {}
    exclusive_loss_err: dict[str, int] = {}
    exclusive_clamped: dict[str, bool] = {}
    for sl, comp_key in (("A", "BC"), ("B", "AC"), ("C", "AB")):
        comp_m, _, comp_raw = coalition_metric(comp_key)
        raw_diff = abc_metric - comp_m
        exclusive_clamped[sl] = raw_diff < 0
        exclusive_loss[sl] = max(0, raw_diff)
        exclusive_loss_err[sl] = int(round(0.00005 * max(1, len(aud["keys"])) * (abc_raw + comp_raw))) if is_est else 0

    metro_walk_sec: dict[str, int] = {}
    for sl in ALL_SLOTS:
        if live_metro_walk_sec and sl in live_metro_walk_sec:
            metro_walk_sec[sl] = int(live_metro_walk_sec[sl])
        else:
            metro_walk_sec[sl] = _extract_mcp_walk_sec(sites_by_slot[sl].get("mcp_walk_to_metro"))

    slot_status: dict[str, dict[str, Any]] = {}
    feasible_slots: list[str] = []
    for sl in ALL_SLOTS:
        reasons = []
        if sl in disabled:
            reasons.append("场地设为突发不可用")
        wsec = metro_walk_sec.get(sl)
        if max_walk_min is not None and wsec is not None and wsec > int(round(max_walk_min * 60)):
            reasons.append(f"散场至地铁口步行 {wsec}s ({wsec/60:.1f}min) > 红线 {max_walk_min:.1f}min")
        ok = len(reasons) == 0
        if ok:
            feasible_slots.append(sl)
        slot_status[sl] = {
            "slot": sl,
            "name": sites_by_slot[sl]["short_name"],
            "feasible": ok,
            "reasons": reasons,
            "metro_walk_sec": wsec,
            "metro_walk_min": round(wsec / 60.0, 2) if wsec is not None else None,
            "metro_name": sites_by_slot[sl]["metro_exit"]["name"],
            "site_metric": site_metrics[sl],
            "site_share": site_shares[sl],
            "exclusive_loss": exclusive_loss[sl],
            "exclusive_loss_err": exclusive_loss_err[sl],
            "cost": costs[sl],
            "exclusive_per_cost": round(exclusive_loss[sl] / costs[sl], 1),
        }

    corridor_thresh_sec = int(round(corridor_reach_min * 60))

    def score_coalition(slots: tuple[str, ...]) -> dict[str, Any]:
        key = "".join(sorted(slots))
        entry = coalitions[key]
        target_est, share, total_dev = coalition_metric(key)
        tot_cost = round(sum(costs[sl] for sl in slots), 2)
        reach_per_cost = round(target_est / tot_cost, 1) if tot_cost > 0 else float(target_est)

        probes = bundle.get("corridor_probes", [])
        min_walks = []
        reachable_cnt = 0
        for p in probes:
            ws = [p["walk_sec"].get(sl) for sl in slots if p["walk_sec"].get(sl) is not None]
            if ws:
                best_w = min(ws)
                min_walks.append(best_w)
                if best_w <= corridor_thresh_sec:
                    reachable_cnt += 1
        reach_ratio = round(reachable_cnt / len(probes), 4) if probes else 0.0
        worst_walk_sec = max(min_walks) if min_walks else None
        avg_walk_sec = round(sum(min_walks) / len(min_walks), 1) if min_walks else None

        is_feasible = all(sl in feasible_slots for sl in slots) and required.issubset(set(slots))
        infeasible_reasons = []
        for sl in slots:
            if not slot_status[sl]["feasible"]:
                infeasible_reasons.append(f"{slot_status[sl]['name']}: {'；'.join(slot_status[sl]['reasons'])}")
        for r in sorted(required):
            if r not in slots:
                infeasible_reasons.append(f"缺少必选站点 {slot_status[r]['name']}")

        cut_s = [sl for sl in ALL_SLOTS if sl not in slots]
        return {
            "key": key,
            "slots": list(slots),
            "cut_slots": cut_s,
            "names": [sites_by_slot[sl]["short_name"] for sl in slots],
            "devices": total_dev,
            "audience_share": share,
            "target_metric": target_est,
            "is_estimated_audience": is_est,
            "total_cost": tot_cost,
            "reach_per_cost": reach_per_cost,
            "reachable_entrances": reachable_cnt,
            "total_entrances": len(probes),
            "reach_ratio": reach_ratio,
            "corridor_reach_min": corridor_reach_min,
            "worst_walk_sec": worst_walk_sec,
            "avg_walk_sec": avg_walk_sec,
            "feasible": is_feasible,
            "infeasible_reasons": infeasible_reasons,
            "taskId": entry["taskId"],
            "traceId": entry["traceId"],
            "personal_map": bundle["personal_maps"].get(key),
        }

    optimize_by = "roi" if str(optimize_by).lower() == "roi" else "coverage"
    candidates_k = list(itertools.combinations(ALL_SLOTS, budget_k))
    evals = [score_coalition(c) for c in candidates_k]
    feasible_evals = [e for e in evals if e["feasible"]]
    if optimize_by == "roi":
        feasible_evals.sort(key=lambda e: (-e["reach_per_cost"], -e["target_metric"], e["key"]))
    else:
        feasible_evals.sort(key=lambda e: (-e["target_metric"], -e["reach_per_cost"], e["key"]))

    best = feasible_evals[0] if feasible_evals else None
    best_roi = max(feasible_evals, key=lambda e: (e["reach_per_cost"], e["target_metric"])) if feasible_evals else None

    # Generalized fallback: if 0 < len(feasible_slots) < budget_k (e.g. k=3 with 1 disabled -> optimal k=2)
    fallback_best = None
    if best is None and feasible_slots:
        fb_k = min(budget_k, len(feasible_slots))
        fb_cands = [score_coalition(c) for c in itertools.combinations(feasible_slots, fb_k)]
        fb_feas = [e for e in fb_cands if e["feasible"]]
        if fb_feas:
            if optimize_by == "roi":
                fb_feas.sort(key=lambda e: (-e["reach_per_cost"], -e["target_metric"], e["key"]))
            else:
                fb_feas.sort(key=lambda e: (-e["target_metric"], -e["reach_per_cost"], e["key"]))
            fallback_best = fb_feas[0]

    user_choice = None
    regret_vs_best = None
    if cut_slot in ALL_SLOTS:
        if budget_k == 2:
            kept = "".join(sorted(sl for sl in ALL_SLOTS if sl != cut_slot))
            user_choice = next((e for e in evals if e["key"] == kept), None)
        elif budget_k == 1:
            user_choice = next((e for e in evals if e["key"] == cut_slot), None)
        if user_choice and best and user_choice["feasible"]:
            regret_vs_best = best["target_metric"] - user_choice["target_metric"]

    naive_slots = tuple(sorted(sorted(ALL_SLOTS, key=lambda sl: (-site_metrics[sl], sl))[:budget_k]))
    naive_baseline = score_coalition(naive_slots)

    # 3-axis Pareto (uniform cost) or 4-axis Pareto (including reach_per_cost when site_costs differ!)
    pareto_keys = []
    for a in feasible_evals:
        dominated = False
        for b in feasible_evals:
            if a["key"] == b["key"]:
                continue
            b_walk = b["worst_walk_sec"] if b["worst_walk_sec"] is not None else 999999
            a_walk = a["worst_walk_sec"] if a["worst_walk_sec"] is not None else 999999
            if has_cost_diff:
                ge_all = (
                    b["target_metric"] >= a["target_metric"]
                    and b["reach_ratio"] >= a["reach_ratio"]
                    and b_walk <= a_walk
                    and b["reach_per_cost"] >= a["reach_per_cost"]
                )
                gt_any = (
                    b["target_metric"] > a["target_metric"]
                    or b["reach_ratio"] > a["reach_ratio"]
                    or b_walk < a_walk
                    or b["reach_per_cost"] > a["reach_per_cost"]
                )
            else:
                ge_all = b["target_metric"] >= a["target_metric"] and b["reach_ratio"] >= a["reach_ratio"] and b_walk <= a_walk
                gt_any = (b["target_metric"] > a["target_metric"]) or (b["reach_ratio"] > a["reach_ratio"]) or (b_walk < a_walk)
            if ge_all and gt_any:
                dominated = True
                break
        if not dominated:
            pareto_keys.append(a["key"])

    ties = [e["key"] for e in feasible_evals if best and e["target_metric"] == best["target_metric"]]

    return {
        "budget_k": budget_k,
        "audience": aud,
        "max_walk_min": max_walk_min,
        "corridor_reach_min": corridor_reach_min,
        "site_costs": costs,
        "has_cost_diff": has_cost_diff,
        "optimize_by": optimize_by,
        "slot_status": slot_status,
        "site_metrics": site_metrics,
        "evaluations": evals,
        "feasible_ranking": feasible_evals,
        "best": best,
        "best_roi": best_roi,
        "ties": ties,
        "fallback_single": fallback_best,  # Back-compat key name
        "fallback_best": fallback_best,
        "user_choice": user_choice,
        "regret_vs_best": regret_vs_best,
        "naive_baseline": naive_baseline,
        "exclusive_loss": exclusive_loss,
        "exclusive_loss_err": exclusive_loss_err,
        "exclusive_clamped": exclusive_clamped,
        "pareto_keys": pareto_keys,
        "abc_total": abc_raw,
        "abc_target_metric": abc_metric,
    }


def parse_spatial_nl_query(query: str, prior_context: dict[str, Any] | None = None) -> dict[str, Any]:
    """
    Hardened, multi-turn-aware Chinese spatial-intent parser (zero-latency fallback + LLM tool schema aligner).
    - Separates `intent_type`: 'explain' | 'what_if' | 'compare' | 'optimize'
    - Prevents street/landmark collisions (e.g., '广州北京路' -> 广州, NOT 北京)
    - Prevents negation inversions (e.g., '为什么撤嘉里不撤湖滨' NEVER disables Hubin!)
    - Parses seconds & minutes ('240秒' -> 4.0min), required_slots, exclusion phrasing, and multi-turn deltas.
    """
    q = (query or "").strip()
    prior = prior_context or {}

    # 1. Intent classification
    intent_type = "optimize"
    if any(w in q for w in ("为什么", "为啥", "凭什么", "原因", "解释", "怎么算", "依据")):
        intent_type = "explain"
    elif any(w in q for w in ("淘汰谁", "会淘汰", "调到", "改成", "改为", "放宽到", "收紧到", "如果", "假如", "假设")):
        intent_type = "what_if"
    elif any(w in q for w in ("对比", "比较", "哪个更", "差异")):
        intent_type = "compare"

    # 2. City detection by earliest valid occurrence (excluding street/station suffixes like 北京路/南京西路)
    all_cities = [
        "杭州", "北京", "上海", "广州", "深圳", "成都", "重庆", "武汉", "南京", "苏州", "西安",
        "天津", "长沙", "郑州", "青岛", "宁波", "厦门", "合肥", "福州", "济南", "沈阳", "昆明",
    ]
    street_suffixes = ("路", "街", "巷", "道", "大道", "站", "桥", "公园", "医院", "广场", "西路", "东路", "南路", "北路")
    best_city = None
    best_pos = 10**9
    for c in all_cities:
        idx = q.find(c)
        while idx != -1:
            after = q[idx + len(c) : idx + len(c) + 2]
            is_street = any(after.startswith(suf) for suf in street_suffixes)
            if not is_street and idx < best_pos:
                best_pos = idx
                best_city = c
                break
            idx = q.find(c, idx + 1)

    # Landmark disambiguation: if Hangzhou-specific sites appear without another city, route back to Hangzhou!
    if best_city is None and any(
        lm in q for lm in ("湖滨", "嘉里", "武林", "西湖", "钱江新城", "吴山广场", "凤起路", "龙翔桥")
    ):
        best_city = "杭州"

    is_followup = (best_city is None) and bool(prior.get("city")) and any(
        w in q for w in ("再", "改成", "调到", "改为", "如果", "换成", "不要", "禁用", "取消", "放宽", "收紧", "留", "淘汰", "那")
    )
    detected_city = best_city or (prior.get("city") if is_followup else "杭州")

    # 3. Audience detection (strictly ordered & boundary-safe so '240秒'/'300米'/'40万' NEVER trigger mature_family!)
    explicit_aud = None
    if re.search(r"银发|老年|老人|康养|无障碍|60\s*岁|65\s*岁", q):
        explicit_aud = "silver_60"
    elif re.search(r"女性|女生|美妆|护肤|轻奢|闺蜜", q):
        explicit_aud = "female_core"
    elif re.search(r"白领|职场|写字楼|商务|办公|管理层|科研|上班族", q):
        explicit_aud = "prime_office"
    elif re.search(r"家庭|亲子|中年|(?:^|[^\d])(?:30|35|40|45)\s*[-–~至]?\s*(?:49|45|40)?\s*岁", q):
        explicit_aud = "mature_family"
    elif re.search(r"[Zz]世代|年轻|青年|大学生|95后|00后|潮玩|新锐", q):
        explicit_aud = "gen_z"
    elif any(w in q for w in ("全量", "全部客群", "不限客群")):
        explicit_aud = "all"
    audience_id = explicit_aud if explicit_aud is not None else (prior.get("audience_id", "all") if is_followup else "all")

    # 4. Budget k detection
    explicit_k = None
    if re.search(r"只留\s*[1一]|留\s*[1一]\s*[站家个]|选\s*[1一]\s*[站家个]|开\s*[1一]\s*[站家个]|挑\s*[1一]\s*[站家个]|单站|一家店|一个点|只开一家|主攻一", q):
        explicit_k = 1
    elif re.search(r"全开|3\s*站都|三站都|全部保留|留\s*[3三]\s*[站家]", q):
        explicit_k = 3
    elif re.search(r"留\s*[2两二]\s*[站家个]|开\s*[2两二]\s*[站家个]|选\s*[2两二]\s*[站家个]|哪两站|哪两家|少摆一站", q):
        explicit_k = 2
    budget_k = explicit_k if explicit_k is not None else (int(prior.get("budget_k", 2)) if is_followup else 2)

    # 5. Walking cutoff (supports both minutes and seconds, e.g. '240秒' -> 4.0min, '4.5分钟' -> 4.5min)
    explicit_walk: float | None = None
    clear_walk = any(w in q for w in ("取消红线", "不限步行", "去掉步行红线", "放开步行"))
    m_sec = re.search(r"(\d+(?:\.\d+)?)\s*秒", q)
    m_min = re.search(r"(\d+(?:\.\d+)?)\s*(?:分钟|分|min)", q, re.I)
    if m_sec and any(w in q for w in ("地铁", "步行", "散场", "红线", "以内", "超过", "淘汰", "调到", "改成")):
        val_m = round(float(m_sec.group(1)) / 60.0, 2)
        if 0.5 <= val_m <= 30.0:
            explicit_walk = val_m
    elif m_min and any(w in q for w in ("地铁", "步行", "散场", "走到", "红线", "以内", "内", "超过", "淘汰", "调到", "改成", "改为")):
        val_m = float(m_min.group(1))
        if 1.0 <= val_m <= 30.0:
            explicit_walk = val_m
    if clear_walk:
        max_walk_min = None
    elif explicit_walk is not None:
        max_walk_min = explicit_walk
    else:
        max_walk_min = prior.get("max_walk_min") if is_followup else None

    # 6. Disabled & Required slots (Hangzhou) — strictly respects negation & never fires on '为什么撤X不撤Y'
    disabled = list(prior.get("disabled_slots", [])) if is_followup else []
    required = list(prior.get("required_slots", [])) if is_followup else []
    if any(w in q for w in ("全部可用", "恢复全部", "取消禁用")):
        disabled = []
        required = []

    slot_aliases = {
        "A": r"(?:湖滨银泰(?:in77)?|湖滨|西湖边|西湖东岸|A站)",
        "B": r"(?:杭州嘉里中心|嘉里中心|嘉里|B站)",
        "C": r"(?:武林广场|武林|C站)",
    }
    mentioned_slots = [sl for sl, pat in slot_aliases.items() if re.search(pat, q)]

    if intent_type != "explain":
        for sl, pat in slot_aliases.items():
            # Required patterns: 一定要留X / 必选X / 必须保留X / 不要撤X / 别撤X / 在西湖边开
            if re.search(rf"(?:一定要留|必须保留|必选|必须留|锁定|不要撤|别撤|不撤|保留|在)\s*{pat}(?:\s*开|\s*落|\s*摆)?|{pat}\s*(?:必选|必须留|一定要留|不能撤|别撤)", q):
                if sl == "A" or not re.search(rf"在\s*{pat}", q):
                    if sl not in required:
                        required.append(sl)
                    if sl in disabled:
                        disabled.remove(sl)
                    continue
            # Explicit exclusion patterns: 禁用X / 排除X / 不要X / 去掉X / X拿不到 / X谈不下 / X不可用
            if re.search(
                rf"(?:禁用|排除|不要|去掉|砍掉|不考虑|没有)\s*{pat}|把\s*{pat}\s*(?:去掉|禁用|排除|砍掉)|{pat}\s*(?:拿不到|谈不下|不可用|没戏|被占|停业)",
                q,
            ):
                if sl not in disabled:
                    disabled.append(sl)

    # 7. Specific POI category first (NEVER let generic '快闪' override '潮玩'/'奶茶'/'咖啡'!)
    explicit_cat = None
    for kw, cat in [
        ("潮玩", "潮玩"), ("手办", "潮玩"), ("盲盒", "潮玩"),
        ("茶饮", "奶茶"), ("奶茶", "奶茶"), ("果茶", "奶茶"),
        ("咖啡", "咖啡"), ("手冲", "咖啡"),
        ("火锅", "火锅"), ("烧烤", "餐厅"), ("餐饮", "餐厅"), ("餐厅", "餐厅"),
        ("充电", "充电站"), ("超充", "充电站"),
        ("药店", "药店"), ("书店", "书店"), ("文创", "书店"),
        ("康养", "医院"), ("养老", "社区"), ("商场", "商场"), ("快闪", "商场"),
    ]:
        if kw in q:
            explicit_cat = cat
            break
    category = explicit_cat or (prior.get("category", "咖啡") if is_followup else "咖啡")

    # 8. Rent / Cost mode trigger
    use_rent_cost = any(w in q for w in ("租金", "房租", "成本", "性价比", "ROI", "roi", "每万元", "贵"))

    # 9. Extract explicit landmarks for non-Hangzhou cities WITHOUT splitting English names on space!
    city_defaults = {
        "上海": ["静安寺", "南京西路兴业太古汇", "陆家嘴正大广场"],
        "北京": ["三里屯太古里", "国贸商城", "朝阳大悦城"],
        "成都": ["春熙路", "成都太古里", "成都万象城"],
        "深圳": ["深圳万象天地", "海岸城购物中心", "福田COCO Park"],
        "广州": ["天河城", "广州太古汇", "珠江新城花城广场"],
        "武汉": ["楚河汉街", "武商梦时代", "光谷步行街"],
        "南京": ["新街口德基广场", "夫子庙", "南京河西万达广场"],
        "苏州": ["苏州中心商场", "观前街", "诚品生活苏州"],
        "西安": ["小寨赛格国际购物中心", "大唐不夜城", "钟楼开元商城"],
        "重庆": ["解放碑步行街", "观音桥步行街", "重庆万象城"],
    }
    extracted_places: list[str] = []
    if detected_city != "杭州":
        # Strip leading conversational framing & trailing intent clauses while preserving spaces inside English names (e.g. COCO Park)
        s = q
        s = re.sub(r"^(?:我想|我要|帮我|请帮|请|去|在|如果在|假设在|对比|比较)+", "", s)
        s = re.sub(r"(?:开|选|做|办|布|建)(?:(?:两|二|一|三|1|2|3|几|哪两|哪一)?(?:家|个|站|处|点)?)?(?:精品|高端|社区|大型)?(?:咖啡|奶茶|茶饮|潮玩|快闪|餐饮|餐厅|火锅|书店|药店|充电站|超充|急救|便民|银发|店|门店|站).*$", "", s)
        s = re.sub(r"(?:怎么选|怎么看|哪两站最互补|哪两站|哪里好|对比一下|分析一下|评估一下|如何选址|怎么布点).*$", "", s)
        s = re.sub(r"[？?。！!]", "", s).strip()
        raw_parts = [p.strip() for p in re.split(r"[、,/，和与及跟]+", s) if p.strip()]
        stop = {detected_city, "商圈", "选址", "快闪", "咖啡", "茶饮", "奶茶", "潮玩", "门店", "组合"}
        deduped = []
        for p in raw_parts:
            if p.startswith(detected_city) and len(p) > len(detected_city) + 1:
                p = p[len(detected_city):].strip()
            p = re.sub(r"^(?:在|去|的)+", "", p)
            p = re.sub(r"(?:开|选|去|的|周边|附近|商圈)+$", "", p).strip()
            if 2 <= len(p) <= 22 and p not in stop and not p.isdigit() and p not in deduped:
                deduped.append(p)
        extracted_places = deduped[:3]
        if len(extracted_places) < 2:
            extracted_places = prior.get("places") if (is_followup and prior.get("places")) else city_defaults.get(
                detected_city, [f"{detected_city}万象城", f"{detected_city}万达广场", f"{detected_city}火车站"]
            )

    return {
        "query": q,
        "intent_type": intent_type,
        "city": detected_city,
        "is_hangzhou": detected_city == "杭州",
        "budget_k": budget_k,
        "audience_id": audience_id,
        "max_walk_min": max_walk_min,
        "disabled_slots": disabled,
        "required_slots": required,
        "mentioned_slots": mentioned_slots,
        "category": category,
        "use_rent_cost": use_rent_cost,
        "optimize_by": "roi" if use_rent_cost else "coverage",
        "places": extracted_places,
        "is_followup": is_followup,
    }


def _mulberry32(seed: int):
    """Exact 32-bit PRNG matching web/worker_mc.js bit-for-bit."""
    a = seed & 0xFFFFFFFF

    def rand() -> float:
        nonlocal a
        a = (a + 0x6D2B79F5) & 0xFFFFFFFF
        t = ((a ^ (a >> 15)) * (1 | a)) & 0xFFFFFFFF
        t = (t + (((t ^ (t >> 7)) * (61 | t)) & 0xFFFFFFFF)) ^ t
        t &= 0xFFFFFFFF
        return ((t ^ (t >> 14)) & 0xFFFFFFFF) / 4294967296.0

    return rand


def _sample_gamma(alpha: float, rng) -> float:
    """Marsaglia & Tsang gamma sampler matching web/worker_mc.js."""
    if alpha <= 0.0:
        return 0.0
    if alpha < 1.0:
        u = max(1e-12, rng())
        return _sample_gamma(alpha + 1.0, rng) * (u ** (1.0 / alpha))
    d = alpha - 1.0 / 3.0
    c = 1.0 / math.sqrt(9.0 * d)
    while True:
        u1 = max(1e-12, rng())
        u2 = rng()
        z = math.sqrt(-2.0 * math.log(u1)) * math.cos(2.0 * math.pi * u2)
        v = 1.0 + c * z
        if v <= 0.0:
            continue
        v = v * v * v
        u = rng()
        if u < 1.0 - 0.0331 * (z * z) * (z * z):
            return d * v
        if math.log(max(1e-12, u)) < 0.5 * z * z + d * (1.0 - v + math.log(v)):
            return d * v


def run_dirichlet_sensitivity(
    evals: list[dict[str, Any]],
    w_cov: float = 0.4,
    w_reach: float = 0.25,
    w_walk: float = 0.15,
    w_cost: float = 0.20,
    n_trials: int = 2000,
    concentration: float = 40.0,
    seed: int = 20261227,
) -> dict[str, Any]:
    """Unified 4-axis Dirichlet Monte Carlo matching web/worker_mc.js (fixes zero-weight & None walk)."""
    feas = [e for e in evals if e.get("feasible")]
    if not feas:
        return {"n_trials": n_trials, "win_rate": {}, "mean_regret": {}, "p95_regret": {}}

    covs = [float(e["target_metric"]) for e in feas]
    reaches = [float(e["reach_ratio"]) for e in feas]
    walks = [float(e["worst_walk_sec"]) if e.get("worst_walk_sec") is not None else 999999.0 for e in feas]
    rois = [float(e.get("reach_per_cost", e["target_metric"])) for e in feas]

    def norm_pos(vals: list[float]) -> list[float]:
        lo, hi = min(vals), max(vals)
        return [1.0 if hi == lo else (v - lo) / (hi - lo) for v in vals]

    def norm_neg(vals: list[float]) -> list[float]:
        lo, hi = min(vals), max(vals)
        return [1.0 if hi == lo else (hi - v) / (hi - lo) for v in vals]

    nc, nr, nw, nroi = norm_pos(covs), norm_pos(reaches), norm_neg(walks), norm_pos(rois)
    rng = _mulberry32(seed)
    w_base = [max(0.0, float(w_cov)), max(0.0, float(w_reach)), max(0.0, float(w_walk)), max(0.0, float(w_cost))]
    sw = sum(w_base)
    if sw <= 0.0:
        w_base = [0.25, 0.25, 0.25, 0.25]
    else:
        w_base = [x / sw for x in w_base]

    wins = {e["key"]: 0.0 for e in feas}
    regrets: dict[str, list[float]] = {e["key"]: [] for e in feas}

    for _ in range(n_trials):
        gammas = [_sample_gamma(concentration * w, rng) if w > 0 else 0.0 for w in w_base]
        sg = sum(gammas) or 1.0
        wt = [g / sg for g in gammas]
        scores = [wt[0] * nc[i] + wt[1] * nr[i] + wt[2] * nw[i] + wt[3] * nroi[i] for i in range(len(feas))]
        mx = max(scores)
        winners = [i for i, sc in enumerate(scores) if abs(sc - mx) < 1e-12]
        for wi in winners:
            wins[feas[wi]["key"]] += 1.0 / len(winners)
        for i, sc in enumerate(scores):
            regrets[feas[i]["key"]].append(mx - sc)

    win_rate = {k: round(v / n_trials, 4) for k, v in wins.items()}
    mean_regret = {k: round(sum(vs) / len(vs), 4) for k, vs in regrets.items()}
    p95_regret = {k: round(sorted(vs)[int(0.95 * (len(vs) - 1))], 4) for k, vs in regrets.items()}
    return {
        "n_trials": n_trials,
        "concentration": concentration,
        "seed": seed,
        "base_weights": {
            "coverage": round(w_base[0], 3),
            "reachability": round(w_base[1], 3),
            "walk_speed": round(w_base[2], 3),
            "cost_roi": round(w_base[3], 3),
        },
        "win_rate": win_rate,
        "mean_regret": mean_regret,
        "p95_regret": p95_regret,
    }


def run_celf_trace(bundle: dict[str, Any], budget_k: int = 2) -> dict[str, Any]:
    budget_k = max(1, min(3, int(budget_k)))
    coalitions = bundle["coalitions_isochrone"]
    sites = {s["slot"]: s["short_name"] for s in bundle["sites"]}
    steps = []
    oracle_calls = 0

    heap = []
    for sl in ALL_SLOTS:
        val = int(coalitions[sl]["devices"])
        oracle_calls += 1
        heap.append({"slot": sl, "name": sites[sl], "gain": val, "iter_eval": 0})
    heap.sort(key=lambda x: (-x["gain"], x["slot"]))
    steps.append({
        "phase": "初始化单点边际上界",
        "selected": [],
        "heap": [dict(x) for x in heap],
        "note": "先用 3 次单点查询建立次模边际上界，后续按上界降序懒惰复核。",
    })

    selected: list[str] = []
    cur_val = 0
    while len(selected) < budget_k and heap:
        while True:
            heap.sort(key=lambda x: (-x["gain"], x["slot"]))
            top = heap.pop(0)
            if top["iter_eval"] == len(selected):
                selected.append(top["slot"])
                cur_val += top["gain"]
                steps.append({
                    "phase": f"第 {len(selected)} 轮命中并选中 {top['slot']} ({top['name']})",
                    "selected": list(selected),
                    "current_total": cur_val,
                    "picked": top,
                    "heap": [dict(x) for x in heap],
                    "note": f"堆顶 {top['slot']} 的边际增益 +{top['gain']:,} 在当前集合下已是最紧上界，直接锁单，免去对其余低上界候选的重复高德 API 调用。",
                })
                break
            else:
                new_key = "".join(sorted(selected + [top["slot"]]))
                new_total = int(coalitions[new_key]["devices"])
                marginal = new_total - cur_val
                oracle_calls += 1
                old_gain = top["gain"]
                top["gain"] = marginal
                top["iter_eval"] = len(selected)
                heap.append(top)
                steps.append({
                    "phase": f"懒惰重估 {top['slot']} 在已有 {''.join(sorted(selected))} 下的净增",
                    "selected": list(selected),
                    "recomputed": {"slot": top["slot"], "old_bound": old_gain, "true_marginal": marginal, "union_key": new_key, "union_total": new_total},
                    "heap": [dict(x) for x in sorted(heap, key=lambda x: (-x["gain"], x["slot"]))],
                    "note": f"次模边际递减验证：{old_gain:,} → {marginal:,}（扣除了与已选站点的真实去重交集）。",
                })

    selected_key = "".join(sorted(selected))
    cands_k = ["".join(c) for c in itertools.combinations(ALL_SLOTS, budget_k)]
    exact_best_key = max(cands_k, key=lambda k: int(coalitions[k]["devices"]))
    exact_best_val = int(coalitions[exact_best_key]["devices"])
    return {
        "budget_k": budget_k,
        "selected": selected,
        "selected_key": selected_key,
        "selected_total": cur_val,
        "exact_best_key": exact_best_key,
        "exact_best_total": exact_best_val,
        "approximation_ratio": round(cur_val / exact_best_val, 5) if exact_best_val else 1.0,
        "theoretical_guarantee": round(1.0 - ((1.0 - 1.0 / budget_k) ** budget_k), 4) if budget_k > 0 else 1.0,
        "oracle_calls_used": oracle_calls,
        "naive_exhaustive_calls_for_k2": 6,
        "steps": steps,
        "scaling_benchmark": run_celf_scaling_benchmark(),
    }


def run_celf_scaling_benchmark(sizes: tuple[int, ...] = (20, 50, 100, 200), k: int = 5, seed: int = 20261227) -> list[dict[str, Any]]:
    """
    Deterministic synthetic submodular set-coverage simulation (explicitly disclosed as synthetic!)
    quantifying exact Naive Greedy vs CELF Lazy Greedy oracle evaluations at N=20/50/100/200, k=5.
    """
    rng = _mulberry32(seed)
    rows: list[dict[str, Any]] = []
    for n in sizes:
        # Build synthetic spatial-grid universe of 400 demand cells with realistic cluster overlap
        centers = [(rng(), rng()) for _ in range(n)]
        cell_pts = [(rng(), rng()) for _ in range(400)]
        radius2 = 0.045
        cov_sets: list[int] = []
        for cx, cy in centers:
            mask = 0
            for ci, (px, py) in enumerate(cell_pts):
                if (px - cx) ** 2 + (py - cy) ** 2 <= radius2:
                    mask |= (1 << ci)
            cov_sets.append(mask)

        # Standard Greedy calls: N + (N-1) + ... + (N-k+1)
        naive_calls = sum(n - i for i in range(k))

        # CELF Lazy Greedy
        heap = [[cov_sets[i].bit_count(), i, 0] for i in range(n)]
        celf_calls = n
        cur_mask = 0
        cur_cnt = 0
        chosen = 0
        while chosen < k and heap:
            heap.sort(key=lambda x: (-x[0], x[1]))
            top = heap.pop(0)
            if top[2] == chosen:
                cur_mask |= cov_sets[top[1]]
                cur_cnt = cur_mask.bit_count()
                chosen += 1
            else:
                gain = (cur_mask | cov_sets[top[1]]).bit_count() - cur_cnt
                celf_calls += 1
                top[0] = gain
                top[2] = chosen
                heap.append(top)

        reduction = round((1.0 - celf_calls / naive_calls) * 100.0, 1) if naive_calls else 0.0
        rows.append({
            "n_candidates": n,
            "budget_k": k,
            "naive_greedy_calls": naive_calls,
            "celf_calls": celf_calls,
            "reduction_pct": reduction,
        })
    return rows


def verify_inclusion_exclusion(counts: dict[str, int]) -> dict[str, Any]:
    a, b, c = counts["A"], counts["B"], counts["C"]
    ab, ac, bc, abc = counts["AB"], counts["AC"], counts["BC"], counts["ABC"]
    i_ab, i_ac, i_bc = a + b - ab, a + c - ac, b + c - bc
    t = a + b + c - ab - ac - bc + abc
    regions = {
        "only_A": abc - bc, "only_B": abc - ac, "only_C": abc - ab,
        "only_AB": i_ab - t, "only_AC": i_ac - t, "only_BC": i_bc - t, "all_ABC": t,
    }
    L = max(0, i_ab + i_ac - a, i_ab + i_bc - b, i_ac + i_bc - c)
    H = min(i_ab, i_ac, i_bc)
    K = a + b + c - i_ab - i_ac - i_bc
    abc_bound = {"low": K + L, "high": K + H, "actual": abc, "inside": (K + L) <= abc <= (K + H), "L_t": L, "H_t": H}
    pairwise_bounds_ok = max(a, b) <= ab <= a + b and max(a, c) <= ac <= a + c and max(b, c) <= bc <= b + c
    monotonicity_ok = a <= ab <= abc and b <= ab <= abc and a <= ac <= abc and c <= ac <= abc and b <= bc <= abc and c <= bc <= abc
    submodularity_ok = (ab - a) >= (abc - ac) and (ac - a) >= (abc - ab) and (ab - b) >= (abc - bc) and (bc - b) >= (abc - ab) and (ac - c) >= (abc - bc) and (bc - c) >= (abc - ac)
    all_non_negative = all(v >= 0 for v in regions.values())
    sum_matches = sum(regions.values()) == abc
    recon = {
        "A": regions["only_A"] + regions["only_AB"] + regions["only_AC"] + regions["all_ABC"],
        "B": regions["only_B"] + regions["only_AB"] + regions["only_BC"] + regions["all_ABC"],
        "C": regions["only_C"] + regions["only_AC"] + regions["only_BC"] + regions["all_ABC"],
        "AB": abc - regions["only_C"], "AC": abc - regions["only_B"], "BC": abc - regions["only_A"], "ABC": sum(regions.values()),
    }
    recon_exact = all(recon[k] == counts[k] for k in counts)
    shapley = {
        "A": round(regions["only_A"] + 0.5 * (regions["only_AB"] + regions["only_AC"]) + regions["all_ABC"] / 3.0, 2),
        "B": round(regions["only_B"] + 0.5 * (regions["only_AB"] + regions["only_BC"]) + regions["all_ABC"] / 3.0, 2),
        "C": round(regions["only_C"] + 0.5 * (regions["only_AC"] + regions["only_BC"]) + regions["all_ABC"] / 3.0, 2),
    }
    return {
        "counts": counts,
        "pairwise_overlap": {"AB": i_ab, "AC": i_ac, "BC": i_bc},
        "regions": regions,
        "shapley": shapley,
        "leave_one_out_abc_bound": abc_bound,
        "naive_pairwise_demo": {
            "true_marginal_C_given_AB": abc - ab,
            "naive_pairwise_subtraction": c - i_ac - i_bc,
            "missing_triple_intersection_t": t,
        },
        "certificate": {
            "pairwise_bounds_ok": pairwise_bounds_ok,
            "monotonicity_ok": monotonicity_ok,
            "submodularity_ok": submodularity_ok,
            "all_non_negative": all_non_negative,
            "sum_matches_abc": sum_matches,
            "reconstruction_exact": recon_exact,
            "certified_feasible": all([pairwise_bounds_ok, monotonicity_ok, submodularity_ok, all_non_negative, sum_matches, recon_exact]),
        },
    }


def _extract_mcp_walk_sec(mcp_record: dict[str, Any] | None) -> int | None:
    if not mcp_record:
        return None
    resp = mcp_record.get("response", {})
    content = resp.get("result", {}).get("content", [])
    for item in content:
        txt = item.get("text", "")
        if not txt:
            continue
        try:
            obj = json.loads(txt)
            paths = obj.get("route", {}).get("paths") or obj.get("paths") or []
            if paths:
                return int(paths[0].get("duration"))
        except Exception:
            pass
    return None


def evaluate_social_equity(
    bundle: dict[str, Any],
    budget_k: int = 2,
    max_walk_min: float | None = None,
    disabled_slots: list[str] | None = None,
    required_slots: list[str] | None = None,
    facility_type: str = "15分钟银发便民服务驿站（康养/助餐/物资集散）",
) -> dict[str, Any]:
    """
    Public-good / Urban civic-service fairness optimizer (aligned with 15-min pedestrian scale:
    senior care / meal service / civic relief stations — NOT 3-min emergency AED!) powered by
    real Qianyu 60+ senior demographics + 12 public-entrance walking durations + Min-Max fairness.
    Respects disabled_slots & required_slots identically to the main 3D sandbox solver.
    """
    dis = list(disabled_slots or [])
    req = list(required_slots or [])
    ev_silver = evaluate_cut_one(
        bundle,
        budget_k=budget_k,
        disabled_slots=dis,
        required_slots=req,
        max_walk_min=max_walk_min,
        corridor_reach_min=15.0,
        audience_id="silver_60",
        optimize_by="coverage",
    )
    ev_all = evaluate_cut_one(
        bundle,
        budget_k=budget_k,
        disabled_slots=dis,
        required_slots=req,
        max_walk_min=max_walk_min,
        corridor_reach_min=15.0,
        audience_id="all",
        optimize_by="coverage",
    )
    all_map = {row["key"]: row for row in ev_all["evaluations"]}

    # Score every feasible coalition on 3 civic-equity axes:
    # 50% Senior (60+) deduplicated coverage + 30% 15-min corridor entrance equity + 20% Min-Max worst-walk speed
    feas = list(ev_silver["feasible_ranking"])
    if not feas and ev_silver.get("fallback_best"):
        feas = [ev_silver["fallback_best"]]

    scored: list[dict[str, Any]] = []
    if feas:
        s_vals = [float(r["target_metric"]) for r in feas]
        r_vals = [float(r["reach_ratio"]) for r in feas]
        w_vals = [float(r["worst_walk_sec"] or 3600.0) for r in feas]
        s_lo, s_hi = min(s_vals), max(s_vals)
        r_lo, r_hi = min(r_vals), max(r_vals)
        w_lo, w_hi = min(w_vals), max(w_vals)

        abc_all = int(bundle["math_audit"]["counts"]["ABC"])
        abc_silver = int(ev_silver.get("abc_target_metric") or max(s_vals))

        for row in feas:
            ns = 1.0 if s_hi == s_lo else (row["target_metric"] - s_lo) / (s_hi - s_lo)
            nr = 1.0 if r_hi == r_lo else (row["reach_ratio"] - r_lo) / (r_hi - r_lo)
            ww = float(row["worst_walk_sec"] or 3600.0)
            nw = 1.0 if w_hi == w_lo else (w_hi - ww) / (w_hi - w_lo)
            equity_score = round((0.50 * ns + 0.30 * nr + 0.20 * nw) * 100.0, 1)
            all_row = all_map.get(row["key"], {})
            all_cov = int(all_row.get("target_metric", row["devices"]))
            retain_all_pct = round(all_cov / abc_all * 100.0, 2) if abc_all else 0.0
            retain_silver_pct = round(row["target_metric"] / abc_silver * 100.0, 2) if abc_silver else 0.0
            scored.append({
                "key": row["key"],
                "slots": row["slots"],
                "names": row["names"],
                "cut_slots": row["cut_slots"],
                "silver_60_est": row["target_metric"],
                "silver_retain_pct": retain_silver_pct,
                "all_dedup_devices": all_cov,
                "all_retain_pct": retain_all_pct,
                "reachable_entrances": row["reachable_entrances"],
                "total_entrances": row["total_entrances"],
                "reach_ratio": row["reach_ratio"],
                "worst_walk_min": round(ww / 60.0, 1),
                "equity_score": equity_score,
                "personal_map": row.get("personal_map"),
            })
        scored.sort(key=lambda x: (-x["equity_score"], -x["silver_60_est"], x["worst_walk_min"]))

    best = scored[0] if scored else None
    stations_saved = max(0, 3 - len(best["slots"])) if best else 0
    green_impact = (
        {
            "stations_avoided": stations_saved,
            "capex_reduction_pct": round(stations_saved / 3.0 * 100.0, 1),
            "est_public_capex_saved_wan": round(stations_saved * 18.0, 1),
            "assumption_note": "本模式演示同源方法论向「15分钟银发便民/康养驿站」城市公共服务迁移：60+银发估算与12处公共入口步行可达率为高德千舆+官方MCP实测真值；避免重复建站按每站 18 万元模块化财政预算参考测算（减少重复建设即可直接降低财政支出与建材能耗）。",
        }
        if best
        else None
    )
    return {
        "facility_type": facility_type,
        "budget_k": budget_k,
        "max_walk_min": max_walk_min,
        "disabled_slots": dis,
        "required_slots": req,
        "best": best,
        "minimax_best": min(scored, key=lambda x: (x["worst_walk_min"], -x["silver_60_est"])) if scored else None,
        "ranking": scored,
        "green_impact": green_impact,
        "slot_status": ev_silver["slot_status"],
    }


def compute_commercial_roi(
    bundle: dict[str, Any],
    coalition_key: str = "AC",
    unit_cost_wan: float = 12.0,
    gross_margin_pct: float = 65.0,
    aov_rmb: float = 68.0,
    use_rent_cost: bool = False,
    conversion_pct: float | None = None,
) -> dict[str, Any]:
    """
    Commercial Unit Economics & Effective Offline CPM Auditor.
    Avoids the rookie mistake of multiplying 15-min pass-by footfall by store conversion rate to invent GMV!
    Instead computes:
    1. Verified Effective Offline CPM (元 / 万真实去重设备);
    2. Marginal Acquisition Premium of adding the 3rd site (e.g. adding Kerry B costs 19.0x more per unique device!);
    3. Inverted Break-Even Threshold: minimum daily orders & required catchment penetration rate (%) to cover cost.
    """
    ck = "".join(sorted(ch for ch in str(coalition_key).upper() if ch in ALL_SLOTS)) or "AC"
    counts = bundle["math_audit"]["counts"]
    abc_cov = int(counts["ABC"])
    cov = int(counts.get(ck, counts["AC"]))
    ab_cov = int(counts["AB"])
    k = len(ck)

    if use_rent_cost:
        rc = COST_PRESETS["commercial_rent"]["costs"]
        avg_w = sum(rc.values()) / 3.0
        site_costs_wan = {sl: round(unit_cost_wan * (rc[sl] / avg_w), 2) for sl in ALL_SLOTS}
    else:
        site_costs_wan = {sl: round(unit_cost_wan, 2) for sl in ALL_SLOTS}

    total_cost_abc_wan = round(sum(site_costs_wan.values()), 2)
    total_cost_ck_wan = round(sum(site_costs_wan[sl] for sl in ck), 2)
    saved_budget_wan = round(max(0.0, total_cost_abc_wan - total_cost_ck_wan), 2)
    saved_budget_pct = round(saved_budget_wan / total_cost_abc_wan * 100.0, 1) if total_cost_abc_wan else 0.0

    # Core Executive Metric 1: Verified Effective Offline CPM (元 / 万真实去重设备)
    cpm_10k_ck = round((total_cost_ck_wan * 10000.0) / (cov / 10000.0), 1) if cov else 0.0
    cpm_10k_abc = round((total_cost_abc_wan * 10000.0) / (abc_cov / 10000.0), 1) if abc_cov else 0.0
    cpm_10k_ab = round((sum(site_costs_wan[s] for s in "AB") * 10000.0) / (ab_cov / 10000.0), 1) if ab_cov else 0.0
    cpm_saving_vs_abc_pct = round((1.0 - cpm_10k_ck / cpm_10k_abc) * 100.0, 1) if cpm_10k_abc else 0.0

    # Core Executive Metric 2: Marginal Cost of Adding the Cut Site(s) to Reach Full ABC
    marginal_extra_devices = max(0, abc_cov - cov)
    marginal_extra_cost_wan = max(0.0, total_cost_abc_wan - total_cost_ck_wan)
    marginal_cpm_10k = (
        round((marginal_extra_cost_wan * 10000.0) / (marginal_extra_devices / 10000.0), 1)
        if marginal_extra_devices > 0 and marginal_extra_cost_wan > 0
        else 0.0
    )
    marginal_premium_x = round(marginal_cpm_10k / cpm_10k_ck, 1) if (cpm_10k_ck > 0 and marginal_cpm_10k > 0) else 1.0

    # Core Executive Metric 3: Inverted Break-Even Threshold (ZERO fabricated GMV!)
    gm = max(5.0, min(100.0, float(gross_margin_pct))) / 100.0
    aov = max(5.0, float(aov_rmb))
    gross_profit_per_order = aov * gm
    breakeven_total_orders = int(math.ceil((total_cost_ck_wan * 10000.0) / max(1.0, gross_profit_per_order)))
    breakeven_daily_orders = int(math.ceil(breakeven_total_orders / 7.0))
    breakeven_per_site_daily = int(math.ceil(breakeven_daily_orders / max(1, k)))
    breakeven_abc_daily = int(math.ceil((total_cost_abc_wan * 10000.0) / max(1.0, gross_profit_per_order * 7.0)))
    req_penetration_pct = round((breakeven_total_orders / cov) * 100.0, 4) if cov else 0.0

    return {
        "coalition_key": ck,
        "k": k,
        "dedup_devices": cov,
        "retain_vs_abc_pct": round(cov / abc_cov * 100.0, 2) if abc_cov else 0.0,
        "gain_vs_naive_ab_devices": cov - ab_cov,
        "site_costs_wan": site_costs_wan,
        "total_cost_wan": total_cost_ck_wan,
        "full_3site_cost_wan": total_cost_abc_wan,
        "saved_budget_wan": saved_budget_wan,
        "saved_budget_pct": saved_budget_pct,
        "cost_per_10k_reach_rmb": cpm_10k_ck,
        "cost_per_10k_abc_rmb": cpm_10k_abc,
        "cost_per_10k_naive_ab_rmb": cpm_10k_ab,
        "cpm_reduction_vs_abc_pct": cpm_saving_vs_abc_pct,
        "marginal_cut_devices": marginal_extra_devices,
        "marginal_cpm_10k_rmb": marginal_cpm_10k,
        "marginal_premium_x": marginal_premium_x,
        "assumptions": {
            "unit_cost_wan": round(float(unit_cost_wan), 2),
            "gross_margin_pct": round(float(gross_margin_pct), 1),
            "aov_rmb": round(aov, 1),
            "use_rent_cost": bool(use_rent_cost),
        },
        "breakeven": {
            "total_7day_orders_needed": breakeven_total_orders,
            "daily_orders_needed": breakeven_daily_orders,
            "per_site_daily_orders": breakeven_per_site_daily,
            "abc_daily_orders_needed": breakeven_abc_daily,
            "required_catchment_penetration_pct": req_penetration_pct,
        },
        "disclaimer": "15分钟步行圈去重设备数属于线下触达腹地曝光量（非进店成交量），绝不拿过路客流直接乘转化率虚构GMV；此处严格核算「每万去重实效CPM」「加站边际溢价倍数」与「反推保本所需日单及腹地渗透率」。",
    }
