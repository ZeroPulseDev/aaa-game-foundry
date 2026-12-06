"""Optional local MCP adapter (stdio, JSON-RPC 2.0, newline-delimited) over the same discovery functions as the CLI.

Start: ``python -m foundry mcp``. Register it in any MCP-capable agent as a stdio server with that command and the
repository root as working directory. No network access, no paid services; the tools are thin wrappers around
foundry.agent.discovery / planner / workflow, so the CLI and MCP never diverge.
"""
from __future__ import annotations

import json
import sys

from . import discovery as D
from . import planner as P

PROTOCOL = "2024-11-05"


def _obj(props, req=()):
    return {"type": "object", "properties": props, "required": list(req)}


TOOLS = {
    "foundry_departments": ("List the eight production departments with op counts and capability states.", _obj({}), lambda a: D.departments()),
    "foundry_department": ("One department: responsibilities, capabilities, missing items, op names.", _obj({"id": {"type": "string"}}, ["id"]),
                           lambda a: D.department(a["id"])),
    "foundry_ops": ("List operations (compact) filtered by lane, department or a query word.",
                    _obj({"lane": {"type": "string"}, "department": {"type": "string"}, "query": {"type": "string"}}),
                    lambda a: D.ops(a.get("lane"), a.get("department"), a.get("query"))),
    "foundry_op_contract": ("Full machine-readable contract of one operation (params, returns, failure modes, example).",
                            _obj({"name": {"type": "string"}}, ["name"]), lambda a: D.op_contract(a["name"])),
    "foundry_capabilities": ("Capability inventory filtered by state / department / kind.",
                             _obj({"state": {"type": "string"}, "department": {"type": "string"}, "kind": {"type": "string"}}),
                             lambda a: D.capabilities(a.get("state"), a.get("department"), a.get("kind"))),
    "foundry_recipes": ("List representative production recipes.", _obj({}), lambda a: D.recipes()),
    "foundry_recipe_validate": ("Statically validate a recipe (ops, arguments, references) without running it.",
                                _obj({"recipe": {"type": "object"}}, ["recipe"]), lambda a: D.recipe_validate(a["recipe"])),
    "foundry_recipe_run": ("Validate then run a recipe with optional declared parameter overrides; returns a compact execution report.",
                           _obj({"recipe": {"type": "object"}, "params": {"type":"object"}}, ["recipe"]),
                           lambda a: D.recipe_run(a["recipe"],overrides=a.get("params"))),
    "foundry_plan": ("Translate a game brief into a production dependency graph and list missing capabilities.",
                     _obj({"brief": {"type": "string"}, "quality": {"type": "string", "enum": ["prototype", "production", "frontier"]},
                           "native_context": {"type":"object"}}, ["brief"]),
                     lambda a: P.plan(a["brief"], a.get("quality", "prototype"), a.get('native_context'))),
    "foundry_op_run": ("Execute one registered operation with JSON arguments; returns {ok, result | error {code, message, hint}} (compact unless full).",
                       _obj({"name": {"type": "string"}, "args": {"type": "object"}, "full": {"type": "boolean"}}, ["name"]),
                       lambda a: D.op_run(a["name"], a.get("args") or {}, bool(a.get("full")))),
    "foundry_doctor": ("Dependency, memory and tool availability check.", _obj({}), lambda a: D.doctor()),
    "foundry_handoff": ("Read the cross-agent handoff checkpoint.", _obj({}), lambda a: D.handoff_read()),
}


def handle(msg: dict) -> dict | None:
    mid, method = msg.get("id"), msg.get("method")
    if mid is None:  # notification
        return None
    try:
        if method == "initialize":
            res = {"protocolVersion": PROTOCOL, "capabilities": {"tools": {}}, "serverInfo": {"name": "aaa-game-foundry", "version": "2"}}
        elif method == "ping":
            res = {}
        elif method == "tools/list":
            res = {"tools": [{"name": k, "description": v[0], "inputSchema": v[1]} for k, v in TOOLS.items()]}
        elif method == "tools/call":
            name = msg.get("params", {}).get("name")
            if name not in TOOLS:
                return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": f"unknown tool {name}"}}
            out = TOOLS[name][2](msg["params"].get("arguments") or {})
            err = isinstance(out, dict) and "error" in out and (len(out) == 1 or out.get("ok") is False)
            res = {"content": [{"type": "text", "text": json.dumps(out, default=str)}], "isError": bool(err)}
        else:
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"method not found: {method}"}}
    except Exception as e:  # tool failures come back as structured errors, never crash the server
        return {"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": json.dumps({"error": {"code": "E_INTERNAL", "message": str(e)[:500]}})}],
                                                          "isError": True}}
    return {"jsonrpc": "2.0", "id": mid, "result": res}


def serve(inp=None, out=None) -> int:
    inp, out = inp or sys.stdin, out or sys.stdout
    for line in inp:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            out.write(json.dumps({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}) + "\n")
            out.flush()
            continue
        r = handle(msg)
        if r is not None:
            out.write(json.dumps(r, default=str) + "\n")
            out.flush()
    return 0
