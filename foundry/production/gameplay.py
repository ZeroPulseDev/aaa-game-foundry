"""Gameplay Foundry and Interface Foundry: engine-neutral runtime contracts with deterministic reference
implementations (entity-component systems, input mapping, chase camera, missions / progression, save data,
HUD layout). Engines (Three.js, Unreal, native C++) implement the same contracts; these Python versions are
the executable specification and test oracle.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math

from ..modeling.registry import OpError, op


# ---------------------------------------------------------------------------------------------- ECS
class World:
    """Minimal deterministic entity-component store: entities are ints, components are dicts per type,
    systems run in declared order over entities that have all required component types."""

    def __init__(self):
        self.next_id, self.components, self.systems = 1, {}, []

    def spawn(self, **comps):
        e = self.next_id
        self.next_id += 1
        for k, v in comps.items():
            self.components.setdefault(k, {})[e] = dict(v)
        return e

    def query(self, *types):
        if not types:
            return []
        ids = set(self.components.get(types[0], {}))
        for t in types[1:]:
            ids &= set(self.components.get(t, {}))
        return sorted(ids)

    def add_system(self, name, requires, fn):
        self.systems.append((name, tuple(requires), fn))

    def step(self, dt):
        for _, req, fn in self.systems:
            for e in self.query(*req):
                fn(self, e, dt)

    def snapshot(self):
        return {t: {str(e): c for e, c in sorted(m.items())} for t, m in sorted(self.components.items())}


BUILTIN_SYSTEMS = {
    "integrate_velocity": (("transform", "velocity"), lambda w, e, dt: w.components["transform"][e].update(
        {"x": w.components["transform"][e].get("x", 0) + w.components["velocity"][e].get("vx", 0) * dt,
         "y": w.components["transform"][e].get("y", 0) + w.components["velocity"][e].get("vy", 0) * dt,
         "z": w.components["transform"][e].get("z", 0) + w.components["velocity"][e].get("vz", 0) * dt})),
    "linear_drag": (("velocity", "drag"), lambda w, e, dt: w.components["velocity"][e].update(
        {k: w.components["velocity"][e].get(k, 0) * math.exp(-w.components["drag"][e].get("k", 0) * dt) for k in ("vx", "vy", "vz")})),
    "lifetime": (("lifetime",), lambda w, e, dt: w.components["lifetime"][e].update({"t": w.components["lifetime"][e].get("t", 0) + dt})),
}


@op("gameplay.ecs_simulate", "G", "Run a deterministic entity-component simulation: spawn entities from component dicts, run built-in systems in order for N fixed steps, return the final component snapshot and a checksum (cross-engine determinism oracle).",
    params={"entities": {"type": "list", "doc": "[{component_type: {field: value}}]"},
            "systems": {"type": "list", "doc": "ordered built-in system names: " + ", ".join(BUILTIN_SYSTEMS)},
            "steps": {"type": "integer", "min": 0, "max": 100000}, "dt": {"type": "number", "min": 1e-5, "max": 1.0, "default": 1 / 60}},
    returns={"type": "object", "doc": "{snapshot, checksum, entities, steps}"},
    failure_modes=[{"code": "E_SYSTEM", "when": "unknown system name", "hint": "use a built-in system name"}])
def ecs_simulate(entities, systems, steps, dt=1 / 60):
    w = World()
    for comps in entities:
        w.spawn(**comps)
    for s in systems:
        if s not in BUILTIN_SYSTEMS:
            raise OpError("E_SYSTEM", f"unknown system {s!r}", f"use one of {sorted(BUILTIN_SYSTEMS)}")
        req, fn = BUILTIN_SYSTEMS[s]
        w.add_system(s, req, fn)
    for _ in range(steps):
        w.step(dt)
    snap = json.loads(json.dumps(w.snapshot()), parse_float=lambda s: round(float(s), 9))  # 9-decimal canonical form
    return {"snapshot": snap, "checksum": hashlib.sha256(json.dumps(snap, sort_keys=True).encode()).hexdigest()[:16],
            "entities": w.next_id - 1, "steps": steps}


# --------------------------------------------------------------------------------------------- input
DEVICES = {"keyboard", "mouse", "gamepad", "touch"}


@op("gameplay.input_map_validate", "G", "Validate an input map: actions (button / axis) bound per device and context, no binding used twice in one context, every action reachable on each required device, axis bindings carry a scale.",
    params={"input_map": {"type": "object", "doc": "{actions: {name: {type: button|axis}}, contexts: {name: [{action, device, key, scale?}]}}"},
            "required_devices": {"type": "list", "default": ["keyboard", "gamepad"]}},
    returns={"type": "object", "doc": "{valid, errors, warnings, coverage: {context: {device: [unbound actions]}}}"},
    failure_modes=[{"code": "E_SCHEMA", "when": "actions or contexts missing", "hint": "pass {'actions': {...}, 'contexts': {...}}"}])
def input_map_validate(input_map, required_devices=("keyboard", "gamepad")):
    A, C = input_map.get("actions"), input_map.get("contexts")
    if not A or not C:
        raise OpError("E_SCHEMA", "input map needs actions and contexts", "pass {'actions': {...}, 'contexts': {...}}")
    err, warn, cov = [], [], {}
    for cname, binds in C.items():
        used, have = {}, {}
        for b in binds:
            a, d, k = b.get("action"), b.get("device"), b.get("key")
            if a not in A:
                err.append({"code": "E_ACTION", "message": f"{cname}: unknown action {a!r}", "hint": "declare it in actions"})
                continue
            if d not in DEVICES:
                err.append({"code": "E_DEVICE", "message": f"{cname}: unknown device {d!r}", "hint": f"use one of {sorted(DEVICES)}"})
            key = (d, k)
            if key in used and used[key] != a and A[a].get("type") != "axis":
                err.append({"code": "E_CONFLICT", "message": f"{cname}: {d}:{k} bound to {used[key]} and {a}", "hint": "rebind one action"})
            used.setdefault(key, a)
            if A[a].get("type") == "axis" and "scale" not in b:
                warn.append({"code": "W_AXIS_SCALE", "message": f"{cname}: axis {a} binding {d}:{k} has no scale", "hint": "set scale (+1 / -1)"})
            have.setdefault(d, set()).add(a)
        cov[cname] = {d: sorted(set(A) - have.get(d, set())) for d in required_devices}
        for d, miss in cov[cname].items():
            if miss and len(miss) < len(A):
                warn.append({"code": "W_UNBOUND", "message": f"{cname}: {d} lacks {miss}", "hint": "bind every action on every required device"})
    return {"valid": not err, "errors": err, "warnings": warn, "coverage": cov}


def resolve_input(input_map, context, pressed):
    """Action values from device state. pressed: {'device:key': value} (keys / buttons 1.0, analog -1..1)."""
    A, C = input_map.get("actions", {}), input_map.get("contexts", {})
    if context not in C:
        raise OpError("E_CONTEXT", f"unknown input context {context!r}", f"use one of {sorted(C)}")
    out = {a: (0.0 if A[a].get("type") == "axis" else False) for a in sorted(A)}
    for b in C[context]:
        raw = pressed.get(f"{b['device']}:{b['key']}")
        if raw is None or b.get("action") not in A:
            continue
        raw = float(raw)
        dz = float(b.get("deadzone", 0.0))
        if abs(raw) <= dz:
            continue
        if A[b["action"]].get("type") == "axis":
            out[b["action"]] = out[b["action"]] + float(b.get("scale", 1.0)) * raw
        else:
            out[b["action"]] = out[b["action"]] or raw >= 0.5
    for a in out:
        if A[a].get("type") == "axis":
            out[a] = max(-1.0, min(1.0, out[a]))
    return out


@op("gameplay.input_resolve", "G", "Resolve device state into action values for one input context: axis bindings sum scale * value (clamped to [-1, 1], per-binding deadzone), button bindings are pressed at >= 0.5; the runtime adapters implement the same function.",
    params={"input_map": {"type": "object"}, "context": {"type": "string"}, "pressed": {"type": "object", "doc": "{'device:key': value}"}},
    returns={"type": "object", "doc": "{action: value}"},
    failure_modes=[{"code": "E_CONTEXT", "when": "unknown context", "hint": "use a context from input_map.contexts"}])
def input_resolve(input_map, context, pressed):
    return resolve_input(input_map, context, pressed)


# -------------------------------------------------------------------------------------------- camera
@op("gameplay.chase_camera", "G", "Critically damped chase-camera reference: follows a target path at a fixed offset behind its heading with spring smoothing; returns camera positions and lag statistics for tuning.",
    params={"target_path": {"type": "polyline3", "doc": "target positions per tick"}, "dt": {"type": "number", "min": 1e-4, "max": 1.0, "default": 1 / 60},
            "distance_m": {"type": "number", "min": 0.1, "max": 100.0, "default": 6.0}, "height_m": {"type": "number", "min": -10.0, "max": 50.0, "default": 2.0},
            "stiffness": {"type": "number", "min": 0.1, "max": 200.0, "default": 8.0, "doc": "angular frequency (1/s) of the critically damped spring"}},
    returns={"type": "object", "doc": "{positions, max_lag_m, mean_lag_m}"})
def chase_camera(target_path, dt=1 / 60, distance_m=6.0, height_m=2.0, stiffness=8.0):
    import numpy as np
    P = np.asarray(target_path, float)
    if len(P) < 2:
        raise OpError("E_PARAM", "target_path needs >= 2 points", "pass the target position per tick")
    hd = np.diff(P, axis=0, prepend=P[:1] - (P[1] - P[0]))
    hd[:, 2] = 0
    nrm = np.linalg.norm(hd, axis=1, keepdims=True)
    hd = np.where(nrm > 1e-9, hd / np.maximum(nrm, 1e-9), np.array([1.0, 0, 0]))
    want = P - hd * distance_m + np.array([0, 0, height_m])
    x, v, out, w = want[0].copy(), np.zeros(3), [], stiffness
    for k in range(len(P)):  # exact critically damped update (stable for any dt)
        d = x - want[k]
        e = math.exp(-w * dt)
        x_new = want[k] + (d + (v + w * d) * dt) * e
        v = (v - w * (v + w * d) * dt) * e
        x = x_new
        out.append(x.copy())
    out = np.array(out)
    lag = np.linalg.norm(out - want, axis=1)
    return {"positions": out.tolist(), "max_lag_m": float(lag.max()), "mean_lag_m": float(lag.mean())}


# ------------------------------------------------------------------------------------ missions / save
@op("gameplay.mission_graph_validate", "G", "Validate a mission / progression graph: unique ids, prerequisites resolve, no cycles, every mission reachable from the start set, rewards / unlocks reference declared items.",
    params={"graph": {"type": "object", "doc": "{missions: [{id, requires: [...], unlocks: [...], rewards: {...}}], items: [...], start: [...]}"}},
    returns={"type": "object", "doc": "{valid, order (topological), unreachable, errors}"},
    failure_modes=[{"code": "E_SCHEMA", "when": "missions missing", "hint": "pass {'missions': [...]}"}])
def mission_graph_validate(graph):
    M = graph.get("missions")
    if not M:
        raise OpError("E_SCHEMA", "graph has no missions", "pass {'missions': [...]}")
    ids = [m["id"] for m in M]
    err = []
    if len(set(ids)) != len(ids):
        err.append({"code": "E_DUPLICATE", "message": "duplicate mission ids", "hint": "use unique ids"})
    items = set(graph.get("items", []))
    by = {m["id"]: m for m in M}
    for m in M:
        for r in m.get("requires", []):
            if r not in by:
                err.append({"code": "E_REQUIRES", "message": f"{m['id']}: requires unknown {r!r}", "hint": "reference an existing mission"})
        for u in m.get("unlocks", []):
            if u not in items and u not in by:
                err.append({"code": "E_UNLOCK", "message": f"{m['id']}: unlocks undeclared {u!r}", "hint": "declare it in items"})
    indeg = {i: len([r for r in by[i].get("requires", []) if r in by]) for i in by}
    q = sorted(i for i, d in indeg.items() if d == 0)
    order = []
    while q:
        i = q.pop(0)
        order.append(i)
        for j in sorted(by):
            if i in by[j].get("requires", []):
                indeg[j] -= 1
                if indeg[j] == 0:
                    q.append(j)
    if len(order) < len(by):
        err.append({"code": "E_CYCLE", "message": f"prerequisite cycle among {sorted(set(by) - set(order))}", "hint": "break the cycle"})
    start = set(graph.get("start", [i for i in by if not by[i].get("requires")]))
    reach = set(start)
    changed = True
    while changed:
        changed = False
        for i in by:
            if i not in reach and all(r in reach for r in by[i].get("requires", [])) and by[i].get("requires"):
                reach.add(i)
                changed = True
    unreach = sorted(set(by) - reach)
    if unreach:
        err.append({"code": "E_UNREACHABLE", "message": f"missions never available: {unreach}", "hint": "fix prerequisites or the start set"})
    return {"valid": not err, "order": order, "unreachable": unreach, "errors": err}


def _migrate(data, migrations):
    d = copy.deepcopy(data)
    while str(d.get("version")) in migrations:
        m = migrations[str(d["version"])]
        for k, v in m.get("add", {}).items():
            d.setdefault("state", {}).setdefault(k, v)
        for old, new in m.get("rename", {}).items():
            if old in d.get("state", {}):
                d["state"][new] = d["state"].pop(old)
        for k in m.get("remove", []):
            d.get("state", {}).pop(k, None)
        d["version"] = m["to"]
    return d


@op("gameplay.save_roundtrip", "G", "Save-data contract: serialise a game state to versioned canonical JSON with a checksum, migrate older versions through declared steps (add / rename / remove), verify required fields and that load(save(x)) == x.",
    params={"state": {"type": "object"}, "version": {"type": "integer", "min": 1}, "required": {"type": "list", "default": []},
            "migrations": {"type": "object", "default": {}, "doc": "{'<from version>': {to, add: {}, rename: {}, remove: []}}"},
            "legacy": {"type": "object", "default": None, "doc": "an older save {version, state} to migrate and check"}},
    returns={"type": "object", "doc": "{ok, bytes, checksum, roundtrip_equal, migrated_version?, missing_required}"},
    failure_modes=[{"code": "E_SAVE", "when": "state is not JSON-serialisable", "hint": "store only JSON types (numbers, strings, lists, dicts, booleans, null)"}])
def save_roundtrip(state, version, required=(), migrations=None, legacy=None):
    try:
        blob = json.dumps({"version": version, "state": state}, sort_keys=True, separators=(",", ":"))
    except TypeError as e:
        raise OpError("E_SAVE", f"state is not JSON-serialisable: {e}", "store only JSON types") from None
    back = json.loads(blob)
    out = {"ok": True, "bytes": len(blob), "checksum": hashlib.sha256(blob.encode()).hexdigest()[:16], "roundtrip_equal": back["state"] == state,
           "missing_required": [k for k in required if k not in state]}
    if legacy is not None:
        mig = _migrate(legacy, migrations or {})
        out["migrated_version"] = mig.get("version")
        out["migrated_missing_required"] = [k for k in required if k not in mig.get("state", {})]
        out["ok"] = out["ok"] and mig.get("version") == version and not out["migrated_missing_required"]
    out["ok"] = out["ok"] and out["roundtrip_equal"] and not out["missing_required"]
    return out


# ------------------------------------------------------------------------------------------------ HUD
ANCHORS = {"top_left": (0, 0), "top": (0.5, 0), "top_right": (1, 0), "left": (0, 0.5), "center": (0.5, 0.5), "right": (1, 0.5),
           "bottom_left": (0, 1), "bottom": (0.5, 1), "bottom_right": (1, 1)}


def _rect(w, res):
    ax, ay = ANCHORS[w["anchor"]]
    W, H = res
    pw, ph = w["size"][0] * (W if w.get("relative", True) else 1), w["size"][1] * (H if w.get("relative", True) else 1)
    ox, oy = w.get("offset", [0, 0])
    ox, oy = (ox * W, oy * H) if w.get("relative", True) else (ox, oy)
    x = ax * W - ax * pw + ox
    y = ay * H - ay * ph + oy
    return (x, y, x + pw, y + ph)


@op("ui.hud_layout_validate", "U", "Validate a HUD layout at several resolutions / aspect ratios: anchored widgets stay inside the title-safe area, do not overlap within a layer, and keep a minimum readable size.",
    params={"widgets": {"type": "list", "min_items": 1, "doc": "[{id, anchor, size: [w, h], offset: [x, y], relative: true, layer: 0, min_px: [w, h]}]"},
            "resolutions": {"type": "list", "default": [[1920, 1080], [2560, 1080], [1280, 800], [3840, 2160]]},
            "safe_area": {"type": "number", "min": 0.5, "max": 1.0, "default": 0.9, "doc": "title-safe fraction of each dimension"}},
    returns={"type": "object", "doc": "{valid, errors: [{code, message, resolution}], rects}"},
    failure_modes=[{"code": "E_SCHEMA", "when": "unknown anchor or missing size", "hint": "use an anchor from " + ", ".join(ANCHORS)}])
def hud_layout_validate(widgets, resolutions=((1920, 1080), (2560, 1080), (1280, 800), (3840, 2160)), safe_area=0.9):
    for w in widgets:
        if w.get("anchor") not in ANCHORS or not w.get("size"):
            raise OpError("E_SCHEMA", f"widget {w.get('id')}: unknown anchor or missing size", "use an anchor from " + ", ".join(ANCHORS))
    err, rects = [], {}
    for res in resolutions:
        W, H = res
        mx, my = W * (1 - safe_area) / 2, H * (1 - safe_area) / 2
        R = {w["id"]: _rect(w, res) for w in widgets}
        rects[f"{W}x{H}"] = {k: [round(v, 1) for v in r] for k, r in R.items()}
        for w in widgets:
            x0, y0, x1, y1 = R[w["id"]]
            if x0 < mx - 0.5 or y0 < my - 0.5 or x1 > W - mx + 0.5 or y1 > H - my + 0.5:
                err.append({"code": "E_SAFE_AREA", "message": f"{w['id']} leaves the {safe_area:.0%} safe area", "resolution": [W, H],
                            "hint": "add an offset inward or anchor differently"})
            mp = w.get("min_px")
            if mp and (x1 - x0 < mp[0] or y1 - y0 < mp[1]):
                err.append({"code": "E_TOO_SMALL", "message": f"{w['id']} below {mp} px", "resolution": [W, H], "hint": "use a pixel minimum or a larger relative size"})
        for i, a in enumerate(widgets):
            for b in widgets[i + 1:]:
                if a.get("layer", 0) != b.get("layer", 0):
                    continue
                ra, rb = R[a["id"]], R[b["id"]]
                if ra[0] < rb[2] and rb[0] < ra[2] and ra[1] < rb[3] and rb[1] < ra[3]:
                    err.append({"code": "E_OVERLAP", "message": f"{a['id']} overlaps {b['id']}", "resolution": [W, H], "hint": "move one or put it on another layer"})
    return {"valid": not err, "errors": err, "rects": rects}


def format_value(fmt, value):
    """Runtime HUD formatter shared with the JS adapter: '{value}', '{value:.Nf}', '{value:d}' placeholders."""
    def rep(m):
        spec = m.group(1)
        if not spec:
            return str(value) if not isinstance(value, float) else repr(value)
        if spec == "d":
            return str(int(round(value)))
        return format(float(value), spec)
    import re
    return re.sub(r"\{value(?::(\.[0-9]f|d))?\}", rep, fmt)


def _path(data, path):
    cur = data
    for k in path.split("."):
        if not isinstance(cur, dict) or k not in cur:
            return None
        cur = cur[k]
    return cur


@op("ui.hud_bind", "U", "HUD data binding contract: resolve each widget's anchored pixel rectangle at a resolution and format its bound value ('bind' path into the data, 'format' with {value}, {value:.Nf} or {value:d}); unresolved bindings are reported. The runtime adapters implement the same function.",
    params={"widgets": {"type": "list", "min_items": 1}, "data": {"type": "object"}, "resolution": {"type": "list", "default": [1920, 1080]}},
    returns={"type": "object", "doc": "{widgets: {id: {rect: [x0, y0, x1, y1], text}}, unresolved: [ids]}"})
def hud_bind(widgets, data, resolution=(1920, 1080)):
    out, unres = {}, []
    for w in widgets:
        if w.get("anchor") not in ANCHORS or not w.get("size"):
            raise OpError("E_SCHEMA", f"widget {w.get('id')}: unknown anchor or missing size", "use an anchor from " + ", ".join(ANCHORS))
        text = None
        if w.get("bind"):
            v = _path(data, w["bind"])
            if v is None:
                unres.append(w["id"])
            else:
                text = format_value(w.get("format", "{value}"), v)
        out[w["id"]] = {"rect": list(_rect(w, resolution)), "text": text}
    return {"widgets": out, "unresolved": unres}


def fixed_steps(frame_dts, dt, max_substeps=8):
    """Fixed-timestep scheduler shared with the runtimes: accumulate frame time, run whole steps (at most max_substeps
    per frame; whole excess steps are dropped), return per-frame step counts and interpolation alphas."""
    acc, steps, alphas, dropped = 0.0, [], [], 0
    for f in frame_dts:
        acc += f
        n = 0
        while acc >= dt and n < max_substeps:
            acc -= dt
            n += 1
        if acc >= dt:
            k = int(acc / dt)
            dropped += k
            acc = max(acc - k * dt, 0.0)
        steps.append(n)
        alphas.append(acc / dt)
    return {"steps": steps, "alphas": alphas, "dropped_steps": dropped, "total_steps": sum(steps)}


@op("gameplay.fixed_step_schedule", "G", "Fixed-timestep scheduling contract: given variable frame times, the number of simulation steps per frame (with a max-substep cap that drops whole excess steps) and the render interpolation alpha; identical in the runtime adapters.",
    params={"frame_dts": {"type": "list", "min_items": 1}, "dt": {"type": "number", "min": 1e-4, "max": 1.0}, "max_substeps": {"type": "integer", "min": 1, "max": 1000, "default": 8}},
    returns={"type": "object", "doc": "{steps, alphas, dropped_steps, total_steps}"})
def fixed_step_schedule(frame_dts, dt, max_substeps=8):
    return fixed_steps([float(x) for x in frame_dts], dt, max_substeps)
