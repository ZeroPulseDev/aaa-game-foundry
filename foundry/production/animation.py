"""Animation engineering: clip sampling (slerp / lerp / step), pose blending, additive animation, masked layers,
root-motion extraction, animation events, and an animator (state machine with blend-space states, phase-synchronised
locomotion, transition durations, exit times, triggers and configurable interruption rules). Procedural fixture clips
(idle, walk, run, jump, fall, turn) are engineering demonstrations, not motion-capture replacements.

Clip: {"name", "duration_s", "loop": bool, "root_motion": bool, "root_joint": "root",
       "tracks": {joint: {"r": {"times": [...], "values": [[x,y,z,w], ...], "interpolation": "LINEAR"|"STEP"},
                          "t": {"times": [...], "values": [[x,y,z], ...]}}},
       "events": [{"t": seconds, "name": str}]}
Poses are local absolute (see rig.py). Mirrored operation order in runtime/threejs/foundry-character.mjs.
"""
from __future__ import annotations

import hashlib
import json
import math

from ..modeling.registry import OpError, op
from .character import _OPS, _match
from .rig import ID_Q, Rig, qaxis, qconj, qdot, qmul, qnormalize, qrot, qslerp, vlerp

# ------------------------------------------------------------------------------------------------- clips


def validate_clip(clip, rig=None):
    err, warn = [], []
    if not isinstance(clip, dict) or not isinstance(clip.get("tracks"), dict):
        raise OpError("E_SCHEMA", "clip needs a tracks object", "pass {'name', 'duration_s', 'tracks': {joint: {'r': {...}, 't': {...}}}}")
    D = clip.get("duration_s")
    if not isinstance(D, (int, float)) or D <= 0:
        err.append({"code": "E_DURATION", "message": f"duration_s {D!r}", "hint": "use a positive duration"})
        D = 0.0
    for jn, tr in clip["tracks"].items():
        if rig is not None and jn not in rig.index:
            err.append({"code": "E_JOINT", "message": f"track for unknown joint {jn!r}", "hint": "retarget the clip or rename the track"})
        for ch, n in (("r", 4), ("t", 3)):
            if ch not in tr:
                continue
            T, V = tr[ch].get("times", []), tr[ch].get("values", [])
            if not T or len(T) != len(V):
                err.append({"code": "E_KEYS", "message": f"{jn}.{ch}: {len(T)} times vs {len(V)} values", "hint": "one value per key"})
                continue
            if any(b <= a for a, b in zip(T, T[1:])):
                err.append({"code": "E_KEYS", "message": f"{jn}.{ch}: times not strictly increasing", "hint": "sort and de-duplicate keys"})
            if T[0] < -1e-9 or (D and T[-1] > D + 1e-6):
                err.append({"code": "E_KEYS", "message": f"{jn}.{ch}: keys outside 0..duration", "hint": "clamp key times to the clip"})
            if any(len(v) != n for v in V):
                err.append({"code": "E_KEYS", "message": f"{jn}.{ch}: values must have {n} components", "hint": "rotations are [x,y,z,w], translations [x,y,z]"})
            elif ch == "r" and any(abs(math.sqrt(sum(c * c for c in v)) - 1.0) > 1e-3 for v in V):
                warn.append({"code": "W_UNNORMALIZED", "message": f"{jn}.r has non-unit quaternions", "hint": "normalise keys (sampling normalises anyway)"})
            if tr[ch].get("interpolation", "LINEAR") not in ("LINEAR", "STEP"):
                err.append({"code": "E_INTERPOLATION", "message": f"{jn}.{ch}: interpolation {tr[ch].get('interpolation')!r}", "hint": "use LINEAR or STEP"})
    for e in clip.get("events", []):
        if not (isinstance(e.get("t"), (int, float)) and 0 <= e["t"] <= (D or e["t"]) and e.get("name")):
            err.append({"code": "E_EVENT", "message": f"event {e!r}", "hint": "events need a name and 0 <= t <= duration"})
    if clip.get("loop"):
        for jn, tr in clip["tracks"].items():
            r = tr.get("r")
            if r and r["values"] and abs(abs(qdot(qnormalize(r["values"][0]), qnormalize(r["values"][-1]))) - 1.0) > 1e-4 and abs(r["times"][-1] - D) < 1e-6:
                warn.append({"code": "W_LOOP_SEAM", "message": f"{jn}: last rotation key differs from the first in a looping clip", "hint": "repeat the first key at t = duration"})
                break
    return {"valid": not err, "errors": err, "warnings": warn, "tracks": len(clip["tracks"]), "duration_s": D}


def _find(times, t):
    lo, hi = 0, len(times) - 1
    if t <= times[0]:
        return 0, 0, 0.0
    if t >= times[hi]:
        return hi, hi, 0.0
    while hi - lo > 1:
        m = (lo + hi) // 2
        if times[m] <= t:
            lo = m
        else:
            hi = m
    return lo, hi, (t - times[lo]) / (times[hi] - times[lo])


def clip_time(clip, t):
    D = float(clip["duration_s"])
    if clip.get("loop"):
        k = math.floor(t / D)
        return t - k * D
    return min(max(t, 0.0), D)


