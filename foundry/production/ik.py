"""Inverse kinematics: analytic two-bone IK with pole vector, skeleton limb IK respecting hinge / ball constraints
(hand and foot targets, end-effector orientation), FABRIK for multi-joint chains, and foot placement with terrain
adaptation and pelvis adjustment. Deterministic scalar math (mirrored by the JS port)."""
from __future__ import annotations

import math

from ..modeling.registry import OpError, op
from . import ground as GR
from .rig import (ID_Q, Rig, constrain_local, qaxis, qbetween, qconj, qmul, qnormalize, qrot, swing_twist, tapply, tmul, vadd, vcross, vdot, vlen,
                  vnorm, vscale, vsub)


def _perp(v, ref):
    p = vsub(v, vscale(ref, vdot(v, ref)))
    return vnorm(p)


def solve_two_bone(a, b, c, target, pole=None):
    """Positions-only two-bone solve. Returns dict(mid, end, reachable, distance, bend, dir)."""
    L1, L2 = vlen(vsub(b, a)), vlen(vsub(c, b))
    if L1 < 1e-9 or L2 < 1e-9:
        raise OpError("E_CHAIN", "zero-length bone in the IK chain", "use a chain with non-zero bone lengths")
    to = vsub(target, a)
    draw = vlen(to)
    lo, hi = abs(L1 - L2), L1 + L2
    reachable = lo - 1e-9 <= draw <= hi + 1e-9
    dt = vnorm(to) if draw > 1e-9 else vnorm(vsub(c, a))
    d = min(max(draw, lo + 1e-9), hi - 1e-9)
    ref = vsub(pole, a) if pole is not None else vsub(b, a)
    bend = _perp(ref, dt)
    if vlen(bend) < 1e-9:  # pole on the target line: keep the current bend, else any perpendicular
        bend = _perp(vsub(b, a), dt)
        if vlen(bend) < 1e-9:
            bend = vnorm(vcross(dt, [0.0, 0.0, 1.0])) if abs(dt[2]) < 0.9 else vnorm(vcross(dt, [1.0, 0.0, 0.0]))
    cosA = min(1.0, max(-1.0, (L1 * L1 + d * d - L2 * L2) / (2.0 * L1 * d)))
    sinA = math.sqrt(max(0.0, 1.0 - cosA * cosA))
    mid = vadd(a, vadd(vscale(dt, L1 * cosA), vscale(bend, L1 * sinA)))
    end = vadd(a, vscale(dt, d))
    return {"mid": mid, "end": end, "reachable": reachable, "distance": draw, "max_reach": hi, "min_reach": lo, "bend": bend, "dir": dt}


def _mat_from_frame(x, y):
    z = vcross(x, y)
    return [x, y, z]  # columns


def _quat_from_cols(cols):
    (m00, m10, m20), (m01, m11, m21), (m02, m12, m22) = cols
    tr = m00 + m11 + m22
    if tr > 0:
        s = math.sqrt(tr + 1.0) * 2
        q = [(m21 - m12) / s, (m02 - m20) / s, (m10 - m01) / s, 0.25 * s]
    elif m00 > m11 and m00 > m22:
        s = math.sqrt(1.0 + m00 - m11 - m22) * 2
        q = [0.25 * s, (m01 + m10) / s, (m02 + m20) / s, (m21 - m12) / s]
    elif m11 > m22:
        s = math.sqrt(1.0 + m11 - m00 - m22) * 2
        q = [(m01 + m10) / s, 0.25 * s, (m12 + m21) / s, (m02 - m20) / s]
    else:
        s = math.sqrt(1.0 + m22 - m00 - m11) * 2
        q = [(m02 + m20) / s, (m12 + m21) / s, 0.25 * s, (m10 - m01) / s]
    return qnormalize(q)


def frame_rotation(x0, y0, x1, y1):
    """Rotation taking the orthonormal frame (x0, y0) onto (x1, y1)."""
    A = _mat_from_frame(x0, y0)
    B = _mat_from_frame(x1, y1)
    # R = B * A^T, built column by column: R e_k = sum_i B_i A_i[k]
    cols = []
    for k in range(3):
        cols.append([B[0][r] * A[0][k] + B[1][r] * A[1][k] + B[2][r] * A[2][k] for r in range(3)])
    return _quat_from_cols(cols)


