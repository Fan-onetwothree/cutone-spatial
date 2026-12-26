"""CUT ONE · MCP 2025-03-26 over newline-delimited UTF-8 JSON-RPC 2.0."""
from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
from pathlib import Path

import cutone_cli as cli

ROOT = Path(__file__).resolve().parent
VERSION = "2025-03-26"
BUDGET = {"type": "integer", "minimum": 1, "maximum": 3, "default": 2,
          "description": "计划站数，杭州取 1–3。"}
WALK = {"type": "number", "exclusiveMinimum": 0, "maximum": 1440,
        "description": "场地至地铁步行分钟上限，独立于 15 分钟入口阈值。"}
SLOTS = {"type": "array", "items": {"type": "string", "enum": list(cli.ALL_SLOTS)},
         "uniqueItems": True, "maxItems": 3, "default": []}


def tool(name, description, properties, required=()):
    return {
        "name": name, "description": description,
        "inputSchema": {"type": "object", "properties": properties, "required": list(required),
                        "additionalProperties": False},
    }


TOOLS = [
    tool("cutone_solve_coalition", "杭州三站七联盟精确去重。全量按设备数，细分按占比估算。"
         "返回可行方案、降级方案、约束原因与踏勘单。默认不限地铁步行。", {
             "k": BUDGET, "max_walk": WALK,
             "audience": {"type": "string", "enum": list(cli.AUDIENCE_PRESETS), "default": "all",
                          "description": "按全量、青年、白领、家庭、女性或银发画像评估。"},
             "rent_cost": {"type": "boolean", "default": False,
                           "description": "启用差异租金假设，单位为万元/周。"},
             "optimize": {"type": "string", "enum": ["coverage", "roi"], "default": "coverage",
                          "description": "最大化目标覆盖或每单位成本触达。"},
             "require": {**SLOTS, "description": "必须入选的站点数组，数量不超过 k。"},
             "disable": {**SLOTS, "description": "禁用站点数组，不能和必选站重叠。"},
         }),
    tool("cutone_social_equity_plan", "15 分钟银发便民服务驿站（康养/助餐/物资集散）均衡初筛。返回60+银发估算、12 处入口"
         "可达率、Min-Max 最坏步行及避免重复建站参考节约，同步支持禁用/锁定站约束。", {
             "k": BUDGET, "max_walk": {**WALK, "default": 4.5},
             "require": {**SLOTS, "description": "必须入选的站点数组，数量不超过 k。"},
             "disable": {**SLOTS, "description": "禁用站点数组，不能和必选站重叠。"},
         }),
    tool("cutone_commercial_roi", "线下实效 CPM、加站边际溢价倍数与反推保本单量测算。严格避免用过路客流虚构 GMV。", {
             "coalition": {"type": "string", "enum": ["A", "B", "C", "AB", "AC", "BC", "ABC"], "default": "AC",
                           "description": "目标评估联盟，默认 AC。"},
             "unit_cost": {"type": "number", "exclusiveMinimum": 0, "maximum": 500, "default": 12.0,
                           "description": "单站投入成本（万元）。"},
             "gross_margin": {"type": "number", "minimum": 5, "maximum": 100, "default": 65.0,
                              "description": "品类毛利率（%）。"},
             "aov": {"type": "number", "minimum": 5, "maximum": 10000, "default": 68.0,
                     "description": "客单价（元）。"},
             "rent_cost": {"type": "boolean", "default": False,
                           "description": "是否按商圈差异租金加权分配单站成本。"},
         }),
    tool("cutone_celf_audit", "回放杭州五站 CELF 每轮选点、剪枝、积分与凭证，另列 N=20–200"
         "合成实验。缺扩展包时仅返回合成实验及缺失说明。", {}),
    tool("cutone_water_barrier_compare", "比较杭州西湖和上海黄浦江水障的几何面积与任务凭证。"
         "缺扩展包时仅返回杭州数据及缺失说明。", {}),
    tool("cutone_explore_any_city", "联网调用高德 MCP 与 Web API，将城市、候选地名和业态发给高德，"
         "消耗接口配额。核验地铁红线、500 m 业态与单站机会分，不推断去重客流。", {
             "city": {"type": "string", "minLength": 1, "maxLength": 24, "description": "中国城市名"},
             "sites": {"type": "array", "minItems": 2, "maxItems": 6, "uniqueItems": True,
                       "items": {"type": "string", "minLength": 1, "maxLength": 40},
                       "description": "同城不同候选地点，可附行政区或门店全名。"},
             "category": {"type": "string", "minLength": 1, "maxLength": 16, "default": "咖啡"},
             "k": {**BUDGET, "maximum": 6, "description": "计划站数，不能超过候选数。"},
             "max_walk": {**WALK, "default": 10.0},
         }, ("city", "sites")),
]
HANDLERS = {
    "cutone_solve_coalition": cli.solve,
    "cutone_social_equity_plan": cli.social,
    "cutone_commercial_roi": cli.roi_cmd,
    "cutone_celf_audit": cli.celf,
    "cutone_water_barrier_compare": cli.barrier,
    "cutone_explore_any_city": cli.explore,
}
SCHEMAS = {item["name"]: item["inputSchema"] for item in TOOLS}


