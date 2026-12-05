"""Pose and animation retargeting between skeletons with different proportions, naming and rest poses.

Method (global-rotation transfer with rest-pose alignment), for each mapped target joint d <- source joint s:
    delta_s = Gs_pose(s) * inverse(Gs_rest(s))                  (world rotation the source joint underwent)
    align   = shortest_arc(target rest bone direction -> source rest bone direction)   (T-pose vs A-pose etc.)
    Gd(d)   = delta_s * align * Gd_rest(d)
Unmapped target joints keep their rest local rotation (they follow their parent); unmapped intermediate source joints
are accounted for automatically because global rotations are transferred. The root / hips translation is transferred
as a displacement scaled by the hip-height ratio ("scaled"), unscaled ("absolute") or not at all ("none").
Coordinate frames: z-up and y-up skeletons are converted by rig.Rig; other frames, left-handed skeletons, side
mismatches and hierarchy inversions are reported as structured errors.
"""
from __future__ import annotations

import math

from ..modeling.registry import OpError, op
from .animation import clip_time, fill_pose, sample_clip
from .character import _side, retarget_map
from .rig import Rig, qbetween, qconj, qmul, qnormalize, qrot, vadd, vdot, vnorm, vscale, vsub

REQUIRED = ("hips", "spine", "head", "upperarm", "forearm", "hand", "thigh", "shin", "foot")


def _dir(rig, i):
    return vnorm(vsub(rig.tail[i], rig.head[i]))


def plan_mapping(src, dst, mapping=None, required=REQUIRED, allow_missing=False, hips=None):
    src_sk, dst_sk = src.sk, dst.sk
    auto = retarget_map(dict(src_sk, joints=src.joints), dict(dst_sk, joints=dst.joints), tuple(required))
    mp = dict(mapping) if mapping is not None else dict(auto["map"])
    err, warn = [], []
    for s, d in mp.items():
        if s not in src.index:
            err.append({"code": "E_MAPPING", "message": f"source joint {s!r} not in the source skeleton", "hint": "fix the mapping"})
        if d not in dst.index:
            err.append({"code": "E_MAPPING", "message": f"target joint {d!r} not in the target skeleton", "hint": "fix the mapping"})
    if err:
        return mp, err, warn, auto
    if len(set(mp.values())) != len(mp):
        dup = sorted({d for d in mp.values() if list(mp.values()).count(d) > 1})
        err.append({"code": "E_MAPPING", "message": f"target joints mapped twice: {dup[:5]}", "hint": "map each target joint from one source joint"})
    for s, d in mp.items():
        ss, sd = _side(s)[0], _side(d)[0]
        if ss in ("L", "R") and sd in ("L", "R") and ss != sd:
            err.append({"code": "E_MAPPING_SIDE", "message": f"{s} -> {d} maps opposite sides", "hint": "map left to left; mirror the animation explicitly if intended"})
    inv = {d: s for s, d in mp.items()}
    for s, d in mp.items():  # hierarchy consistency: nearest mapped target ancestor must map from a source ancestor
        a = dst.parent[dst.index[d]]
        while a >= 0 and dst.names[a] not in inv:
            a = dst.parent[a]
        if a < 0:
            continue
        sa = inv[dst.names[a]]
        x = src.parent[src.index[s]]
        ok = False
        while x >= 0:
            if src.names[x] == sa:
                ok = True
                break
            x = src.parent[x]
        if not ok:
            err.append({"code": "E_HIERARCHY", "message": f"{d}'s mapped ancestor {dst.names[a]} comes from {sa}, which is not an ancestor of {s}",
                        "hint": "the two skeletons' hierarchies disagree; fix the mapping"})
    if mapping is None and auto["missing_required"] and not allow_missing:
        err.append({"code": "E_MAPPING_INCOMPLETE", "message": f"required joints unmapped: {auto['missing_required']}", "hint": "pass an explicit mapping or allow_missing=true"})
    for s, d in mp.items():
        ang = math.degrees(math.acos(max(-1.0, min(1.0, vdot(_dir(src, src.index[s]), _dir(dst, dst.index[d]))))))
        if ang > 120.0:
            warn.append({"code": "W_REST_MISMATCH", "message": f"{s} -> {d}: rest bone directions differ by {ang:.0f} deg", "hint": "check joint orientation conventions / facing; alignment may flip the bone"})
    return mp, err, warn, auto


def _hips(rig, mp_values=None):
    for n in rig.names:
        b = n.lower().split(":")[-1]
        if b.endswith("hips") or b.endswith("pelvis"):
            return rig.index[n]
    return rig.root


def retarget_pose_rigs(src, dst, mp, pose, root_mode="scaled"):
    Gs = src.fk(pose)
    Gd_rest = dst.rest_global
    inv = {dst.index[d]: src.index[s] for s, d in mp.items()}
    Gq = [None] * len(dst.names)
    for i in dst.order:
        if i in inv:
            si = inv[i]
            delta = qmul(Gs[si][0], qconj(src.rest_global[si][0]))
            align = qbetween(_dir(dst, i), _dir(src, si))
            Gq[i] = qnormalize(qmul(qmul(delta, align), Gd_rest[i][0]))
        else:
            p = dst.parent[i]
            Gq[i] = qnormalize(qmul(Gq[p], dst.rest_local[i][0])) if p >= 0 else Gd_rest[i][0]
    out = dst.pose_from_globals(Gq)
    hs, hd = _hips(src), _hips(dst)
    if root_mode != "none" and src.names[hs] in mp:
        disp = vsub(Gs[hs][1], src.rest_global[hs][1])
        if root_mode == "scaled":
            k = dst.rest_global[hd][1][2] / max(src.rest_global[hs][1][2], 1e-9)
            disp = vscale(disp, k)
        want = vadd(dst.rest_global[hd][1], disp)
        p = dst.parent[hd]
        if p >= 0:
            Gp = dst.fk(out)[p]
            local_t = qrot(qconj(Gp[0]), vsub(want, Gp[1]))
        else:
            local_t = want
        out[dst.names[hd]]["t"] = local_t
    return out