def sample_track(tr, t, rot):
    i, j, f = _find(tr["times"], t)
    a, b = tr["values"][i], tr["values"][j]
    if tr.get("interpolation") == "STEP" or i == j:
        return qnormalize(a) if rot else list(a)
    return qslerp(qnormalize(a), qnormalize(b), f) if rot else vlerp(a, b, f)


def sample_clip(clip, t, rig=None):
    """Local pose at time t (loop or clamp). Joints without tracks are omitted (the rig keeps rest)."""
    tt = clip_time(clip, t)
    pose = {}
    for jn, tr in clip["tracks"].items():
        e = {}
        if "r" in tr:
            e["r"] = sample_track(tr["r"], tt, True)
        if "t" in tr:
            e["t"] = sample_track(tr["t"], tt, False)
        pose[jn] = e
    return pose


def fill_pose(rig, pose):
    out = {}
    for i, n in enumerate(rig.names):
        L = rig.local(pose, i)
        out[n] = {"r": list(L[0]), "t": list(L[1])}
    return out


def blend_poses(poses, weights):
    """Weighted blend of full poses: normalised-weight quaternion nlerp (hemisphere-aligned to the first pose) and
    linear translation. Order-dependent only through the alignment reference (first pose)."""
    tw = sum(weights)
    if tw <= 0:
        raise OpError("E_WEIGHTS", "blend weights sum to zero", "give at least one positive weight")
    ws = [w / tw for w in weights]
    out = {}
    for n in poses[0]:
        q0 = poses[0][n]["r"]
        x = y = z = w = 0.0
        tx = ty = tz = 0.0
        for p, wt in zip(poses, ws):
            q = p[n]["r"]
            s = wt if qdot(q0, q) >= 0 else -wt
            x += q[0] * s
            y += q[1] * s
            z += q[2] * s
            w += q[3] * s
            t = p[n]["t"]
            tx += t[0] * wt
            ty += t[1] * wt
            tz += t[2] * wt
        out[n] = {"r": qnormalize([x, y, z, w]), "t": [tx, ty, tz]}
    return out


def additive_delta(pose, ref):
    """Additive delta of a full pose relative to a reference pose (local): dq = conj(ref) * q, dt = t - ref_t."""
    return {n: {"r": qnormalize(qmul(qconj(ref[n]["r"]), pose[n]["r"])), "t": [pose[n]["t"][k] - ref[n]["t"][k] for k in range(3)]} for n in pose}


def apply_layer(base, layer, weight, mask=None, mode="override", joint_weights=None):
    out = {}
    for n, e in base.items():
        jw = weight * ((joint_weights or {}).get(n, 1.0)) if (mask is None or n in mask) else 0.0
        if jw <= 0 or n not in layer:
            out[n] = {"r": list(e["r"]), "t": list(e["t"])}
            continue
        L = layer[n]
        if mode == "additive":
            out[n] = {"r": qnormalize(qmul(e["r"], qslerp(ID_Q, L["r"], jw))), "t": [e["t"][k] + jw * L["t"][k] for k in range(3)]}
        else:
            out[n] = {"r": qslerp(e["r"], L["r"], jw), "t": vlerp(e["t"], L["t"], jw)}
    return out


def mask_joints(rig, mask):
    if mask is None or mask == "full":
        return set(rig.names)
    if isinstance(mask, list):
        bad = [m for m in mask if m not in rig.index]
        if bad:
            raise OpError("E_MASK", f"mask joints {bad[:5]} not in the skeleton", "use skeleton joint names")
        return set(mask)
    names = {b: next((n for n in rig.names if _base_name(n) == b), None) for b in ("spine", "hips", "root")}
    if mask == "upper_body":
        if not names["spine"]:
            raise OpError("E_MASK", "upper_body mask needs a joint named spine", "pass an explicit joint list")
        return set(rig.subtree(names["spine"]))
    if mask == "lower_body":
        if not names["spine"]:
            raise OpError("E_MASK", "lower_body mask needs a joint named spine", "pass an explicit joint list")
        return set(rig.names) - set(rig.subtree(names["spine"]))
    raise OpError("E_MASK", f"unknown mask {mask!r}", "use full, upper_body, lower_body or a joint list")


def _base_name(n):
    n = n.split(":")[-1]
    for pre in ("rig_", "mixamorig", "def_"):
        if n.startswith(pre):
            n = n[len(pre):]
    for suf in ("_L", "_R", ".L", ".R", "Left", "Right"):
        if n.endswith(suf):
            return n[: -len(suf)]
    return n


