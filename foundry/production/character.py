"""Character Foundry (rigging contracts) and Animation Foundry (state machines, blending, retargeting maps).

Skeleton: {"name", "up": "z", "joints": [{"name", "parent": null|name, "head": [x,y,z], "tail": [x,y,z]}]} in metres,
rest pose. A valid skeleton has exactly one root, no cycles, unique names, positive bone lengths, and (when it
uses _L/_R or .L/.R suffixes) mirrored pairs whose rest positions mirror across x = 0 within a tolerance.

State machine: {"initial": "idle", "parameters": {"speed": 0.0, "grounded": true},
 "states": {"idle": {"clip": "idle", "loop": true}, ...},
 "transitions": [{"from": "idle" | "*", "to": "walk", "when": [["speed", ">", 0.1]], "blend_s": 0.2, "priority": 0}]}
Conditions compare a parameter with a literal (>, >=, <, <=, ==, != or gt, ge, lt, le, eq, ne; use the word forms in
recipe JSON, where a leading '=' marks an expression). Evaluation is deterministic: on each tick
the highest-priority matching transition (then declaration order) out of the current state fires.
"""
from __future__ import annotations

import math
import re

from ..modeling.registry import OpError, op

_SIDE = re.compile(r"^(.*?)([._])(L|R|l|r)$|^(.*?)(Left|Right)$")
_OPS = {">": lambda a, b: a > b, ">=": lambda a, b: a >= b, "<": lambda a, b: a < b, "<=": lambda a, b: a <= b,
        "==": lambda a, b: a == b, "!=": lambda a, b: a != b}
# word forms (recipes treat strings starting with '=' as expressions, so prefer these in recipe JSON)
_OPS.update({"gt": _OPS[">"], "ge": _OPS[">="], "lt": _OPS["<"], "le": _OPS["<="], "eq": _OPS["=="], "ne": _OPS["!="]})
# common joint-name aliases used by retargeting (lower-case, separators removed)
ALIASES = {"hips": ["pelvis", "hip", "root_hips", "mixamorighips"], "spine": ["spine1", "spine_01", "mixamorigspine"],
           "chest": ["spine2", "spine_02", "upperchest", "mixamorigspine2"], "neck": ["neck_01", "mixamorigneck"], "head": ["mixamorighead"],
           "upperarm": ["upper_arm", "arm", "shoulder_lower"], "forearm": ["lowerarm", "lower_arm", "elbow"], "hand": ["wrist"],
           "thigh": ["upperleg", "upper_leg", "upleg"], "shin": ["calf", "lowerleg", "lower_leg", "leg", "knee"], "foot": ["ankle"], "toe": ["toes", "ball"]}


def _side(name):
    m = _SIDE.match(name)
    if not m:
        return None, name
    if m.group(1) is not None:
        return m.group(3).upper(), m.group(1)
    return m.group(5)[0], m.group(4)


def _canon(name):
    side, base = _side(name)
    b = re.sub(r"[^a-z0-9]", "", base.lower())
    b = re.sub(r"^(mixamorig|bip01|def|org)", "", b)
    for k, al in ALIASES.items():
        if b == k or b in al:
            b = k
            break
    return (side or "") + ":" + b