def limb_ik(rig, pose, upper, mid, end, target, pole=None, end_rotation=None, keep_end_rotation=True, respect_constraints=True):
    pose = {k: dict(v) for k, v in (pose or {}).items()}
    iu, im, ie = rig.j(upper), rig.j(mid), rig.j(end)
    if rig.parent[im] != iu or rig.parent[ie] != im:
        raise OpError("E_CHAIN", f"{upper} -> {mid} -> {end} is not a parent chain", "pass three consecutive joints (e.g. thigh, shin, foot)")
    G = rig.fk(pose)
    a, b, c = G[iu][1], G[im][1], G[ie][1]
    s = solve_two_bone(a, b, c, target, pole)
    u_old, u_new = vnorm(vsub(b, a)), vnorm(vsub(s["mid"], a))
    l_new = vnorm(vsub(s["end"], s["mid"]))
    hinge = rig.constraints.get(mid) if respect_constraints else None
    hinge = hinge if hinge and hinge.get("type") == "hinge" else None
    axis_new = vnorm(vcross(s["bend"], s["dir"]))
    if hinge:
        k = vnorm(hinge["axis"])
        r0 = rig.rest_local[im][0]
        axis_old = vnorm(qrot(qmul(G[iu][0], r0), k))  # current world hinge axis
    else:
        l_old = vsub(c, b)
        axis_old = vcross(u_old, l_old)
        axis_old = vnorm(axis_old) if vlen(axis_old) > 1e-9 else axis_new
    y0, y1 = _perp(axis_old, u_old), _perp(axis_new, u_new)
    if vlen(y0) < 1e-9 or vlen(y1) < 1e-9:
        R = qbetween(u_old, u_new)
    else:
        R = frame_rotation(u_old, y0, u_new, y1)
    Gu_q = qnormalize(qmul(R, G[iu][0]))
    p = rig.parent[iu]
    Pq = G[p][0] if p >= 0 else ID_Q
    lu = qnormalize(qmul(qconj(Pq), Gu_q))
    viol = {}
    if respect_constraints:
        lu2, v = constrain_local(rig, iu, lu)
        if v > 1e-6:
            viol[upper] = v
            lu = lu2
    pose.setdefault(upper, {})["r"] = lu
    G = rig.fk(pose)
    if hinge:
        frame = qmul(G[iu][0], rig.rest_local[im][0])
        kw = vnorm(qrot(frame, hinge["axis"]))
        b0 = _perp(qrot(frame, rig.tail_local[im]), kw)  # mid bone direction at hinge angle 0
        lp = _perp(l_new, kw)
        ang = math.atan2(vdot(kw, vcross(b0, lp)), vdot(b0, lp))
        lo, hi = math.radians(hinge.get("min_deg", -180)), math.radians(hinge.get("max_deg", 180))
        ca = min(max(ang, lo), hi)
        if abs(ca - ang) > 1e-9:
            viol[mid] = math.degrees(abs(ca - ang))
        lm = qmul(rig.rest_local[im][0], qaxis(hinge["axis"], ca))
    else:
        cur = vnorm(qrot(G[im][0], rig.tail_local[im]))
        Gm_q = qnormalize(qmul(qbetween(cur, l_new), G[im][0]))
        lm = qnormalize(qmul(qconj(G[iu][0]), Gm_q))
        if respect_constraints:
            lm2, v = constrain_local(rig, im, lm)
            if v > 1e-6:
                viol[mid] = v
                lm = lm2
    pose.setdefault(mid, {})["r"] = lm
    G2 = rig.fk(pose)
    want_end = end_rotation if end_rotation is not None else (G[ie][0] if keep_end_rotation else None)
    if want_end is not None:
        le = qnormalize(qmul(qconj(G2[im][0]), qnormalize(want_end)))
        pose.setdefault(end, {})["r"] = le
        G2 = rig.fk(pose)
    err = vlen(vsub(G2[ie][1], target))
    return {"pose": pose, "reachable": s["reachable"], "reached": err < 1e-6, "error_m": err, "end_position": G2[ie][1], "mid_position": G2[im][1],
            "max_reach": s["max_reach"], "min_reach": s["min_reach"], "constraint_violations": {k: round(v, 6) for k, v in viol.items()}}


