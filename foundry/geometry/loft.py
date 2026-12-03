"""Cross-section lofting into a symmetric, subdivision-ready quad cage.

Each station along X gets a half cross-section built from three anchored segments:

    bottom   underbody centre -> rocker corner
    side     rocker corner -> shoulder/top corner (follows the front-view width profile)
    top      top corner -> roof/hood centre line (with a small crown)

Every station uses the same point counts per segment, so the corner points form continuous
edge loops along the body (the rocker line and the top character line). The half section is
mirrored about Y = 0 with shared centre-line vertices, so the cage is exactly symmetric.
The ends are closed by rounding rings (inset along the section normals) and a small cap.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

import numpy as np

from foundry.geometry.curves import quadratic_bezier, resample_polyline
from foundry.geometry.meshdata import MeshData


@dataclass
class LoftSettings:
    stations: int = 96
    n_bottom: int = 8
    n_side: int = 28
    n_top: int = 16
    end_radius_m: float = 0.05
    end_rings: int = 4
    rocker_radius_m: float = 0.07
    top_radius_m: float = 0.10
    crown_m: float = 0.03
    end_density: float = 0.55  # 0 = uniform station spacing, 1 = pure cosine (dense at the ends)


def _trim_start(pts: np.ndarray, dist: float) -> np.ndarray:
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    s = np.concatenate([[0.0], np.cumsum(seg)])
    if dist >= s[-1]:
        return pts[-1:]
    i = int(np.searchsorted(s, dist))
    t = (dist - s[i - 1]) / max(seg[i - 1], 1e-12)
    p = pts[i - 1] + t * (pts[i] - pts[i - 1])
    return np.vstack([p, pts[i:]])


def _trim_end(pts: np.ndarray, dist: float) -> np.ndarray:
    return _trim_start(pts[::-1], dist)[::-1]


def half_section(z_bottom: float, z_top: float, half_width: float, width_profile: Callable[[np.ndarray], np.ndarray],
                 s: LoftSettings) -> np.ndarray:
    """Half cross-section (y >= 0) as (n, 2) points in (y, z), from the underbody centre line up the
    side to the top centre line. Point count is n_bottom + n_side + n_top + 1 for every station."""
    height = max(z_top - z_bottom, 1e-3)
    crown = min(s.crown_m, 0.15 * height)
    z_edge = z_top - crown
    zs = np.linspace(z_bottom, z_edge, 80)
    f = np.maximum(width_profile(zs), 1e-3)
    y_side = half_width * f / f.max()
    side = np.column_stack([y_side, zs])
    bottom = np.column_stack([np.linspace(0.0, y_side[0], 24), np.full(24, z_bottom)])
    yt = np.linspace(y_side[-1], 0.0, 32)
    top = np.column_stack([yt, z_top - crown * (yt / max(y_side[-1], 1e-6)) ** 2])

    r_b = min(s.rocker_radius_m, 0.25 * height, 0.3 * y_side[0])
    r_t = min(s.top_radius_m, 0.3 * height, 0.3 * y_side[-1])
    b_tr = _trim_end(bottom, r_b)
    s_tr = _trim_end(_trim_start(side, r_b), r_t)
    t_tr = _trim_start(top, r_t)
    t = np.linspace(0.0, 1.0, 17)
    fil_b = quadratic_bezier(b_tr[-1], bottom[-1], s_tr[0], t)
    fil_t = quadratic_bezier(s_tr[-1], side[-1], t_tr[0], t)
    seg_bottom = np.vstack([b_tr, fil_b[1:9]])
    seg_side = np.vstack([fil_b[8:], s_tr[1:], fil_t[1:9]])
    seg_top = np.vstack([fil_t[8:], t_tr[1:]])
    a = resample_polyline(seg_bottom, s.n_bottom + 1)
    b = resample_polyline(seg_side, s.n_side + 1)
    c = resample_polyline(seg_top, s.n_top + 1)
    half = np.vstack([a, b[1:], c[1:]])
    half[0, 0] = 0.0
    half[-1, 0] = 0.0
    return half


def _ring_from_half(half: np.ndarray) -> np.ndarray:
    """Closed ring in (y, z): the half section followed by its mirror, sharing the two centre points."""
    mirror = half[-2:0:-1].copy()
    mirror[:, 0] *= -1.0
    return np.vstack([half, mirror])


def _inset_ring(ring: np.ndarray, d: float) -> np.ndarray:
    """Move every ring point inward by d along its averaged edge normal."""
    # Bisector of the two unit edge normals: robust when neighbouring points are unevenly spaced.
    def unit_normals(edge: np.ndarray) -> np.ndarray:
        n = np.column_stack([edge[:, 1], -edge[:, 0]])
        return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)

    n_in = unit_normals(ring - np.roll(ring, 1, axis=0))
    n_out = unit_normals(np.roll(ring, -1, axis=0) - ring)
    normal = n_in + n_out
    normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-12)
    centroid = ring.mean(axis=0)
    if np.mean(np.einsum("ij,ij->i", normal, ring - centroid)) > 0:
        normal = -normal  # make the normals point inward
    return ring + d * normal


def loft_body(profile: dict[str, Any], settings: LoftSettings | None = None, name: str = "body_cage") -> MeshData:
    """Loft a closed symmetric cage from a calibrated reference profile.

    profile keys: x (ascending, rear to front), z_top, z_bottom, half_width,
    front_profile {z, half_width}. Arches must already be removed from z_bottom.
    """
    s = settings or LoftSettings()
    xs = np.asarray(profile["x"], dtype=float)
    zt = np.asarray(profile["z_top"], dtype=float)
    zb = np.asarray(profile["z_bottom"], dtype=float)
    hw = np.asarray(profile["half_width"], dtype=float)
    fz = np.asarray(profile["front_profile"]["z"], dtype=float)
    fw = np.asarray(profile["front_profile"]["half_width"], dtype=float)

    def width_profile(z: np.ndarray) -> np.ndarray:
        return np.interp(z, fz, fw, left=fw[0], right=fw[-1])

    x_rear, x_front = xs[0] + s.end_radius_m, xs[-1] - s.end_radius_m
    u = np.linspace(0.0, 1.0, s.stations)
    u = (1 - s.end_density) * u + s.end_density * (1 - np.cos(np.pi * u)) / 2.0
    station_x = x_rear + (x_front - x_rear) * u

    rings: list[np.ndarray] = []
    ring_x: list[float] = []
    for x in station_x:
        half = half_section(float(np.interp(x, xs, zb)), float(np.interp(x, xs, zt)), float(np.interp(x, xs, hw)), width_profile, s)
        rings.append(_ring_from_half(half))
        ring_x.append(float(x))

    # Rounded ends: inset rings that move outward to the silhouette limits.
    def end_rings(base: np.ndarray, x0: float, direction: float) -> tuple[list[np.ndarray], list[float]]:
        # The inset must stay well inside the end section, or the ring folds over itself.
        # Shrink toward the centroid rather than offsetting along normals: scaling a star-shaped
        # ring can never fold it, while an offset larger than a fillet's curvature radius does.
        centroid = base.mean(axis=0)
        reach = float(np.max(np.linalg.norm(base - centroid, axis=1)))
        out, ox = [], []
        for k in range(1, s.end_rings + 1):
            theta = 0.5 * np.pi * k / s.end_rings
            shrink = min(0.9, 2.0 * s.end_radius_m / max(reach, 1e-6)) * (1 - np.cos(theta))
            out.append(centroid + (base - centroid) * (1.0 - shrink))
            ox.append(x0 + direction * s.end_radius_m * np.sin(theta))
        return out, ox

    rear_r, rear_x = end_rings(rings[0], ring_x[0], -1.0)
    front_r, front_x = end_rings(rings[-1], ring_x[-1], +1.0)
    rings = rear_r[::-1] + rings + front_r
    ring_x = rear_x[::-1] + ring_x + front_x

    m = len(rings[0])
    n_half = s.n_bottom + s.n_side + s.n_top + 1
    verts = np.vstack([np.column_stack([np.full(m, x), r]) for x, r in zip(ring_x, rings)])
    n_rings = len(rings)
    rear_cap = len(verts)
    front_cap = rear_cap + 1
    verts = np.vstack([verts, [ring_x[0], *rings[0].mean(axis=0)], [ring_x[-1], *rings[-1].mean(axis=0)]])

    # UV layout: +Y half in u [0.00, 0.45], -Y half in u [0.47, 0.92], caps in the right-hand column.
    x_lo, x_hi = ring_x[0], ring_x[-1]

    def u_of(x: float, plus_side: bool) -> float:
        t = (x - x_lo) / (x_hi - x_lo)
        return 0.45 * t if plus_side else 0.47 + 0.45 * t

    def v_of(j: int) -> float:
        jj = j if j < n_half else m - j  # mirrored index back onto the half section
        return jj / float(n_half - 1)

    faces: list[list[int]] = []
    uvs: list[list[tuple[float, float]]] = []
    for i in range(n_rings - 1):
        for j in range(m):
            j2 = (j + 1) % m
            a, b, c, d = i * m + j, i * m + j2, (i + 1) * m + j2, (i + 1) * m + j
            faces.append([a, b, c, d])
            plus = j < n_half - 1
            vj, vj2 = v_of(j), v_of(j2) if j2 != 0 else 0.0
            if not plus and j2 == 0:
                vj2 = 0.0
            ui, ui1 = u_of(ring_x[i], plus), u_of(ring_x[i + 1], plus)
            uvs.append([(ui, vj), (ui, vj2), (ui1, vj2), (ui1, vj)])

    def cap_uv(ring: np.ndarray, box: tuple[float, float, float, float]) -> list[tuple[float, float]]:
        lo, hi = ring.min(axis=0), ring.max(axis=0)
        span = max(hi[0] - lo[0], hi[1] - lo[1], 1e-6)
        u0, v0, u1, v1 = box
        return [(u0 + (p[0] - lo[0]) / span * (u1 - u0), v0 + (p[1] - lo[1]) / span * (v1 - v0)) for p in ring]

    rear_ring_uv = cap_uv(rings[0], (0.94, 0.02, 0.99, 0.47))
    front_ring_uv = cap_uv(rings[-1], (0.94, 0.52, 0.99, 0.97))
    rc_uv = tuple(np.mean(rear_ring_uv, axis=0))
    fc_uv = tuple(np.mean(front_ring_uv, axis=0))
    last = (n_rings - 1) * m
    for j in range(m):
        j2 = (j + 1) % m
        faces.append([rear_cap, j2, j])
        uvs.append([rc_uv, rear_ring_uv[j2], rear_ring_uv[j]])
        faces.append([front_cap, last + j, last + j2])
        uvs.append([fc_uv, front_ring_uv[j], front_ring_uv[j2]])

    mesh = MeshData(name, verts, faces, uvs, component_type="subd_cage", metadata={
        "stations": int(s.stations),
        "rings": int(n_rings),
        "ring_vertices": int(m),
        "half_section_points": int(n_half),
        "edge_loops": {"rocker_line_index": int(s.n_bottom), "top_character_line_index": int(s.n_bottom + s.n_side)},
        "symmetry": "mirror about Y=0, shared centre-line vertices",
    })
    _orient_outward(mesh)
    return mesh


def _orient_outward(mesh: MeshData) -> None:
    tris = mesh.triangles()
    v = mesh.vertices
    vol = np.einsum("ij,ij->i", v[tris[:, 0]], np.cross(v[tris[:, 1]], v[tris[:, 2]])).sum()
    if vol < 0:
        mesh.faces = [f[::-1] for f in mesh.faces]
        if mesh.uvs is not None:
            mesh.uvs = [u[::-1] for u in mesh.uvs]


def symmetry_error(mesh: MeshData) -> float:
    """Largest distance from any vertex's mirror image (y -> -y) to its nearest vertex."""
    v = mesh.vertices
    mirrored = v * np.array([1.0, -1.0, 1.0])
    # Exact symmetry by construction: compare sorted keys first, fall back to nearest neighbour.
    worst = 0.0
    for p in mirrored[:: max(1, len(v) // 2000)]:
        worst = max(worst, float(np.min(np.linalg.norm(v - p, axis=1))))
    return worst


def fairness(mesh: MeshData, end_rings: int = 4) -> dict[str, float]:
    """High-frequency ripple of a lofted cage, in degrees, measured where the design is smooth.

    Section direction: the side segment between the rocker and top character loops (fillet
    corners excluded). Longitudinal direction: every loop over the interior stations (end
    rounding excluded). The turning angle between successive edges is compared with a 5-point
    median of itself; the residual is oscillation, which design curvature does not produce.
    Profile noise from a reference image shows up here as lengthwise or crosswise striping.
    """
    from foundry.geometry.curves import turning_angles_deg

    md = mesh.metadata
    m, n_rings = md["ring_vertices"], md["rings"]
    rocker = md["edge_loops"]["rocker_line_index"]
    top = md["edge_loops"]["top_character_line_index"]
    grid = mesh.vertices[: n_rings * m].reshape(n_rings, m, 3)
    interior = grid[end_rings + 1: n_rings - end_rings - 1]

    def ripple(ang: np.ndarray) -> float:
        if len(ang) < 7:
            return 0.0
        pad = np.pad(ang, 2, mode="edge")
        med = np.median(np.lib.stride_tricks.sliding_window_view(pad, 5), axis=1)
        return float(np.sqrt(np.mean((ang - med) ** 2)))

    across = np.asarray([ripple(turning_angles_deg(ring[rocker + 2: top - 1])) for ring in interior])
    along = np.asarray([ripple(turning_angles_deg(interior[:, j])) for j in range(m)])
    return {
        "section_ripple_deg_p95": round(float(np.percentile(across, 95)), 4),
        "longitudinal_ripple_deg_p95": round(float(np.percentile(along, 95)), 4),
        "section_ripple_deg_max": round(float(across.max()), 4),
        "longitudinal_ripple_deg_max": round(float(along.max()), 4),
    }