def validate_skeleton_dict(sk: dict, mirror_tol=0.005) -> dict:
    J = sk.get("joints") if isinstance(sk, dict) else None
    if not J:
        raise OpError("E_SCHEMA", "skeleton has no joints", "pass {'joints': [{'name', 'parent', 'head', 'tail'}]}")
    err, warn = [], []
    names = [j.get("name") for j in J]
    dup = sorted({n for n in names if names.count(n) > 1})
    if dup:
        err.append({"code": "E_DUPLICATE", "message": f"duplicate joint names {dup}", "hint": "rename joints uniquely"})
    by = {j["name"]: j for j in J if j.get("name")}
    roots = [j["name"] for j in J if j.get("parent") in (None, "")]
    if len(roots) != 1:
        err.append({"code": "E_ROOT", "message": f"{len(roots)} root joints {roots[:5]}", "hint": "parent every joint under a single root (e.g. 'root' or 'hips')"})
    for j in J:
        p = j.get("parent")
        if p not in (None, "") and p not in by:
            err.append({"code": "E_PARENT", "message": f"{j['name']}: parent {p!r} not found", "hint": "fix the parent name"})
        h, t = j.get("head"), j.get("tail")
        if not (isinstance(h, (list, tuple)) and len(h) == 3 and isinstance(t, (list, tuple)) and len(t) == 3):
            err.append({"code": "E_SCHEMA", "message": f"{j.get('name')}: head / tail must be [x, y, z]", "hint": "give rest-pose positions in metres"})
        elif math.dist(h, t) < 1e-4:
            err.append({"code": "E_ZERO_BONE", "message": f"{j['name']}: zero-length bone", "hint": "move the tail at least 0.1 mm from the head"})
    depth = {}
    for n in by:  # cycle detection by walking parents
        seen, cur = set(), n
        while cur not in (None, "") and cur in by:
            if cur in seen:
                err.append({"code": "E_CYCLE", "message": f"cycle through {cur}", "hint": "break the parent loop"})
                break
            seen.add(cur)
            cur = by[cur].get("parent")
        depth[n] = len(seen)
    pairs = {}
    for n in by:
        s, base = _side(n)
        if s in ("L", "R"):
            pairs.setdefault(base, {})[s] = n
    unpaired, asym = [], []
    for base, d in pairs.items():
        if len(d) == 1:
            unpaired.append(next(iter(d.values())))
            continue
        a, b = by[d["L"]], by[d["R"]]
        if all(isinstance(a.get(k), (list, tuple)) and isinstance(b.get(k), (list, tuple)) for k in ("head", "tail")):
            dev = max(abs(a[k][0] + b[k][0]) + abs(a[k][1] - b[k][1]) + abs(a[k][2] - b[k][2]) for k in ("head", "tail"))
            if dev > mirror_tol:
                asym.append({"pair": [d["L"], d["R"]], "deviation_m": round(dev, 5)})
    if unpaired:
        warn.append({"code": "W_UNPAIRED", "message": f"side joints without a mirror partner: {unpaired[:8]}", "hint": "add the opposite side or rename"})
    if asym:
        warn.append({"code": "W_ASYMMETRIC", "message": f"{len(asym)} mirrored pairs deviate > {mirror_tol} m", "hint": "symmetrise the rest pose across x = 0",
                     "pairs": asym[:8]})
    return {"name": sk.get("name", "skeleton"), "valid": not err, "joints": len(J), "root": roots[0] if len(roots) == 1 else None,
            "max_depth": max(depth.values()) if depth else 0, "mirrored_pairs": sum(1 for d in pairs.values() if len(d) == 2),
            "errors": err, "warnings": warn}


@op("rig.validate_skeleton", "R", "Validate a skeleton hierarchy: single root, no cycles, unique names, resolvable parents, non-zero bones, mirrored _L/_R pairs symmetric across x = 0.",
    params={"skeleton": {"type": "object", "doc": "{name, joints: [{name, parent, head, tail}]} (metres, rest pose)"},
            "mirror_tolerance": {"type": "number", "min": 0.0, "max": 0.1, "default": 0.005}},
    returns={"type": "object", "doc": "{valid, joints, root, max_depth, mirrored_pairs, errors, warnings}"},
    failure_modes=[{"code": "E_SCHEMA", "when": "no joints list", "hint": "pass {'joints': [...]}"}])
def validate_skeleton(skeleton, mirror_tolerance=0.005):
    return validate_skeleton_dict(skeleton, mirror_tolerance)


@op("rig.retarget_map", "R", "Build a joint-name retargeting map from a source skeleton to a target skeleton (canonical names, side suffixes and common aliases); reports unmapped required joints instead of guessing.",
    params={"source": {"type": "object"}, "target": {"type": "object"},
            "required": {"type": "list", "default": ["hips", "spine", "head", "upperarm", "forearm", "hand", "thigh", "shin", "foot"],
                         "doc": "canonical joints that must map (sided ones are required on both sides)"}},
    returns={"type": "object", "doc": "{map: {source: target}, unmapped_source, unmapped_target, missing_required, complete}"},
    failure_modes=[{"code": "E_SCHEMA", "when": "a skeleton has no joints", "hint": "validate both skeletons first"}])