def fabrik_chain(points, target, iterations=32, tolerance=1e-5, max_angle_deg=None):
    P = [list(map(float, p)) for p in points]
    if len(P) < 2:
        raise OpError("E_CHAIN", "FABRIK needs at least two joints", "pass the chain positions root -> tip")
    L = [vlen(vsub(P[i + 1], P[i])) for i in range(len(P) - 1)]
    if min(L) < 1e-9:
        raise OpError("E_CHAIN", "zero-length segment", "remove duplicate joints")
    root = list(P[0])
    reach = sum(L)
    dist = vlen(vsub(target, root))
    lim = math.radians(max_angle_deg) if max_angle_deg is not None else None
    if dist > reach:  # unreachable: stretch toward the target
        d = vnorm(vsub(target, root))
        for i in range(len(L)):
            P[i + 1] = vadd(P[i], vscale(d, L[i]))
        return {"positions": P, "iterations": 0, "error_m": vlen(vsub(P[-1], target)), "reachable": False, "reach_m": reach}
    it = 0
    err = vlen(vsub(P[-1], target))
    while it < iterations and err > tolerance:
        it += 1
        P[-1] = list(target)
        for i in range(len(P) - 2, -1, -1):
            d = vnorm(vsub(P[i], P[i + 1]))
            P[i] = vadd(P[i + 1], vscale(d, L[i]))
        P[0] = list(root)
        for i in range(len(P) - 1):
            d = vnorm(vsub(P[i + 1], P[i]))
            if lim is not None and i > 0:
                prev = vnorm(vsub(P[i], P[i - 1]))
                ang = math.acos(max(-1.0, min(1.0, vdot(prev, d))))
                if ang > lim:
                    ax = vcross(prev, d)
                    ax = vnorm(ax) if vlen(ax) > 1e-12 else vnorm(vcross(prev, [0.0, 0.0, 1.0]))
                    d = qrot(qaxis(ax, lim), prev)
            P[i + 1] = vadd(P[i], vscale(d, L[i]))
        err = vlen(vsub(P[-1], target))
    return {"positions": P, "iterations": it, "error_m": err, "reachable": True, "reach_m": reach, "converged": err <= tolerance}


def chain_pose(rig, pose, joints, positions):
    """Rotations that move a joint chain onto solved positions (minimal-arc per bone, root to tip)."""
    pose = {k: dict(v) for k, v in (pose or {}).items()}
    idx = [rig.j(n) for n in joints]
    for k in range(1, len(idx)):
        if rig.parent[idx[k]] != idx[k - 1]:
            raise OpError("E_CHAIN", f"{joints[k - 1]} -> {joints[k]} is not a parent link", "pass consecutive joints root -> tip")
    for k in range(len(idx) - 1):
        G = rig.fk(pose)
        i = idx[k]
        cur = vnorm(vsub(G[idx[k + 1]][1], G[i][1]))
        want = vnorm(vsub(positions[k + 1], positions[k]))
        Gq = qnormalize(qmul(qbetween(cur, want), G[i][0]))
        p = rig.parent[i]
        pose.setdefault(joints[k], {})["r"] = qnormalize(qmul(qconj(G[p][0] if p >= 0 else ID_Q), Gq))
    return pose


