"""Patch-layout surface construction (reusable for any vehicle).

A *region* is a parametric surface ``F(u, v) -> xyz`` (vectorised). A *layout* places named
points in the region's parameter domain, joins them with named edges (parameter-space
polylines: straight, or any sampled curve such as a wheel-arch arc) and covers the domain with
four-sided patches. Each patch carries a label: a body panel, a glass pane, trim, or ``void:<id>``
for an opening (grille, intake, lamp aperture, wheel arch).

Meshing:

* Edge counts are made *conforming*: opposite sides of a patch must have equal segment counts, so
  edges are grouped into classes (union-find) and each class takes the count its longest member
  needs for the patch-level target edge length (feature-driven density, not a global subdivision
  level).
* Every edge is sampled once, uniformly in 3-D arc length, so neighbours share identical boundary
  vertices (boundary matching).
* Patch interiors are transfinite (Coons) interpolations in parameter space, then mapped through
  the region surface, so every vertex lies exactly on the design surface.
* Patches with the same label are welded into one panel; different labels stay separate, which is
  where panel gaps come from (see :func:`finish_panel`).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

import numpy as np

from .curves import resample, unit


@dataclass
class Edge:
    name: str
    a: str
    b: str
    uv: np.ndarray  # dense parameter-space polyline from point a to point b
    tag: str = ""  # what lies across this edge when no other patch owns it (arch, panel, underside)
    adapt: float = 0.0  # > 0: curvature-adaptive sampling strength (see surfacing.refine); 0 = uniform


@dataclass
class Patch:
    name: str
    bottom: list[str]  # node chain c00 -> ... -> c10
    right: list[str]  # c10 -> ... -> c11
    top: list[str]  # c01 -> ... -> c11
    left: list[str]  # c00 -> ... -> c01
    label: str
    target: float = 0.014  # target edge length in metres

    @property
    def corners(self):
        return self.bottom[0], self.bottom[-1], self.top[-1], self.top[0]


@dataclass
class PanelMesh:
    label: str
    verts: np.ndarray
    faces: np.ndarray  # (n, 4) quads, outward winding
    uv: np.ndarray  # region parameters per vertex
    boundary_tag: np.ndarray  # per vertex: neighbour label across the boundary ('' inside)
    meta: dict = field(default_factory=dict)


class Layout:
    def __init__(self, name: str, surface: Callable[[np.ndarray, np.ndarray], np.ndarray]):
        self.name = name
        self.surface = surface
        self.points: dict[str, np.ndarray] = {}
        self.edges: dict[tuple[str, str], Edge] = {}
        self.patches: list[Patch] = []

    # ------------------------------------------------------------------ definition API
    def point(self, name: str, u: float, v: float) -> str:
        self.points[name] = np.array([float(u), float(v)])
        return name

    def edge(self, a: str, b: str, uv: np.ndarray | None = None, name: str | None = None) -> Edge:
        if uv is None:
            uv = np.linspace(self.points[a], self.points[b], 64)
        uv = np.asarray(uv, float)
        if np.linalg.norm(uv[0] - self.points[a]) > 1e-6 or np.linalg.norm(uv[-1] - self.points[b]) > 1e-6:
            raise ValueError(f"edge {a}->{b} endpoints do not match its points")
        e = Edge(name or f"{a}-{b}", a, b, uv)
        self.edges[(a, b)] = e
        return e

    def _get(self, a: str, b: str) -> tuple[Edge, bool]:
        if (a, b) in self.edges:
            return self.edges[(a, b)], False
        if (b, a) in self.edges:
            return self.edges[(b, a)], True
        e = self.edge(a, b)  # default straight edge in parameter space
        return e, False

    def patch(self, name: str, bottom: list[str], right: list[str], top: list[str], left: list[str], label: str, target: float = 0.014) -> Patch:
        """Four-sided patch whose sides are node chains (T-junctions allowed). Corners:
        bottom[0]=left[0]=c00, bottom[-1]=right[0]=c10, top[-1]=right[-1]=c11, top[0]=left[-1]=c01."""
        if not (bottom[0] == left[0] and bottom[-1] == right[0] and top[-1] == right[-1] and top[0] == left[-1]):
            raise ValueError(f"patch {name}: side chains do not share corners")
        p = Patch(name, list(bottom), list(right), list(top), list(left), label, target)
        for chain in (p.bottom, p.right, p.top, p.left):
            for a, b in zip(chain[:-1], chain[1:]):
                self._get(a, b)
        self.patches.append(p)
        return p

    # ------------------------------------------------------------------ meshing
    def _edge_len3d(self, e: Edge) -> float:
        p = self.surface(e.uv[:, 0], e.uv[:, 1])
        return float(np.linalg.norm(np.diff(p, axis=0), axis=1).sum())

    def _key(self, a, b):
        return (a, b) if (a, b) in self.edges else (b, a)

    def solve_counts(self, min_count: int = 1, max_iter: int = 500) -> dict[tuple[str, str], int]:
        """Segment counts per edge such that opposite patch sides have equal totals.
        Start from the counts each edge needs for its patches' target size, then raise the
        shorter side of any unbalanced pair (on its coarsest edge) until everything balances."""
        lens = {k: self._edge_len3d(e) for k, e in self.edges.items()}
        cnt = {k: min_count for k in self.edges}
        for p in self.patches:
            for chain in (p.bottom, p.right, p.top, p.left):
                for a, b in zip(chain[:-1], chain[1:]):
                    k = self._key(a, b)
                    cnt[k] = max(cnt[k], int(np.ceil(lens[k] / p.target)))
        for _ in range(max_iter):
            changed = False
            for p in self.patches:
                for s1, s2 in ((p.bottom, p.top), (p.left, p.right)):
                    k1 = [self._key(a, b) for a, b in zip(s1[:-1], s1[1:])]
                    k2 = [self._key(a, b) for a, b in zip(s2[:-1], s2[1:])]
                    n1, n2 = sum(cnt[k] for k in k1), sum(cnt[k] for k in k2)
                    if n1 == n2:
                        continue
                    ks = k1 if n1 < n2 else k2
                    for _ in range(abs(n1 - n2)):
                        k = max(ks, key=lambda kk: lens[kk] / cnt[kk])
                        cnt[k] += 1
                    changed = True
            if not changed:
                return cnt
        raise RuntimeError(f"layout {self.name}: edge counts did not balance")

    def _sample_edge(self, e: Edge, n: int) -> np.ndarray:
        """n+1 parameter samples, uniform in 3-D arc length along the edge."""
        dense = resample(e.uv, max(200, 8 * n))
        p = self.surface(dense[:, 0], dense[:, 1])
        ds = np.linalg.norm(np.diff(p, axis=0), axis=1)
        if e.adapt > 0:
            from .surfacing.refine import curvature_weights  # local import: optional feature
            ds = ds * curvature_weights(p, e.adapt)
        s = np.concatenate([[0.0], np.cumsum(ds)])
        t = np.linspace(0, s[-1], n + 1)
        out = np.stack([np.interp(t, s, dense[:, 0]), np.interp(t, s, dense[:, 1])], 1)
        out[0], out[-1] = e.uv[0], e.uv[-1]
        return out

    def mesh(self) -> list[PanelMesh]:
        counts = self.solve_counts()
        samples = {k: self._sample_edge(e, counts[k]) for k, e in self.edges.items()}
        edge_owner: dict = {}
        for p in self.patches:
            for chain in (p.bottom, p.right, p.top, p.left):
                for a, b in zip(chain[:-1], chain[1:]):
                    edge_owner.setdefault(self._key(a, b), []).append(p.label)

        def chain_samples(chain):
            pts, tags = [], []
            for i, (a, b) in enumerate(zip(chain[:-1], chain[1:])):
                k = self._key(a, b)
                sm = samples[k] if k == (a, b) else samples[k][::-1]
                pts.append(sm if i == 0 else sm[1:])
                tags.append((k, len(sm) - (0 if i == 0 else 1)))
            return np.vstack(pts), tags

        by_label: dict[str, list] = {}
        for p in self.patches:
            B, tb = chain_samples(p.bottom)
            T, tt = chain_samples(p.top)
            Lf, tl = chain_samples(p.left)
            R, tr = chain_samples(p.right)
            nu, nv = len(B) - 1, len(Lf) - 1
            if len(T) - 1 != nu or len(R) - 1 != nv:
                raise RuntimeError(f"non-conforming patch {p.name}")
            # Arc-length fractions along each side drive the blend (better with T-junction sides).
            def frac(P):
                q = self.surface(P[:, 0], P[:, 1])
                d = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))])
                return d / d[-1]
            fb, ft, fl, fr = frac(B), frac(T), frac(Lf), frac(R)
            r_ = np.linspace(0, 1, nv + 1)[:, None]
            s_ = np.linspace(0, 1, nu + 1)[None, :]
            sgrid = (1 - r_) * fb[None, :] + r_ * ft[None, :]
            rgrid = (1 - s_) * fl[:, None] + s_ * fr[:, None]
            s3, r3 = sgrid[..., None], rgrid[..., None]
            P00, P10, P11, P01 = B[0], B[-1], T[-1], T[0]
            grid = ((1 - r3) * B[None, :, :] + r3 * T[None, :, :] + (1 - s3) * Lf[:, None, :] + s3 * R[:, None, :]
                    - ((1 - s3) * (1 - r3) * P00 + s3 * (1 - r3) * P10 + s3 * r3 * P11 + (1 - s3) * r3 * P01))
            grid[0, :] = B
            grid[-1, :] = T
            grid[:, 0] = Lf
            grid[:, -1] = R
            tags = np.full((nv + 1, nu + 1), "", dtype=object)

            def put(side_tags, setter):
                pos = 0
                for k, n in side_tags:
                    others = [lab for lab in edge_owner[k] if lab != p.label]
                    if len(edge_owner[k]) == 1:
                        tag = self.edges[k].tag or "open"
                    else:
                        tag = others[0] if others else ""
                    for i in range(pos, pos + n):
                        setter(i, tag)
                    pos += n

            def set_b(i, tag):
                if tag and not tags[0, i]:
                    tags[0, i] = tag

            def set_t(i, tag):
                if tag and not tags[-1, i]:
                    tags[-1, i] = tag

            def set_l(j, tag):
                if tag and not tags[j, 0]:
                    tags[j, 0] = tag

            def set_r(j, tag):
                if tag and not tags[j, -1]:
                    tags[j, -1] = tag

            put(tb, set_b)
            put(tt, set_t)
            put(tl, set_l)
            put(tr, set_r)
            by_label.setdefault(p.label, []).append((grid, tags))
        return [_weld(label, grids, self.surface) for label, grids in by_label.items()]


def _weld(label: str, grids, surface) -> PanelMesh:
    verts, uvs, tags, faces = [], [], [], []
    index: dict = {}
    for grid, gtags in grids:
        nv, nu = grid.shape[:2]
        xyz = surface(grid[..., 0].ravel(), grid[..., 1].ravel()).reshape(nv, nu, 3)
        ids = np.zeros((nv, nu), int)
        for j in range(nv):
            for i in range(nu):
                key = (round(grid[j, i, 0], 9), round(grid[j, i, 1], 9))
                if key in index:
                    k = index[key]
                    if gtags[j, i] and not tags[k]:
                        tags[k] = gtags[j, i]
                else:
                    k = len(verts)
                    index[key] = k
                    verts.append(xyz[j, i])
                    uvs.append(grid[j, i])
                    tags.append(gtags[j, i])
                ids[j, i] = k
        for j in range(nv - 1):
            for i in range(nu - 1):
                faces.append((ids[j, i], ids[j, i + 1], ids[j + 1, i + 1], ids[j + 1, i]))
    v = np.array(verts)
    f = np.array(faces, int)
    # A vertex is interior if its edge count matches a closed fan; we keep tags only on real
    # boundary vertices (computed from face adjacency).
    bnd = boundary_vertices(f, len(v))
    t = np.array([tg if b else "" for tg, b in zip(tags, bnd)], dtype=object)
    return PanelMesh(label, v, f, np.array(uvs), t)


def boundary_edges(faces: np.ndarray) -> list[tuple[int, int]]:
    cnt: dict = {}
    for f in faces:
        n = len(f)
        for k in range(n):
            a, b = int(f[k]), int(f[(k + 1) % n])
            key = (min(a, b), max(a, b))
            cnt[key] = cnt.get(key, 0) + 1
    out = []
    for f in faces:
        n = len(f)
        for k in range(n):
            a, b = int(f[k]), int(f[(k + 1) % n])
            if cnt[(min(a, b), max(a, b))] == 1:
                out.append((a, b))  # oriented as in the face
    return out


def boundary_vertices(faces: np.ndarray, nverts: int) -> np.ndarray:
    m = np.zeros(nverts, bool)
    for a, b in boundary_edges(faces):
        m[a] = m[b] = True
    return m


def vertex_normals(v: np.ndarray, f: np.ndarray) -> np.ndarray:
    n = np.zeros_like(v)
    a, b, c, d = (v[f[:, k]] for k in range(4))
    fn = np.cross(c - a, d - b)
    for k in range(4):
        np.add.at(n, f[:, k], fn)
    return unit(n)


def orient_outward(pm: PanelMesh, outward_hint: Callable[[np.ndarray], np.ndarray]) -> None:
    """Flip winding so face normals agree with an outward direction field (e.g. away from the
    car's centre axis)."""
    n = vertex_normals(pm.verts, pm.faces)
    hint = outward_hint(pm.verts)
    if np.sum(np.einsum("ij,ij->i", n, hint)) < 0:
        pm.faces = pm.faces[:, ::-1].copy()


def mirror_weld(pm: PanelMesh, tol: float = 1e-6, snap: bool = False) -> PanelMesh:
    """Mirror a half panel across y = 0 and weld vertices on the plane (centre-crossing panels).

    ``snap`` (V2): the half panel's *boundary* vertices within ``tol`` of the plane are moved onto
    it exactly before welding. Sculpt displacement along a smoothed normal can drift the
    symmetry-plane boundary by up to ~1e-6 m; vertices that miss the weld tolerance leave a
    zero-width slit along the plane that the panel finish then rolls into folded faces."""
    v, f = pm.verts, pm.faces
    n = len(v)
    if snap:
        v = v.copy()
        bnd0 = boundary_vertices(np.asarray(f), n)
        near = bnd0 & (np.abs(v[:, 1]) < tol)
        v[near, 1] = 0.0
    on = np.abs(v[:, 1]) < tol
    mv = v * [1, -1, 1]
    remap = np.arange(n) + n
    remap[on] = np.flatnonzero(on)
    keep = ~on
    new_idx = np.full(n, -1)
    new_idx[keep] = n + np.arange(keep.sum())
    remap = np.where(on, np.arange(n), new_idx)
    verts = np.vstack([v, mv[keep]])
    faces2 = remap[f][:, ::-1]
    uv = np.vstack([pm.uv, pm.uv[keep] * [1, 1]])
    tags = np.concatenate([pm.boundary_tag, pm.boundary_tag[keep]])
    faces = np.vstack([f, faces2])
    bnd = boundary_vertices(faces, len(verts))
    tags = np.array([t if b else "" for t, b in zip(tags, bnd)], dtype=object)
    return PanelMesh(pm.label, verts, faces, uv, tags, dict(pm.meta, mirrored="welded"))


def mirror_copy(pm: PanelMesh, label: str) -> PanelMesh:
    faces = [tuple(reversed(tuple(f))) for f in pm.faces]
    return PanelMesh(label, pm.verts * [1, -1, 1], faces, pm.uv.copy(), pm.boundary_tag.copy(), dict(pm.meta, mirrored="copy"))


FOLD_KEEP = 0.02


def _guard_folds(v, v2, faces, n, bverts, shrink, keep: float = None, passes: int = 24):
    keep = FOLD_KEEP if keep is None else keep
    F = np.asarray(faces)
    moved = np.zeros(len(v), bool)
    moved[bverts] = np.linalg.norm(v2[bverts] - v[bverts], axis=1) > 0
    fidx = np.nonzero(moved[F].any(1))[0]
    if not len(fidx):
        return v2, {"guarded_vertices": 0}
    Fi = F[fidx]

    def area_vec(P, Q):
        a, b, c, d = (P[Q[:, k]] for k in range(4))
        return 0.5 * np.cross(c - a, d - b)
    a0 = area_vec(v, Fi)
    a0n = np.linalg.norm(a0, axis=1)
    nrm = a0 / np.maximum(a0n[:, None], 1e-30)
    disp = v2 - v
    scale = np.ones(len(v))
    guarded = set()
    for _ in range(passes):
        cur = v + disp * scale[:, None]
        a1 = (area_vec(cur, Fi) * nrm).sum(1)
        # also every triangle of the quad (either diagonal) must keep its orientation
        bad = a1 < keep * a0n
        for d0, d1, d2 in ((0, 1, 2), (0, 2, 3), (0, 1, 3), (1, 2, 3)):
            t = 0.5 * (np.cross(cur[Fi[:, d1]] - cur[Fi[:, d0]], cur[Fi[:, d2]] - cur[Fi[:, d0]]) * nrm).sum(1)
            t0 = 0.5 * (np.cross(v[Fi[:, d1]] - v[Fi[:, d0]], v[Fi[:, d2]] - v[Fi[:, d0]]) * nrm).sum(1)
            bad |= (t0 > 0) & (t < keep * t0)  # only triangles that were positive in the design
        if not bad.any():
            break
        vs = np.unique(Fi[bad].ravel())
        vs = vs[moved[vs]]
        scale[vs] *= 0.5
        guarded.update(int(i) for i in vs)
    kept = [float(shrink[i] * scale[i]) for i in guarded]
    return v + disp * scale[:, None], {"guarded_vertices": len(guarded),
                                       "min_kept_shrink_m": round(min(kept), 5) if kept else None}


def finish_panel(pm: PanelMesh, gap: float, radius: float, depth_for: Callable[[str], float], keep_open: Callable[[np.ndarray], np.ndarray] | None = None,
                 roll_segments: int = 3, flange_normal: Callable[[np.ndarray], np.ndarray | None] | None = None,
                 flange_scale: Callable[[np.ndarray], np.ndarray] | None = None, fold_guard: bool = False,
                 gap_for: Callable[[str], float] | None = None, seam_clearance: float = 0.0) -> PanelMesh:
    """Shrink the panel's boundary by half the panel gap plus the edge radius, then roll the edge
    under with a quarter-round of ``radius`` and a return flange whose depth depends on what the
    neighbour across the boundary is (another panel, an opening, nothing).

    ``keep_open(verts)`` marks boundary vertices that must not be touched (symmetry plane).
    ``flange_normal(p)`` (V2, optional): per boundary position, the normal the return flange runs
    against (e.g. the seam bisector of this panel and its neighbour, so neighbouring flanges stay
    parallel instead of converging and crossing at convex seams); NaN rows keep the panel's own
    normal. ``flange_scale(p)`` (V2, optional): per boundary position, a factor on the flange
    depth (short flanges where three or more panels meet, so their flanges cannot cross).
    ``fold_guard`` (V2, optional): after the shrink, any face touching a moved boundary vertex
    must keep at least ``FOLD_KEEP`` of its design area and its orientation; where it would not
    (cells narrower across the boundary than the shrink, e.g. inside an acute panel tip), the
    shrink of that vertex is halved until it does. The local gap is then narrower than nominal;
    the number of guarded vertices and the smallest kept shrink are recorded in ``meta``.
    ``gap_for(tag)`` (V2, optional): the shut-line gap per boundary tag (the neighbour across the
    boundary) instead of one ``gap`` for every boundary, e.g. no gap against glass, which is
    bonded into its aperture and carries its own clearance.
    ``seam_clearance`` (V2, optional, with ``flange_normal``): every roll and flange point of a
    boundary vertex that has a neighbour across the seam is kept at least ``seam_clearance / 2``
    on this panel's side of the seam plane (through the design boundary, containing the boundary
    tangent and the seam bisector). Where the seam runs over a sharp crest the two panels' bisector
    flanges otherwise converge and overlap behind the shut line."""
    v = pm.verts.copy()
    f = pm.faces
    n = vertex_normals(v, f)
    bedges = boundary_edges(f)
    if not bedges:
        return pm
    # Inward direction per boundary vertex: perpendicular to the boundary in the tangent plane.
    inward = np.zeros_like(v)
    for a, b in bedges:
        d = v[b] - v[a]
        # Faces wind counter-clockwise seen from outside, so interior is to the left of a->b.
        left = np.cross(n[a] + n[b], d)
        inward[a] += unit(left)
        inward[b] += unit(left)
    bverts = sorted({a for a, _ in bedges} | {b for _, b in bedges})
    fixed = keep_open(v[bverts]) if keep_open else np.zeros(len(bverts), bool)
    nxt = {a: b for a, b in bedges}
    prv = {b: a for a, b in bedges}
    shrink = np.zeros(len(v))
    for k, i in enumerate(bverts):
        if fixed[k]:
            continue
        d = unit(inward[i])
        # Mitre: at a corner the two edge offsets meet further in.
        e1 = unit(v[i] - v[prv[i]]) if i in prv else None
        e2 = unit(v[nxt[i]] - v[i]) if i in nxt else None
        mit = 1.0
        if e1 is not None and e2 is not None:
            c = float(np.clip(np.dot(e1, e2), -1, 1))
            mit = min(2.0, 1.0 / max(0.5, np.sqrt((1 + c) / 2)))
        inward[i] = d
        g = gap if gap_for is None else gap_for(str(pm.boundary_tag[i]) if pm.boundary_tag[i] else "open")
        shrink[i] = (g / 2 + radius) * mit
    v2 = v + inward * shrink[:, None]
    # Do not let the shrink cross the next row: clamp by the distance to the interior neighbour.
    nbr: dict = {}
    for face in f:
        for k in range(4):
            a, b = int(face[k]), int(face[(k + 1) % 4])
            nbr.setdefault(a, set()).add(b)
            nbr.setdefault(b, set()).add(a)
    bset = set(bverts)
    for i in bverts:
        inner = [j for j in nbr[i] if j not in bset]
        if inner and shrink[i] > 0:
            dmin = min(np.linalg.norm(v[j] - v[i]) for j in inner)
            if shrink[i] > 0.6 * dmin:
                v2[i] = v[i] + inward[i] * 0.6 * dmin
    guard_info = None
    if fold_guard:
        v2, guard_info = _guard_folds(v, v2, f, n, bverts, shrink)
    verts = [v2]
    faces = [f]
    tags = pm.boundary_tag
    cur = {i: i for i in bverts}
    nv = len(v2)
    rings = []
    angles = np.linspace(0, np.pi / 2, roll_segments + 1)[1:]
    for ang in angles:
        rings.append(("roll", ang))
    rings.append(("flange", None))
    nf = n.copy()
    if flange_normal is not None:
        fb = flange_normal(v[bverts])
        ok = np.all(np.isfinite(fb), axis=1)
        nf[np.array(bverts)[ok]] = fb[ok]
    has_nb = np.zeros(len(v), bool)
    if flange_normal is not None:
        has_nb[np.array(bverts)[ok]] = True
    fs = np.ones(len(v))
    if flange_scale is not None:
        fs[np.array(bverts)] = flange_scale(v[bverts])
    for kind, ang in rings:
        new = {}
        pts = []
        for k, i in enumerate(bverts):
            if fixed[k]:
                new[i] = cur[i]
                continue
            base = v2[i]
            out = -inward[i]
            if kind == "roll":
                p = base + out * radius * np.sin(ang) - n[i] * radius * (1 - np.cos(ang))
            else:
                p = base + out * radius - n[i] * radius - nf[i] * depth_for(str(tags[i]) if tags[i] else "open") * fs[i]
            if seam_clearance > 0 and has_nb[i] and i in nxt and i in prv:
                # One seam plane per adjacent boundary edge (they differ at a panel corner, where
                # the boundary turns and a single averaged tangent would put the plane askew).
                e_in, e_out = unit(v[i] - v[prv[i]]), unit(v[nxt[i]] - v[i])
                tangents = [unit(e_in + e_out)] if np.dot(e_in, e_out) > 0.7 else [e_in, e_out]
                for tg in tangents:
                    m = np.cross(tg, nf[i])
                    if np.linalg.norm(m) < 1e-9:
                        continue
                    m = unit(m)
                    if np.dot(m, inward[i]) < 0:
                        m = -m
                    dd = float(np.dot(p - v[i], m))
                    if dd < seam_clearance / 2:
                        p = p + m * (seam_clearance / 2 - dd)
            new[i] = nv + len(pts)
            pts.append(p)
        if pts:
            verts.append(np.array(pts))
        quads = []
        for a, b in bedges:
            ka, kb = bverts.index(a), bverts.index(b)
            if fixed[ka] and fixed[kb]:
                continue
            # Boundary edge a->b has the panel on its left; the new strip continues outward.
            quads.append((cur[b], cur[a], new[a], new[b]))
        if quads:
            faces.append(np.array(quads))
        nv += len(pts)
        cur = new
    flist = []
    for arr in faces:
        for fc in arr:
            q = [int(x) for x in fc]
            q = [x for k, x in enumerate(q) if x != q[k - 1]]  # drop repeated (collapsed) corners
            if len(q) >= 3:
                flist.append(tuple(q))
    out = PanelMesh(pm.label, np.vstack(verts), flist, pm.uv, np.concatenate([tags, np.full(nv - len(v2), "", dtype=object)]),
                    dict(pm.meta, gap=gap, edge_radius=radius))
    out.meta["flange_rings"] = len(rings)
    if guard_info is not None:
        out.meta["fold_guard"] = guard_info
    # Degenerate strip quads (where a fixed vertex meets a moved one) collapse to triangles; keep
    # them as quads with a repeated vertex removed downstream.
    return out
