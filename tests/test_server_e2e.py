#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""End-to-end HTTP & live Amap MCP integration test suite for CutOne server."""
from __future__ import annotations

import json
import subprocess
import sys
import time
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PORT = 18796
BASE = f"http://127.0.0.1:{PORT}"


class TestCutOneServerE2E(unittest.TestCase):
    proc: subprocess.Popen | None = None

    @classmethod
    def setUpClass(cls) -> None:
        cls.proc = subprocess.Popen(
            [sys.executable, str(ROOT / "app" / "server.py"), "--host", "127.0.0.1", "--port", str(PORT)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        t0 = time.time()
        while time.time() - t0 < 10:
            try:
                with urllib.request.urlopen(f"{BASE}/api/health", timeout=2) as r:
                    if r.status == 200:
                        return
            except Exception:
                time.sleep(0.25)
        raise RuntimeError("CutOne test server failed to start")

    @classmethod
    def tearDownClass(cls) -> None:
        if cls.proc:
            cls.proc.terminate()
            try:
                cls.proc.wait(timeout=5)
            except Exception:
                cls.proc.kill()

    def _get_json(self, path: str) -> dict:
        with urllib.request.urlopen(f"{BASE}{path}", timeout=20) as r:
            self.assertEqual(r.status, 200)
            return json.loads(r.read().decode("utf-8"))

    def _post_json(self, path: str, body: dict) -> dict:
        req = urllib.request.Request(
            f"{BASE}{path}",
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=40) as r:
            self.assertEqual(r.status, 200)
            return json.loads(r.read().decode("utf-8"))

    def test_01_health_and_zero_secret_leak_in_config(self):
        h = self._get_json("/api/health")
        self.assertTrue(h["ok"])
        self.assertTrue(h["bundle_ready"])
        self.assertEqual(h["version"], "3.2.0")

        cfg = self._get_json("/api/config")
        raw = json.dumps(cfg)
        self.assertIn("amapJsKey", cfg)
        self.assertEqual(cfg["serviceHost"], "/_AMapService")
        # Ensure secrets are NEVER exposed (gracefully skip env lookup when running offline from clean ZIP!)
        env_path = ROOT / ".env.local"
        if env_path.exists():
            env = dict(
                line.strip().split("=", 1)
                for line in env_path.read_text(encoding="utf-8").splitlines()
                if line.strip() and not line.startswith("#") and "=" in line
            )
            for k in ("QIANYU_API_KEY", "AMAP_WEB_KEY", "AMAP_JS_SECURITY_CODE"):
                if env.get(k):
                    self.assertNotIn(env[k], raw)

    def test_02_static_pages_served(self):
        for p in ("/", "/styles.css", "/app.js", "/worker_mc.js"):
            with urllib.request.urlopen(f"{BASE}{p}", timeout=10) as r:
                self.assertEqual(r.status, 200)
                self.assertGreater(len(r.read()), 500)

    def test_03_bundle_and_evaluate_counterfactuals(self):
        b = self._get_json("/api/bundle")
        self.assertTrue(b["bundle"]["math_audit"]["certificate"]["certified_feasible"])
        self.assertEqual(len(b["bundle"]["sites"]), 3)

        ev_cut = self._post_json("/api/evaluate", {"cut_slot": "A", "budget_k": 2, "audience_id": "gen_z"})
        self.assertEqual(ev_cut["user_choice"]["key"], "BC")
        self.assertTrue(ev_cut["user_choice"]["is_estimated_audience"])
        self.assertLess(ev_cut["compute_ms"], 50.0)

        # Disabled site counterfactual
        ev_dis = self._post_json("/api/evaluate", {"budget_k": 2, "disabled_slots": ["C"]})
        self.assertEqual(ev_dis["best"]["key"], "AB")

    def test_04_live_official_amap_mcp_walk_verify(self):
        if not self._get_json("/api/health").get("mcp_ready"):
            self.skipTest("Offline mode without AMAP_WEB_KEY")
        res = self._post_json("/api/mcp/verify-walk", {"max_walk_min": 5.0, "budget_k": 2})
        self.assertTrue(res["ok"])
        self.assertIn(res["channel_mode"], ("mcp_live", "mcp_plus_web", "web_fallback", "partial"))
        self.assertEqual(len(res["mcp_traces"]), 4)  # 3 sites + city weather
        self.assertEqual(len(res["live_metro_walk_sec"]), 3)

    def test_05_live_national_mcp_explorer(self):
        if not self._get_json("/api/health").get("mcp_ready"):
            self.skipTest("Offline mode without AMAP_WEB_KEY")
        res = self._post_json(
            "/api/explore/national",
            {"city": "上海", "category": "奶茶", "queries": ["静安寺", "陆家嘴正大广场"], "budget_k": 2},
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["category"], "奶茶")
        self.assertEqual(len(res["sites"]), 2)
        self.assertEqual(len(res["pairs"]), 1)
        self.assertEqual(len(res["recommended_k_sites"]), 2)
        self.assertGreater(res["pairs"][0]["distance_m"], 1000)
        self.assertGreater(res["sites"][0]["poi_radar"]["competitor_count"], 0)
        self.assertGreater(res["sites"][0]["poi_radar"]["office_count"], 0)

    def test_06_local_svg_qr_and_demographics(self):
        b = self._get_json("/api/bundle")
        self.assertIn("demographics", b)
        self.assertEqual(len(b["demographics"]["age_labels"]), 10)
        pm_ac = b["bundle"]["personal_maps"]["AC"]
        self.assertTrue(pm_ac["localQrUrl"].startswith("/api/qr.svg?data="))
        self.assertTrue(pm_ac["webUrl"].startswith("https://uri.amap.com/marker"))
        with urllib.request.urlopen(f"{BASE}{pm_ac['localQrUrl']}", timeout=10) as r:
            self.assertEqual(r.status, 200)
            self.assertIn("image/svg+xml", r.headers.get("Content-Type", ""))
            body = r.read().decode("utf-8")
            self.assertTrue(body.startswith("<svg ") and body.endswith("</svg>"))

    def test_07_spatial_ai_agent_hangzhou_and_national(self):
        hz = self._post_json(
            "/api/agent/chat",
            {"query": "杭州开2家Z世代咖啡快闪，要求散场步行3.5分钟内到地铁"},
        )
        self.assertTrue(hz["ok"])
        self.assertEqual(hz["mode"], "hangzhou_exact")
        self.assertGreaterEqual(len(hz["steps"]), 3)
        self.assertGreaterEqual(len(hz["answer_lines"]), 3)
        self.assertEqual(hz["ui_sync"]["audience_id"], "gen_z")
        self.assertEqual(hz["ui_sync"]["max_walk_min"], 3.5)

        if self._get_json("/api/health").get("mcp_ready"):
            sh = self._post_json(
                "/api/agent/chat",
                {"query": "上海静安寺、陆家嘴正大广场开两家咖啡快闪怎么选"},
            )
            self.assertTrue(sh["ok"])
            self.assertEqual(sh["mode"], "national_live")
            self.assertEqual(sh["ui_sync"]["city"], "上海")
            self.assertEqual(len(sh["national_data"]["sites"]), 2)

        # Explain query must NOT disable Hubin!
        exp = self._post_json("/api/agent/chat", {"query": "为什么撤嘉里中心不撤湖滨银泰？"})
        self.assertEqual(exp["intent"]["intent_type"], "explain")
        self.assertEqual(exp["intent"]["disabled_slots"], [])
        self.assertIn("45,492", "\n".join(exp["answer_lines"]))

        # Tough judge Copilot queries (evidence authenticity, reusability, 5-site CELF CD vs AC)
        proof = self._post_json("/api/agent/chat", {"query": "你的数据可靠吗？怎么证明不是编的？"})
        self.assertIn("11,614", "\n".join(proof["answer_lines"]))
        reuse = self._post_json("/api/agent/chat", {"query": "这套方法怎么复用到我自己的城市？"})
        self.assertIn("collect_custom_city.py", "\n".join(reuse["answer_lines"]))
        celf5 = self._post_json("/api/agent/chat", {"query": "5站CELF里为什么选AC不选CD（万象城+武林）？"})
        self.assertIn("1,729,604", "\n".join(celf5["answer_lines"]))

    def test_08_security_allowlist_and_input_validation(self):
        import urllib.error
        # Disallowed proxy path -> 403
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(f"{BASE}/_AMapService/v3/illegal/endpoint", timeout=5)
        self.assertEqual(ctx.exception.code, 403)
        # Invalid budget_k -> 400 (never HTTP 500)
        req = urllib.request.Request(
            f"{BASE}/api/evaluate",
            data=json.dumps({"budget_k": 0}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx2:
            urllib.request.urlopen(req, timeout=5)
        self.assertEqual(ctx2.exception.code, 400)
        # Non-dict JSON body -> 400 (never AttributeError 500)
        req_list = urllib.request.Request(
            f"{BASE}/api/evaluate",
            data=json.dumps([1, 2, 3]).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx3:
            urllib.request.urlopen(req_list, timeout=5)
        self.assertEqual(ctx3.exception.code, 400)

    def test_09_v32_civic_cpm_telemetry_expansion_and_regressions(self):
        h = self._get_json("/api/health")
        self.assertEqual(h["version"], "3.2.0")
        eq = self._post_json("/api/social-equity", {"budget_k": 2})
        self.assertTrue(eq["ok"])
        self.assertEqual(eq["best"]["key"], "AC")
        self.assertGreater(eq["best"]["silver_retain_pct"], 95.0)
        eq_dis = self._post_json("/api/social-equity", {"budget_k": 2, "disabled_slots": ["C"]})
        self.assertEqual(eq_dis["best"]["key"], "AB")

        roi = self._post_json("/api/roi", {"coalition_key": "AC", "unit_cost_wan": 12.0, "gross_margin_pct": 65.0, "aov_rmb": 68.0})
        self.assertTrue(roi["ok"])
        self.assertAlmostEqual(roi["saved_budget_wan"], 12.0, places=2)
        self.assertGreater(roi["marginal_premium_x"], 15.0)
        self.assertGreater(roi["breakeven"]["per_site_daily_orders"], 0)

        tel = self._get_json("/api/telemetry")
        self.assertTrue(tel["ok"])
        self.assertGreaterEqual(len(tel["amap_stack"]), 5)
        self.assertGreaterEqual(tel["total_recorded"], 1)

        # Civic senior station agent chat shortcut
        soc_chat = self._post_json("/api/agent/chat", {"query": "切换公共普惠模式，评估15分钟银发便民服务驿站最优布点"})
        self.assertTrue(soc_chat["ok"])
        self.assertEqual(soc_chat["mode"], "social_equity")
        self.assertEqual(soc_chat["ui_sync"]["domain_mode"], "social")

        # Unified 28-task evidence ledger in /api/bundle
        b = self._get_json("/api/bundle")
        self.assertEqual(len(b["bundle"]["evidence_index"]), 17)
        if b.get("v3_expansion"):
            self.assertEqual(len(b["v3_evidence_index"]), 11)

        # v3 expansion endpoint (check schema when ready)
        exp = self._get_json("/api/v3/expansion")
        if exp.get("ready"):
            self.assertIn("hangzhou_5site", exp)
            self.assertIn("shanghai_huangpu_barrier", exp)
            self.assertGreaterEqual(len(exp["platform_vs_formb_benchmark"]), 4)

        # v3.2 regressions: Preset #3 returns BOTH 5-site CELF and Shanghai Huangpu River
        dual_chat = self._post_json(
            "/api/agent/chat",
            {"query": "展示杭州5站真数据CELF省积分实测与上海黄浦江跨江水障对比"},
        )
        self.assertTrue(dual_chat["ok"])
        dual_txt = "\n".join(dual_chat["answer_lines"])
        self.assertIn("2,118,987", dual_txt)
        self.assertIn("0.004", dual_txt)

        # v3.2 regression: Hangzhou landmark disambiguation after Shenzhen context
        hz_back = self._post_json(
            "/api/agent/chat",
            {
                "query": "湖滨银泰和武林广场怎么样",
                "history": [
                    {"role": "user", "text": "深圳南山海岸城、福田COCO Park怎么选"},
                    {"role": "assistant", "text": "深圳已评估海岸城与COCO Park"},
                ],
            },
        )
        self.assertTrue(hz_back["ok"])
        self.assertEqual(hz_back["mode"], "hangzhou_exact")

        # v3.2 regression: /api/personal-map gracefully works even offline without QIANYU_API_KEY
        pm = self._post_json(
            "/api/personal-map",
            {
                "title": "CutOne 测试踏勘图",
                "points": [{"name": "湖滨银泰in77", "lon": 120.163687, "lat": 30.255712}],
            },
        )
        self.assertTrue(pm["ok"])
        self.assertTrue(pm["webUrl"].startswith("https://uri.amap.com/marker"))
        self.assertTrue(pm["localQrUrl"].startswith("/api/qr.svg?data="))


if __name__ == "__main__":
    unittest.main(verbosity=2)