def foot_placement_pose(rig, pose, terrain, legs, forward=(0.0, -1.0, 0.0), max_pelvis_drop=0.35, align_feet=True, max_tilt_deg=35.0,
                        pelvis="hips", root_motion_root=None):
    GR.check_terrain(terrain)
    pose = {k: dict(v) for k, v in (pose or {}).items()}
    G = rig.fk(pose)
    rest = rig.fk({})
    plans = []
    for leg in legs:
        it, ish, ift = rig.j(leg["thigh"]), rig.j(leg["shin"]), rig.j(leg["foot"])
        ankle = G[ift][1]
        sole = rest[ift][1][2]  # rest ankle height above the floor (rest skeletons stand on z = 0)
        gz, n, hit = GR.ground(terrain, ankle[0], ankle[1], ankle[2], 0.6)
        target = [ankle[0], ankle[1], gz + sole]
        hip = G[it][1]
        reach = rig.length[it] + rig.length[ish]
        plans.append({"leg": leg, "ankle": ankle, "target": target, "normal": n, "ground_z": gz, "box": hit, "hip": hip, "reach": reach})
    drop = 0.0
    for pl in plans:  # lower the pelvis until every target is within 99.5 % of leg reach
        dz_needed = 0.0
        h, t, r = pl["hip"], pl["target"], pl["reach"] * 0.995
        horiz = math.hypot(t[0] - h[0], t[1] - h[1])
        if horiz < r:
            zmax = math.sqrt(r * r - horiz * horiz)
            if h[2] - t[2] > zmax:
                dz_needed = (h[2] - t[2]) - zmax
        drop = max(drop, dz_needed)
    drop = min(drop, max_pelvis_drop)
    ip = rig.j(pelvis)
    if drop > 0:
        L = rig.local(pose, ip)
        pq = G[rig.parent[ip]][0] if rig.parent[ip] >= 0 else ID_Q
        dl = qrot(qconj(pq), [0.0, 0.0, -drop])
        pose.setdefault(pelvis, {})["t"] = vadd(L[1], dl)
        pose[pelvis].setdefault("r", L[0])
    out = []
    fwd = vnorm(list(forward))
    for pl in plans:
        leg = pl["leg"]
        G = rig.fk(pose)
        knee = G[rig.j(leg["shin"])][1]
        pole = vadd(knee, vscale(fwd, 0.5))
        foot_q = G[rig.j(leg["foot"])][0]
        tilt = 0.0
        if align_feet:
            n = pl["normal"]
            ang = math.acos(max(-1.0, min(1.0, n[2])))
            lim = math.radians(max_tilt_deg)
            nn = n if ang <= lim else vnorm(vadd(vscale([0.0, 0.0, 1.0], math.cos(lim)), vscale(_perp(n, [0.0, 0.0, 1.0]), math.sin(lim))))
            tilt = math.degrees(min(ang, lim))
            foot_q = qnormalize(qmul(qbetween([0.0, 0.0, 1.0], nn), foot_q))
        r = limb_ik(rig, pose, leg["thigh"], leg["shin"], leg["foot"], pl["target"], pole, end_rotation=foot_q)
        pose = r["pose"]
        out.append({"foot": leg["foot"], "ground_z": pl["ground_z"], "on_box": pl["box"], "target": pl["target"], "reached": r["reached"], "error_m": r["error_m"],
                    "tilt_deg": tilt, "constraint_violations": r["constraint_violations"]})
    return {"pose": pose, "pelvis_drop_m": drop, "feet": out, "all_reached": all(f["reached"] for f in out)}


_SK = {"type": "object", "doc": "skeleton (see rig.rest_matrices)"}


@op("ik.two_bone", "K", "Analytic two-bone IK on positions: given root, mid and end joint positions, a target and a pole point, return the solved mid / end positions, reachability (min / max reach) and the bend plane; bone lengths are preserved exactly.",
    params={"root": {"type": "list"}, "mid": {"type": "list"}, "end": {"type": "list"}, "target": {"type": "list"}, "pole": {"type": "list", "default": None}},
    returns={"type": "object", "doc": "{mid, end, reachable, distance, max_reach, min_reach, bend, dir}"},
    validation=["bone lengths preserved to 1e-12", "reachable targets are hit exactly; unreachable ones are approached along the target line"],
    failure_modes=[{"code": "E_CHAIN", "when": "a bone has zero length", "hint": "use distinct joint positions"}])
def two_bone(root, mid, end, target, pole=None):
    return solve_two_bone(root, mid, end, target, pole)


@op("ik.limb", "K", "Skeleton limb IK (arm / leg): rotate an upper -> mid -> end joint chain so the end joint reaches a target, bend plane set by a pole point, hinge constraints honoured exactly (mid rotates only about its hinge axis, clamped to limits), ball limits applied to the upper joint, end-effector orientation kept or set (hand attachment / foot alignment).",
    params={"skeleton": _SK, "pose": {"type": "object", "default": None}, "upper": {"type": "string"}, "mid": {"type": "string"}, "end": {"type": "string"},
            "target": {"type": "list"}, "pole": {"type": "list", "default": None}, "end_rotation": {"type": "list", "default": None, "doc": "world quaternion for the end joint (grip / foot)"},
            "keep_end_rotation": {"type": "boolean", "default": True}, "respect_constraints": {"type": "boolean", "default": True}},
    returns={"type": "object", "doc": "{pose, reachable, reached, error_m, end_position, mid_position, max_reach, min_reach, constraint_violations}"},
    failure_modes=[{"code": "E_CHAIN", "when": "joints are not a parent chain", "hint": "pass three consecutive joints"},
                   {"code": "E_JOINT", "when": "unknown joint", "hint": "use skeleton joint names"}])
