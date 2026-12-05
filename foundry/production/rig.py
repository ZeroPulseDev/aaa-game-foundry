"""Skeletal engineering core: quaternion / rigid-transform math, rest-pose matrices, forward kinematics, joint
constraints, skin-weight validation and normalisation, linear blend skinning and equipment sockets.

Conventions (shared by the JS port in runtime/threejs/foundry-character.mjs and documented in
docs/agents/architecture.md):
  * right-handed, z up, metres; characters face -Y with their left side on +X (glTF conversion maps this to the glTF
    convention: +Y up, facing +Z, left on +X);
  * quaternions are [x, y, z, w]; transforms are rigid (rotation quaternion q, translation t), no scale;
  * a joint's rest orientation is its *global* rest rotation ``rest_rotation`` (default identity = "world_aligned");
    rest local transforms are derived from heads and rest rotations;
  * pose rotations / translations are *local, absolute* (as in glTF): ``pose = {joint: {"r": q, "t": [x, y, z]}}``;
    joints missing from the pose keep their rest local transform;
  * skinning matrix S_j = G_j * inverse(G_rest_j); v' = sum_j w_j S_j v (linear blend skinning).
Pure scalar Python in a fixed operation order (no numpy) so the JS port reproduces results to ~1e-12.
"""
from __future__ import annotations

import math

from ..modeling.registry import OpError, op
from .character import validate_skeleton_dict

ID_Q = [0.0, 0.0, 0.0, 1.0]


# ------------------------------------------------------------------------------------------------ vectors
def vadd(a, b):
    return [a[0] + b[0], a[1] + b[1], a[2] + b[2]]


def vsub(a, b):
    return [a[0] - b[0], a[1] - b[1], a[2] - b[2]]


def vscale(a, s):
    return [a[0] * s, a[1] * s, a[2] * s]


def vdot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def vcross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def vlen(a):
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def vnorm(a):
    n = vlen(a)
    return [0.0, 0.0, 0.0] if n < 1e-12 else [a[0] / n, a[1] / n, a[2] / n]


def vlerp(a, b, t):
    return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t]


# -------------------------------------------------------------------------------------------- quaternions
def qmul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return [aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw,
            aw * bw - ax * bx - ay * by - az * bz]


def qconj(q):
    return [-q[0], -q[1], -q[2], q[3]]


def qnormalize(q):
    n = math.sqrt(q[0] * q[0] + q[1] * q[1] + q[2] * q[2] + q[3] * q[3])
    if n < 1e-12:
        return list(ID_Q)
    return [q[0] / n, q[1] / n, q[2] / n, q[3] / n]


def qrot(q, v):
    x, y, z, w = q
    tx = 2.0 * (y * v[2] - z * v[1])
    ty = 2.0 * (z * v[0] - x * v[2])
    tz = 2.0 * (x * v[1] - y * v[0])
    return [v[0] + w * tx + (y * tz - z * ty), v[1] + w * ty + (z * tx - x * tz), v[2] + w * tz + (x * ty - y * tx)]


def qaxis(axis, angle):
    a = vnorm(axis)
    s = math.sin(angle * 0.5)
    return [a[0] * s, a[1] * s, a[2] * s, math.cos(angle * 0.5)]


def qdot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2] + a[3] * b[3]


def _ortho(u):
    a = [1.0, 0.0, 0.0] if abs(u[0]) < 0.9 else [0.0, 1.0, 0.0]
    return vnorm(vcross(u, a))


def qbetween(u, v):
    """Shortest-arc rotation taking direction u to direction v."""
    a, b = vnorm(u), vnorm(v)
    d = vdot(a, b)
    if d > 1.0 - 1e-12:
        return list(ID_Q)
    if d < -1.0 + 1e-12:
        return qaxis(_ortho(a), math.pi)
    c = vcross(a, b)
    return qnormalize([c[0], c[1], c[2], 1.0 + d])


def qslerp(a, b, t):
    d = qdot(a, b)
    if d < 0.0:
        b, d = [-b[0], -b[1], -b[2], -b[3]], -d
    if d > 0.9995:
        return qnormalize([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t, a[3] + (b[3] - a[3]) * t])
    th = math.acos(d)
    s = math.sin(th)
    wa, wb = math.sin((1.0 - t) * th) / s, math.sin(t * th) / s
    return [a[0] * wa + b[0] * wb, a[1] * wa + b[1] * wb, a[2] * wa + b[2] * wb, a[3] * wa + b[3] * wb]


