---
name: cutone-spatial
description: Reuse CutOne v3.2 (少摆一站) Amap Qianyu exact multi-site deduplication, water-excluded isochrone verification, online CELF submodular pruning, effective offline CPM & break-even unit economics, 15-min civic senior-service equity siting, and live Official Amap MCP walking-redline evaluation across any Chinese city or custom CSV/JSON site portfolio.
---

# CutOne Spatial Intelligence Skill (`cutone-spatial`)

Reuse the complete **少摆一站 · CUT ONE v3.2** spatial decision methodology (2026 Amap Spatial Intelligence Developer Contest · Track B) from any AI coding agent (Claude Code, Codex, Cursor, OpenClaw, Antigravity) or command line.

## 1. When to Use (and When NOT to Use)
- **Use for**:
  - Multi-site store / pop-up / warehouse / EV-charger portfolio selection when candidate trade areas overlap and naive single-site heat double-counts visitors (including locking existing chain stores via `required_slots`).
  - Waterfront / cross-river urban siting (e.g., West Lake, Huangpu River) where Euclidean circles falsely cross water barriers.
  - Civic 15-min pedestrian-scale facility siting (15-min community senior-care / meal-service / civic relief stations) requiring 60+ senior retention and Min-Max worst-walk fairness.
  - Honest offline media/siting unit economics (Effective Offline CPM per 10k unique reach, marginal cost premium of adding redundant sites, inverted break-even daily orders).
  - Live multi-city (2–6 site) feasibility triage under hard walking-to-metro operational redlines and anti-cannibalization k-combination selection.
- **Do NOT use for**:
  - Fabricating crowd counts for cities without paid Amap Qianyu `crowd_aggregate_profile` runs (national mode honestly reports Amap MCP walking/metro/500m POI radar only, never synthetic footfall).
  - Multiplying 15-min pass-by footfall by store conversion rate to invent GMV (always report Effective Offline CPM + inverted break-even threshold instead).
  - Applying 15-min walking radii to 3–4 min life-critical emergency cardiac AED planning (keep 15-min civic scenarios strictly matched to 15-min senior care / convenience stations).

## 2. Three Standardized Invocation Paths

### Path A: Standard CLI & Custom City Planner (`cutone_cli.py`, zero third-party deps)
```bash
# 1. Exact 7-coalition commercial deduplication + rent-weighted ROI + store locking
python cutone_cli.py solve --k 2 --rent-cost --optimize roi --format md
python cutone_cli.py solve --k 2 --require A --max-walk 3.5 --format csv

# 2. Civic 15-min senior-service station fairness optimizer (supports --disable / --require / --bundle)
python cutone_cli.py social --k 2 --format table

# 3. Honest Effective Offline CPM, 3rd-site marginal acquisition premium & inverted break-even
python cutone_cli.py roi --coalition AC --unit-cost 12 --gross-margin 65 --aov 68

# 4. Real 5-site Hangzhou online CELF audit (dual-baseline vs brute-force 25 & greedy 12) + N=20..200 scaling
python cutone_cli.py celf --format table

# 5. Dual-city water barrier proof (Hangzhou West Lake x Shanghai Huangpu River)
python cutone_cli.py barrier --format table

# 6. Live any-city 2-6 site Official Amap MCP + 500m POI radar + anti-overlap k-combo
python cutone_cli.py explore --city 上海 --sites 外滩 正大广场 静安寺 徐家汇 --k 2 --category 咖啡 --max-walk 10

# 7. Zero-code custom-city migration planner & 3-tier Qianyu credit budget calculator
python scripts/collect_custom_city.py --city 成都 --sites 春熙路 成都太古里 成都万象城 --k 2 --dry-run

# 8. Static code quality, AST security, SSRF & zero-leak audit
python cutone_cli.py audit
```

### Path B: Standard MCP Server (`cutone_mcp_server.py`, JSON-RPC 2.0 stdio, 6 Tools)
Register in any MCP client (`mcp_config.json` / `.mcp.json` / Claude Desktop / Codex):
```json
{
  "mcpServers": {
    "cutone-spatial": {
      "command": "python",
      "args": ["cutone_mcp_server.py"]
    }
  }
}
```
Exposed MCP tools:
1. `cutone_solve_coalition` — Exact Inclusion-Exclusion 7-coalition optimization + ROI + walking redline + store locking.
2. `cutone_social_equity_plan` — 15-min civic senior-service station Min-Max fairness optimizer.
3. `cutone_commercial_roi` — Effective Offline CPM, marginal cost premium & inverted break-even threshold.
4. `cutone_celf_audit` — Real 5-site Hangzhou online CELF pruning ledger + scaling benchmark.
5. `cutone_water_barrier_compare` — Hangzhou West Lake × Shanghai Huangpu River water-barrier proof.
6. `cutone_explore_any_city` — Live Official Amap MCP + Web API 2–6 site evaluation anywhere in China.

Verify installation locally anytime:
```bash
python cutone_mcp_server.py --self-test
```

### Path C: HTTP API & Web 3D Workbench (`app/server.py`)
```bash
python app/server.py --host 127.0.0.1 --port 8796
```
Key endpoints: `GET /api/bundle`, `GET /api/v3/expansion`, `POST /api/evaluate`, `POST /api/social-equity`, `POST /api/roi`, `POST /api/mcp/verify-walk`, `POST /api/explore/national`, `POST /api/agent/chat` (supports optional HTTPS OpenAI-compatible LLM Function Calling with strict SSRF IP protection), `GET /api/telemetry`, `GET /api/code-audit`.

## 3. Adapting to Your Own City / Dataset (Reusability SOP)
1. **Zero-credit triage & budget planning first**: Run `scripts/collect_custom_city.py --city <CITY> --sites <S1> <S2> <S3> --k 2 --dry-run` to review 3-tier Qianyu credit budgets, then run `cutone_cli.py explore` (uses Amap free personal quota via Official MCP + Web API v3) to eliminate sites failing metro walking redlines.
2. **Same-source Qianyu discipline**: When spending Qianyu credits on your surviving candidates, ALWAYS query singletons AND unions through the **same** endpoint (`crowd_aggregate_profile` with `locations` of length 1..k), identical 7-day calendar window (`startTime`/`endTime`), and `isochrone(excludeWater=true, transportModeCode=2)`. Never mix `single_location_profile` counts into union algebra.
3. **Submodular CELF pruning for $N \ge 5$**: Initialize all $N$ singletons in a max-heap, then evaluate `crowd_aggregate_profile` lazily only when a candidate's stale upper bound exceeds the current best fresh marginal gain—skipping low-bound API calls with zero loss in greedy approximation guarantee ($1 - 1/e$).
4. **Drop-in replay with `--bundle`**: Pass `--bundle <your_city_bundle.json>` to `cutone_cli.py solve/social/roi` and run `verify_inclusion_exclusion()` (6/6 axioms) before publishing decisions.
