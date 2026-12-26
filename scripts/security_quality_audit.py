#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Automated Static Code Quality, AST Security & Zero-Leak Compliance Auditor
for "少摆一站 · CUT ONE" v3.0 (Zero third-party dependencies, Python 3.10+ stdlib).

Produces a verifiable JSON scorecard at `data/code_audit_report.json` surfaced directly
in the live Web Audit Console & Whitepaper (Contest Rubric #1: 代码规范性/扫描报告/漏洞).
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = ROOT / "data" / "code_audit_report.json"

SCAN_TARGETS = [
    "app/spatial_math.py",
    "app/amap_clients.py",
    "app/llm_agent.py",
    "app/qr_svg.py",
    "app/server.py",
    "cutone_cli.py",
    "cutone_mcp_server.py",
    "scripts/collect_custom_city.py",
    "web/index.html",
    "web/styles.css",
    "web/app.js",
    "web/v3_enhancements.js",
    "web/worker_mc.js",
    "tests/test_spatial_math.py",
    "tests/test_server_e2e.py",
    "skills/cutone-spatial/SKILL.md",
    "README.md",
]

# Build regexes dynamically so this audit file itself never triggers false positives
_WIN_PATH_PAT = re.compile(r"[A-Za-z]:" + r"\\" + r"(?:Users|amap|claude|Desktop)", re.I)
_ID_CARD_PAT = re.compile(r"(?<!\d)[1-6]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)")
_PHONE_PAT = re.compile(r"(?<![\d.])1[3-9]\d{9}(?!\d)")
_SK_KEY_PAT = re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b")

_STDLIB_NAMES = set(getattr(sys, "stdlib_module_names", set())) | {
    "amap_clients",
    "llm_agent",
    "qr_svg",
    "spatial_math",
    "cutone_cli",
    "cutone_mcp_server",
    "app",
    "scripts",
}

_FORBIDDEN_CALLS = {
    ("builtins", "eval"),
    ("builtins", "exec"),
    ("os", "system"),
    ("os", "popen"),
    ("pickle", "loads"),
    ("pickle", "load"),
}


def _load_local_secrets() -> list[str]:
    secrets: list[str] = []
    env_p = ROOT / ".env.local"
    if env_p.exists():
        for line in env_p.read_text(encoding="utf-8", errors="ignore").splitlines():
            s = line.strip()
            if s and not s.startswith("#") and "=" in s:
                val = s.split("=", 1)[1].strip()
                if len(val) >= 12:
                    secrets.append(val)
    return secrets


def _analyze_python_ast(path: Path, src: str) -> dict[str, Any]:
    try:
        tree = ast.parse(src, filename=str(path.name))
    except SyntaxError as e:
        return {"syntax_ok": False, "syntax_error": str(e), "functions": 0, "classes": 0, "unsafe_calls": [], "third_party_imports": []}

    funcs = 0
    classes = 0
    unsafe: list[dict[str, Any]] = []
    third_party: set[str] = set()

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            funcs += 1
        elif isinstance(node, ast.ClassDef):
            classes += 1
        elif isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                if top not in _STDLIB_NAMES:
                    third_party.add(top)
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0 and node.module:
                top = node.module.split(".")[0]
                if top not in _STDLIB_NAMES:
                    third_party.add(top)
        elif isinstance(node, ast.Call):
            fn = node.func
            if isinstance(fn, ast.Name) and fn.id in ("eval", "exec"):
                unsafe.append({"line": node.lineno, "call": fn.id})
            elif isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name):
                pair = (fn.value.id, fn.attr)
                if pair in _FORBIDDEN_CALLS:
                    unsafe.append({"line": node.lineno, "call": f"{pair[0]}.{pair[1]}"})
                if fn.value.id == "subprocess" and any(
                    kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value is True
                    for kw in node.keywords
                ):
                    unsafe.append({"line": node.lineno, "call": f"subprocess.{fn.attr}(shell=True)"})

    return {
        "syntax_ok": True,
        "syntax_error": None,
        "functions": funcs,
        "classes": classes,
        "unsafe_calls": unsafe,
        "third_party_imports": sorted(third_party),
    }


