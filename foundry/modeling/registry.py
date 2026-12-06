"""Operation registry with machine-readable contracts.

Every modeling operation is a plain Python function registered with :func:`op`. The contract
records what an agent (or an LLM writing a recipe) needs to call it correctly without reading the
implementation:

* ``name`` (dotted, e.g. ``cage.insert_loop``), ``lane`` (A..E), one-line ``summary``;
* ``params``: {name: {type, required, default, min, max, enum, doc}}. Types: number, integer,
  boolean, string, enum, vec2, vec3, polyline2, polyline3, mesh, surface, curve, object, list, any;
* ``returns``: type and description; ``validation``: what the op checks after it runs;
* ``failure_modes``: [{code, when, hint}]: every :class:`OpError` an op raises carries a code
  from this list, so callers can repair and retry deterministically;
* ``examples``: recipe-step snippets that are executed by the regression tests.

Arguments are checked against the contract *before* the function runs (type, range, enum,
required), so malformed calls fail with ``E_PARAM`` and a precise message instead of a traceback.
"""

from __future__ import annotations

import inspect
import json
from dataclasses import dataclass, field
from typing import Any, Callable

import numpy as np

LANES = {
    "A": "procedural generators (wheels, brakes, rails, roads, package-driven parts)",
    "B": "feature-driven subdivision (control cage, loops, creases, controlled subdivision)",
    "C": "precision patches (B-spline / NURBS, boundary interpolation, blends, trims)",
    "D": "sculpt / optional AI candidate interface (local only, validation-gated)",
    "E": "component assembly (identities, transforms, pivots, materials, provenance, interfaces)",
    "V": "validation and inspection (curvature, topology, continuity, intersections)",
    # production departments beyond geometry (foundry/production; see foundry/production/departments.py)
    "M": "materials (PBR definitions, parameter schemas, engine material export)",
    "Q": "graphics (lighting, atmosphere, rendering and resource budgets)",
    "R": "characters and rigging (skeleton hierarchies, retargeting maps)",
    "N": "animation (state machines, blending)",
    "W": "world (terrain, biomes, roads, chunk streaming)",
    "G": "gameplay (entity-component systems, input, cameras, missions, save data, NPC behaviour)",
    "U": "interface (HUD layout and safe areas)",
    "P": "navigation (grid A*, reachability, re-planning, road routing, lane graphs, route progress)",
    "T": "traffic (lane-following simulation, signals, junction reservations, collision risk)",
    "Y": "vehicle dynamics (single-track reference model, drivetrain, brakes, state serialisation)",
    "X": "interchange (glTF export validation, versioned department data schemas)",
    "K": "inverse kinematics (two-bone limbs with poles and constraints, FABRIK chains, foot placement on terrain)",
    "L": "character locomotion and third-person gameplay (character controller, orbit camera, targeting, interaction, NPC path following, combat queries)",
}


class OpError(Exception):
    def __init__(self, code: str, message: str, hint: str = ""):
        super().__init__(f"{code}: {message}")
        self.code, self.message, self.hint = code, message, hint

    def as_dict(self) -> dict:
        return {"code": self.code, "message": self.message, "hint": self.hint}


@dataclass
class OpSpec:
    name: str
    lane: str
    summary: str
    params: dict
    returns: dict
    validation: list
    failure_modes: list
    examples: list
    fn: Callable = field(repr=False, default=None)

    def contract(self) -> dict:
        return {"name": self.name, "lane": self.lane, "lane_description": LANES[self.lane], "summary": self.summary,
                "params": self.params, "returns": self.returns, "validation": self.validation,
                "failure_modes": [{"code": "E_PARAM", "when": "an argument violates the parameter contract", "hint": "fix the argument named in the message"}]
                + self.failure_modes, "examples": self.examples}


REGISTRY: dict[str, OpSpec] = {}


def op(name: str, lane: str, summary: str, params: dict, returns: dict, validation: list | None = None,
       failure_modes: list | None = None, examples: list | None = None):
    if lane not in LANES:
        raise ValueError(f"unknown lane {lane}")

    def deco(fn):
        sig = inspect.signature(fn)
        for p in params:
            if p not in sig.parameters:
                raise ValueError(f"{name}: contract param {p} not in function signature")
        for p, v in sig.parameters.items():
            if p not in params and v.default is inspect._empty:
                raise ValueError(f"{name}: required function param {p} missing from contract")
        REGISTRY[name] = OpSpec(name, lane, summary, params, returns, validation or [], failure_modes or [], examples or [], fn)
        fn.op_name = name
        return fn
    return deco


def _is_num(x):
    return isinstance(x, (int, float, np.integer, np.floating)) and not isinstance(x, bool)