def qangle(q):
    """Rotation angle (rad, 0..pi) of a unit quaternion."""
    return 2.0 * math.acos(min(1.0, abs(q[3])))


def swing_twist(q, axis):
    """Decompose q = swing * twist with twist about the unit ``axis``; returns (swing, twist, twist_angle)."""
    p = vdot([q[0], q[1], q[2]], axis)
    tw = [axis[0] * p, axis[1] * p, axis[2] * p, q[3]]
    n = math.sqrt(tw[0] * tw[0] + tw[1] * tw[1] + tw[2] * tw[2] + tw[3] * tw[3])
    if n < 1e-12:
        tw = list(ID_Q)
    else:
        tw = [tw[0] / n, tw[1] / n, tw[2] / n, tw[3] / n]
    if tw[3] < 0.0:
        tw = [-tw[0], -tw[1], -tw[2], -tw[3]]
    ang = 2.0 * math.atan2(vdot([tw[0], tw[1], tw[2]], axis), tw[3])
    return qmul(q, qconj(tw)), tw, ang


# ---------------------------------------------------------------------------------------------- transforms
def tmul(a, b):
    """(qa, ta) * (qb, tb): apply b then a."""
    return (qmul(a[0], b[0]), vadd(qrot(a[0], b[1]), a[1]))


def tinv(a):
    qi = qconj(a[0])
    return (qi, vscale(qrot(qi, a[1]), -1.0))


def tapply(a, p):
    return vadd(qrot(a[0], p), a[1])


def tmatrix(a):
    """Column-major 4x4 matrix (glTF layout) of a rigid transform."""
    x, y, z, w = a[0]
    t = a[1]
    return [1 - 2 * (y * y + z * z), 2 * (x * y + z * w), 2 * (x * z - y * w), 0.0,
            2 * (x * y - z * w), 1 - 2 * (x * x + z * z), 2 * (y * z + x * w), 0.0,
            2 * (x * z + y * w), 2 * (y * z - x * w), 1 - 2 * (x * x + y * y), 0.0,
            t[0], t[1], t[2], 1.0]


def matmul4(a, b):
    """Column-major 4x4 product a * b."""
    return [sum(a[r + 4 * k] * b[k + 4 * c] for k in range(4)) for c in range(4) for r in range(4)]