def root_motion(clip, t0, t1):
    """Root displacement (x, y, z) and yaw change (rad) of the clip's root joint between t0 and t1 (loop aware)."""
    rj = clip.get("root_joint", "root")
    tr = clip["tracks"].get(rj, {})
    D = float(clip["duration_s"])

    def pos(t):
        return sample_track(tr["t"], t, False) if "t" in tr else [0.0, 0.0, 0.0]

    def yaw(t):
        if "r" not in tr:
            return 0.0
        q = sample_track(tr["r"], t, True)
        f = qrot(q, [0.0, -1.0, 0.0])
        return math.atan2(f[0], -f[1])  # yaw about +z relative to the -Y facing
    if clip.get("loop"):
        c0, c1 = math.floor(t0 / D), math.floor(t1 / D)
        a, b = t0 - c0 * D, t1 - c1 * D
        cyc = [pos(D)[k] - pos(0.0)[k] for k in range(3)]
        cy = yaw(D) - yaw(0.0)
        n = c1 - c0
        d = [pos(b)[k] - pos(a)[k] + n * cyc[k] for k in range(3)]
        return d, (yaw(b) - yaw(a) + n * cy)
    a, b = min(max(t0, 0.0), D), min(max(t1, 0.0), D)
    return [pos(b)[k] - pos(a)[k] for k in range(3)], yaw(b) - yaw(a)


def strip_root_motion(clip_pose, clip, rig):
    rj = clip.get("root_joint", "root")
    if rj in clip_pose:
        e = clip_pose[rj]
        rest_t = rig.rest_local[rig.j(rj)][1] if rig is not None else [0.0, 0.0, 0.0]
        clip_pose[rj] = {"r": list(ID_Q), "t": [rest_t[0], rest_t[1], e.get("t", rest_t)[2]]}
    return clip_pose


def events_between(clip, t0, t1):
    """Events whose time lies in (t0, t1] of the clip timeline (loop aware); t1 >= t0."""
    out = []
    D = float(clip["duration_s"])
    evs = clip.get("events", [])
    if not evs or t1 <= t0:
        return out
    if clip.get("loop"):
        c = math.floor(t0 / D)
        while c * D < t1:
            for e in evs:
                te = c * D + e["t"]
                if t0 < te <= t1:
                    out.append((te, e["name"]))
            c += 1
        out.sort()
        return [n for _, n in out]
    return [e["name"] for e in sorted(evs, key=lambda e: e["t"]) if t0 < e["t"] <= t1 or (t0 == 0.0 and e["t"] == 0.0 and t1 > 0)]


def pose_checksum(pose, digits=9):
    s = {n: [round(c, digits) + 0.0 for c in pose[n]["r"]] + [round(c, digits) + 0.0 for c in pose[n]["t"]] for n in sorted(pose)}
    return hashlib.sha256(json.dumps(s, sort_keys=True).encode()).hexdigest()[:16]


