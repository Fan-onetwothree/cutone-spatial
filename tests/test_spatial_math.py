#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unit & real-bundle mathematical verification tests for CutOne Spatial Kernel."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))

from qr_svg import make_qr_matrix, render_qr_svg  # noqa: E402
from llm_agent import ApiTelemetryRing, SPATIAL_AGENT_TOOLS, _validate_https_public_url  # noqa: E402
from spatial_math import (  # noqa: E402
    analyze_demographics,
    compute_commercial_roi,
    evaluate_cut_one,
    evaluate_social_equity,
    jensen_shannon_divergence,
    parse_spatial_nl_query,
    run_celf_trace,
    run_dirichlet_sensitivity,
    verify_inclusion_exclusion,
)


class TestSpatialMathSynthetic(unittest.TestCase):
    def test_exact_7_region_inclusion_exclusion_and_shapley(self):
        # Construct ground-truth disjoint universes:
        # only_A=100, only_B=40, only_C=120, only_AB=80, only_AC=20, only_BC=30, all_ABC=50
        counts = {
            "A": 100 + 80 + 20 + 50,      # 250
            "B": 40 + 80 + 30 + 50,       # 200
            "C": 120 + 20 + 30 + 50,      # 220
            "AB": 100 + 40 + 80 + 20 + 30 + 50,  # 320
            "AC": 100 + 120 + 80 + 20 + 30 + 50, # 400
            "BC": 40 + 120 + 80 + 20 + 30 + 50,  # 340
            "ABC": 100 + 40 + 120 + 80 + 20 + 30 + 50,  # 440
        }
        res = verify_inclusion_exclusion(counts)
        self.assertTrue(res["certificate"]["certified_feasible"])
        self.assertEqual(res["regions"]["only_A"], 100)
        self.assertEqual(res["regions"]["only_B"], 40)
        self.assertEqual(res["regions"]["only_C"], 120)
        self.assertEqual(res["regions"]["all_ABC"], 50)
        self.assertTrue(res["leave_one_out_abc_bound"]["inside"])
        # Shapley sum equals ABC exactly
        sh_sum = res["shapley"]["A"] + res["shapley"]["B"] + res["shapley"]["C"]
        self.assertAlmostEqual(sh_sum, 440.0, places=1)
        # Naive pairwise misses triple intersection t=50
        self.assertEqual(res["naive_pairwise_demo"]["true_marginal_C_given_AB"], 120)
        self.assertEqual(res["naive_pairwise_demo"]["naive_pairwise_subtraction"], 70)
        self.assertEqual(res["naive_pairwise_demo"]["missing_triple_intersection_t"], 50)

    def test_inconsistent_counts_rejected(self):
        # Violates submodularity / non-negativity
        bad = {"A": 100, "B": 100, "C": 100, "AB": 190, "AC": 190, "BC": 190, "ABC": 200}
        res = verify_inclusion_exclusion(bad)
        self.assertFalse(res["certificate"]["certified_feasible"])

    def test_js_divergence_bounds(self):
        p = {"a": "0.5", "b": "0.5"}
        q = {"a": "0.5", "b": "0.5"}
        self.assertEqual(jensen_shannon_divergence(p, q), 0.0)
        r = {"a": "1.0", "b": "0.0"}
        self.assertGreater(jensen_shannon_divergence(p, r), 0.2)
        self.assertLessEqual(jensen_shannon_divergence(p, r), 1.0)