# ------------------------------------------------------------------------------------------------ skeleton
class Rig:
    """A validated skeleton prepared for evaluation: topological order, rest local / global transforms."""

    def __init__(self, sk):
        if not isinstance(sk, dict) or not sk.get("joints"):
            raise OpError("E_SCHEMA", "skeleton has no joints", "pass {'joints': [{'name', 'parent', 'head', 'tail'}]}")
        hand = sk.get("handedness", "right")
        if hand != "right":
            raise OpError("E_COORDINATES", f"handedness {hand!r} unsupported", "convert the skeleton to a right-handed frame (mirror one axis) first")
        up = sk.get("up", "z")
        if up not in ("z", "y"):
            raise OpError("E_COORDINATES", f"up axis {up!r} unsupported", "use 'z' (Foundry) or 'y' (glTF / three.js); other frames must be converted first")
        conv = (lambda p: [float(p[0]), -float(p[2]), float(p[1])]) if up == "y" else (lambda p: [float(p[0]), float(p[1]), float(p[2])])
        qconv = (lambda q: qnormalize([float(q[0]), -float(q[2]), float(q[1]), float(q[3])])) if up == "y" else (lambda q: qnormalize([float(c) for c in q]))
        J = [dict(j, head=conv(j["head"]), tail=conv(j["tail"]), **({"rest_rotation": qconv(j["rest_rotation"])} if j.get("rest_rotation") else {}))
             for j in sk["joints"]]
        v = validate_skeleton_dict(dict(sk, joints=J))
        if not v["valid"]:
            e = v["errors"][0]
            raise OpError("E_SKELETON", f"skeleton invalid: {e['message']}", e["hint"])
        self.sk, self.up, self.joints = sk, up, J
        self.names = [j["name"] for j in J]
        self.index = {n: i for i, n in enumerate(self.names)}
        self.parent = [self.index[j["parent"]] if j.get("parent") else -1 for j in J]
        self.children = [[] for _ in J]
        for i, p in enumerate(self.parent):
            if p >= 0:
                self.children[p].append(i)
        order, seen = [], set()

        def visit(i):
            if i in seen:
                return
            if self.parent[i] >= 0:
                visit(self.parent[i])
            seen.add(i)
            order.append(i)
        for i in range(len(J)):
            visit(i)
        self.order = order
        self.head = [j["head"] for j in J]
        self.tail = [j["tail"] for j in J]
        self.rest_q = [j.get("rest_rotation") or list(ID_Q) for j in J]
        self.rest_global = [(self.rest_q[i], self.head[i]) for i in range(len(J))]
        self.rest_local = []
        for i in range(len(J)):
            p = self.parent[i]
            self.rest_local.append(self.rest_global[i] if p < 0 else tmul(tinv(self.rest_global[p]), self.rest_global[i]))
        self.tail_local = [qrot(qconj(self.rest_q[i]), vsub(self.tail[i], self.head[i])) for i in range(len(J))]
        self.length = [vlen(vsub(self.tail[i], self.head[i])) for i in range(len(J))]
        self.root = self.parent.index(-1)
        self.constraints = {j["name"]: j["constraint"] for j in J if j.get("constraint")}

    def j(self, name):
        if name not in self.index:
            raise OpError("E_JOINT", f"unknown joint {name!r}", f"use one of {self.names[:12]}{'...' if len(self.names) > 12 else ''}")
        return self.index[name]

    def subtree(self, name):
        out, stack = [], [self.j(name)]
        while stack:
            i = stack.pop()
            out.append(self.names[i])
            stack += self.children[i]
        return sorted(out, key=lambda n: self.index[n])

    def local(self, pose, i):
        rq, rt = self.rest_local[i]
        e = (pose or {}).get(self.names[i])
        if not e:
            return (rq, rt)
        return (qnormalize(e["r"]) if e.get("r") is not None else rq, [float(c) for c in e["t"]] if e.get("t") is not None else rt)

    def fk(self, pose=None):
        G = [None] * len(self.names)
        for i in self.order:
            L = self.local(pose, i)
            G[i] = L if self.parent[i] < 0 else tmul(G[self.parent[i]], L)
        return G

    def rest_pose(self):
        return {n: {"r": list(self.rest_local[i][0]), "t": list(self.rest_local[i][1])} for i, n in enumerate(self.names)}

    def pose_from_globals(self, Gq, root_t=None):
        """Local pose from global rotations (list indexed by joint; None = keep rest-relative)."""
        pose = {}
        for i in self.order:
            p = self.parent[i]
            q = Gq[i]
            if p < 0:
                pose[self.names[i]] = {"r": q, "t": list(root_t if root_t is not None else self.rest_local[i][1])}
            else:
                pose[self.names[i]] = {"r": qnormalize(qmul(qconj(Gq[p]), q)), "t": list(self.rest_local[i][1])}
        return pose


def _rig(skeleton):
    return skeleton if isinstance(skeleton, Rig) else Rig(skeleton)


def skin_transforms(rig, G):
    return [tmul(G[i], tinv(rig.rest_global[i])) for i in range(len(G))]


def lbs(rig, mesh, pose):
    G = rig.fk(pose)
    S = skin_transforms(rig, G)
    out, nrm = [], []
    has_n = bool(mesh.get("normals"))
    for vi, p in enumerate(mesh["positions"]):
        x = y = z = 0.0
        nx = ny = nz = 0.0
        for jj, w in zip(mesh["joints"][vi], mesh["weights"][vi]):
            if w == 0.0:
                continue
            q = qrot(S[jj][0], p)
            x += w * (q[0] + S[jj][1][0])
            y += w * (q[1] + S[jj][1][1])
            z += w * (q[2] + S[jj][1][2])
            if has_n:
                n = qrot(S[jj][0], mesh["normals"][vi])
                nx += w * n[0]
                ny += w * n[1]
                nz += w * n[2]
        out.append([x, y, z])
        if has_n:
            nrm.append(vnorm([nx, ny, nz]))
    return out, nrm, G


