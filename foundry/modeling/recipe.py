"""JSON recipe executor: an agent composes contract ops instead of writing geometry code.

Recipe format (``aaa-foundry/modeling-recipe/1``)::

    {
      "recipe": "name", "units": "m",
      "params": {"length": 1.0, "height": 0.6},           # overridable inputs
      "steps": [
        {"id": "cage", "op": "cage.from_rows", "args": {"rows": [[[0,0,0],["${length}",0,0]], ...]}},
        {"id": "c2", "op": "cage.crease", "args": {"mesh": "$cage", "path": ["r1@0", "r1@1"]}},
        {"id": "surf", "op": "subd.evaluate", "args": {"mesh": "$c2", "levels": 3}}
      ],
      "outputs": {"panel": "$surf", "cage": "$c2"}
    }

* ``"$id"`` references the result of an earlier step; ``"$id.attr"`` an attribute or key of it.
* ``"${name}"`` substitutes a recipe parameter; ``"=expr"`` evaluates a small arithmetic
  expression over parameters (``+ - * / ** ( )``, numbers, parameter names, ``sin cos tan sqrt pi``).
* Every step is validated against its op contract before it runs. A failure stops the recipe and
  returns ``{"ok": false, "failed_step", "op", "error": {code, message, hint}}`` - deterministic,
  machine-readable, repairable.
"""

from __future__ import annotations

import ast
import json
import math
import operator
import time
from pathlib import Path

from .registry import OpError, call

_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Pow: operator.pow,
        ast.USub: operator.neg, ast.UAdd: operator.pos}
_FN = {"sin": math.sin, "cos": math.cos, "tan": math.tan, "sqrt": math.sqrt, "radians": math.radians, "min": min, "max": max}


def safe_eval(expr: str, names: dict) -> float:
    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return n.value
        if isinstance(n, ast.Name):
            if n.id == "pi":
                return math.pi
            if n.id in names:
                return names[n.id]
            raise OpError("E_EXPR", f"unknown name {n.id}")
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            return _OPS[type(n.op)](ev(n.left), ev(n.right))
        if isinstance(n, ast.UnaryOp) and type(n.op) in _OPS:
            return _OPS[type(n.op)](ev(n.operand))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in _FN:
            return _FN[n.func.id](*[ev(a) for a in n.args])
        raise OpError("E_EXPR", f"unsupported expression element {type(n).__name__}")
    try:
        return float(ev(ast.parse(expr, mode="eval")))
    except SyntaxError:
        raise OpError("E_EXPR", f"cannot parse {expr!r}") from None


def _resolve(x, env: dict, params: dict):
    if isinstance(x, str):
        if x.startswith("$") and not x.startswith("${"):
            ref, _, attr = x[1:].partition(".")
            if ref not in env:
                raise OpError("E_REF", f"reference ${ref} is not an earlier step", "steps run in order; check the id")
            v = env[ref]
            for a in [s for s in attr.split(".") if s]:
                v = v[a] if isinstance(v, dict) else (v[int(a)] if isinstance(v, list) else getattr(v, a))
            return v
        if x.startswith("${") and x.endswith("}") and x.count("${") == 1:
            k = x[2:-1]
            if k not in params:
                raise OpError("E_REF", f"unknown parameter {k}")
            return params[k]
        if x.startswith("="):
            return safe_eval(x[1:], params)
        return x
    if isinstance(x, list):
        return [_resolve(v, env, params) for v in x]
    if isinstance(x, dict):
        return {k: _resolve(v, env, params) for k, v in x.items()}
    return x


def run(recipe: dict, overrides: dict | None = None, context: dict | None = None) -> dict:
    """``context``: named Python objects (e.g. a design-shape callable) addressable as ``$name``."""
    from . import ops  # noqa: F401  (register all ops)
    params = dict(recipe.get("params", {}))
    params.update(overrides or {})
    env: dict = dict(context or {})
    log = []
    for i, st in enumerate(recipe.get("steps", [])):
        sid = st.get("id", f"step{i}")
        t = time.perf_counter()
        try:
            args = _resolve(st.get("args", {}), env, params)
            env[sid] = call(st["op"], **args)
        except OpError as e:
            return {"ok": False, "failed_step": sid, "op": st.get("op"), "error": e.as_dict(), "log": log, "env": env}
        except Exception as e:  # an op bug must still come back machine-readable, never as a crash
            return {"ok": False, "failed_step": sid, "op": st.get("op"),
                    "error": {"code": "E_INTERNAL", "message": f"{type(e).__name__}: {e}"[:500],
                              "hint": "op raised an unexpected error; report it with the recipe step"}, "log": log, "env": env}
        log.append({"id": sid, "op": st["op"], "s": round(time.perf_counter() - t, 4)})
    outs = {}
    for k, v in recipe.get("outputs", {}).items():
        outs[k] = _resolve(v, env, params)
    return {"ok": True, "outputs": outs, "log": log, "env": env, "params": params}


def load(path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))