def retarget_map(source, target, required=("hips", "spine", "head", "upperarm", "forearm", "hand", "thigh", "shin", "foot")):
    for s in (source, target):
        if not s.get("joints"):
            raise OpError("E_SCHEMA", "skeleton has no joints", "validate both skeletons first")
    tgt = {}
    for j in target["joints"]:
        tgt.setdefault(_canon(j["name"]), j["name"])
    mp, uns = {}, []
    for j in source["joints"]:
        c = _canon(j["name"])
        if c in tgt:
            mp[j["name"]] = tgt[c]
        else:
            uns.append(j["name"])
    mapped_c = {_canon(s) for s in mp}
    sided = {"upperarm", "forearm", "hand", "thigh", "shin", "foot", "toe"}
    need = [(("L:" + r), ("R:" + r)) if r in sided else ((":" + r),) for r in required]
    missing = [c for grp in need for c in grp if c not in mapped_c]
    return {"map": mp, "unmapped_source": uns, "unmapped_target": sorted(set(tgt.values()) - set(mp.values())), "missing_required": missing,
            "complete": not missing}


def validate_fsm(sm: dict) -> dict:
    if not isinstance(sm, dict) or not sm.get("states"):
        raise OpError("E_SCHEMA", "state machine has no states", "pass {'initial', 'states': {...}, 'transitions': [...]}")
    S, T, P = sm["states"], sm.get("transitions", []), sm.get("parameters", {})
    err, warn = [], []
    ini = sm.get("initial")
    if ini not in S:
        err.append({"code": "E_INITIAL", "message": f"initial state {ini!r} not defined", "hint": "set 'initial' to a state name"})
    for i, t in enumerate(T):
        if t.get("from") != "*" and t.get("from") not in S:
            err.append({"code": "E_STATE", "message": f"transition {i}: from {t.get('from')!r} undefined", "hint": "use a defined state or '*'"})
        if t.get("to") not in S:
            err.append({"code": "E_STATE", "message": f"transition {i}: to {t.get('to')!r} undefined", "hint": "use a defined state"})
        for c in t.get("when", []):
            if not (isinstance(c, (list, tuple)) and len(c) == 3 and c[1] in _OPS):
                err.append({"code": "E_CONDITION", "message": f"transition {i}: bad condition {c}", "hint": "use [parameter, op, value] with op in " + " ".join(_OPS)})
            elif c[0] not in P:
                err.append({"code": "E_PARAMETER", "message": f"transition {i}: parameter {c[0]!r} not declared", "hint": "declare it in 'parameters' with a default"})
        if float(t.get("blend_s", 0)) < 0:
            err.append({"code": "E_RANGE", "message": f"transition {i}: blend_s < 0", "hint": "use >= 0"})
    reach, frontier = {ini}, [ini]
    while frontier:
        s = frontier.pop()
        for t in T:
            if t.get("from") in (s, "*") and t.get("to") in S and t["to"] not in reach:
                reach.add(t["to"])
                frontier.append(t["to"])
    unreach = sorted(set(S) - reach)
    if unreach:
        warn.append({"code": "W_UNREACHABLE", "message": f"states unreachable from {ini}: {unreach}", "hint": "add transitions or remove the states"})
    dead = sorted(s for s in reach if s in S and not any(t.get("from") in (s, "*") for t in T) and not S[s].get("terminal"))
    if dead:
        warn.append({"code": "W_DEAD_END", "message": f"states with no way out: {dead}", "hint": "add an exit transition or mark the state 'terminal': true"})
    return {"valid": not err, "states": len(S), "transitions": len(T), "unreachable": unreach, "errors": err, "warnings": warn}


def _match(t, params):
    return all(_OPS[op_](params.get(k), v) for k, op_, v in t.get("when", []))