# ---------------------------------------------------------------------------------------------- constraints
def constrain_local(rig, i, q_local):
    """Clamp a local rotation to the joint's constraint; returns (q, violation_deg)."""
    c = rig.constraints.get(rig.names[i])
    if not c:
        return q_local, 0.0
    r0 = rig.rest_local[i][0]
    d = qnormalize(qmul(qconj(r0), q_local))  # rotation relative to rest, in the rest local frame
    if d[3] < 0:
        d = [-d[0], -d[1], -d[2], -d[3]]
    kind = c.get("type")
    if kind == "hinge":
        ax = vnorm(c["axis"])
        swing, _, ang = swing_twist(d, ax)
        lo, hi = math.radians(c.get("min_deg", -180)), math.radians(c.get("max_deg", 180))
        ca = min(max(ang, lo), hi)
        viol = math.degrees(qangle(swing)) + math.degrees(abs(ang - ca))
        return qmul(r0, qaxis(ax, ca)), viol
    if kind == "ball":
        tax = vnorm(c.get("twist_axis") or rig.tail_local[i])
        swing, tw, ang = swing_twist(d, tax)
        smax, tmax = math.radians(c.get("swing_deg", 180)), math.radians(c.get("twist_deg", 180))
        sa = qangle(swing)
        viol = 0.0
        if sa > smax:
            viol += math.degrees(sa - smax)
            swing = qslerp(ID_Q, swing, smax / sa)
        ca = min(max(ang, -tmax), tmax)
        viol += math.degrees(abs(ang - ca))
        return qmul(r0, qmul(swing, qaxis(tax, ca))), viol
    raise OpError("E_CONSTRAINT", f"{rig.names[i]}: unknown constraint type {kind!r}", "use 'hinge' {axis, min_deg, max_deg} or 'ball' {swing_deg, twist_deg, twist_axis}")


def apply_constraints_pose(rig, pose):
    out, viol = {}, {}
    for i, n in enumerate(rig.names):
        L = rig.local(pose, i)
        q, v = constrain_local(rig, i, L[0])
        out[n] = {"r": q, "t": L[1]}
        if v > 1e-6:
            viol[n] = v
    return out, viol


# ---------------------------------------------------------------------------------------------- skin weights
def _seg_dist(p, a, b):
    ab = vsub(b, a)
    L2 = vdot(ab, ab)
    t = 0.0 if L2 < 1e-18 else min(1.0, max(0.0, vdot(vsub(p, a), ab) / L2))
    return vlen(vsub(p, vadd(a, vscale(ab, t))))