# ----------------------------------------------------------------------------------------------- animator
class Animator:
    def __init__(self, rig, clips, graph):
        self.rig, self.clips, self.g = rig, {c["name"]: c for c in clips}, graph
        v = validate_graph(graph, self.clips)
        if not v["valid"]:
            e = v["errors"][0]
            raise OpError("E_GRAPH", f"animation graph invalid: {e['message']}", e["hint"])
        self.params = dict(graph.get("parameters", {}))
        self.triggers = set(graph.get("triggers", []))
        self.state = graph["initial"]
        self.phase = 0.0          # normalised time of the current state (0..1 per cycle)
        self.time_in = 0.0
        self.prev = None          # {"pose": snapshot or None, "state": name, "phase": float, "duration", "elapsed", "priority"}
        self.layers = graph.get("layers", [])
        self.order = sorted(range(len(graph.get("transitions", []))), key=lambda i: (-graph["transitions"][i].get("priority", 0), i))
        self.masks = {i: mask_joints(rig, L.get("mask")) for i, L in enumerate(self.layers)}

    # state evaluation: list of (clip, weight) and the cycle duration used to advance the phase
    def _state_clips(self, name):
        st = self.g["states"][name]
        if "blend_space" in st:
            bs = st["blend_space"]
            pts = sorted((float(a), c) for a, c in bs["points"])
            v = float(self.params.get(bs["parameter"], 0.0))
            if v <= pts[0][0]:
                return [(pts[0][1], 1.0)]
            if v >= pts[-1][0]:
                return [(pts[-1][1], 1.0)]
            for (a, ca), (b, cb) in zip(pts, pts[1:]):
                if a <= v <= b:
                    w = (v - a) / (b - a)
                    return [(ca, 1.0 - w), (cb, w)]
        return [(st["clip"], 1.0)]

    def _rate(self, name):
        cl = self._state_clips(name)
        sp = float(self.g["states"][name].get("speed", 1.0))
        return sp * sum(w / float(self.clips[c]["duration_s"]) for c, w in cl)

    def _loops(self, name):
        cl = self._state_clips(name)
        return all(self.clips[c].get("loop") for c, _ in cl)

    def _state_pose(self, name, phase):
        cl = self._state_clips(name)
        poses, ws = [], []
        for c, w in cl:
            clip = self.clips[c]
            t = phase * float(clip["duration_s"])
            p = sample_clip(clip, t if clip.get("loop") else min(t, float(clip["duration_s"])), self.rig)
            if clip.get("root_motion") and self.g.get("extract_root_motion", True):
                p = strip_root_motion(p, clip, self.rig)
            poses.append(fill_pose(self.rig, p))
            ws.append(w)
        return poses[0] if len(poses) == 1 else blend_poses(poses, ws)

    def _advance(self, name, phase, dt):
        """Advance a state's phase; returns (new_phase, events, root_delta, yaw_delta)."""
        rate = self._rate(name)
        new = phase + rate * dt
        if not self._loops(name):
            new = min(new, 1.0)
        ev, rd, ry = [], [0.0, 0.0, 0.0], 0.0
        for c, w in self._state_clips(name):
            clip = self.clips[c]
            D = float(clip["duration_s"])
            t0, t1 = phase * D, new * D
            if w >= 0.5:
                ev += events_between(clip, t0, t1)
            if clip.get("root_motion"):
                d, y = root_motion(clip, t0, t1)
                rd = [rd[k] + w * d[k] for k in range(3)]
                ry += w * y
        return new, ev, rd, ry

    def _blend_weight(self):
        p = self.prev
        return 1.0 if p["duration"] <= 0 else min(1.0, p["elapsed"] / p["duration"])

    def step(self, updates, dt):
        self.params.update(updates or {})
        fired = None
        blending = self.prev is not None
        for i in self.order:
            t = self.g["transitions"][i]
            if t.get("from") not in (self.state, "*") or t["to"] == self.state:
                continue
            if not _match(t, self.params) or self.time_in < float(t.get("min_time_s", 0)):
                continue
            if t.get("exit_time") is not None and self.phase < float(t["exit_time"]) - 1e-12:
                continue
            if blending:
                rule = t.get("interrupt", "none")
                if rule == "none" or (rule == "higher_priority" and t.get("priority", 0) <= self.prev["priority"]):
                    continue
            fired = (i, t)
            break
        events = []
        if fired is not None:
            i, t = fired
            if blending:  # interruption: freeze the current blended pose as the new source
                snap = self.pose()
                self.prev = {"pose": snap, "state": None, "phase": 0.0, "duration": float(t.get("blend_s", 0.0)), "elapsed": 0.0,
                             "priority": t.get("priority", 0), "from": self.state}
            else:
                self.prev = {"pose": None, "state": self.state, "phase": self.phase, "duration": float(t.get("blend_s", 0.0)), "elapsed": 0.0,
                             "priority": t.get("priority", 0), "from": self.state}
            for k, _o, _v in t.get("when", []):
                if k in self.triggers:
                    self.params[k] = False
            self.state, self.phase, self.time_in = t["to"], 0.0, 0.0
            events.append(f"enter:{t['to']}")
        self.phase, ev, rd, ry = self._advance(self.state, self.phase, dt)
        w = 1.0
        if self.prev is not None:
            self.prev["elapsed"] += dt
            w = self._blend_weight()
            if self.prev["state"] is not None and w < 1.0:
                self.prev["phase"], ev2, rd2, ry2 = self._advance(self.prev["state"], self.prev["phase"], dt)
                ev = ev + [e for e in ev2 if (1.0 - w) >= 0.5]
                rd = [rd[k] * w + rd2[k] * (1.0 - w) for k in range(3)]
                ry = ry * w + ry2 * (1.0 - w)
            if w >= 1.0:
                self.prev = None
        self.time_in += dt
        return {"state": self.state, "phase": self.phase, "blend": w, "events": events + ev, "root_delta": rd, "root_yaw_delta": ry,
                "from": self.prev["from"] if self.prev else None}

    def pose(self):
        cur = self._state_pose(self.state, self.phase)
        if self.prev is not None:
            w = self._blend_weight()
            src = self.prev["pose"] if self.prev["pose"] is not None else self._state_pose(self.prev["state"], self.prev["phase"])
            cur = blend_poses([src, cur], [1.0 - w, w]) if w < 1.0 else cur
        for i, L in enumerate(self.layers):
            wt = float(self.params.get(L["weight_parameter"], L.get("weight", 1.0))) if L.get("weight_parameter") else float(L.get("weight", 1.0))
            if wt <= 0:
                continue
            clip = self.clips[L["clip"]]
            lp = fill_pose(self.rig, sample_clip(clip, self.time_in if clip.get("loop") else min(self.time_in, clip["duration_s"]), self.rig))
            if L.get("mode", "override") == "additive":
                ref = fill_pose(self.rig, sample_clip(clip, 0.0, self.rig))
                lp = additive_delta(lp, ref)
            cur = apply_layer(cur, lp, wt, self.masks[i], L.get("mode", "override"))
        return cur