def run_audit(out_path: Path | None = DEFAULT_OUT) -> dict[str, Any]:
    secrets = _load_local_secrets()
    file_reports: list[dict[str, Any]] = []
    leaks: list[dict[str, Any]] = []
    unsafe_all: list[dict[str, Any]] = []
    syntax_errors = 0
    total_lines = 0
    total_functions = 0
    third_party_all: set[str] = set()

    amap_markers = {
        "qianyu_open_api": False,
        "amap_official_mcp": False,
        "amap_web_api_v3": False,
        "amap_js_loca_2": False,
        "ssrf_https_ip_guard": False,
        "cutone_cli": (ROOT / "cutone_cli.py").exists(),
        "cutone_mcp_server": (ROOT / "cutone_mcp_server.py").exists(),
        "cutone_agent_skill": (ROOT / "skills" / "cutone-spatial" / "SKILL.md").exists(),
    }

    missing_files: list[str] = []
    for rel in SCAN_TARGETS:
        p = ROOT / rel
        if not p.exists():
            missing_files.append(rel)
            continue
        raw = p.read_text(encoding="utf-8", errors="ignore")
        lines = raw.splitlines()
        total_lines += len(lines)

        if "aicloud.amap.com/rest/api/qianyu" in raw:
            amap_markers["qianyu_open_api"] = True
        if "mcp.amap.com/mcp" in raw:
            amap_markers["amap_official_mcp"] = True
        if "restapi.amap.com/v3/" in raw:
            amap_markers["amap_web_api_v3"] = True
        if "webapi.amap.com/loca" in raw or "AMap.Map" in raw:
            amap_markers["amap_js_loca_2"] = True
        if "_validate_https_public_url" in raw and "ipaddress" in raw:
            amap_markers["ssrf_https_ip_guard"] = True

        file_leaks: list[str] = []
        for sec in secrets:
            if sec in raw:
                file_leaks.append(f"secret_match({sec[:4]}...)")
        if _WIN_PATH_PAT.search(raw):
            file_leaks.append("host_absolute_path")
        if _ID_CARD_PAT.search(raw):
            file_leaks.append("id_card_pattern")
        if _PHONE_PAT.search(raw):
            file_leaks.append("phone_pattern")
        if _SK_KEY_PAT.search(raw):
            file_leaks.append("sk_api_key_pattern")

        for lk in file_leaks:
            leaks.append({"file": rel, "kind": lk})

        entry: dict[str, Any] = {
            "file": rel,
            "lines": len(lines),
            "bytes": p.stat().st_size,
            "leaks": file_leaks,
        }
        if p.suffix == ".py":
            ast_info = _analyze_python_ast(p, raw)
            entry.update(ast_info)
            if not ast_info["syntax_ok"]:
                syntax_errors += 1
            total_functions += ast_info["functions"]
            for u in ast_info["unsafe_calls"]:
                unsafe_all.append({"file": rel, **u})
            third_party_all.update(ast_info["third_party_imports"])
        file_reports.append(entry)

    passed = (
        len(file_reports) > 0
        and len(missing_files) == 0
        and len(leaks) == 0
        and len(unsafe_all) == 0
        and syntax_errors == 0
    )
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "version": "3.0.0",
        "overall_status": "PASS" if passed else "FAIL",
        "summary": {
            "files_scanned": len(file_reports),
            "missing_files": missing_files,
            "total_lines": total_lines,
            "total_python_functions": total_functions,
            "syntax_errors": syntax_errors,
            "secret_or_pii_leaks": len(leaks),
            "unsafe_ast_calls": len(unsafe_all),
            "third_party_dependencies": sorted(third_party_all),
            "zero_dependency_runtime": len(third_party_all) == 0,
            "amap_stack_verified_count": sum(1 for v in amap_markers.values() if v),
            "amap_stack_total": len(amap_markers),
        },
        "amap_capabilities_verified": amap_markers,
        "security_scan": {
            "secret_leaks_count": len(leaks),
            "secret_leaks": leaks,
            "unsafe_ast_count": len(unsafe_all),
            "unsafe_ast_calls": unsafe_all,
        },
        "files": file_reports,
    }
    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description="CutOne v3.0 static code quality & zero-leak auditor")
    ap.add_argument("--out", default=str(DEFAULT_OUT), help="Output JSON report path")
    args = ap.parse_args()
    rep = run_audit(Path(args.out))
    s = rep["summary"]
    print(
        f"[AUDIT {rep['overall_status']}] files={s['files_scanned']} lines={s['total_lines']} "
        f"funcs={s['total_python_functions']} syntax_err={s['syntax_errors']} "
        f"leaks={s['secret_or_pii_leaks']} unsafe_ast={s['unsafe_ast_calls']} "
        f"3p_deps={len(s['third_party_dependencies'])} amap_stack={s['amap_stack_verified_count']}/{s['amap_stack_total']}"
    )
    if rep["security_scan"]["secret_leaks"]:
        print("LEAKS:", rep["security_scan"]["secret_leaks"])
    if rep["security_scan"]["unsafe_ast_calls"]:
        print("UNSAFE AST:", rep["security_scan"]["unsafe_ast_calls"])
    return 0 if rep["overall_status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