class RpcError(Exception):
    def __init__(self, message, code=-32602):
        super().__init__(message)
        self.code = code


def validate(name, value, schema):
    """Enforce the exact JSON Schema subset advertised above, including bool vs int."""
    kind = schema["type"]
    types = {"integer": (int,), "number": (int, float), "boolean": (bool,),
             "array": (list,), "string": (str,), "object": (dict,)}
    if type(value) not in types[kind]:
        raise RpcError(f"{name} 应为 {kind}")
    if "enum" in schema and value not in schema["enum"]:
        raise RpcError(f"{name} 不在可选值中")
    if kind == "object":
        props = schema["properties"]
        if set(value) - props.keys() or not set(schema["required"]).issubset(value):
            raise RpcError("存在未知参数或缺少必填参数，请查看 tools/list")
        for key, child in value.items():
            validate(key, child, props[key])
    elif kind == "array":
        if not schema.get("minItems", 0) <= len(value) <= schema["maxItems"]:
            raise RpcError(f"{name} 数量不符")
        for item in value:
            validate(name, item, schema["items"])
        if schema.get("uniqueItems") and len(set(value)) != len(value):
            raise RpcError(f"{name} 不允许重复")
    elif kind == "string":
        if not schema.get("minLength", 0) <= len(value.strip()) <= schema.get("maxLength", math.inf):
            raise RpcError(f"{name} 长度不符")
    elif kind in ("integer", "number"):
        if not schema.get("minimum", -math.inf) <= value <= schema["maximum"]:
            raise RpcError(f"{name} 超出范围")
        if value <= schema.get("exclusiveMinimum", -math.inf):
            raise RpcError(f"{name} 必须为正数")


def as_text(message, error=False):
    return {"content": [{"type": "text", "text": message}], "isError": error}