def validate_graph(g, clips):
    err = []
    if not isinstance(g, dict) or not g.get("states"):
        raise OpError("E_SCHEMA", "graph has no states", "pass {initial, states, transitions}")
    S = g["states"]
    if g.get("initial") not in S:
        err.append({"code": "E_INITIAL", "message": f"initial {g.get('initial')!r} undefined", "hint": "name a defined state"})
    for n, st in S.items():
        if "blend_space" in st:
            bs = st["blend_space"]
            if bs.get("parameter") not in g.get("parameters", {}):
                err.append({"code": "E_PARAMETER", "message": f"{n}: blend parameter {bs.get('parameter')!r} undeclared", "hint": "declare it in parameters"})
            pts = bs.get("points", [])
            if len(pts) < 1 or len({float(a) for a, _ in pts}) != len(pts):
                err.append({"code": "E_BLEND_SPACE", "message": f"{n}: blend points missing or duplicated", "hint": "give distinct thresholds"})
            for _, c in pts:
                if c not in clips:
                    err.append({"code": "E_CLIP", "message": f"{n}: clip {c!r} not provided", "hint": "pass the clip"})
        elif st.get("clip") not in clips:
            err.append({"code": "E_CLIP", "message": f"{n}: clip {st.get('clip')!r} not provided", "hint": "pass the clip or use a blend_space"})
    for i, t in enumerate(g.get("transitions", [])):
        if t.get("from") != "*" and t.get("from") not in S or t.get("to") not in S:
            err.append({"code": "E_STATE", "message": f"transition {i}: {t.get('from')} -> {t.get('to')} undefined", "hint": "use defined states"})
        for c in t.get("when", []):
            if not (isinstance(c, (list, tuple)) and len(c) == 3 and c[1] in _OPS) or c[0] not in g.get("parameters", {}):
                err.append({"code": "E_CONDITION", "message": f"transition {i}: bad condition {c}", "hint": "use [declared parameter, op, value]"})
        if t.get("interrupt", "none") not in ("none", "higher_priority", "any"):
            err.append({"code": "E_INTERRUPT", "message": f"transition {i}: interrupt {t.get('interrupt')!r}", "hint": "use none, higher_priority or any"})
        if t.get("exit_time") is not None and not 0 <= float(t["exit_time"]) <= 1:
            err.append({"code": "E_RANGE", "message": f"transition {i}: exit_time outside 0..1", "hint": "exit_time is normalised"})
    for L in g.get("layers", []):
        if L.get("clip") not in clips:
            err.append({"code": "E_CLIP", "message": f"layer {L.get('name')}: clip {L.get('clip')!r} missing", "hint": "pass the clip"})
        if L.get("mode", "override") not in ("override", "additive"):
            err.append({"code": "E_LAYER", "message": f"layer {L.get('name')}: mode {L.get('mode')!r}", "hint": "use override or additive"})
    return {"valid": not err, "errors": err}


def run_animator(rig, clips, graph, timeline, dt, pose_every=0):
    an = Animator(rig, clips, graph)
    trace, poses, h = [], [], hashlib.sha256()
    root = [0.0, 0.0, 0.0]
    yaw = 0.0
    for k, upd in enumerate(timeline):
        r = an.step(upd, dt)
        c, s = math.cos(yaw), math.sin(yaw)
        d = r["root_delta"]
        root = [root[0] + c * d[0] - s * d[1], root[1] + s * d[0] + c * d[1], root[2] + d[2]]
        yaw += r["root_yaw_delta"]
        p = an.pose()
        cs = pose_checksum(p)
        h.update(cs.encode())
        trace.append({"tick": k, "state": r["state"], "phase": round(r["phase"], 9), "blend": round(r["blend"], 9), "events": r["events"], "pose_checksum": cs})
        if pose_every and (k + 1) % pose_every == 0:
            poses.append({"tick": k, "pose": p})
    return {"final_state": an.state, "trace": trace, "root_motion": {"position": root, "yaw": yaw}, "checksum": h.hexdigest()[:16],
            **({"poses": poses} if pose_every else {}), "final_pose": an.pose()}


# ----------------------------------------------------------------------------------------- procedural clips
def _namer(skeleton):
    """Map canonical base names (+ side) to the skeleton's joint names."""
    names = [j["name"] for j in skeleton["joints"]]
    table = {}
    for n in names:
        b = _base_name(n)
        side = "L" if n.endswith(("_L", ".L", "Left")) else ("R" if n.endswith(("_R", ".R", "Right")) else None)
        table[(b, side)] = n
    return lambda b, s=None: table.get((b, s))