class TestRealHangzhouBundle(unittest.TestCase):
    def test_real_bundle_if_present(self):
        bpath = ROOT / "data" / "hangzhou_cutone_bundle.json"
        if not bpath.exists():
            self.skipTest("hangzhou_cutone_bundle.json not yet generated")
        bundle = json.loads(bpath.read_text(encoding="utf-8"))
        # 1. Mathematical feasibility certificate must pass 6/6 on real Qianyu data
        cert = bundle["math_audit"]["certificate"]
        self.assertTrue(cert["pairwise_bounds_ok"], cert)
        self.assertTrue(cert["monotonicity_ok"], cert)
        self.assertTrue(cert["submodularity_ok"], cert)
        self.assertTrue(cert["all_non_negative"], cert)
        self.assertTrue(cert["sum_matches_abc"], cert)
        self.assertTrue(cert["reconstruction_exact"], cert)
        self.assertTrue(cert["certified_feasible"], cert)
        # 2. Waterfall identity exact
        self.assertTrue(bundle["waterfall"]["identity_ok"])
        # 3. Hybrid fence bounds valid
        self.assertTrue(bundle["hybrid_fence_audit_A"]["bounds_ok"])
        # 4. Water removal at West Lake > 0
        self.assertGreater(bundle["water_exclusion_audit_A"]["water_removed_km2"], 0.1)
        # 5. All 7 non-empty personal maps present with schemaUrl (including ABC!)
        for k in ("A", "B", "C", "AB", "AC", "BC", "ABC"):
            self.assertIn("amapuri://", bundle["personal_maps"][k]["schemaUrl"])

        # 5b. Zero failed MCP traces inside shipped bundle
        for pk, rec in bundle.get("mcp_pairwise_walking", {}).items():
            self.assertFalse(rec.get("is_error"), f"Failed MCP pairwise record {pk}: {rec}")
            self.assertFalse(rec.get("response", {}).get("result", {}).get("isError"))

        # 6. Decision engine, CELF (k=1,2,3), generalized fallback & rent-weighted Pareto
        ev = evaluate_cut_one(bundle, cut_slot="A", budget_k=2)
        self.assertIsNotNone(ev["best"])
        self.assertEqual(len(ev["evaluations"]), 3)
        for k in (1, 2, 3):
            celf = run_celf_trace(bundle, budget_k=k)
            self.assertGreaterEqual(celf["approximation_ratio"], celf["theoretical_guarantee"])
        ev_fb = evaluate_cut_one(bundle, budget_k=3, disabled_slots=["B"])
        self.assertIsNone(ev_fb["best"])
        self.assertEqual(ev_fb["fallback_best"]["key"], "AC")

        # Rent-weighted ROI unlocks genuine 2-member Pareto frontier + live MC sensitivity + optimize_by='roi'
        ev_rent = evaluate_cut_one(bundle, budget_k=2, site_costs={"A": 1.8, "B": 1.3, "C": 1.0})
        self.assertGreaterEqual(len(ev_rent["pareto_keys"]), 2)
        ev_roi = evaluate_cut_one(bundle, budget_k=2, site_costs={"A": 1.8, "B": 1.3, "C": 1.0}, optimize_by="roi")
        self.assertEqual(ev_roi["best"]["key"], "BC")
        self.assertEqual(len(run_celf_trace(bundle, budget_k=2)["scaling_benchmark"]), 4)
        mc_cov = run_dirichlet_sensitivity(ev_rent["evaluations"], w_cov=0.9, w_reach=0.05, w_walk=0.05, w_cost=0.0, seed=20261227)
        mc_roi = run_dirichlet_sensitivity(ev_rent["evaluations"], w_cov=0.05, w_reach=0.05, w_walk=0.0, w_cost=0.9, seed=20261227)
        self.assertNotEqual(mc_cov["win_rate"], mc_roi["win_rate"])
        # Zero-weight safety fallback
        mc_zero = run_dirichlet_sensitivity(ev["evaluations"], w_cov=0, w_reach=0, w_walk=0, w_cost=0, seed=20261227)
        self.assertEqual(mc_zero["win_rate"]["AC"], 1.0)
        mc1 = run_dirichlet_sensitivity(ev["evaluations"], seed=20261227)
        mc2 = run_dirichlet_sensitivity(ev["evaluations"], seed=20261227)
        self.assertEqual(mc1, mc2)

        # 7. Fix #1: 36/36 corridor probes complete
        probes = bundle["corridor_probes"]
        self.assertEqual(len(probes), 12)
        for p in probes:
            for sl in ("A", "B", "C"):
                self.assertIsNotNone(p["walk_sec"].get(sl), f"Missing walk_sec for {p['name']}->{sl}")

        # 8. Fix #2: Decoupled max_walk_min (site->metro) vs corridor_reach_min=15.0
        ev_strict = evaluate_cut_one(bundle, budget_k=2, max_walk_min=3.5, corridor_reach_min=15.0)
        ac_default = next(e for e in ev["evaluations"] if e["key"] == "AC")
        ac_strict = next(e for e in ev_strict["evaluations"] if e["key"] == "AC")
        self.assertEqual(ac_default["reachable_entrances"], 8)
        self.assertEqual(ac_strict["reachable_entrances"], 8)
        self.assertEqual(ev_strict["pareto_keys"], ["AC"])

        # 9. Fix #3: Audience synchronization across site_metrics & exclusive_loss
        ev_gz = evaluate_cut_one(bundle, budget_k=2, audience_id="gen_z")
        self.assertLess(ev_gz["site_metrics"]["A"], ev["site_metrics"]["A"])
        self.assertLess(ev_gz["exclusive_loss"]["B"], ev["exclusive_loss"]["B"])
        self.assertEqual(ev_gz["abc_target_metric"] - next(e for e in ev_gz["evaluations"] if e["key"] == "AC")["target_metric"], ev_gz["exclusive_loss"]["B"])

        # 10. Fix #5: Demographics, structural deltas & JS divergence ratio
        demo = analyze_demographics(bundle)
        self.assertEqual(len(demo["age_labels"]), 10)
        self.assertEqual(len(demo["occupation_labels"]), 8)
        self.assertGreater(demo["js_divergence"]["AC"]["occ_js"], demo["js_divergence"]["AB"]["occ_js"])
        self.assertGreater(demo["occ_js_ratio_ac_vs_ab"], 5.0)
        self.assertGreaterEqual(len(demo["structural_deltas_c_minus_a"]), 4)

        # 11. Hardened NL Spatial parser regressions
        q_exp = parse_spatial_nl_query("为什么撤嘉里中心不撤湖滨银泰？")
        self.assertEqual(q_exp["intent_type"], "explain")
        self.assertEqual(q_exp["disabled_slots"], [])
        q_gz = parse_spatial_nl_query("广州天河城、北京路、珠江新城怎么选两家店")
        self.assertEqual(q_gz["city"], "广州")
        q_sec = parse_spatial_nl_query("杭州步行到地铁不能超过240秒")
        self.assertEqual(q_sec["max_walk_min"], 4.0)
        self.assertEqual(q_sec["audience_id"], "all")
        q_bj = parse_spatial_nl_query("北京三里屯太古里、国贸商城、朝阳大悦城开潮玩快闪哪两站最互补？")
        self.assertEqual(q_bj["category"], "潮玩")
        q_sz = parse_spatial_nl_query("深圳南山万象天地、海岸城、福田COCO Park开茶饮怎么选")
        self.assertEqual(q_sz["places"], ["南山万象天地", "海岸城", "福田COCO Park"])
        self.assertEqual(q_sz["category"], "奶茶")
        q_fu = parse_spatial_nl_query("把步行红线调到4.5分钟会淘汰谁？", prior_context={"city": "杭州", "audience_id": "gen_z", "budget_k": 2})
        self.assertEqual(q_fu["intent_type"], "what_if")
        self.assertEqual(q_fu["max_walk_min"], 4.5)
        self.assertEqual(q_fu["audience_id"], "gen_z")
        q_req = parse_spatial_nl_query("杭州留两站，不要撤嘉里")
        self.assertEqual(q_req["required_slots"], ["B"])
        q_exp2 = parse_spatial_nl_query("为什么撤武林不撤嘉里？")
        self.assertEqual(q_exp2["intent_type"], "explain")
        self.assertEqual(set(q_exp2["mentioned_slots"]), {"B", "C"})
        q_cd = parse_spatial_nl_query("成都春熙路和太古里选一家精品咖啡怎么看")
        self.assertEqual(q_cd["city"], "成都")
        self.assertEqual(q_cd["places"], ["春熙路", "太古里"])
        self.assertEqual(q_cd["budget_k"], 1)
        q_xh = parse_spatial_nl_query("在西湖边开两家店怎么选")
        self.assertEqual(q_xh["required_slots"], ["A"])

        # 12. Pure-Python QR SVG works on real schemaUrl
        svg = render_qr_svg(bundle["personal_maps"]["ABC"]["schemaUrl"])
        self.assertTrue(svg.startswith("<svg ") and svg.endswith("</svg>"))
        self.assertGreaterEqual(len(make_qr_matrix(bundle["personal_maps"]["ABC"]["schemaUrl"])), 29)

        # 13. v3.1 Civic 15-min Senior Access + Honest Offline CPM/19x/Break-Even + SSRF Guard + Telemetry Ring
        eq = evaluate_social_equity(bundle, budget_k=2)
        self.assertIsNotNone(eq["best"])
        self.assertEqual(eq["best"]["key"], "AC")
        self.assertGreater(eq["best"]["silver_retain_pct"], 95.0)
        self.assertEqual(eq["green_impact"]["stations_avoided"], 1)
        # Disabling C must sync identically with the main solver -> AB
        eq_dis = evaluate_social_equity(bundle, budget_k=2, disabled_slots=["C"])
        self.assertEqual(eq_dis["best"]["key"], "AB")
        # Impossible constraints -> best=None & green_impact=None (no fabricated savings!)
        eq_none = evaluate_social_equity(bundle, budget_k=2, disabled_slots=["A", "B", "C"])
        self.assertIsNone(eq_none["best"])
        self.assertIsNone(eq_none["green_impact"])

        roi = compute_commercial_roi(bundle, coalition_key="AC", unit_cost_wan=12.0, gross_margin_pct=65.0, aov_rmb=68.0)
        self.assertAlmostEqual(roi["saved_budget_wan"], 12.0, places=2)
        self.assertGreater(roi["cpm_reduction_vs_abc_pct"], 30.0)
        self.assertGreater(roi["marginal_premium_x"], 15.0)
        self.assertGreater(roi["breakeven"]["per_site_daily_orders"], 0)
        self.assertLess(roi["breakeven"]["required_catchment_penetration_pct"], 1.0)

        # SSRF guard must reject non-HTTPS and private/loopback/metadata IPs
        for bad_url in (
            "http://api.deepseek.com/v1",
            "https://127.0.0.1/v1",
            "https://localhost/v1",
            "https://169.254.169.254/latest/meta-data",
            "https://10.0.0.1/v1",
        ):
            ok_u, _ = _validate_https_public_url(bad_url)
            self.assertFalse(ok_u, f"SSRF guard unexpectedly allowed {bad_url}")

        ring = ApiTelemetryRing(10)
        ev_t = ring.record("amap_official_mcp", "maps_weather", {"city": "杭州", "api_key": "SHOULD_DROP"}, ok=True, latency_ms=123.4)
        self.assertNotIn("api_key", ev_t["params"])
        self.assertEqual(len(SPATIAL_AGENT_TOOLS), 6)


if __name__ == "__main__":
    unittest.main(verbosity=2)