def limb(skeleton, upper, mid, end, target, pose=None, pole=None, end_rotation=None, keep_end_rotation=True, respect_constraints=True):
    return limb_ik(Rig(skeleton), pose, upper, mid, end, target, pole, end_rotation, keep_end_rotation, respect_constraints)


@op("ik.fabrik", "K", "FABRIK multi-joint IK: solve a joint chain (spine, tail, tentacle, finger) toward a target with optional per-joint bend limits; with a skeleton and joint names it returns the pose that realises the solved positions.",
    params={"points": {"type": "list", "default": None, "doc": "chain positions root -> tip (or use skeleton + joints)"}, "target": {"type": "list"},
            "skeleton": {"type": "object", "default": None}, "joints": {"type": "list", "default": None}, "pose": {"type": "object", "default": None},
            "iterations": {"type": "integer", "min": 1, "max": 1000, "default": 32}, "tolerance": {"type": "number", "min": 1e-9, "max": 0.1, "default": 1e-5},
            "max_angle_deg": {"type": "number", "default": None, "doc": "maximum bend between consecutive segments"}},
    returns={"type": "object", "doc": "{positions, iterations, error_m, reachable, converged, reach_m, pose?}"},
    failure_modes=[{"code": "E_CHAIN", "when": "fewer than two joints or zero-length segments", "hint": "pass a valid chain"}])
def fabrik(target, points=None, skeleton=None, joints=None, pose=None, iterations=32, tolerance=1e-5, max_angle_deg=None):
    if skeleton is not None:
        rig = Rig(skeleton)
        G = rig.fk(pose or {})
        if not joints or len(joints) < 2:
            raise OpError("E_CHAIN", "pass at least two joint names", "joints root -> tip")
        tip = rig.j(joints[-1])
        pts = [G[rig.j(n)][1] for n in joints[:-1]] + [G[tip][1]]
        pts.append(tapply(G[tip], rig.tail_local[tip]))
        r = fabrik_chain(pts, target, iterations, tolerance, max_angle_deg)
        r["pose"] = chain_pose(rig, pose, joints, r["positions"])
        return r
    if points is None:
        raise OpError("E_CHAIN", "pass points or skeleton + joints", "give chain positions")
    return fabrik_chain(points, target, iterations, tolerance, max_angle_deg)


@op("ik.foot_placement", "K", "Foot placement with terrain adaptation: project each foot onto the ground (plane, heightfield or box steps), lower the pelvis when a foot cannot reach, solve leg IK with knee poles along the facing direction and tilt feet to the ground normal (clamped).",
    params={"skeleton": _SK, "pose": {"type": "object", "default": None}, "terrain": {"type": "object", "doc": "{base: plane|heightfield, boxes: [...]}"},
            "legs": {"type": "list", "doc": "[{thigh, shin, foot}]"}, "forward": {"type": "list", "default": [0.0, -1.0, 0.0]},
            "max_pelvis_drop": {"type": "number", "min": 0.0, "max": 1.0, "default": 0.35}, "align_feet": {"type": "boolean", "default": True},
            "max_tilt_deg": {"type": "number", "min": 0.0, "max": 80.0, "default": 35.0}, "pelvis": {"type": "string", "default": "hips"}},
    returns={"type": "object", "doc": "{pose, pelvis_drop_m, feet: [{foot, ground_z, on_box, target, reached, error_m, tilt_deg}], all_reached}"},
    failure_modes=[{"code": "E_TERRAIN", "when": "terrain malformed", "hint": "pass {base, boxes}"}])
def foot_placement(skeleton, terrain, legs, pose=None, forward=(0.0, -1.0, 0.0), max_pelvis_drop=0.35, align_feet=True, max_tilt_deg=35.0, pelvis="hips"):
    return foot_placement_pose(Rig(skeleton), pose, terrain, legs, forward, max_pelvis_drop, align_feet, max_tilt_deg, pelvis)