def procedural_clips(character, fps=30, walk_speed=1.4, run_speed=3.5, which=("idle", "walk", "run", "jump", "fall", "turn_left", "turn_right")):
    sk = character["skeleton"] if "skeleton" in character else character
    rig = Rig(sk)
    N = _namer(sk)
    need = [("hips", None), ("spine", None), ("chest", None), ("root", None)] + [(b, s) for b in ("upperarm", "forearm", "thigh", "shin", "foot") for s in "LR"]
    miss = [b + ("_" + s if s else "") for b, s in need if N(b, s) is None]
    if miss:
        raise OpError("E_SKELETON", f"procedural clips need canonical humanoid joints; missing {miss[:6]}", "build the skeleton with character.build_skeleton or retarget the clips")
    rest_pose = (character.get("rest_pose") or {}).get("name", "T") if "skeleton" in character else "T"
    arm_rest = math.radians((character.get("rest_pose") or {}).get("arm_angle_deg", 0.0)) if rest_pose == "A" else 0.0
    hip_rest = rig.rest_local[rig.j(N("hips"))][1]
    flex_axis = {s: rig.constraints.get(N("forearm", s), {}).get("axis", [0.0, 0.0, 1.0 if s == "R" else -1.0]) for s in "LR"}
    X, Y, Z = [1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]

    def arm_q(s, down_extra, swing):
        down = math.radians(72.0) - arm_rest + down_extra  # bring arms from the rest pose to hang near the body
        qd = qaxis(Y, down if s == "L" else -down)
        return qnormalize(qmul(qaxis(X, swing), qd))

    def make(name, dur, loop, f, events=(), root_motion=False):
        n = max(2, int(round(dur * fps)) + 1)
        tracks = {}
        for k in range(n):
            t = dur * k / (n - 1)
            for jn, e in f(t / dur, t).items():
                tr = tracks.setdefault(jn, {})
                for ch in ("r", "t"):
                    if ch in e:
                        tr.setdefault(ch, {"times": [], "values": []})
                        tr[ch]["times"].append(round(t, 9))
                        tr[ch]["values"].append([round(c, 12) for c in e[ch]])
        return {"name": name, "duration_s": dur, "loop": loop, "root_motion": root_motion, "root_joint": N("root"), "tracks": tracks,
                "events": [{"t": round(tt, 9), "name": en} for tt, en in events], "label": "procedural engineering clip (not motion capture)"}

    def gait(amp_thigh, amp_knee, amp_arm, bob, lean, elbow, speed, dur):
        def f(u, t):
            ph = 2 * math.pi * u
            out = {N("root"): {"t": [0.0, -speed * t, 0.0], "r": list(ID_Q)},
                   N("hips"): {"t": [hip_rest[0], hip_rest[1], hip_rest[2] - bob * (1 - math.cos(2 * ph)) * 0.5], "r": qaxis(Z, math.radians(4.0) * math.sin(ph))},
                   N("spine"): {"r": qaxis(X, math.radians(lean) * 0.5)}, N("chest"): {"r": qnormalize(qmul(qaxis(X, math.radians(lean) * 0.5), qaxis(Z, -math.radians(6.0) * math.sin(ph))))}}
            for s, off in (("L", 0.0), ("R", math.pi)):
                phs = ph + off  # leg phase: thigh furthest forward (heel strike) at phs = pi / 2
                th = -math.radians(amp_thigh) * math.sin(phs)
                kn = math.radians(5.0 + amp_knee * max(0.0, math.cos(phs - 0.3)))  # flex while the leg swings forward
                out[N("thigh", s)] = {"r": qaxis(X, th)}
                out[N("shin", s)] = {"r": qaxis(X, kn)}
                out[N("foot", s)] = {"r": qaxis(X, -0.3 * (th + kn))}
                out[N("upperarm", s)] = {"r": arm_q(s, 0.0, math.radians(amp_arm) * math.sin(phs))}  # arm swings back with the same-side leg forward
                out[N("forearm", s)] = {"r": qaxis(flex_axis[s], math.radians(elbow + 0.4 * amp_arm * (1 + math.sin(phs))))}
            return out
        return f

    clips = []
    if "idle" in which:
        def f_idle(u, t):
            ph = 2 * math.pi * u
            out = {N("root"): {"t": [0.0, 0.0, 0.0], "r": list(ID_Q)}, N("hips"): {"t": [hip_rest[0], hip_rest[1], hip_rest[2] - 0.004 * (1 - math.cos(ph))], "r": list(ID_Q)},
                   N("spine"): {"r": qaxis(X, math.radians(1.5) * math.sin(ph))}, N("chest"): {"r": qaxis(X, math.radians(1.0) * math.sin(ph + 0.5))}}
            for s in "LR":
                out[N("upperarm", s)] = {"r": arm_q(s, math.radians(1.0) * math.sin(ph), 0.0)}
                out[N("forearm", s)] = {"r": qaxis(flex_axis[s], math.radians(12.0))}
                out[N("thigh", s)] = {"r": list(ID_Q)}
                out[N("shin", s)] = {"r": qaxis(X, math.radians(3.0))}
                out[N("foot", s)] = {"r": qaxis(X, -math.radians(1.5))}
            return out
        clips.append(make("idle", 2.0, True, f_idle, root_motion=True))
    if "walk" in which:
        d = 1.1
        clips.append(make("walk", d, True, gait(24.0, 45.0, 18.0, 0.025, 4.0, 15.0, walk_speed, d),
                          [(0.25 * d, "footstep_L"), (0.75 * d, "footstep_R")], root_motion=True))
    if "run" in which:
        d = 0.7
        clips.append(make("run", d, True, gait(42.0, 85.0, 35.0, 0.05, 12.0, 70.0, run_speed, d),
                          [(0.25 * d, "footstep_L"), (0.75 * d, "footstep_R")], root_motion=True))
    if "jump" in which:
        def f_jump(u, t):
            crouch = math.sin(math.pi * min(u / 0.25, 1.0)) if u < 0.25 else 0.0
            tuck = math.sin(math.pi * (u - 0.3) / 0.45) if 0.3 <= u <= 0.75 else 0.0
            land = math.sin(math.pi * (u - 0.75) / 0.25) if u > 0.75 else 0.0
            k = 55.0 * crouch + 65.0 * tuck + 45.0 * land
            out = {N("root"): {"t": [0.0, 0.0, 0.0], "r": list(ID_Q)},
                   N("hips"): {"t": [hip_rest[0], hip_rest[1], hip_rest[2] - 0.12 * crouch - 0.09 * land], "r": list(ID_Q)},
                   N("spine"): {"r": qaxis(X, math.radians(10.0 * (crouch + land) + 6.0 * tuck))}, N("chest"): {"r": list(ID_Q)}}
            for s in "LR":
                out[N("thigh", s)] = {"r": qaxis(X, -math.radians(0.55 * k + 20.0 * tuck))}
                out[N("shin", s)] = {"r": qaxis(X, math.radians(k))}
                out[N("foot", s)] = {"r": qaxis(X, -math.radians(0.4 * k))}
                out[N("upperarm", s)] = {"r": arm_q(s, -math.radians(55.0 * tuck), -math.radians(30.0 * crouch) + math.radians(40.0 * tuck))}
                out[N("forearm", s)] = {"r": qaxis(flex_axis[s], math.radians(20.0 + 40.0 * tuck))}
            return out
        clips.append(make("jump", 1.0, False, f_jump, [(0.25, "takeoff"), (0.75, "land")]))
    if "fall" in which:
        def f_fall(u, t):
            ph = 2 * math.pi * u
            out = {N("root"): {"t": [0.0, 0.0, 0.0], "r": list(ID_Q)}, N("hips"): {"t": list(hip_rest), "r": list(ID_Q)},
                   N("spine"): {"r": qaxis(X, math.radians(5.0))}, N("chest"): {"r": list(ID_Q)}}
            for s, sg in (("L", 1.0), ("R", -1.0)):
                out[N("thigh", s)] = {"r": qaxis(X, -math.radians(25.0 + 8.0 * math.sin(ph) * sg))}
                out[N("shin", s)] = {"r": qaxis(X, math.radians(40.0))}
                out[N("foot", s)] = {"r": qaxis(X, -math.radians(10.0))}
                out[N("upperarm", s)] = {"r": arm_q(s, -math.radians(45.0 + 6.0 * math.sin(ph)), 0.0)}
                out[N("forearm", s)] = {"r": qaxis(flex_axis[s], math.radians(25.0))}
            return out
        clips.append(make("fall", 0.8, True, f_fall))
    for name, sgn in (("turn_left", 1.0), ("turn_right", -1.0)):
        if name not in which:
            continue

        def f_turn(u, t, sgn=sgn):
            sm = u * u * (3 - 2 * u)
            out = {N("root"): {"t": [0.0, 0.0, 0.0], "r": qaxis(Z, sgn * math.pi / 2 * sm)}, N("hips"): {"t": list(hip_rest), "r": list(ID_Q)},
                   N("spine"): {"r": qaxis(Z, sgn * math.radians(8.0) * math.sin(math.pi * u))}, N("chest"): {"r": list(ID_Q)}}
            for s, sg in (("L", 1.0), ("R", -1.0)):
                step = math.sin(math.pi * min(1.0, max(0.0, (u - (0.0 if sg * sgn > 0 else 0.4)) / 0.6)))
                out[N("thigh", s)] = {"r": qaxis(X, -math.radians(18.0) * step)}
                out[N("shin", s)] = {"r": qaxis(X, math.radians(30.0) * step)}
                out[N("foot", s)] = {"r": list(ID_Q)}
                out[N("upperarm", s)] = {"r": arm_q(s, 0.0, 0.0)}
                out[N("forearm", s)] = {"r": qaxis(flex_axis[s], math.radians(12.0))}
            return out
        clips.append(make(name, 0.8, False, f_turn, [(0.25, "footstep_" + ("L" if sgn > 0 else "R")), (0.65, "footstep_" + ("R" if sgn > 0 else "L"))],
                          root_motion=True))
    return clips