def _check(pname: str, spec: dict, val: Any) -> Any:
    t = spec.get("type", "any")
    bad = lambda why: OpError("E_PARAM", f"{pname}: {why}", spec.get("doc", ""))  # noqa: E731
    if t in ("number", "integer"):
        if not _is_num(val):
            raise bad(f"expected {t}, got {type(val).__name__}")
        if t == "integer":
            if int(val) != val:
                raise bad("expected an integer")
            val = int(val)
        else:
            val = float(val)
        if "min" in spec and val < spec["min"]:
            raise bad(f"{val} < min {spec['min']}")
        if "max" in spec and val > spec["max"]:
            raise bad(f"{val} > max {spec['max']}")
    elif t == "boolean":
        if not isinstance(val, (bool, np.bool_)):
            raise bad("expected boolean")
    elif t == "string":
        if not isinstance(val, str):
            raise bad("expected string")
    elif t == "enum":
        if val not in spec["enum"]:
            raise bad(f"{val!r} not in {spec['enum']}")
    elif t in ("vec2", "vec3"):
        n = 2 if t == "vec2" else 3
        a = np.asarray(val, float) if not isinstance(val, str) else None
        if a is None or a.shape != (n,) or not np.all(np.isfinite(a)):
            raise bad(f"expected {n} finite numbers")
        val = a
    elif t in ("polyline2", "polyline3"):
        n = 2 if t == "polyline2" else 3
        try:
            a = np.asarray(val, float)
        except (TypeError, ValueError):
            raise bad("expected a list of points") from None
        if a.ndim != 2 or a.shape[1] != n or len(a) < spec.get("min_points", 2) or not np.all(np.isfinite(a)):
            raise bad(f"expected >= {spec.get('min_points', 2)} points of {n} finite numbers")
        val = a
    elif t == "list":
        if not isinstance(val, (list, tuple)):
            raise bad("expected a list")
        if "min_items" in spec and len(val) < spec["min_items"]:
            raise bad(f"needs >= {spec['min_items']} items")
    elif t == "surface":
        from .nurbs import BSplineSurface, CompositeSurface
        if not isinstance(val, (BSplineSurface, CompositeSurface)):
            raise bad("expected a surface (BSplineSurface or CompositeSurface) result of an earlier step")
    elif t == "mesh":
        from .mesh import PolyMesh
        if not isinstance(val, PolyMesh):
            raise bad("expected a mesh (PolyMesh) result of an earlier step")
    return val


def call(name: str, /, **kwargs):
    if name not in REGISTRY:
        raise OpError("E_UNKNOWN_OP", f"no operation named {name}", "list operations with foundry.modeling.registry.contracts()")
    spec = REGISTRY[name]
    args = {}
    for p, ps in spec.params.items():
        if p in kwargs:
            args[p] = _check(p, ps, kwargs[p])
        elif ps.get("required", "default" not in ps):
            raise OpError("E_PARAM", f"{p}: required", ps.get("doc", ""))
    extra = set(kwargs) - set(spec.params)
    if extra:
        raise OpError("E_PARAM", f"unknown argument(s) {sorted(extra)}", f"valid: {sorted(spec.params)}")
    return spec.fn(**args)


def contracts() -> list[dict]:
    from . import ops  # noqa: F401  (registers everything)
    return [REGISTRY[k].contract() for k in sorted(REGISTRY)]


def export(json_path, md_path=None) -> dict:
    cs = contracts()
    doc = {"schema": "aaa-foundry/modeling-ops/1", "lanes": LANES, "operations": cs}
    from pathlib import Path
    Path(json_path).parent.mkdir(parents=True, exist_ok=True)
    Path(json_path).write_text(json.dumps(doc, indent=2, default=_jsonable) + "\n", encoding="utf-8")
    if md_path:
        Path(md_path).write_text(_markdown(doc), encoding="utf-8")
    return doc


def _jsonable(o):
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, (np.floating, np.integer)):
        return o.item()
    return str(o)


def _markdown(doc: dict) -> str:
    out = ["# Foundry modeling operations (generated)", "",
           "Generated from `foundry/modeling/registry.py` contracts by `python -m foundry modeling-contracts`. "
           "Do not edit by hand. The JSON form is `foundry/modeling/contracts.json`.", "", "## Lanes", ""]
    for k, v in doc["lanes"].items():
        out.append(f"- **{k}**: {v}")
    out.append("")
    by_lane: dict = {}
    for c in doc["operations"]:
        by_lane.setdefault(c["lane"], []).append(c)
    for lane in doc["lanes"]:
        if lane not in by_lane:
            continue
        out += [f"## Lane {lane}", ""]
        for c in by_lane[lane]:
            out += [f"### `{c['name']}`", "", c["summary"], "", "| param | type | default | range / values | description |", "|---|---|---|---|---|"]
            for p, s in c["params"].items():
                rng = s.get("enum") or (f"[{s.get('min', '')}, {s.get('max', '')}]" if ("min" in s or "max" in s) else "")
                dflt = "required" if s.get("required", "default" not in s) else json.dumps(s.get("default"), default=_jsonable)
                out.append(f"| `{p}` | {s.get('type', 'any')} | {dflt} | {rng} | {s.get('doc', '')} |")
            out += ["", f"Returns: {c['returns'].get('type')}: {c['returns'].get('doc', '')}", ""]
            if c["validation"]:
                out += ["Validation: " + "; ".join(c["validation"]), ""]
            out.append("Failure modes: " + "; ".join(f"`{f['code']}` ({f['when']})" for f in c["failure_modes"]))
            out.append("")
            for ex in c["examples"]:
                out += ["```json", json.dumps(ex, default=_jsonable), "```", ""]
    return "\n".join(out)


def main(argv=None) -> int:
    """``python -m foundry modeling-contracts``: regenerate foundry/modeling/contracts.json and docs/modeling_ops.md."""
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    export(root / "foundry/modeling/contracts.json", root / "docs/modeling_ops.md")
    print(f"{len(REGISTRY)} operations exported")
    return 0