def weights_report(rig, mesh, max_influences=4, tol=1e-3, distant_factor=None):
    P, Jn, W = mesh.get("positions"), mesh.get("joints"), mesh.get("weights")
    if not (isinstance(P, list) and isinstance(Jn, list) and isinstance(W, list)):
        raise OpError("E_SCHEMA", "mesh needs positions, joints and weights lists", "pass {'positions', 'joints', 'weights'} (one influence list per vertex)")
    err, warn = [], []

    def add(lst, code, msg, hint, verts):
        lst.append({"code": code, "message": msg, "hint": hint, "count": len(verts), "vertices": verts[:10]})
    if not (len(P) == len(Jn) == len(W)):
        add(err, "E_COUNT", f"{len(P)} positions, {len(Jn)} joint lists, {len(W)} weight lists", "give one influence list per vertex", [])
        return {"valid": False, "errors": err, "warnings": warn, "vertices": len(P)}
    nj = len(rig.names)
    bad = {k: [] for k in ("len", "idx", "neg", "nan", "zero", "sum", "many", "dup", "tiny", "far")}
    used = set()
    for v, (js, ws) in enumerate(zip(Jn, W)):
        if len(js) != len(ws):
            bad["len"].append(v)
            continue
        if any(not isinstance(w, (int, float)) or w != w or w in (float("inf"), float("-inf")) for w in ws):
            bad["nan"].append(v)
            continue
        if any(not isinstance(j, int) or j < 0 or j >= nj for j, w in zip(js, ws) if w != 0):
            bad["idx"].append(v)
            continue
        if any(w < 0 for w in ws):
            bad["neg"].append(v)
        nz = [(j, w) for j, w in zip(js, ws) if w != 0]
        s = sum(w for _, w in nz)
        if not nz or s <= 0:
            bad["zero"].append(v)
            continue
        if abs(s - 1.0) > tol:
            bad["sum"].append(v)
        if len(nz) > max_influences:
            bad["many"].append(v)
        if len({j for j, _ in nz}) != len(nz):
            bad["dup"].append(v)
        if any(0 < w < 1e-4 for _, w in nz):
            bad["tiny"].append(v)
        for j, w in nz:
            used.add(j)
            if distant_factor and w > 0.05:
                if _seg_dist(P[v], rig.head[j], rig.tail[j]) > distant_factor * max(rig.length[j], 0.05):
                    bad["far"].append(v)
                    break
    E = [("len", "E_COUNT", "joint and weight lists differ in length", "pair every joint index with a weight"),
         ("nan", "E_NAN", "non-finite weights", "replace NaN / inf weights"),
         ("idx", "E_JOINT_INDEX", "influence references a joint index outside the skeleton", f"use indices 0..{nj - 1}"),
         ("neg", "E_NEGATIVE_WEIGHT", "negative weights", "clamp weights to >= 0 and renormalise (rig.normalize_weights)"),
         ("zero", "E_ZERO_WEIGHT", "vertices with no influence", "assign the nearest bone (rig.normalize_weights repairs this)"),
         ("sum", "E_UNNORMALIZED", f"weights do not sum to 1 (tol {tol})", "run rig.normalize_weights"),
         ("many", "E_TOO_MANY_INFLUENCES", f"more than {max_influences} non-zero influences", "keep the strongest influences (rig.normalize_weights)"),
         ("dup", "E_DUPLICATE_INFLUENCE", "the same joint appears twice in one vertex", "merge duplicate influences")]
    for k, code, msg, hint in E:
        if bad[k]:
            add(err, code, msg, hint, bad[k])
    if bad["tiny"]:
        add(warn, "W_TINY_WEIGHT", "influences below 1e-4", "prune tiny weights (they cost bandwidth and add noise)", bad["tiny"])
    if bad["far"]:
        add(warn, "W_DISTANT_INFLUENCE", f"vertices weighted to bones farther than {distant_factor} x bone length", "check for mis-assigned weights", bad["far"])
    unused = [rig.names[j] for j in range(nj) if j not in used]
    return {"valid": not err, "errors": err, "warnings": warn, "vertices": len(P), "unused_joints": unused,
            "max_influences_found": max((sum(1 for w in ws if w != 0) for ws in W), default=0)}


def normalize_weights_mesh(rig, mesh, max_influences=4, prune_below=1e-4):
    P, Jn, W = mesh["positions"], mesh["joints"], mesh["weights"]
    oj, ow, repaired, pruned = [], [], [], 0
    nj = len(rig.names)
    for v, (js, ws) in enumerate(zip(Jn, W)):
        acc = {}
        for j, w in zip(js, ws):
            if isinstance(j, int) and 0 <= j < nj and isinstance(w, (int, float)) and w == w and w > 0:
                acc[j] = acc.get(j, 0.0) + float(w)
        items = sorted(acc.items(), key=lambda kv: (-kv[1], kv[0]))
        keep = [(j, w) for j, w in items if w >= prune_below][:max_influences]
        pruned += len(items) - len(keep)
        if not keep:
            d = [(_seg_dist(P[v], rig.head[j], rig.tail[j]), j) for j in range(nj)]
            keep = [(min(d)[1], 1.0)]
            repaired.append(v)
        s = sum(w for _, w in keep)
        keep = [(j, w / s) for j, w in keep]
        while len(keep) < max_influences:
            keep.append((0, 0.0))
        oj.append([j for j, _ in keep])
        ow.append([w for _, w in keep])
    return {"joints": oj, "weights": ow, "repaired_vertices": repaired, "pruned_influences": pruned}


# ---------------------------------------------------------------------------------------------- sockets
def socket_world(rig, G, sock):
    i = rig.j(sock["joint"])
    local = (qnormalize(sock.get("rotation") or ID_Q), [float(c) for c in sock.get("offset", [0, 0, 0])])
    return tmul(G[i], local)


