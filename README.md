# 少摆一站 · CUT ONE v3.2 — 高德全栈空间智能决策引擎

> **2026 高德空间智能开发者大赛「探图者计划」V2（形式 B：使用高德 AI 能力的应用）**  
> **在线实机体验**：https://cutone.fanfanai.app/  
> 一句话定位：**三个热门候选点只能留两站——你敢撤哪一站？（商业实效 CPM 与 19 倍边际溢价 × 15 分钟银发便民公平 × 双城水障真值 × 5 站真 CELF × Web/CLI/MCP/Skill 四位一体）**

## 一、核心突破与高德 5 层能力协同
1. **高德千舆 Open API 独家真数据护城河（累计实耗 11,614 积分 / 28 项异步任务全留痕，0 伪造数据）**：
   - **杭州核心 3 站全联盟精确容斥（7,552 积分 / 17 异步任务 + 3 AOI + 7 个人地图）**：`isochrone(excludeWater=true)` 剔除西湖水面 `-0.841 km²` + 同源同窗（`2026-12-14 ~ 12-20`）7 联盟 `crowd_aggregate_profile` + `single_location_profile` 跨接口口径对照 + 3 点 `regeocode(withAoi=true)` + 全 7 联盟 `personal_map`（含 ABC 全开）。
   - **杭州 5 站真实在线 CELF 懒惰贪心实跑（4,062 积分部分含上海对照）**：同窗扩采 **D·钱江新城万象城（62.9 万）** + **E·吴山广场（41.1 万）**，在真实千舆接口上实跑 CELF 优先队列——`k=2` 实时剪枝跳过 `E` 卫冕 `AC (1,729,604)`；`k=3` 爆发 **8.56× 惊天反转**：单站排第 4 的钱江新城万象城贡献 **`+389,383`** 净增（`ACD = 2,118,987`），碾压单站排第 3 的嘉里中心（`+45,492`，`ABC = 1,775,096`）。双基线诚实核算：11 次查询替代 25 次全穷举（**−56.0% / 等价 7,000 积分**），相比标准贪心 12 次实跳 `E` 省 1 次（**500 积分**），候选池扩大至 N=20–200 时剪枝率升至 **60–63%**。
   - **上海黄浦江跨江硬水域断层双城对照**：浦西外滩 × 浦东陆家嘴直线仅 **871 m**，传统 1km 欧氏圆虚假重叠 **1.449 km² (Jaccard 30.1%)**；高德千舆 15min 剔水步行圈真实重叠骤降至 **0.004 km² (Jaccard 0.1%，降幅 99.7%)**，水体剔除合计 **0.726 km²**，步行绕行实测 **2,789 m / 37.2 分钟**。
2. **高德官方 MCP Server 实时空间智能体**：
   - 后端直连 `https://mcp.amap.com/mcp`（JSON-RPC 2.0 Streamable HTTP + 共享 QPS 治理 + 四态诚实通道回报），实时执行 `maps_direction_walking`、`maps_text_search`、`maps_around_search`、`maps_weather`、`maps_schema_personal_map`，驱动杭州散场步行硬红线淘汰与全国任意城市 2–6 点（支持 CSV 批量导入与防互吃 k 站组合求解）实时探索。
3. **高德 JS API 2.0 + LOCA 2.0 3D 可视化与 `/_AMapService/` 安全密钥代理**：
   - 白名单与限流保护安全密钥，浏览器零明文密钥；16 帧平滑 3D 棱柱动画（`PrismLayer`）、5 站扩展叠加、存量已开门店锁定（`required_slots`）、暗夜模式即时重建与本地纯 Python 离线矢量 QRCode（V1–V12 比特级校验）。
4. **真 LLM Function Calling 副驾驶 + 商业实效 CPM / 城市银发便民双场景闭环**：
   - 内置 6 大可执行空间工具的标准 OpenAI 兼容多步 Tool-Calling 智能体（带 HTTPS + 私有 IP/回环/元数据网段 SSRF 强防护，支持环境变量或会话级可选接入，同时具备零依赖确定性推理引擎兜底）；
   - 一键切换 **「商业选址 · 线下实效 CPM 与保本测算（不拿过路客流虚构 GMV，精准核算每万去重实效 CPM ¥1,388、加开第 3 站 19.0× 边际溢价 ¥26,378/万 及反推单站保本单量/0.015% 腹地渗透）」** ↔ **「城市便民 · 15 分钟社区银发便民服务驿站（60+ 银发 97.4% 留存、Min-Max 步行公平、避免重复建站财政节约）」**。
5. **标准 CLI + 6 工具 MCP Server + Agent Skill + 自定义城市迁移器 + 静态安全审计**：
   - `cutone_cli.py`：命令行批量选址（支持 `--bundle` 自定义城市包）、城市便民、商业实效 CPM、CELF、双城水障、跨城探索与表格/JSON/CSV/Markdown 导出；
   - `cutone_mcp_server.py`：标准 MCP `2025-03-26` stdio Server（暴露 6 大工具，自带 `--self-test`）；
   - `scripts/collect_custom_city.py`：任意城市零代码迁移规划与三档积分预算器（`--dry-run` 离线即跑）；
   - `skills/cutone-spatial/SKILL.md`：可复用 AI Agent Skill 规范；
   - `scripts/security_quality_audit.py`：AST 安全 + SSRF 防护校验 + 零密钥/隐私/路径泄露自动化审计（`data/code_audit_report.json`）。

## 二、开箱运行（零第三方依赖，Python 3.10+）

1. 可选：在根目录配置 `.env.local`（**不配置亦可离线开箱**体验完整杭州 3 站/5 站、上海黄浦江水障、15 分钟银发便民、实效 CPM、CLI/MCP 与全部自动化测试）：
   ```env
   AMAP_JS_KEY=你的高德Web端JS_Key
   AMAP_JS_SECURITY_CODE=你的高德Web端安全密钥
   AMAP_WEB_KEY=你的高德Web服务Key
   QIANYU_API_KEY=你的高德千舆Open_API_Key
   # 可选：接入任意 HTTPS OpenAI 兼容大模型启用多步 Function Calling
   LLM_API_BASE=https://api.deepseek.com/v1
   LLM_API_KEY=你的模型Key
   LLM_MODEL=deepseek-chat
   ```
2. 启动 Web 3D 决策台：
   ```bash
   python app/server.py --host 127.0.0.1 --port 8796
   ```
   浏览器打开 `http://127.0.0.1:8796/` 即可体验。
3. 使用命令行 CLI / 自定义城市迁移器 / MCP Server / 自动化验证：
   ```bash
   python cutone_cli.py solve --k 2 --rent-cost --optimize roi --format md
   python cutone_cli.py social --k 2 --format table
   python cutone_cli.py roi --coalition AC --unit-cost 12 --gross-margin 65 --aov 68
   python cutone_cli.py celf --format table
   python cutone_cli.py barrier --format table
   python scripts/collect_custom_city.py --city 成都 --sites 春熙路 成都太古里 成都万象城 --k 2 --dry-run
   python cutone_mcp_server.py --self-test
   python scripts/security_quality_audit.py
   python tests/test_spatial_math.py
   python tests/test_server_e2e.py
   ```