# --------------------------------------------------------------------------------------------------- ops
@op("anim.validate_clip", "N", "Validate an animation clip: key counts and ordering, key times inside the duration, quaternion / vector arity, interpolation modes, events, loop seams and (with a skeleton) track joints.",
    params={"clip": {"type": "object"}, "skeleton": {"type": "object", "default": None}},
    returns={"type": "object", "doc": "{valid, errors, warnings, tracks, duration_s}"},
    failure_modes=[{"code": "E_SCHEMA", "when": "no tracks object", "hint": "pass {name, duration_s, tracks}"}])
def anim_validate_clip(clip, skeleton=None):
    return validate_clip(clip, Rig(skeleton) if skeleton else None)


@op("anim.sample_clip", "N", "Sample an animation clip at a time (looping or clamped): quaternion slerp / translation lerp / STEP keys, returning the local pose, events crossed since an optional previous time and the root-motion delta.",
    params={"clip": {"type": "object"}, "time_s": {"type": "number"}, "previous_time_s": {"type": "number", "default": None},
            "skeleton": {"type": "object", "default": None, "doc": "fill missing joints with rest and strip root motion"}, "in_place": {"type": "boolean", "default": False}},
    returns={"type": "object", "doc": "{pose, clip_time_s, events, root_delta, root_yaw_delta}"},
    failure_modes=[{"code": "E_CLIP", "when": "clip fails anim.validate_clip", "hint": "fix the reported track"}])