def call_tool(params):
    name, args = params.get("name"), params.get("arguments", {})
    if not isinstance(name, str) or name not in HANDLERS:
        raise RpcError("未知工具，请查看 tools/list")
    validate("arguments", args, SCHEMAS[name])
    try:
        data = HANDLERS[name](**args)
        return as_text(json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")))
    except cli.InputError as exc:
        return as_text(str(exc), True)
    except (OSError, ImportError, ValueError, KeyError, TypeError):
        return as_text("执行失败，请核对数据包、依赖模块与连接配置。", True)


def failure(request_id, code, message):
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


class Session:
    def __init__(self):
        self.phase = "new"

    def dispatch(self, method, params, batch):
        if method == "ping":
            return {}
        if method == "initialize":
            if batch or self.phase != "new":
                raise RpcError("请在会话开始时单独初始化", -32600)
            info = params.get("clientInfo")
            if not (isinstance(params.get("protocolVersion"), str)
                    and isinstance(params.get("capabilities"), dict)
                    and isinstance(info, dict) and isinstance(info.get("name"), str)
                    and isinstance(info.get("version"), str)):
                raise RpcError("缺少 protocolVersion、capabilities 或 clientInfo")
            self.phase = "negotiated"
            return {"protocolVersion": VERSION, "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": "cutone-spatial", "version": "3.2.0"}}
        if self.phase != "ready":
            raise RpcError("请先完成 initialize 和 notifications/initialized", -32002)
        if method == "tools/list":
            if params.get("cursor"):
                raise RpcError("工具列表无需分页")
            return {"tools": TOOLS}
        if method == "tools/call":
            return call_tool(params)
        raise RpcError("Method not found", -32601)

    def handle(self, obj, batch=False):
        if not isinstance(obj, dict) or obj.get("jsonrpc") != "2.0" or not isinstance(obj.get("method"), str):
            return failure(None, -32600, "Invalid Request")
        method, params = obj["method"], obj.get("params", {})
        if "id" not in obj:
            if method == "notifications/initialized" and self.phase == "negotiated" and isinstance(params, dict):
                self.phase = "ready"
            return None
        ident = obj["id"]
        if type(ident) not in (int, str):
            return failure(None, -32600, "Invalid request id")
        try:
            if not isinstance(params, dict):
                raise RpcError("params 应为对象")
            result = self.dispatch(method, params, batch)
            return {"jsonrpc": "2.0", "id": ident, "result": result}
        except RpcError as exc:
            return failure(ident, exc.code, str(exc))
        except Exception:
            return failure(ident, -32603, "Internal error")

    def process(self, line):
        try:
            request = json.loads(line.decode("utf-8"), parse_constant=reject_constant)
        except (ValueError, RecursionError):
            return failure(None, -32700, "Parse error")
        if isinstance(request, list):
            if not request:
                return failure(None, -32600, "Empty batch")
            return [reply for req in request if (reply := self.handle(req, batch=True)) is not None] or None
        return self.handle(request)


def reject_constant(_):
    raise ValueError("Non-JSON constant")


def serve():
    session = Session()
    for line in sys.stdin.buffer:
        response = session.process(line)
        if response is not None:
            message = json.dumps(response, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
            sys.stdout.buffer.write(message.encode("utf-8") + b"\n")
            sys.stdout.buffer.flush()


def self_test():
    """Exercise real pipes, including notification silence and response framing."""
    frames = [
        {"id": 1, "method": "initialize", "params": {
            "protocolVersion": VERSION, "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}}},
        {"method": "notifications/initialized"},
        {"id": "p", "method": "ping"},
        {"id": 2, "method": "tools/list"},
        {"id": 3, "method": "tools/call", "params": {
            "name": "cutone_solve_coalition", "arguments": {"k": 2, "audience": "all"}}},
    ]
    payload = "".join(json.dumps({"jsonrpc": "2.0", **frame}) + "\n" for frame in frames)
    process = subprocess.run([sys.executable, "-B", str(Path(__file__).resolve())], cwd=ROOT,
                             input=payload, capture_output=True, encoding="utf-8", timeout=30, check=True)
    replies = [json.loads(line) for line in process.stdout.splitlines()]
    if [r["id"] for r in replies] != [1, "p", 2, 3] or any(r["jsonrpc"] != "2.0" for r in replies):
        raise RuntimeError("Unexpected JSON-RPC response framing")
    init, ping, listed, called = [r["result"] for r in replies]
    names = {item["name"] for item in listed["tools"]}
    if init["protocolVersion"] != VERSION or ping != {} or names != HANDLERS.keys() or called["isError"]:
        raise RuntimeError("Handshake or tool discovery failed")
    data = json.loads(called["content"][0]["text"])
    best = data["best"]
    if len(data["coalition_devices"]) != 7 or best["devices"] != max(r["devices"] for r in data["evaluations"]):
        raise RuntimeError("Invalid solution")
    print(f"PASS stdio MCP {VERSION} | initialize + initialized + ping + tools/list ({len(names)}) "
          f"+ tools/call | {best['key']} = {best['devices']:,}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true", help="离线子进程 stdio 往返自检")
    if parser.parse_args().self_test:
        self_test()
    else:
        serve()