def retarget_clip_rigs(src, dst, mp, clip, fps=30, root_mode="scaled"):
    D = float(clip["duration_s"])
    n = max(2, int(round(D * fps)) + 1)
    tracks = {}
    hd = dst.names[_hips(dst)]
    mapped = set(mp.values())
    for k in range(n):
        t = D * k / (n - 1)
        p = fill_pose(src, sample_clip(clip, clip_time(clip, t) if not clip.get("loop") else (t if t < D else D), src))
        rp = retarget_pose_rigs(src, dst, mp, p, root_mode)
        for jn, e in rp.items():
            if jn not in mapped and jn != hd:
                continue
            tr = tracks.setdefault(jn, {"r": {"times": [], "values": []}})
            tr["r"]["times"].append(round(t, 9))
            tr["r"]["values"].append(e["r"])
            if jn == hd:
                tr.setdefault("t", {"times": [], "values": []})
                tr["t"]["times"].append(round(t, 9))
                tr["t"]["values"].append(e["t"])
    rj = clip.get("root_joint")
    out = {"name": clip["name"], "duration_s": D, "loop": bool(clip.get("loop")), "root_motion": False, "tracks": tracks,
           "events": list(clip.get("events", [])), "retargeted_from": src.sk.get("name", "source")}
    if clip.get("root_motion") and rj in mp:  # carry root motion on the mapped root, scaled like the hips
        k = dst.rest_global[_hips(dst)][1][2] / max(src.rest_global[_hips(src)][1][2], 1e-9) if root_mode == "scaled" else 1.0
        tr = clip["tracks"][rj]
        nt = {}
        if "t" in tr:
            nt["t"] = {"times": list(tr["t"]["times"]), "values": [vscale(v, k) for v in tr["t"]["values"]]}
        if "r" in tr:
            nt["r"] = {"times": list(tr["r"]["times"]), "values": [list(v) for v in tr["r"]["values"]]}
        out["tracks"][mp[rj]] = nt
        out["root_motion"], out["root_joint"] = True, mp[rj]
    return out


@op("anim.retarget", "N", "Retarget a pose or an animation clip between humanoid skeletons with different proportions, joint names, rest poses (T / A) and up axes: global-rotation transfer with rest-pose bone alignment, missing-joint handling, scaled root / hips translation, root motion carried over, structured mapping errors.",
    params={"source": {"type": "object", "doc": "source skeleton"}, "target": {"type": "object", "doc": "target skeleton"},
            "pose": {"type": "object", "default": None, "doc": "source pose to retarget"}, "clip": {"type": "object", "default": None, "doc": "source clip to retarget (resampled)"},
            "mapping": {"type": "object", "default": None, "doc": "{source joint: target joint} (default: rig.retarget_map)"},
            "root_mode": {"type": "string", "enum": ["scaled", "absolute", "none"], "default": "scaled"}, "fps": {"type": "integer", "min": 5, "max": 120, "default": 30},
            "allow_missing": {"type": "boolean", "default": False}},
    returns={"type": "object", "doc": "{pose? | clip?, mapping, unmapped_target, warnings}"},
    validation=["identical rest poses map rest to rest", "mapped bone directions match the source pose directions"],
    failure_modes=[{"code": "E_MAPPING_INCOMPLETE", "when": "required joints have no counterpart", "hint": "pass an explicit mapping or allow_missing"},
                   {"code": "E_MAPPING_SIDE", "when": "left mapped to right", "hint": "map same sides"},
                   {"code": "E_HIERARCHY", "when": "mapped hierarchies disagree", "hint": "fix the mapping"},
                   {"code": "E_COORDINATES", "when": "unsupported up axis / handedness", "hint": "convert first"}])
def retarget(source, target, pose=None, clip=None, mapping=None, root_mode="scaled", fps=30, allow_missing=False):
    src, dst = Rig(source), Rig(target)
    mp, err, warn, auto = plan_mapping(src, dst, mapping, allow_missing=allow_missing)
    if err:
        e = err[0]
        raise OpError(e["code"], e["message"] + (f" (+{len(err) - 1} more)" if len(err) > 1 else ""), e["hint"])
    if (pose is None) == (clip is None):
        raise OpError("E_PARAM", "pass exactly one of pose or clip", "retarget one pose or one clip per call")
    out = {"mapping": mp, "unmapped_target": [n for n in dst.names if n not in set(mp.values())], "warnings": warn}
    if pose is not None:
        out["pose"] = retarget_pose_rigs(src, dst, mp, pose, root_mode)
    else:
        out["clip"] = retarget_clip_rigs(src, dst, mp, clip, fps, root_mode)
    return out
