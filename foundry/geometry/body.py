"""Body cage with wheel arches built into the topology (Phase 2A.1).

Replaces the Phase 2A approach (loft, then cut wheel wells with an exact boolean). The boolean
split the well-liner faces next to their corners, and every triangulation of those polygons
produced needle triangles (root cause recorded in benchmarks/v2/phase2a1/sliver_root_cause.json).

Here the wells are part of the cage from the start:

* Stations are placed exactly where each arch meets the underbody, plus adaptive density.
* Around each arch, nested U-shaped paths of the structured grid are warped onto concentric arcs:
  the lip loop, two support loops, then a blend back to the untouched grid. These are the
  controlled arch edge loops.
* The cells inside the lip are removed and replaced by a liner band: a rolled lip (a fillet of
  radius `lip_radius_m` from the side surface into the well) and a cylindrical liner down to the
  well depth. Its end columns are the underbody grid vertices, so the well is open at the bottom
  where the tyre sits, and the underbody gets a matching notch.
* A structured inner cap (transfinite / Coons patch) closes the well.
* Nose and tail are closed by domed Coons patches instead of a triangle fan.

Everything is quads. The result is symmetric about Y = 0 and closed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

from foundry.geometry.curves import moving_average, quadratic_bezier, resample_polyline
from foundry.geometry.loft import LoftSettings, _ring_from_half, _trim_end, _trim_start
from foundry.geometry.meshdata import MeshData

BODY = "body"
LINER = "liner"


@dataclass
class BodySettings:
    n_bottom: int = 12
    n_side: int = 34
    n_top: int = 12
    stations: int = 84
    station_mode: str = "adaptive"  # "adaptive" (curvature-driven) or "cosine" (Phase 2A)
    adaptive_strength: float = 4.0
    end_radius_m: float = 0.05
    end_rings: int = 4
    rocker_radius_m: float = 0.07
    top_radius_m: float = 0.10
    crown_m: float = 0.03
    cap_dome_m: float = 0.015
    bottom_grading: float = 1.35  # geometric growth of underbody loop spacing away from the rocker
    well_depth_m: float = 0.30
    lip_radius_m: float = 0.012
    support_offsets_m: tuple = (0.008, 0.022)
    blend_rings: int = 2
    arch_clearance_m: float = 0.0


# ---------------------------------------------------------------- sections

def _graded(pts: np.ndarray, n: int, ratio: float) -> np.ndarray:
    """Resample an open polyline to n+1 points with segment lengths growing geometrically from the
    END of the polyline toward its start (so spacing is finest at the end)."""
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    s = np.concatenate([[0.0], np.cumsum(seg)])
    w = ratio ** np.arange(n)[::-1]  # largest first, smallest at the end
    t = np.concatenate([[0.0], np.cumsum(w)]) / w.sum() * s[-1]
    return np.column_stack([np.interp(t, s, pts[:, k]) for k in range(pts.shape[1])])


def half_section(zb: float, zt: float, w: float, width_fn, s: BodySettings, dense: bool = False) -> np.ndarray:
    """Like loft.half_section, but the underbody segment is graded toward the rocker so the first
    loops inside the rocker match the rolled arch lip. dense=True returns a fine polyline used for
    surface lookups."""
    height = max(zt - zb, 1e-3)
    crown = min(s.crown_m, 0.15 * height)
    z_edge = zt - crown
    zs = np.linspace(zb, z_edge, 160)
    f = np.maximum(width_fn(zs), 1e-3)
    y_side = w * f / f.max()
    side = np.column_stack([y_side, zs])
    bottom = np.column_stack([np.linspace(0.0, y_side[0], 48), np.full(48, zb)])
    yt = np.linspace(y_side[-1], 0.0, 64)
    top = np.column_stack([yt, zt - crown * (yt / max(y_side[-1], 1e-6)) ** 2])
    r_b = min(s.rocker_radius_m, 0.25 * height, 0.3 * y_side[0])
    r_t = min(s.top_radius_m, 0.3 * height, 0.3 * y_side[-1])
    b_tr = _trim_end(bottom, r_b)
    s_tr = _trim_end(_trim_start(side, r_b), r_t)
    t_tr = _trim_start(top, r_t)
    tt = np.linspace(0.0, 1.0, 33)
    fil_b = quadratic_bezier(b_tr[-1], bottom[-1], s_tr[0], tt)
    fil_t = quadratic_bezier(s_tr[-1], side[-1], t_tr[0], tt)
    seg_bottom = np.vstack([b_tr, fil_b[1:17]])
    seg_side = np.vstack([fil_b[16:], s_tr[1:], fil_t[1:17]])
    seg_top = np.vstack([fil_t[16:], t_tr[1:]])
    if dense:
        return seg_side  # rocker fillet midpoint -> top fillet midpoint; z increases monotonically
    a = _graded(seg_bottom, s.n_bottom, s.bottom_grading)
    b = resample_polyline(seg_side, s.n_side + 1)
    c = resample_polyline(seg_top, s.n_top + 1)
    half = np.vstack([a, b[1:], c[1:]])
    half[0, 0] = 0.0
    half[-1, 0] = 0.0
    return half


class Surface:
    """Evaluate the lofted side surface: y as a function of (x, z) on the rocker-to-shoulder band."""

    def __init__(self, profile: dict[str, Any], s: BodySettings):
        self.xs = np.asarray(profile["x"], dtype=float)
        self.zt = np.asarray(profile["z_top"], dtype=float)
        self.zb = np.asarray(profile["z_bottom"], dtype=float)
        self.hw = np.asarray(profile["half_width"], dtype=float)
        fz = np.asarray(profile["front_profile"]["z"], dtype=float)
        fw = np.asarray(profile["front_profile"]["half_width"], dtype=float)
        self.width_fn = lambda z: np.interp(z, fz, fw, left=fw[0], right=fw[-1])
        self.s = s

    def params(self, x: float) -> tuple[float, float, float]:
        return (float(np.interp(x, self.xs, self.zb)), float(np.interp(x, self.xs, self.zt)), float(np.interp(x, self.xs, self.hw)))

    def section(self, x: float) -> np.ndarray:
        zb, zt, w = self.params(x)
        return half_section(zb, zt, w, self.width_fn, self.s)

    def y_at(self, x: float, z: float) -> float:
        zb, zt, w = self.params(x)
        side = half_section(zb, zt, w, self.width_fn, self.s, dense=True)
        # The side segment is single-valued in z from the rocker corner to the shoulder corner.
        order = np.argsort(side[:, 1])
        return float(np.interp(z, side[order, 1], side[order, 0]))


# ---------------------------------------------------------------- stations

def station_positions(profile: dict[str, Any], s: BodySettings, forced: list[float]) -> np.ndarray:
    xs = np.asarray(profile["x"], dtype=float)
    # The end rings add end_radius and the domed cap adds cap_dome beyond the last station, so the
    # stations stop that far inside the reference length.
    lo, hi = xs[0] + s.end_radius_m + s.cap_dome_m, xs[-1] - s.end_radius_m - s.cap_dome_m
    if s.station_mode == "cosine":
        u = np.linspace(0.0, 1.0, s.stations)
        u = 0.45 * u + 0.55 * (1 - np.cos(np.pi * u)) / 2.0
        base = lo + (hi - lo) * u
    else:
        # Equidistribute a monitor of profile curvature: more stations where the silhouette bends.
        grid = np.linspace(lo, hi, 600)
        mon = np.ones_like(grid)
        for key in ("z_top", "half_width", "z_bottom"):
            y = np.interp(grid, xs, np.asarray(profile[key], dtype=float))
            d2 = np.abs(np.gradient(np.gradient(y, grid), grid))
            mon += s.adaptive_strength * d2 / max(np.percentile(d2, 95), 1e-9) / 3.0
        mon = moving_average(mon, 15)
        cdf = np.concatenate([[0.0], np.cumsum(0.5 * (mon[1:] + mon[:-1]) * np.diff(grid))])
        base = np.interp(np.linspace(0, cdf[-1], s.stations), cdf, grid)
    spacing = (hi - lo) / s.stations
    keep = [x for x in base if all(abs(x - f) > 0.45 * spacing for f in forced)]
    return np.sort(np.concatenate([keep, forced]))


# ---------------------------------------------------------------- main builder

def build_body(profile: dict[str, Any], s: BodySettings | None = None, name: str = "FP01_Body_Cage") -> MeshData:
    s = s or BodySettings()
    if s.n_bottom != s.n_top:
        raise ValueError("n_bottom must equal n_top so the end caps fill with a structured patch")
    surf = Surface(profile, s)
    arches = sorted(profile.get("arches", []), key=lambda a: a["x"])
    n_half = s.n_bottom + s.n_side + s.n_top + 1
    m = 2 * (n_half - 1)
    nb = s.n_bottom
    top_corner = s.n_bottom + s.n_side

    # Stations exactly where each liner cylinder (radius R) meets the underbody.
    forced, arch_x_ends = [], []
    for a in arches:
        R = a["radius"] + s.arch_clearance_m
        zb_c = surf.params(a["x"])[0]
        dz = a["z"] - zb_c
        if R <= abs(dz):
            raise ValueError(f"arch at x={a['x']} does not reach the underbody")
        half = float(np.sqrt(R ** 2 - dz ** 2))
        arch_x_ends.append((a["x"] - half, a["x"] + half))
        forced += [a["x"] - half, a["x"] + half]
    station_x = station_positions(profile, s, forced)

    rings = [_ring_from_half(surf.section(float(x))) for x in station_x]
    ring_x = [float(x) for x in station_x]

    def end_rings(base: np.ndarray, x0: float, direction: float):
        centroid = base.mean(axis=0)
        reach = float(np.max(np.linalg.norm(base - centroid, axis=1)))
        out, ox = [], []
        for k in range(1, s.end_rings + 1):
            th = 0.5 * np.pi * k / s.end_rings
            shrink = min(0.9, 2.0 * s.end_radius_m / max(reach, 1e-6)) * (1 - np.cos(th))
            out.append(centroid + (base - centroid) * (1.0 - shrink))
            ox.append(x0 + direction * s.end_radius_m * np.sin(th))
        return out, ox

    rr, rx = end_rings(rings[0], ring_x[0], -1.0)
    fr, fx = end_rings(rings[-1], ring_x[-1], +1.0)
    rings = rr[::-1] + rings + fr
    ring_x = rx[::-1] + ring_x + fx
    n_rings = len(rings)
    off = s.end_rings  # index of the first real station

    V = np.vstack([np.column_stack([np.full(m, x), r]) for x, r in zip(ring_x, rings)]).astype(float)

    def vid(i: int, j: int) -> int:
        return i * m + (j % m)

    def mirror_j(j: int) -> int:
        return (m - j) % m

    removed: set[tuple[int, int]] = set()  # (ring i, cell j) quads removed from the grid
    new_faces: list[tuple[list[int], str, list[tuple[float, float]]]] = []
    arch_meta = []
    # UV layout: skin +Y in u [0, 0.44], skin -Y in [0.45, 0.89], -Y wells [0.91, 0.95], +Y wells
    # [0.955, 0.995] (v 0.50-0.97), end caps [0.94, 0.99] (v 0.02-0.46).
    uv_boxes = [(0.955, 0.50, 0.995, 0.61), (0.955, 0.62, 0.995, 0.73), (0.955, 0.74, 0.995, 0.85), (0.955, 0.86, 0.995, 0.97)]
    box_k = 0

    for a, (x_l, x_r) in zip(arches, arch_x_ends):
        xc, zc, R = a["x"], a["z"], a["radius"] + s.arch_clearance_m
        i_l = off + int(np.argmin(np.abs(station_x - x_l)))
        i_r = off + int(np.argmin(np.abs(station_x - x_r)))
        # top loop of the hole: first side loop clearly above the lip at the arch centre
        i_mid = (i_l + i_r) // 2
        r0 = R + s.lip_radius_m
        j1 = None
        for j in range(nb + 2, top_corner - len(s.support_offsets_m)):
            if V[vid(i_mid, j), 2] > zc + r0 + 0.015:
                j1 = j
                break
        if j1 is None:
            raise ValueError("body is too low above the arch to fit the lip and support loops")
        # underbody loop at the well's inner wall (well depth measured from the rocker)
        y_rock = V[vid(i_l, nb), 1]
        j_w = int(np.argmin([abs(V[vid(i_l, j), 1] - (y_rock - s.well_depth_m)) for j in range(0, nb)]))
        j_w = min(j_w, nb - 2)
        h = j1 - nb
        B = i_r - i_l
        # Loops available between the lip and the shoulder line: the lip and both support loops are
        # required; blend loops are added only where the fender is tall enough.
        available = (top_corner - 1) - j1
        # Always keep at least one blend loop: ending the warp on a support loop next to the
        # untouched grid leaves a crease. Where the fender is short, a support loop is traded for it.
        if available < 2:
            raise ValueError(f"arch at x={xc}: only {available} loops above the lip; at least 2 are needed")
        n_support = min(len(s.support_offsets_m), available - 1)
        n_blend = min(s.blend_rings, available - n_support)
        k_total = n_support + n_blend
        if i_l - k_total - 1 < off or i_r + k_total + 1 > n_rings - off - 1:
            raise ValueError("not enough stations around the arch for its support loops")

        # --- warp nested U paths onto concentric arcs (+Y side; -Y is mirrored afterwards)
        def u_path(k: int) -> list[tuple[int, int]]:
            jj = j1 + k
            left = [(i_l - k, j) for j in range(nb, jj + 1)]
            top = [(i, jj) for i in range(i_l - k + 1, i_r + k + 1)]
            right = [(i_r + k, j) for j in range(jj - 1, nb - 1, -1)]
            return left + top + right

        radii = [r0] + [r0 + o for o in s.support_offsets_m[:n_support]]
        fixed: set[tuple[int, int]] = set()
        for k in range(n_support + 1):
            path = u_path(k)
            orig = np.array([[V[vid(i, j), 0], V[vid(i, j), 2]] for i, j in path])
            seg = np.linalg.norm(np.diff(orig, axis=0), axis=1)
            frac = np.concatenate([[0.0], np.cumsum(seg)]) / max(seg.sum(), 1e-9)
            Rk = radii[k]
            zl, zr = orig[0, 1], orig[-1, 1]
            xl = xc - np.sqrt(max(Rk ** 2 - (zl - zc) ** 2, 1e-9))
            xr = xc + np.sqrt(max(Rk ** 2 - (zr - zc) ** 2, 1e-9))
            th_l = np.arctan2(zl - zc, xl - xc) % (2 * np.pi)
            th_r = np.arctan2(zr - zc, xr - xc)
            th = th_l + frac * (th_r - th_l)
            for (i, j), a_ in zip(path, th):
                V[vid(i, j), 0] = xc + Rk * np.cos(a_)
                V[vid(i, j), 2] = zc + Rk * np.sin(a_)
                fixed.add((i, j))

        # Harmonic relaxation of the surrounding grid in the side (x, z) plane: the lip and support
        # loops stay on their arcs, the box border stays put, interior vertices settle smoothly.
        pad = n_support + 6
        i0, i1_ = max(off + 1, i_l - pad), min(n_rings - off - 2, i_r + pad)
        jj0, jj1 = nb, top_corner
        free = [(i, j) for i in range(i0 + 1, i1_) for j in range(jj0 + 1, jj1)
                if (i, j) not in fixed and not (i_l <= i <= i_r and j <= j1)]
        for _ in range(400):
            upd = {}
            for i, j in free:
                nbrs = [(i - 1, j), (i + 1, j), (i, j - 1), (i, j + 1)]
                if any(i_l <= ni <= i_r and nj < j1 and (ni, nj) not in fixed for ni, nj in nbrs):
                    continue  # never pull toward vertices inside the opening
                upd[(i, j)] = np.mean([[V[vid(ni, nj), 0], V[vid(ni, nj), 2]] for ni, nj in nbrs], axis=0)
            for (i, j), (x, z) in upd.items():
                V[vid(i, j), 0], V[vid(i, j), 2] = x, z
        moved = list(fixed) + free
        for i, j in moved:
            x, z = V[vid(i, j), 0], V[vid(i, j), 2]
            y = surf.y_at(x, z)
            V[vid(i, j)] = [x, y, z]
            V[vid(i, mirror_j(j))] = [x, -y, z]
        n_blend = len(free)

        # --- remove the hole cells on both sides
        for i in range(i_l, i_r):
            for j in range(j_w, j1):
                removed.add((i, j))
                removed.add((i, (m - j - 1) % m))

        # --- liner band: rows from the lip (row 0) inward; end columns are underbody grid vertices
        lip = u_path(0)
        n_arc = len(lip)
        rows = nb - j_w  # rows 1..rows are new; row r ends at loop nb - r
        band_ids = [[vid(i, j) for i, j in lip]]
        lip_xyz = np.array([V[vid(i, j)] for i, j in lip])
        fr_arc = np.linspace(0.0, 1.0, n_arc)
        y_lip_l, y_lip_r = lip_xyz[0, 1], lip_xyz[-1, 1]
        # every liner row follows the angle of its lip vertex, so band quads never twist
        lip_ang = np.unwrap(np.arctan2(lip_xyz[:, 2] - zc, lip_xyz[:, 0] - xc))
        for r in range(1, rows + 1):
            el = V[vid(i_l, nb - r)]
            er = V[vid(i_r, nb - r)]
            depth_l, depth_r = y_lip_l - el[1], y_lip_r - er[1]
            row = [vid(i_l, nb - r)]
            th_l = np.arctan2(el[2] - zc, el[0] - xc) % (2 * np.pi)
            th_r = np.arctan2(er[2] - zc, er[0] - xc)
            rad_l = np.hypot(el[0] - xc, el[2] - zc)
            rad_r = np.hypot(er[0] - xc, er[2] - zc)
            for q in range(1, n_arc - 1):
                f = fr_arc[q]
                depth = (1 - f) * depth_l + f * depth_r
                if depth < s.lip_radius_m:  # rolled lip: fillet from the skin into the liner
                    phi = np.arccos(np.clip(1 - depth / s.lip_radius_m, -1, 1))
                    rad = R + s.lip_radius_m - s.lip_radius_m * np.sin(phi)
                else:
                    rad = R
                w_end = np.clip(1.0 - min(f, 1 - f) / 0.12, 0.0, 1.0) ** 2  # pull toward the end vertices
                rad = (1 - w_end) * rad + w_end * ((1 - f) * rad_l + f * rad_r)
                end_ang = (1 - f) * np.unwrap([lip_ang[0], th_l])[1] + f * np.unwrap([lip_ang[-1], th_r])[1]
                ang = (1 - w_end) * lip_ang[q] + w_end * end_ang
                x = xc + rad * np.cos(ang)
                z = zc + rad * np.sin(ang)
                y = lip_xyz[q, 1] - depth
                V = np.vstack([V, [x, y, z], [x, -y, z]])
                row.append(len(V) - 2)
            row.append(vid(i_r, nb - r))
            band_ids.append(row)

        # --- inner cap (Coons patch) between the last band row and the underbody line j_w
        last = band_ids[-1]
        bottom = [vid(i, j_w) for i in range(i_l, i_r + 1)]
        P = lambda idx: V[idx]  # noqa: E731
        cap = [[None] * (B + 1) for _ in range(h + 1)]
        for u in range(B + 1):
            cap[0][u] = bottom[u]
            cap[h][u] = last[h + u]
        for v in range(h + 1):
            cap[v][0] = last[v]
            cap[v][B] = last[2 * h + B - v]
        c00, c10, c01, c11 = P(bottom[0]), P(bottom[B]), P(last[h]), P(last[h + B])
        for v in range(1, h):
            for u in range(1, B):
                su, tv = u / B, v / h
                p = ((1 - su) * P(last[v]) + su * P(last[2 * h + B - v]) + (1 - tv) * P(bottom[u]) + tv * P(last[h + u])
                     - ((1 - su) * (1 - tv) * c00 + su * (1 - tv) * c10 + (1 - su) * tv * c01 + su * tv * c11))
                V = np.vstack([V, p, p * [1, -1, 1]])
                cap[v][u] = len(V) - 2

        # --- faces (+Y and mirrored -Y), with UVs in this well's box
        box = uv_boxes[box_k % 4]
        box_k += 1
        u0, v0, u1, v1 = box
        vb = v0 + 0.45 * (v1 - v0)

        def band_uv(r: int, q: int):
            return (u0 + q / (n_arc - 1) * (u1 - u0), v1 - r / rows * (v1 - vb))

        def cap_uv(v: int, u: int):
            return (u0 + 0.1 * (u1 - u0) + u / B * 0.8 * (u1 - u0), v0 + v / h * 0.9 * (vb - v0))

        # The rolled lip (rows inside the fillet) is body panel; the liner starts where the fillet ends.
        row_depth = [0.0] + [lip_xyz[0, 1] - V[vid(i_l, nb - r), 1] for r in range(1, rows + 1)]
        for r in range(rows):
            mat = BODY if row_depth[r + 1] <= s.lip_radius_m * 1.05 else LINER
            for q in range(n_arc - 1):
                quad = [band_ids[r][q], band_ids[r][q + 1], band_ids[r + 1][q + 1], band_ids[r + 1][q]]
                new_faces.append((quad, mat, [band_uv(r, q), band_uv(r, q + 1), band_uv(r + 1, q + 1), band_uv(r + 1, q)]))
        for v in range(h):
            for u in range(B):
                quad = [cap[v][u], cap[v][u + 1], cap[v + 1][u + 1], cap[v + 1][u]]
                new_faces.append((quad, LINER, [cap_uv(v, u), cap_uv(v, u + 1), cap_uv(v + 1, u + 1), cap_uv(v + 1, u)]))
        arch_meta.append({"x": xc, "z": zc, "radius": R, "lip_radius_m": s.lip_radius_m, "stations": [i_l, i_r],
                          "lip_loop_top": j1, "well_floor_loop": j_w, "support_loops": n_support,
                          "relaxed_vertices": n_blend, "lip_loop_radius_m": round(r0, 4)})

    # ---------------------------------------------------------------- skin faces and UVs
    x_lo, x_hi = ring_x[0], ring_x[-1]

    def u_of(x: float, plus: bool) -> float:
        t = (x - x_lo) / (x_hi - x_lo)
        return 0.44 * t if plus else 0.45 + 0.44 * t

    def v_of(j: int) -> float:
        jj = j if j < n_half else m - j
        return jj / float(n_half - 1)

    faces: list[list[int]] = []
    uvs: list[list[tuple[float, float]]] = []
    mats: list[str] = []
    for i in range(n_rings - 1):
        for j in range(m):
            if (i, j) in removed:
                continue
            j2 = (j + 1) % m
            faces.append([vid(i, j), vid(i, j2), vid(i + 1, j2), vid(i + 1, j)])
            plus = j < n_half - 1
            vj, vj2 = v_of(j), v_of(j2)
            ui, ui1 = u_of(ring_x[i], plus), u_of(ring_x[i + 1], plus)
            uvs.append([(ui, vj), (ui, vj2), (ui1, vj2), (ui1, vj)])
            mats.append(BODY)

    # ---------------------------------------------------------------- domed Coons end caps
    nt2 = 2 * s.n_top

    def cap_patch(ring_i: int, direction: float, box: tuple[float, float, float, float]):
        nonlocal V
        ring = [vid(ring_i, j) for j in range(m)]
        # sides of the ring: bottom (through j=0), +Y side, top, -Y side
        bottom = [ring[(j) % m] for j in range(-nb, nb + 1)]  # from -Y rocker to +Y rocker
        plus = [ring[j] for j in range(nb, top_corner + 1)]
        top = [ring[j % m] for j in range(top_corner, top_corner + nt2 + 1)][::-1]  # from -Y top corner to +Y top corner
        minus = [ring[(m - j) % m] for j in range(nb, top_corner + 1)]
        U, W = nt2, s.n_side
        grid = [[None] * (U + 1) for _ in range(W + 1)]
        for u in range(U + 1):
            grid[0][u] = bottom[u]
            grid[W][u] = top[u]
        for v in range(W + 1):
            grid[v][0] = minus[v]
            grid[v][U] = plus[v]
        c00, c10, c01, c11 = V[grid[0][0]], V[grid[0][U]], V[grid[W][0]], V[grid[W][U]]
        for v in range(1, W):
            for u in range(1, U):
                su, tv = u / U, v / W
                p = ((1 - su) * V[grid[v][0]] + su * V[grid[v][U]] + (1 - tv) * V[grid[0][u]] + tv * V[grid[W][u]]
                     - ((1 - su) * (1 - tv) * c00 + su * (1 - tv) * c10 + (1 - su) * tv * c01 + su * tv * c11))
                p = p.copy()
                p[0] += direction * s.cap_dome_m * (1 - (2 * su - 1) ** 2) * (1 - (2 * tv - 1) ** 2)
                V = np.vstack([V, p])
                grid[v][u] = len(V) - 1
        bu0, bv0, bu1, bv1 = box
        out = []
        for v in range(W):
            for u in range(U):
                quad = [grid[v][u], grid[v][u + 1], grid[v + 1][u + 1], grid[v + 1][u]]
                uv = [(bu0 + uu / U * (bu1 - bu0), bv0 + vv / W * (bv1 - bv0)) for uu, vv in ((u, v), (u + 1, v), (u + 1, v + 1), (u, v + 1))]
                out.append((quad, uv))
        return out

    for quad, uv in cap_patch(0, -1.0, (0.94, 0.02, 0.99, 0.22)) + cap_patch(n_rings - 1, +1.0, (0.94, 0.26, 0.99, 0.46)):
        faces.append(quad)
        uvs.append(uv)
        mats.append(BODY)

    # well faces: +Y as built, -Y mirrored (vertex index +1 for new vertices, mirror_j for grid ones)
    n_grid = n_rings * m

    def mirror_vid(idx: int) -> int:
        if idx < n_grid:
            return (idx // m) * m + mirror_j(idx % m)
        return idx + 1  # new vertices were appended as (+Y, -Y) pairs

    for quad, mat, uv in new_faces:
        faces.append(quad)
        uvs.append(uv)
        mats.append(mat)
        faces.append([mirror_vid(i) for i in quad][::-1])
        uvs.append([(c[0] - 0.045, c[1]) for c in uv][::-1])  # -Y wells use the second column of UV boxes
        mats.append(mat)

    # Fairness on the structured grid, excluding the deliberately warped arch zones.
    fair = _grid_fairness(V[: n_rings * m].reshape(n_rings, m, 3), s, arch_meta, nb, top_corner)

    mesh = MeshData(name, V, faces, uvs, component_type="subd_cage", metadata={
        "fairness": fair,
        "builder": "foundry.geometry.body.build_body",
        "settings": {k: (list(v) if isinstance(v, tuple) else v) for k, v in s.__dict__.items()},
        "stations": int(len(station_x)),
        "rings": int(n_rings),
        "ring_vertices": int(m),
        "half_section_points": int(n_half),
        "edge_loops": {"rocker_line_index": int(nb), "top_character_line_index": int(top_corner)},
        "arches": arch_meta,
        "face_materials": mats,
        "symmetry": "mirror about Y=0, shared centre-line vertices",
    })
    _compact(mesh)
    _orient(mesh)
    return mesh


def _grid_fairness(grid: np.ndarray, s: BodySettings, arch_meta: list, nb: int, top_corner: int) -> dict[str, float]:
    """Same ripple measure as loft.fairness, skipping end rounding and the warped arch zones."""
    from foundry.geometry.curves import turning_angles_deg

    n_rings = grid.shape[0]
    pad = 2 + 6 + 1
    skip = set(range(0, s.end_rings + 1)) | set(range(n_rings - s.end_rings - 1, n_rings))
    for a in arch_meta:
        i_l, i_r = a["stations"]
        skip |= set(range(i_l - pad, i_r + pad + 1))

    def ripple(ang: np.ndarray) -> float:
        if len(ang) < 7:
            return 0.0
        pad_ = np.pad(ang, 2, mode="edge")
        med = np.median(np.lib.stride_tricks.sliding_window_view(pad_, 5), axis=1)
        return float(np.sqrt(np.mean((ang - med) ** 2)))

    keep = [i for i in range(n_rings) if i not in skip]
    across = [ripple(turning_angles_deg(grid[i][nb + 2: top_corner - 1])) for i in keep]
    along = []
    runs, run = [], []
    for i in range(n_rings):
        if i in skip:
            if run:
                runs.append(run)
            run = []
        else:
            run.append(i)
    if run:
        runs.append(run)
    for r in runs:
        if len(r) >= 9:
            for j in range(grid.shape[1]):
                along.append(ripple(turning_angles_deg(grid[r, j])))
    return {
        "section_ripple_deg_p95": round(float(np.percentile(across, 95)), 4),
        "longitudinal_ripple_deg_p95": round(float(np.percentile(along, 95)), 4) if along else None,
        "stations_measured": len(keep),
        "excluded": "end rounding and arch zones (deliberately warped)",
    }


def _compact(mesh: MeshData) -> None:
    """Drop vertices no face uses (grid points inside the removed wheel openings) and reindex."""
    used = np.zeros(len(mesh.vertices), dtype=bool)
    for f in mesh.faces:
        used[f] = True
    remap = -np.ones(len(mesh.vertices), dtype=np.int64)
    remap[used] = np.arange(int(used.sum()))
    mesh.vertices = mesh.vertices[used]
    mesh.faces = [[int(remap[i]) for i in f] for f in mesh.faces]
    mesh.metadata["removed_unused_vertices"] = int((~used).sum())


def _orient(mesh: MeshData) -> None:
    """Make every face's winding agree with its neighbours, then point the whole shell outward."""
    from collections import defaultdict, deque

    faces = mesh.faces
    edge_faces = defaultdict(list)
    for fi, f in enumerate(faces):
        for k in range(len(f)):
            a, b = f[k], f[(k + 1) % len(f)]
            edge_faces[(min(a, b), max(a, b))].append((fi, a < b))
    flipped = [False] * len(faces)
    seen = [False] * len(faces)
    for start in range(len(faces)):
        if seen[start]:
            continue
        seen[start] = True
        q = deque([start])
        while q:
            fi = q.popleft()
            f = faces[fi]
            for k in range(len(f)):
                a, b = f[k], f[(k + 1) % len(f)]
                for fj, _ in edge_faces[(min(a, b), max(a, b))]:
                    if fj == fi or seen[fj]:
                        continue
                    g = faces[fj]
                    # neighbour must traverse the shared edge in the opposite direction
                    same = any(g[t] == a and g[(t + 1) % len(g)] == b for t in range(len(g)))
                    if same != flipped[fi]:
                        flipped[fj] = True
                    seen[fj] = True
                    q.append(fj)
    for fi, fl in enumerate(flipped):
        if fl:
            faces[fi] = faces[fi][::-1]
            if mesh.uvs is not None:
                mesh.uvs[fi] = mesh.uvs[fi][::-1]
    v = mesh.vertices
    tris = mesh.triangles()
    vol = np.einsum("ij,ij->i", v[tris[:, 0]], np.cross(v[tris[:, 1]], v[tris[:, 2]])).sum()
    if vol < 0:
        mesh.faces = [f[::-1] for f in mesh.faces]
        if mesh.uvs is not None:
            mesh.uvs = [u[::-1] for u in mesh.uvs]