def _pose_arg(pose):
    if pose is None:
        return {}
    if not isinstance(pose, dict):
        raise OpError("E_POSE", "pose must be {joint: {r: [x,y,z,w], t: [x,y,z]}}", "pass local absolute joint rotations")
    for n, e in pose.items():
        if not isinstance(e, dict) or (e.get("r") is not None and len(e["r"]) != 4) or (e.get("t") is not None and len(e["t"]) != 3):
            raise OpError("E_POSE", f"pose entry {n!r} malformed", "use {'r': [x, y, z, w], 't': [x, y, z]}")
    return pose


# ------------------------------------------------------------------------------------------------------ ops
_SK = {"type": "object", "doc": "skeleton {name, up: z|y, handedness: right, joints: [{name, parent, head, tail, rest_rotation?, constraint?}]}"}
_POSE = {"type": "object", "default": None, "doc": "{joint: {r: [x,y,z,w] local absolute, t: [x,y,z] local}}; missing joints keep rest"}


@op("rig.rest_matrices", "R", "Rest-pose evaluation of a skeleton: local and global rest transforms, column-major 4x4 rest matrices and inverse bind matrices (with the IBM * global = identity residual), topological order, bone lengths.",
    params={"skeleton": _SK},
    returns={"type": "object", "doc": "{order, joints: [{name, parent, local: {r, t}, global_matrix, inverse_bind_matrix, length}], max_ibm_residual}"},
    validation=["inverse_bind_matrix * global_matrix = identity within 1e-9"],
    failure_modes=[{"code": "E_SKELETON", "when": "the skeleton fails rig.validate_skeleton", "hint": "fix the reported joint"},
                   {"code": "E_COORDINATES", "when": "unsupported up axis or left-handed frame", "hint": "convert to z-up (or y-up) right-handed"}])
def rest_matrices(skeleton):
    rig = _rig(skeleton)
    out, worst = [], 0.0
    for i, n in enumerate(rig.names):
        g = tmatrix(rig.rest_global[i])
        ib = tmatrix(tinv(rig.rest_global[i]))
        prod = matmul4(ib, g)
        worst = max(worst, max(abs(prod[k] - (1.0 if k % 5 == 0 else 0.0)) for k in range(16)))
        out.append({"name": n, "parent": rig.names[rig.parent[i]] if rig.parent[i] >= 0 else None, "local": {"r": rig.rest_local[i][0], "t": rig.rest_local[i][1]},
                    "global_matrix": g, "inverse_bind_matrix": ib, "length": rig.length[i]})
    return {"order": [rig.names[i] for i in rig.order], "joints": out, "max_ibm_residual": worst, "conventions": "z-up, right-handed, metres, quaternion [x,y,z,w]"}


@op("rig.forward_kinematics", "R", "Hierarchical pose evaluation (forward kinematics): local absolute joint rotations / translations -> global joint transforms, head / tail positions and equipment-socket transforms.",
    params={"skeleton": _SK, "pose": _POSE, "sockets": {"type": "list", "default": [], "doc": "[{name, joint, offset, rotation}] (local to the joint)"}},
    returns={"type": "object", "doc": "{joints: {name: {r, t, head, tail}}, sockets: {name: {r, t, matrix}}}"},
    validation=["rest pose reproduces rest heads / tails", "child heads stay at constant distance from parent heads"],
    failure_modes=[{"code": "E_POSE", "when": "a pose entry is malformed", "hint": "use {r: [x,y,z,w], t: [x,y,z]}"},
                   {"code": "E_JOINT", "when": "a socket names an unknown joint", "hint": "use a skeleton joint"}])
def forward_kinematics(skeleton, pose=None, sockets=()):
    rig = _rig(skeleton)
    G = rig.fk(_pose_arg(pose))
    joints = {n: {"r": G[i][0], "t": G[i][1], "head": G[i][1], "tail": tapply(G[i], rig.tail_local[i])} for i, n in enumerate(rig.names)}
    socks = {}
    for s in sockets or ():
        w = socket_world(rig, G, s)
        socks[s["name"]] = {"r": w[0], "t": w[1], "matrix": tmatrix(w)}
    return {"joints": joints, "sockets": socks}


@op("rig.apply_constraints", "R", "Clamp a pose to the skeleton's joint constraints (hinge: rotation about one axis within [min, max]; ball: swing cone and twist limits about the bone axis) and report violations in degrees.",
    params={"skeleton": _SK, "pose": _POSE},
    returns={"type": "object", "doc": "{pose, violations: {joint: degrees}, constrained_joints}"},
    failure_modes=[{"code": "E_CONSTRAINT", "when": "unknown constraint type", "hint": "use hinge or ball"}])