def simulate_fsm(sm, timeline, dt):
    r = validate_fsm(sm)
    if not r["valid"]:
        raise OpError("E_INVALID", f"state machine invalid: {[e['code'] for e in r['errors']]}", "fix with anim.state_machine_validate first")
    params = dict(sm.get("parameters", {}))
    cur, t_in, blend, trace = sm["initial"], 0.0, None, []
    order = sorted(range(len(sm.get("transitions", []))), key=lambda i: (-sm["transitions"][i].get("priority", 0), i))
    for k, frame in enumerate(timeline):
        params.update(frame)
        for i in order:
            t = sm["transitions"][i]
            if t.get("from") in (cur, "*") and t["to"] != cur and _match(t, params) and t_in >= float(t.get("min_time_s", 0)):
                blend = {"from": cur, "to": t["to"], "duration_s": float(t.get("blend_s", 0)), "elapsed_s": 0.0}
                cur, t_in = t["to"], 0.0
                break
        if blend is not None:
            blend["elapsed_s"] = round(blend["elapsed_s"] + dt, 9)
            w = 1.0 if blend["duration_s"] <= 0 else min(1.0, blend["elapsed_s"] / blend["duration_s"])
            weights = {blend["to"]: round(w, 6)} if w >= 1 else {blend["from"]: round(1 - w, 6), blend["to"]: round(w, 6)}
            if w >= 1:
                blend = None
        else:
            weights = {cur: 1.0}
        trace.append({"tick": k, "state": cur, "weights": weights})
        t_in += dt
    return {"final_state": cur, "trace": trace}


@op("anim.state_machine_validate", "N", "Validate an animation / behaviour state machine: initial state, transition endpoints, condition syntax, declared parameters; reports unreachable and dead-end states.",
    params={"machine": {"type": "object", "doc": "{initial, parameters, states, transitions: [{from|'*', to, when: [[param, op, value]], blend_s, priority, min_time_s}]}"}},
    returns={"type": "object", "doc": "{valid, states, transitions, unreachable, errors, warnings}"},
    failure_modes=[{"code": "E_SCHEMA", "when": "no states", "hint": "pass {'states': {...}}"}])
def state_machine_validate(machine):
    return validate_fsm(machine)


@op("anim.state_machine_simulate", "N", "Run a state machine deterministically over a parameter timeline (one dict of parameter updates per tick) and return the active state and cross-fade weights per tick.",
    params={"machine": {"type": "object"}, "timeline": {"type": "list", "doc": "list of {parameter: value} updates, one per tick"},
            "dt": {"type": "number", "min": 1e-4, "max": 1.0, "default": 1 / 30}},
    returns={"type": "object", "doc": "{final_state, trace: [{tick, state, weights}]}"},
    validation=["weights of each tick sum to 1"],
    failure_modes=[{"code": "E_INVALID", "when": "the machine fails validation", "hint": "run anim.state_machine_validate"}])
def state_machine_simulate(machine, timeline, dt=1 / 30):
    return simulate_fsm(machine, timeline, dt)


@op("anim.blend_space", "N", "1-D blend space: weights of the two clips bracketing a parameter value (e.g. speed between idle / walk / run thresholds); clamps outside the range.",
    params={"points": {"type": "list", "min_items": 1, "doc": "[[threshold, clip], ...] (any order)"}, "value": {"type": "number"}},
    returns={"type": "object", "doc": "{clip: weight} summing to 1"},
    failure_modes=[{"code": "E_PARAM", "when": "duplicate thresholds", "hint": "give each clip a distinct threshold"}])
def blend_space(points, value):
    pts = sorted((float(a), str(b)) for a, b in points)
    if len({a for a, _ in pts}) != len(pts):
        raise OpError("E_PARAM", "duplicate thresholds", "give each clip a distinct threshold")
    if value <= pts[0][0]:
        return {pts[0][1]: 1.0}
    if value >= pts[-1][0]:
        return {pts[-1][1]: 1.0}
    for (a, ca), (b, cb) in zip(pts, pts[1:]):
        if a <= value <= b:
            w = (value - a) / (b - a)
            return {ca: round(1 - w, 9), cb: round(w, 9)} if 0 < w < 1 else ({cb: 1.0} if w >= 1 else {ca: 1.0})
    return {pts[-1][1]: 1.0}
