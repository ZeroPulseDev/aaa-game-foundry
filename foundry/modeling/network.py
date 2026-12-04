"""Lane C surface-patch networks: several B-spline patches joined along shared edges in both
parameter directions (not only end to end along u), with caps, closed construction and a
watertight tessellation.

* ``network.build``      declare patches + joins (patch edge <-> patch edge), detect orientation,
                         snap shared control rows (exact G0), check closedness.
* ``network.cap``        crown / end cap: a 4-sided patch whose boundary rows ARE the four given
                         patch edges (discrete Coons on the control nets, optional exact crown point).
* ``network.enforce_g1`` G1 per join by aligning the first interior control rows (nurbs.align_g1),
                         blended out toward corners where three or more patches meet; the normal
                         jump is measured on every join, never assumed.
* ``network.tessellate`` shared-edge sampling (one parameter sampling per chain of joined edges,
                         curvature-aware), optional openings per patch group (a group of patches
                         joined along u becomes one composite so a trim may span their seams),
                         welded into one watertight mesh.
* ``network.measure``    gaps, normal jumps, boundary loops, Euler characteristic.

Continuity statements are measurements of the evaluated patches. G2 / Class-A is not claimed.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from .mesh import PolyMesh
from .nurbs import BSplineSurface, CompositeSurface, adaptive_params, align_g1
from .registry import OpError, op

EDGES = ("u0", "u1", "v0", "v1")


def _edge_rows(P, e):
    """(boundary row, first interior row) of a control net along edge e."""
    if e == "u0":
        return P[0], P[1]
    if e == "u1":
        return P[-1], P[-2]
    if e == "v0":
        return P[:, 0], P[:, 1]
    if e == "v1":
        return P[:, -1], P[:, -2]
    raise OpError("E_PARAM", f"edge must be one of {EDGES}, got {e!r}")


def _set_edge_row(P, e, row):
    if e == "u0":
        P[0] = row
    elif e == "u1":
        P[-1] = row
    elif e == "v0":
        P[:, 0] = row
    else:
        P[:, -1] = row


def _edge_dir(e):
    """Parameter direction that runs ALONG edge e."""
    return "v" if e in ("u0", "u1") else "u"


def _edge_knots(s, e):
    return s.V if e in ("u0", "u1") else s.U


def _edge_points(s, e, t):
    t = np.asarray(t, float)
    c = np.zeros_like(t) if e in ("u0", "v0") else np.ones_like(t)
    uv = np.stack([c, t], 1) if e in ("u0", "u1") else np.stack([t, c], 1)
    return s.points(uv), uv


def _normals(s, uv):
    from .trim import frame
    return frame(s, uv)[3]


@dataclass
class PatchNetwork:
    patches: dict
    joins: list
    open_edges: list = field(default_factory=list)
    meta: dict = field(default_factory=dict)

    @property
    def closed(self) -> bool:
        return not self.open_edges

    def copy(self):
        return PatchNetwork({k: v.copy() for k, v in self.patches.items()}, [dict(j) for j in self.joins], list(self.open_edges), dict(self.meta))


def _join_report(net, j, samples=41):
    a, b = net.patches[j["a"]], net.patches[j["b"]]
    t = np.linspace(0, 1, samples)
    Pa, uva = _edge_points(a, j["a_edge"], t)
    Pb, uvb = _edge_points(b, j["b_edge"], 1 - t if j["reversed"] else t)
    na, nb = _normals(a, uva), _normals(b, uvb)
    ang = np.degrees(np.arccos(np.clip(np.abs((na * nb).sum(1)), -1, 1)))
    inner = ang[3:-3] if len(ang) > 8 else ang
    return {"join": f"{j['a']}.{j['a_edge']}-{j['b']}.{j['b_edge']}", "continuity": j.get("continuity", "G0"),
            "gap_max_m": float(np.linalg.norm(Pa - Pb, axis=1).max()),
            "normal_jump_max_deg": round(float(ang.max()), 4), "normal_jump_p95_deg": round(float(np.percentile(ang, 95)), 4),
            "normal_jump_interior_max_deg": round(float(inner.max()), 4),
            "note": "measured on the evaluated patches; interior excludes 3 samples at each end (corners)"}


@op("network.build", "C", "Declare a surface-patch network: patches joined edge to edge in any parameter direction; orientation detected, shared control rows snapped (exact G0), closedness checked.",
    params={"patches": {"type": "list", "min_items": 1, "doc": "list of surfaces (BSplineSurface), names taken from .name (must be unique)"},
            "joins": {"type": "list", "doc": "[{a, a_edge, b, b_edge, continuity: G0|G1}] with edges u0|u1|v0|v1"},
            "open_edges": {"type": "list", "default": [], "doc": "[[patch, edge]] boundary edges that are intentionally open"},
            "snap": {"type": "boolean", "default": True, "doc": "average each shared control row (needs equal control counts and knots)"},
            "tol": {"type": "number", "min": 0, "max": 0.05, "default": 0.002, "doc": "largest edge gap accepted before snapping (m)"}},
    returns={"type": "any", "doc": "PatchNetwork; meta.joins has gap and normal jump per join; meta.unmatched_edges lists edges neither joined nor declared open"},
    failure_modes=[{"code": "E_NETWORK", "when": "a join's edges are farther apart than tol, or an edge is neither joined nor declared open", "hint": "build patches from shared boundary curves; declare intended boundaries in open_edges"},
                   {"code": "E_COMPAT", "when": "snap needs equal control counts / knots along a join", "hint": "build joined patches with the same sampling along the shared edge"}])
def build(patches, joins, open_edges=(), snap=True, tol=0.002):
    P = {}
    for s in patches:
        if not isinstance(s, BSplineSurface):
            raise OpError("E_PARAM", "network patches must be BSplineSurface (not composite)", "join composites' patches individually")
        if s.name in P:
            raise OpError("E_PARAM", f"duplicate patch name {s.name!r}", "give every patch a unique name")
        P[s.name] = s.copy()
    J = []
    used = set()
    for k, j in enumerate(joins):
        j = dict(j)
        for key in ("a", "b"):
            if j.get(key) not in P:
                raise OpError("E_PARAM", f"join {k}: unknown patch {j.get(key)!r}", f"patches: {sorted(P)}")
        a, b = P[j["a"]], P[j["b"]]
        ra, _ = _edge_rows(a.P, j["a_edge"])
        rb, _ = _edge_rows(b.P, j["b_edge"])
        Pa, _ = _edge_points(a, j["a_edge"], np.linspace(0, 1, 21))
        Pb, _ = _edge_points(b, j["b_edge"], np.linspace(0, 1, 21))
        fwd, rev = np.linalg.norm(Pa - Pb, axis=1).max(), np.linalg.norm(Pa - Pb[::-1], axis=1).max()
        j["reversed"] = bool(rev < fwd)
        gap = float(min(fwd, rev))
        if gap > tol:
            raise OpError("E_NETWORK", f"join {k} ({j['a']}.{j['a_edge']} - {j['b']}.{j['b_edge']}): edges are {gap * 1000:.2f} mm apart (tol {tol * 1000:.2f} mm)",
                          "build patches from shared boundary curves")
        j.setdefault("continuity", "G0")
        if snap:
            ka, kb = _edge_knots(a, j["a_edge"]), _edge_knots(b, j["b_edge"])
            kb_ = (1 - kb[::-1]) if j["reversed"] else kb
            if len(ra) != len(rb) or len(ka) != len(kb_) or np.abs(ka - kb_).max() > 1e-9:
                raise OpError("E_COMPAT", f"join {k}: shared edge needs equal control counts and knots ({len(ra)} vs {len(rb)})",
                              "build joined patches with the same sampling along the shared edge")
            rb_o = rb[::-1] if j["reversed"] else rb
            avg = 0.5 * (ra + rb_o)
            _set_edge_row(a.P, j["a_edge"], avg)
            _set_edge_row(b.P, j["b_edge"], avg[::-1] if j["reversed"] else avg)
        used.add((j["a"], j["a_edge"]))
        used.add((j["b"], j["b_edge"]))
        J.append(j)
    opened = [tuple(e) for e in open_edges]
    unmatched = [(n, e) for n in P for e in EDGES if (n, e) not in used and (n, e) not in opened and not _degenerate_edge(P[n], e)]
    if unmatched:
        raise OpError("E_NETWORK", f"edges neither joined nor declared open: {unmatched}", "join them or list them in open_edges")
    net = PatchNetwork(P, J, opened)
    net.meta["joins"] = [_join_report(net, j) for j in J]
    net.meta["closed"] = net.closed
    return net


def _degenerate_edge(s, e):
    r, _ = _edge_rows(s.P, e)
    return float(np.linalg.norm(r - r[0], axis=1).max()) < 1e-9


def _greville(U, p, n):
    return np.array([U[i + 1:i + p + 1].mean() for i in range(n)])


@op("network.cap", "C", "Crown / end cap: a 4-sided patch whose boundary rows are exactly four patch edges forming a closed loop (discrete Coons on the control nets); optional exact crown point at the cap centre.",
    params={"patches": {"type": "list", "min_items": 1, "doc": "surfaces whose edges bound the cap"},
            "loop": {"type": "list", "min_items": 4, "doc": "[[patch_name, edge], x4] in loop order: they become the cap's v0, u1, v1 (reversed), u0 (reversed)"},
            "crown_point": {"type": "any", "default": None, "doc": "[x,y,z] the cap passes through at (0.5, 0.5); moves interior controls only (outer two rows fixed so a later G1 alignment is kept)"},
            "name": {"type": "string", "default": "cap"}},
    returns={"type": "surface", "doc": "BSplineSurface; its boundary rows equal the given edges (G0 exact)"},
    failure_modes=[{"code": "E_NETWORK", "when": "the four edges do not form a closed loop (corner gap > 1e-6 m)", "hint": "order the edges around the loop; snap the network first"},
                   {"code": "E_COMPAT", "when": "opposite edges differ in control count or knots", "hint": "build opposite patches with the same sampling along those edges"}])
def cap(patches, loop, crown_point=None, name="cap"):
    if len(loop) != 4:
        raise OpError("E_PARAM", "loop needs exactly 4 edges", "split n-sided boundaries into 4-sided caps")
    P = {s.name: s for s in patches}
    rows, knots, degs = [], [], []
    for n, e in loop:
        if n not in P:
            raise OpError("E_PARAM", f"unknown patch {n!r}", f"patches: {sorted(P)}")
        s = P[n]
        r, _ = _edge_rows(s.P, e)
        rows.append(np.array(r))
        knots.append(np.array(_edge_knots(s, e)))
        degs.append(s.pv if e in ("u0", "u1") else s.pu)
    # orient each edge so the loop is continuous
    for k in range(4):
        nxt = rows[(k + 1) % 4]
        end_fwd = min(np.linalg.norm(rows[k][-1] - nxt[0]), np.linalg.norm(rows[k][-1] - nxt[-1]))
        end_rev = min(np.linalg.norm(rows[k][0] - nxt[0]), np.linalg.norm(rows[k][0] - nxt[-1]))
        if end_rev < end_fwd:
            rows[k], knots[k] = rows[k][::-1], 1 - knots[k][::-1]
    for k in range(4):
        if np.linalg.norm(rows[k][-1] - rows[(k + 1) % 4][0]) > 1e-6:
            # the first edge may itself be the reversed one
            if k == 0 and np.linalg.norm(rows[0][0] - rows[1][0]) < 1e-6:
                rows[0], knots[0] = rows[0][::-1], 1 - knots[0][::-1]
                continue
            raise OpError("E_NETWORK", f"cap loop is not closed between edge {k} and {(k + 1) % 4} "
                                       f"({np.linalg.norm(rows[k][-1] - rows[(k + 1) % 4][0]) * 1000:.3f} mm)", "order the edges around the loop; snap the network first")
    bottom, right = rows[0], rows[1]
    top, left = rows[2][::-1], rows[3][::-1]
    Ub, Ut = knots[0], 1 - knots[2][::-1]
    Vr, Vl = knots[1], 1 - knots[3][::-1]
    if len(bottom) != len(top) or len(Ub) != len(Ut) or np.abs(Ub - Ut).max() > 1e-9:
        raise OpError("E_COMPAT", f"opposite cap edges 0/2 differ ({len(bottom)} vs {len(top)} controls)", "build opposite patches with the same sampling")
    if len(left) != len(right) or len(Vr) != len(Vl) or np.abs(Vr - Vl).max() > 1e-9:
        raise OpError("E_COMPAT", f"opposite cap edges 1/3 differ ({len(right)} vs {len(left)} controls)", "build opposite patches with the same sampling")
    pu, pv = degs[0], degs[1]
    nu, nv = len(bottom), len(left)
    r_ = _greville(Ub, pu, nu)[:, None, None]
    s_ = _greville(Vr, pv, nv)[None, :, None]
    B, T = bottom[:, None, :], top[:, None, :]
    L, R = left[None, :, :], right[None, :, :]
    P00, P10, P01, P11 = bottom[0], bottom[-1], top[0], top[-1]
    C = ((1 - s_) * B + s_ * T + (1 - r_) * L + r_ * R
         - ((1 - r_) * (1 - s_) * P00 + r_ * (1 - s_) * P10 + (1 - r_) * s_ * P01 + r_ * s_ * P11))
    C[0], C[-1], C[:, 0], C[:, -1] = left, right, bottom, top
    out = BSplineSurface(C, pu, pv, Ub, Vr, name=name)
    if crown_point is not None:
        out = crown_to(out, crown_point)
    out.meta = {"cap_of": [list(x) for x in loop]}
    return out


def crown_to(s: BSplineSurface, point, at=(0.5, 0.5), fixed_rows: int = 2) -> BSplineSurface:
    """Move interior controls (a bubble weight, zero on the outer ``fixed_rows`` rows) so the surface
    passes exactly through ``point`` at parameter ``at``."""
    from .nurbs import basis
    s = s.copy()
    nu, nv = s.P.shape[:2]
    if nu < 2 * fixed_rows + 1 or nv < 2 * fixed_rows + 1:
        raise OpError("E_COMPAT", f"crown needs >= {2 * fixed_rows + 1} controls per direction ({nu} x {nv})", "build the bounding patches with more controls")
    gu, gv = _greville(s.U, s.pu, nu), _greville(s.V, s.pv, nv)
    wu = np.sin(np.pi * np.clip((gu - gu[fixed_rows - 1]) / (gu[nu - fixed_rows] - gu[fixed_rows - 1]), 0, 1))
    wv = np.sin(np.pi * np.clip((gv - gv[fixed_rows - 1]) / (gv[nv - fixed_rows] - gv[fixed_rows - 1]), 0, 1))
    wu[:fixed_rows], wu[nu - fixed_rows:] = 0, 0
    wv[:fixed_rows], wv[nv - fixed_rows:] = 0, 0
    W = wu[:, None] * wv[None, :]
    Bu = basis(s.U, s.pu, np.array([at[0]]))[0][0]
    Bv = basis(s.V, s.pv, np.array([at[1]]))[0][0]
    gain = float(Bu @ W @ Bv)
    if gain < 1e-9:
        raise OpError("E_COMPAT", "crown point is outside the movable interior", "crown at an interior parameter")
    d = np.asarray(point, float) - s.points(np.array([at]))[0]
    s.P = s.P + (W / gain)[..., None] * d
    return s


@op("network.enforce_g1", "C", "G1 across the network's G1 joins by aligning first interior control rows (align_g1), blended out toward corners shared by three or more patches; returns the network with the measured normal jump per join.",
    params={"network": {"type": "any"}, "free_span": {"type": "integer", "min": 0, "max": 20, "default": 3, "doc": "control legs over which G1 blends out toward a multi-patch corner"},
            "ratio": {"type": "number", "min": 0, "max": 10, "default": 0.0, "doc": "leg length ratio (0 keeps B's own leg lengths)"}},
    returns={"type": "any", "doc": "PatchNetwork copy; meta.joins re-measured (normal_jump_interior_max_deg excludes corner samples)"},
    failure_modes=[{"code": "E_COMPAT", "when": "a G1 join's edges differ in control count", "hint": "build joined patches with the same sampling along the shared edge"}])
def enforce_g1(network, free_span=3, ratio=0.0):
    net = network.copy()
    # valence of corner points (how many patches share a point)
    corners = []
    for n, s in net.patches.items():
        for c in (s.P[0, 0], s.P[-1, 0], s.P[0, -1], s.P[-1, -1]):
            corners.append((n, np.asarray(c)))

    def valence(pt):
        return len({n for n, c in corners if np.linalg.norm(c - pt) < 1e-6})

    for j in net.joins:
        if j.get("continuity") != "G1":
            continue
        a, b = net.patches[j["a"]], net.patches[j["b"]]
        row, _ = _edge_rows(a.P, j["a_edge"])
        free = []
        if valence(row[0]) >= 3:
            free.append("start")
        if valence(row[-1]) >= 3:
            free.append("end")
        net.patches[j["b"]] = align_g1(a, b, j["a_edge"], j["b_edge"], ratio=ratio, free_ends=free if free_span else (), free_span=max(free_span, 1))
        net.patches[j["b"]].name = b.name
        j["free_ends"] = free
    net.meta["joins"] = [_join_report(net, j) for j in net.joins]
    return net


class _UF:
    def __init__(self):
        self.p, self.par = {}, {}

    def find(self, x):
        if x not in self.p:
            self.p[x], self.par[x] = x, False
        if self.p[x] == x:
            return x, False
        r, pr = self.find(self.p[x])
        self.p[x], self.par[x] = r, self.par[x] ^ pr
        return r, self.par[x]

    def union(self, a, b, flip):
        ra, pa = self.find(a)
        rb, pb = self.find(b)
        if ra == rb:
            return
        self.p[rb], self.par[rb] = ra, pa ^ pb ^ flip


def _dedupe(t, tol=2e-4):
    t = np.unique(np.clip(np.asarray(t, float), 0, 1))
    keep = [t[0]]
    for x in t[1:]:
        if x - keep[-1] > tol:
            keep.append(x)
    keep[-1] = 1.0
    keep[0] = 0.0
    return np.array(keep)


def _density(s, d, max_edge, max_angle_deg, n_probe=400):
    """Sampling density along direction d (same measure as nurbs.adaptive_params): arc length /
    max_edge + turning angle / max_angle, maximised over 9 iso-lines; on a fixed probe grid."""
    g = np.linspace(0, 1, n_probe)
    other = np.linspace(0, 1, 9)
    P = s.grid(g, other) if d == "u" else np.transpose(s.grid(other, g), (1, 0, 2))
    seg = np.linalg.norm(np.diff(P, axis=0), axis=2)
    T = np.diff(P, axis=0)
    T = T / np.maximum(np.linalg.norm(T, axis=2, keepdims=True), 1e-30)
    ang = np.degrees(np.arccos(np.clip((T[1:] * T[:-1]).sum(2), -1, 1)))
    ang = np.vstack([ang[:1], ang])
    return (seg / max_edge + ang / max_angle_deg).max(1), seg.max(1)  # density and arc length per probe interval


def shared_samples(net, max_edge, max_angle_deg, extra=None, n_probe=400):
    """One parameter sampling per chain of joined edges: union-find over (patch, direction) with a
    parity bit for reversed joins; the members' density functions are combined (pointwise maximum,
    mapped through the parity) and the class is sampled once (curvature-aware); localized extra
    samples (e.g. graded around openings) are added on top. Every member receives the same
    parameters, so joined edges are sampled at identical points."""
    uf = _UF()
    for n in net.patches:
        uf.find((n, "u"))
        uf.find((n, "v"))
    for j in net.joins:
        uf.union((j["a"], _edge_dir(j["a_edge"])), (j["b"], _edge_dir(j["b_edge"])), j["reversed"])
    dens, ext = {}, {}
    for n, s in net.patches.items():
        for d in ("u", "v"):
            r, par = uf.find((n, d))
            dd, seg = _density(s, d, max_edge, max_angle_deg, n_probe)
            mid = 0.5 * (np.linspace(0, 1, n_probe)[1:] + np.linspace(0, 1, n_probe)[:-1])
            for lo, hi, h in (extra or {}).get((n, d), []):  # local refinement (e.g. around an opening): edges <= h in [lo, hi]
                dd = np.maximum(dd, np.where((mid >= lo) & (mid <= hi), seg / h, 0.0))
            dens[r] = np.maximum(dens.get(r, 0), dd[::-1] if par else dd)
    g = np.linspace(0, 1, n_probe)
    cls = {}
    for r, dd in dens.items():
        m = np.concatenate([[0], np.cumsum(dd)])
        n = int(np.clip(np.ceil(m[-1]), 4, 600))
        t = np.interp(np.linspace(0, m[-1], n + 1), m, g)
        cls[r] = _dedupe(t, 0.25 / max(n, 1))
    out = {}
    for n in net.patches:
        for d in ("u", "v"):
            r, par = uf.find((n, d))
            t = cls[r]
            out[(n, d)] = np.sort(1 - t) if par else t
    return out


@op("network.tessellate", "C", "Watertight tessellation of a patch network: shared-edge sampling (one curvature-aware sampling per chain of joined edges), optional openings per patch group (patches joined along u form one composite so a trim may span their seams), welded.",
    params={"network": {"type": "any"}, "max_edge": {"type": "number", "min": 0.001, "max": 1.0, "default": 0.02},
            "max_angle_deg": {"type": "number", "min": 0.5, "max": 30, "default": 4.0},
            "groups": {"type": "list", "default": [], "doc": "[{patches: [names joined end to end along u], openings: [nurbs.trimmed_openings opening dicts; outline_3d allowed instead of outline_uv]}]"},
            "trim_max_edge": {"type": "number", "min": 0.0005, "max": 0.2, "default": 0.008},
            "tag": {"type": "string", "default": ""}},
    returns={"type": "mesh", "doc": "PolyMesh (tags = patch / group names); meta.network has samples per class, boundary loops and weld report"},
    failure_modes=[{"code": "E_NETWORK", "when": "group patches are not joined end to end along u", "hint": "order the group's patches so patch k.u1 joins patch k+1.u0"},
                   {"code": "E_GEOMETRY", "when": "an opening outline lies off the group surface", "hint": "author outlines on the cabin surface; check outline_3d"}])
def tessellate(network, max_edge=0.02, max_angle_deg=4.0, groups=(), trim_max_edge=0.008, tag=""):
    from . import trim as TR
    from .cage import from_rows
    from .nurbs import trimmed_openings
    net = network
    gmap = {}
    comp = []
    for gi, g in enumerate(groups):
        names = list(g["patches"])
        for k in range(len(names) - 1):
            ok = any(j for j in net.joins if {(j["a"], j["a_edge"]), (j["b"], j["b_edge"])} == {(names[k], "u1"), (names[k + 1], "u0")})
            if not ok:
                raise OpError("E_NETWORK", f"group {gi}: {names[k]}.u1 is not joined to {names[k + 1]}.u0", "order the group's patches along u")
        for n in names:
            gmap[n] = gi
        surf = net.patches[names[0]] if len(names) == 1 else CompositeSurface([net.patches[n] for n in names], name=g.get("name", "+".join(names)))
        ops_ = []
        for o in g.get("openings", []):
            o = dict(o)
            if "outline_3d" in o:
                uv, d = TR.project_points(surf, np.asarray(o.pop("outline_3d"), float))
                if float(d.max()) > o.pop("tol", 0.003):
                    raise OpError("E_GEOMETRY", f"opening {o.get('name')}: outline is {float(d.max()) * 1000:.2f} mm off the group surface", "author outlines on the surface")
                o["outline_uv"] = uv
            ops_.append(o)
        comp.append((names, surf, ops_))
    # pass 1: openings refine the shared classes locally (edges <= trim_max_edge over each opening's range, +25 %)
    extra = {}
    for names, surf, ops_ in comp:
        for o in ops_:
            lo, hi = np.min(o["outline_uv"], 0), np.max(o["outline_uv"], 0)
            pad = 0.25 * (hi - lo)
            lo, hi = lo - pad, hi + pad
            if len(names) == 1:
                extra.setdefault((names[0], "u"), []).append((lo[0], hi[0], trim_max_edge))
                extra.setdefault((names[0], "v"), []).append((lo[1], hi[1], trim_max_edge))
            else:
                br = surf.breaks
                for i, n in enumerate(names):
                    a_, b_ = max(lo[0], br[i]), min(hi[0], br[i + 1])
                    if b_ > a_:
                        extra.setdefault((n, "u"), []).append(((a_ - br[i]) / (br[i + 1] - br[i]), (b_ - br[i]) / (br[i + 1] - br[i]), trim_max_edge))
                    extra.setdefault((n, "v"), []).append((lo[1], hi[1], trim_max_edge))
    smp = shared_samples(net, max_edge, max_angle_deg, extra)
    verts, faces, tags = [], [], []
    base = 0
    done = set()
    opening_meta = []
    for names, surf, ops_ in comp:
        if len(names) == 1:
            u, v = smp[(names[0], "u")], smp[(names[0], "v")]
        else:
            br = surf.breaks
            u = _dedupe(np.concatenate([br[i] + smp[(n, "u")] * (br[i + 1] - br[i]) for i, n in enumerate(names)]), 1e-9)
            v = smp[(names[0], "v")]
        gname = "+".join(names)
        if ops_:
            m = trimmed_openings(surf, ops_, max_edge=max_edge, max_angle_deg=max_angle_deg, trim_max_edge=trim_max_edge,
                                 tag=gname, u_samples=u, v_samples=v)
            opening_meta += [dict(o, group=gname) for o in m.meta.get("openings", [])]
        else:
            S = surf.grid(u, v)
            m = from_rows([S[:, j] for j in range(len(v))], tag=gname)
        verts.append(m.verts)
        faces += [tuple(int(i) + base for i in f) for f in m.faces]
        tags += list(m.face_tags)
        base += len(m.verts)
        done |= set(names)
    for n, s in net.patches.items():
        if n in done:
            continue
        u, v = smp[(n, "u")], smp[(n, "v")]
        S = s.grid(u, v)
        m = from_rows([S[:, j] for j in range(len(v))], tag=n)
        verts.append(m.verts)
        faces += [tuple(int(i) + base for i in f) for f in m.faces]
        tags += [n] * len(m.faces)
        base += len(m.verts)
    V0 = np.vstack(verts)
    keep_tags, Ft = [], []
    # weld shared-edge vertices (identical samples of identical control rows); drop faces collapsed by
    # the weld (degenerate patch edges, e.g. a pole) together with their tags
    key = np.round(V0 / 1e-6).astype(np.int64)
    _, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
    inv = inv.reshape(-1)
    for f, t in zip(faces, tags):
        g = tuple(int(inv[i]) for i in f)
        g2 = [x for k, x in enumerate(g) if x != g[k - 1]]
        if len(set(g2)) >= 3:
            Ft.append(tuple(g2))
            keep_tags.append(t)
    from .cage import _orient_consistent
    out = _orient_consistent(PolyMesh(V0[first], Ft, {}, {}, None, keep_tags).compact())
    loops = out.boundary_loops() if hasattr(out, "boundary_loops") else []
    out.meta.update(lane="C", network={"patches": len(net.patches), "joins": len(net.joins), "closed_network": net.closed,
                                       "samples": {f"{n}.{d}": int(len(t)) for (n, d), t in smp.items()},
                                       "boundary_loops": len(loops), "welded_vertices": int(len(V0) - len(out.verts))},
                    openings=opening_meta)
    return out


def euler_characteristic(m: PolyMesh) -> int:
    E = {tuple(sorted((f[k], f[(k + 1) % len(f)]))) for f in m.faces for k in range(len(f))}
    return len(m.verts) - len(E) + len(m.faces)


@op("network.measure", "C", "Measure a network and its tessellation: per-join gap and normal jump, boundary loops, Euler characteristic (2 = closed sphere-like shell), non-manifold edges.",
    params={"network": {"type": "any"}, "mesh": {"type": "mesh", "default": None, "required": False}},
    returns={"type": "any", "doc": "dict"},
    failure_modes=[])
def measure(network, mesh=None):
    out = {"patches": len(network.patches), "joins": [_join_report(network, j) for j in network.joins], "closed_network": network.closed,
           "open_edges": [list(e) for e in network.open_edges]}
    if mesh is not None:
        ef = mesh.edge_faces()
        out["mesh"] = {"faces": len(mesh.faces), "boundary_edges": int(sum(1 for v in ef.values() if len(v) == 1)),
                       "non_manifold_edges": int(sum(1 for v in ef.values() if len(v) > 2)), "euler_characteristic": euler_characteristic(mesh)}
    return out


@op("network.crown_surface", "C", "Crowned cap surface for an n-sided boundary loop: a height-field B-spline over the loop's plan bounds fitted (regularised least squares) through the loop points and an optional crown point; trimmed to the loop by network.fill_loop.",
    params={"loop": {"type": "list", "min_items": 8, "doc": "[[x,y,z], ...] closed boundary loop (e.g. the ring's top edge samples)"},
            "crown_point": {"type": "any", "default": None, "doc": "[x,y,z] the surface should pass through (weighted like the loop points)"},
            "axis": {"type": "enum", "enum": ["x", "y", "z"], "default": "z", "doc": "height axis (the cap is a graph over the other two)"},
            "controls": {"type": "list", "default": [12, 12]}, "margin": {"type": "number", "min": 0.0, "max": 0.5, "default": 0.04},
            "smooth": {"type": "number", "min": 0.0, "max": 10.0, "default": 1e-4, "doc": "thin-plate weight on control second differences"},
            "name": {"type": "string", "default": "crown"}},
    returns={"type": "surface", "doc": "BSplineSurface; .fit_report has loop / crown residuals (m)"},
    failure_modes=[{"code": "E_FIT", "when": "the loop is not a graph over the plan (folds back on itself in the height axis)", "hint": "choose the axis the cap is seen along"}])
def crown_surface(loop, crown_point=None, axis="z", controls=(12, 12), margin=0.04, smooth=1e-4, name="crown"):
    from .nurbs import basis, clamped_knots
    L = np.asarray(loop, float)
    ax = "xyz".index(axis)
    pa = [k for k in range(3) if k != ax]
    lo, hi = L[:, pa].min(0) - margin, L[:, pa].max(0) + margin
    nu, nv = int(controls[0]), int(controls[1])
    U, V = clamped_knots(nu, 3), clamped_knots(nv, 3)
    pts = [L] + ([np.asarray(crown_point, float)[None]] if crown_point is not None else [])
    X = np.vstack(pts)
    uv = (X[:, pa] - lo) / (hi - lo)
    Bu, Bv = basis(U, 3, uv[:, 0])[0], basis(V, 3, uv[:, 1])[0]
    A = (Bu[:, :, None] * Bv[:, None, :]).reshape(len(X), nu * nv)
    w = np.ones(len(X))
    if crown_point is not None:
        w[-1] = max(10.0, 0.05 * len(L))
    rows, rhs = [A * w[:, None]], [X[:, ax] * w]
    if smooth > 0:
        R = []
        idx = np.arange(nu * nv).reshape(nu, nv)
        for i in range(nu):
            for j in range(nv):
                if 0 < i < nu - 1:
                    r = np.zeros(nu * nv)
                    r[idx[i - 1, j]], r[idx[i, j]], r[idx[i + 1, j]] = 1, -2, 1
                    R.append(r)
                if 0 < j < nv - 1:
                    r = np.zeros(nu * nv)
                    r[idx[i, j - 1]], r[idx[i, j]], r[idx[i, j + 1]] = 1, -2, 1
                    R.append(r)
        rows.append(np.array(R) * math.sqrt(smooth * len(X)))
        rhs.append(np.zeros(len(R)))
    Z = np.linalg.lstsq(np.vstack(rows), np.concatenate(rhs), rcond=None)[0].reshape(nu, nv)
    gu, gv = _greville(U, 3, nu), _greville(V, 3, nv)
    C = np.zeros((nu, nv, 3))
    C[..., pa[0]] = (lo[0] + gu * (hi[0] - lo[0]))[:, None]
    C[..., pa[1]] = (lo[1] + gv * (hi[1] - lo[1]))[None, :]
    C[..., ax] = Z
    s = BSplineSurface(C, 3, 3, U, V, name=name)
    res = np.abs(s.points(uv)[:, ax] - X[:, ax])
    s.fit_report = {"loop_residual_max_m": float(res[:len(L)].max()), "loop_residual_rms_m": float(np.sqrt((res[:len(L)] ** 2).mean())),
                    "crown_residual_m": float(res[-1]) if crown_point is not None else None, "controls": [nu, nv], "axis": axis}
    s.plan = {"lo": lo.tolist(), "hi": hi.tolist(), "axes": pa, "height": ax}
    return s


@op("network.fill_loop", "C", "Mesh a surface inside an exact 3D vertex loop (e.g. the welded top edge of a patch ring): curvature-aware grid inside the loop joined to the loop vertices by an orientation-checked zipper; the boundary vertices ARE the loop (watertight weld to the neighbours).",
    params={"surface": {"type": "surface"}, "loop": {"type": "list", "min_items": 8, "doc": "[[x,y,z], ...] closed loop in order"},
            "max_edge": {"type": "number", "min": 0.001, "max": 1.0, "default": 0.02}, "max_angle_deg": {"type": "number", "min": 0.5, "max": 30, "default": 4.0},
            "margin": {"type": "number", "min": 0.3, "max": 3.0, "default": 0.8, "doc": "grid kept this many cell sizes inside the loop before zippering"},
            "tag": {"type": "string", "default": "cap"}},
    returns={"type": "mesh", "doc": "PolyMesh; vertices 0..len(loop)-1 are the loop; meta.fill has the loop-to-surface distance (surface-level G0 deviation)"},
    failure_modes=[{"code": "E_GEOMETRY", "when": "the loop does not project into the surface domain, or no single interior region remains", "hint": "enlarge the surface (margin) or reduce max_edge"}])
def fill_loop(surface, loop, max_edge=0.02, max_angle_deg=4.0, margin=0.8, tag="cap"):
    from . import trim as TR
    L = np.asarray(loop, float)
    s = surface
    luv, dist = TR.project_points(s, L)
    if np.any(luv < -1e-6) or np.any(luv > 1 + 1e-6):
        raise OpError("E_GEOMETRY", "loop projects outside the surface domain", "enlarge the surface (margin)")
    u = adaptive_params(s, "u", max_edge, max_angle_deg)
    v = adaptive_params(s, "v", max_edge, max_angle_deg)
    G = s.grid(u, v)
    Su = float(np.linalg.norm(np.diff(G, axis=0), axis=2).sum(0).mean())
    Sv = float(np.linalg.norm(np.diff(G, axis=1), axis=2).sum(1).mean())
    Sc = np.array([Su, Sv])
    nu, nv = len(u), len(v)
    UV0 = np.array([[uu, vv] for vv in v for uu in u])
    V0 = np.array([G[i, j] for j in range(nv) for i in range(nu)])
    F0 = TR.grid_faces(nu, nv)
    lm = luv * Sc
    if TR._signed_area(lm) < 0:
        order = np.arange(len(L))[::-1]
    else:
        order = np.arange(len(L))
    lm_o = lm[order]
    h = max(np.median(np.diff(u)) * Su, np.median(np.diff(v)) * Sv)
    inside = TR._inside(lm_o, UV0 * Sc)
    from .trim import _dist_to_loop
    dd = _dist_to_loop(UV0 * Sc, lm_o)
    best = None
    for mg in (margin, margin * 1.5, margin * 2.2, margin * 0.6):
        ok = inside & (dd > mg * h)
        sel = np.array([ok[list(f)].all() for f in F0])
        if not sel.any():
            continue
        sel = TR.clean_region(F0, sel)
        fg = [f for f, x in zip(F0, sel) if x]
        loops = TR.boundary_loops(fg) if fg else []
        if len(loops) != 1:
            continue
        il = loops[0]
        if TR._signed_area(UV0[il] * Sc) < 0:
            il = il[::-1]
        try:
            z = TR.zipper(UV0[il] * Sc, lm_o)
        except OpError:
            continue
        best = (mg, fg, il, z)
        break
    if best is None:
        raise OpError("E_GEOMETRY", "no single interior grid region could be zippered to the loop", "reduce max_edge or check the loop")
    mg, fg, il, z = best
    used = sorted(set(i for f in fg for i in f))
    gmap = {g: len(L) + k for k, g in enumerate(used)}
    verts = np.vstack([L, V0[used]])
    faces = [tuple(gmap[i] for i in f) for f in fg]
    for tri in z:
        faces.append(tuple(gmap[il[k]] if lab == "I" else int(order[k]) for lab, k in tri))
    from .cage import _orient_consistent
    out = _orient_consistent(PolyMesh(verts, faces, {}, {}, None, [tag] * len(faces)))
    out.meta = {"lane": "C", "fill": {"loop_vertices": int(len(L)), "grid_faces": len(fg), "zipper_triangles": len(z), "margin_cells": mg,
                                      "loop_to_surface_max_m": float(dist.max()), "loop_to_surface_rms_m": float(np.sqrt((dist ** 2).mean())),
                                      "note": "boundary vertices are the given loop; loop_to_surface is the surface-level G0 deviation"}}
    return out


def boundary_loop_xyz(m: PolyMesh, pick: str = "top", axis: int = 2):
    """Vertex index loop of a mesh boundary chosen by mean height (top / bottom)."""
    loops = m.boundary_loops()
    if not loops:
        raise OpError("E_GEOMETRY", "mesh has no boundary loop", "")
    z = [float(m.verts[lp][:, axis].mean()) for lp in loops]
    k = int(np.argmax(z)) if pick == "top" else int(np.argmin(z))
    return loops[k]