def apply_constraints(skeleton, pose=None):
    rig = _rig(skeleton)
    p, viol = apply_constraints_pose(rig, _pose_arg(pose))
    return {"pose": p, "violations": {k: round(v, 6) for k, v in viol.items()}, "constrained_joints": sorted(rig.constraints)}


@op("rig.skin_weights_validate", "R", "Detect invalid skin influences: count mismatches, out-of-range joint indices, negative / non-finite / zero / unnormalised weights, too many influences, duplicates, tiny weights, vertices weighted to distant bones, unused joints.",
    params={"skeleton": _SK, "mesh": {"type": "object", "doc": "{positions, joints: [[j...]], weights: [[w...]]}"},
            "max_influences": {"type": "integer", "min": 1, "max": 8, "default": 4}, "tolerance": {"type": "number", "min": 1e-9, "max": 0.1, "default": 1e-3},
            "distant_factor": {"type": "number", "default": None, "doc": "warn when a vertex is farther than factor x bone length from an influencing bone"}},
    returns={"type": "object", "doc": "{valid, errors: [{code, message, hint, count, vertices}], warnings, unused_joints, max_influences_found}"},
    failure_modes=[{"code": "E_SCHEMA", "when": "mesh lists missing", "hint": "pass positions, joints and weights"}])
def skin_weights_validate(skeleton, mesh, max_influences=4, tolerance=1e-3, distant_factor=None):
    return weights_report(_rig(skeleton), mesh, max_influences, tolerance, distant_factor)


@op("rig.normalize_weights", "R", "Repair skin weights: drop invalid / negative / tiny influences, merge duplicates, keep the strongest max_influences, renormalise to 1, assign the nearest bone to vertices with no influence; output padded fixed-width lists.",
    params={"skeleton": _SK, "mesh": {"type": "object"}, "max_influences": {"type": "integer", "min": 1, "max": 8, "default": 4},
            "prune_below": {"type": "number", "min": 0.0, "max": 0.5, "default": 1e-4}},
    returns={"type": "object", "doc": "{joints, weights, repaired_vertices, pruned_influences, report}"},
    validation=["output passes rig.skin_weights_validate"])
def normalize_weights(skeleton, mesh, max_influences=4, prune_below=1e-4):
    rig = _rig(skeleton)
    out = normalize_weights_mesh(rig, mesh, max_influences, prune_below)
    rep = weights_report(rig, dict(mesh, joints=out["joints"], weights=out["weights"]), max_influences)
    return dict(out, report={"valid": rep["valid"], "errors": rep["errors"]})


@op("rig.skin_mesh", "R", "Linear blend skinning: deform mesh vertices (and normals) by a pose using S_j = G_j * inverse(G_rest_j); returns deformed positions and displacement statistics.",
    params={"skeleton": _SK, "mesh": {"type": "object", "doc": "{positions, normals?, joints, weights} in skeleton space (rest pose)"}, "pose": _POSE,
            "validate": {"type": "boolean", "default": True}},
    returns={"type": "object", "doc": "{positions, normals, max_displacement_m, moved_vertices}"},
    validation=["rest pose leaves vertices unchanged", "a vertex weighted 1.0 to a joint moves rigidly with it"],
    failure_modes=[{"code": "E_WEIGHTS", "when": "weights fail rig.skin_weights_validate", "hint": "run rig.normalize_weights"}])
def skin_mesh(skeleton, mesh, pose=None, validate=True):
    rig = _rig(skeleton)
    if validate:
        rep = weights_report(rig, mesh)
        if not rep["valid"]:
            e = rep["errors"][0]
            raise OpError("E_WEIGHTS", f"{e['code']}: {e['message']} ({e['count']} vertices)", e["hint"])
    P, N, _ = lbs(rig, mesh, _pose_arg(pose))
    d = [vlen(vsub(a, b)) for a, b in zip(P, mesh["positions"])]
    return {"positions": P, "normals": N, "max_displacement_m": max(d) if d else 0.0, "moved_vertices": sum(1 for x in d if x > 1e-9)}