def anim_sample_clip(clip, time_s, previous_time_s=None, skeleton=None, in_place=False):
    rig = Rig(skeleton) if skeleton else None
    v = validate_clip(clip, rig)
    if not v["valid"]:
        e = v["errors"][0]
        raise OpError("E_CLIP", e["message"], e["hint"])
    p = sample_clip(clip, time_s, rig)
    if in_place:
        p = strip_root_motion(p, clip, rig)
    if rig is not None:
        p = fill_pose(rig, p)
    out = {"pose": p, "clip_time_s": clip_time(clip, time_s)}
    if previous_time_s is not None:
        out["events"] = events_between(clip, previous_time_s, time_s)
        d, y = root_motion(clip, previous_time_s, time_s)
        out["root_delta"], out["root_yaw_delta"] = d, y
    return out


@op("anim.blend_poses", "N", "Skeletal pose blending and layering: weighted blend of full poses (hemisphere-aligned nlerp), then optional layers applied in order - override (slerp) or additive (delta relative to a reference pose) - restricted to a body mask (upper_body, lower_body, full or a joint list).",
    params={"skeleton": {"type": "object"}, "poses": {"type": "list", "min_items": 1}, "weights": {"type": "list", "default": None},
            "layers": {"type": "list", "default": [], "doc": "[{pose, weight, mask, mode: override|additive, reference? (additive)}]"}},
    returns={"type": "object", "doc": "{pose, checksum}"},
    validation=["blending identical poses returns the pose", "weights (1, 0) return the first pose"],
    failure_modes=[{"code": "E_WEIGHTS", "when": "weights sum to zero or count mismatch", "hint": "one positive weight per pose"},
                   {"code": "E_MASK", "when": "unknown mask", "hint": "use full, upper_body, lower_body or a joint list"}])
def anim_blend_poses(skeleton, poses, weights=None, layers=()):
    rig = Rig(skeleton)
    full = [fill_pose(rig, p) for p in poses]
    w = weights or [1.0] * len(full)
    if len(w) != len(full):
        raise OpError("E_WEIGHTS", f"{len(w)} weights for {len(full)} poses", "one weight per pose")
    out = blend_poses(full, w)
    for L in layers or ():
        lp = fill_pose(rig, L["pose"])
        mode = L.get("mode", "override")
        if mode == "additive":
            lp = additive_delta(lp, fill_pose(rig, L.get("reference") or {}))
        out = apply_layer(out, lp, float(L.get("weight", 1.0)), mask_joints(rig, L.get("mask")), mode)
    return {"pose": out, "checksum": pose_checksum(out)}


@op("anim.animator_simulate", "N", "Run an animation graph deterministically: states play clips or 1-D blend spaces (phase-synchronised), transitions with conditions, priorities, blend durations, exit times (one-shots), triggers and interruption rules (none / higher_priority / any, with an inertial pose snapshot), masked override / additive layers, animation events and root-motion accumulation.",
    params={"skeleton": {"type": "object"}, "clips": {"type": "list"}, "graph": {"type": "object", "doc": "{initial, parameters, triggers, states: {name: {clip | blend_space: {parameter, points}, speed}}, transitions: [{from, to, when, blend_s, priority, exit_time, min_time_s, interrupt}], layers: [{name, clip, mask, mode, weight | weight_parameter}], extract_root_motion}"},
            "timeline": {"type": "list", "doc": "parameter updates per tick"}, "dt": {"type": "number", "min": 1e-4, "max": 0.5, "default": 1 / 60},
            "pose_every": {"type": "integer", "min": 0, "default": 0}},
    returns={"type": "object", "doc": "{final_state, trace: [{tick, state, phase, blend, events, pose_checksum}], root_motion: {position, yaw}, checksum, final_pose, poses?}"},
    failure_modes=[{"code": "E_GRAPH", "when": "graph references undefined states, clips or parameters", "hint": "fix the reported item"}])
def animator_simulate(skeleton, clips, graph, timeline, dt=1 / 60, pose_every=0):
    return run_animator(Rig(skeleton), clips, graph, timeline, dt, pose_every)


@op("anim.procedural_clips", "N", "Generate procedural engineering clips for a canonical humanoid (idle, walk, run, jump, fall, turn_left, turn_right): keyframed at a fixed rate, looping gaits with root motion and footstep events, a one-shot jump with takeoff / land events, in-place turns with root yaw. Engineering demonstrations, not motion capture.",
    params={"character": {"type": "object", "doc": "character from character.build_skeleton (or a skeleton with canonical joint names)"},
            "fps": {"type": "integer", "min": 5, "max": 120, "default": 30}, "walk_speed": {"type": "number", "min": 0.2, "max": 3.0, "default": 1.4},
            "run_speed": {"type": "number", "min": 1.0, "max": 10.0, "default": 3.5},
            "which": {"type": "list", "default": ["idle", "walk", "run", "jump", "fall", "turn_left", "turn_right"]}},
    returns={"type": "list", "doc": "[clip]"},
    failure_modes=[{"code": "E_SKELETON", "when": "canonical humanoid joints are missing", "hint": "build with character.build_skeleton or retarget"}])
def anim_procedural_clips(character, fps=30, walk_speed=1.4, run_speed=3.5, which=("idle", "walk", "run", "jump", "fall", "turn_left", "turn_right")):
    return procedural_clips(character, fps, walk_speed, run_speed, tuple(which))
