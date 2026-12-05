"""Parametric component generators: wheels (tyre, rim, brake), lamps, grilles, intakes, mirrors,
splitter, side skirts, diffuser, exhausts, wheel-well liners, underbody, door handles.

Every generator takes dimensions (from the design spec or the body's opening meshes) and returns
quad-dominant meshes; none of them is tied to one vehicle.
"""

from __future__ import annotations

import math

import numpy as np

from .curves import resample, unit
from .layout import PanelMesh, boundary_edges, vertex_normals


# ------------------------------------------------------------------ primitive builders

def grid_faces(nr: int, nc: int, wrap_c: bool = False, offset: int = 0) -> list[tuple]:
    f = []
    cols = nc if wrap_c else nc - 1
    for r in range(nr - 1):
        for c in range(cols):
            c2 = (c + 1) % nc
            f.append((offset + r * nc + c, offset + r * nc + c2, offset + (r + 1) * nc + c2, offset + (r + 1) * nc + c))
    return f


def lathe(profile: np.ndarray, n: int, axis_origin: np.ndarray, axis: np.ndarray, ref: np.ndarray, collapse_poles: bool = False) -> tuple[np.ndarray, list]:
    """Revolve a profile of (radius, axial) pairs about an axis. Returns verts, faces (rows = profile).

    ``collapse_poles=True`` delegates to ``radial.revolve`` (on-axis points become single pole vertices
    with triangle fans: no zero-area faces). The default keeps the original row layout, so earlier
    designs (V1 / V2) rebuild bit-identically."""
    if collapse_poles:
        from ..modeling.radial import revolve_vf
        v, f, _ = revolve_vf(profile, n, axis_origin, axis, ref)
        return v, f
    axis = unit(axis)
    ref = unit(ref - np.dot(ref, axis) * axis)
    third = np.cross(axis, ref)
    ang = np.linspace(0, 2 * math.pi, n, endpoint=False)
    verts = []
    for r, a in profile:
        for t in ang:
            verts.append(axis_origin + axis * a + r * (math.cos(t) * ref + math.sin(t) * third))
    return np.array(verts), grid_faces(len(profile), n, wrap_c=True)


def sweep(path: np.ndarray, section: np.ndarray, up: np.ndarray = np.array([0, 0, 1.0]), closed_section: bool = True,
          scale: np.ndarray | None = None) -> tuple[np.ndarray, list]:
    """Sweep a 2-D section (u, v) along a 3-D path with a rotation-minimising-ish frame."""
    verts = []
    n = len(path)
    for i in range(n):
        t = unit(path[min(i + 1, n - 1)] - path[max(i - 1, 0)])
        u = unit(np.cross(up, t)) if np.linalg.norm(np.cross(up, t)) > 1e-6 else unit(np.cross([1, 0, 0], t))
        v = np.cross(t, u)
        s = 1.0 if scale is None else scale[i]
        for a, b in section:
            verts.append(path[i] + s * (a * u + b * v))
    return np.array(verts), grid_faces(n, len(section), wrap_c=closed_section)


def cap(verts: np.ndarray, ring: list[int], centre: np.ndarray, flip: bool = False) -> tuple[np.ndarray, list]:
    c = len(verts)
    v = np.vstack([verts, centre[None]])
    f = []
    for k in range(len(ring)):
        a, b = ring[k], ring[(k + 1) % len(ring)]
        f.append((a, b, c) if not flip else (b, a, c))
    return v, f


def box(center, size, rot: np.ndarray | None = None) -> tuple[np.ndarray, list]:
    sx, sy, sz = np.asarray(size) / 2
    v = np.array([[x, y, z] for z in (-sz, sz) for y in (-sy, sy) for x in (-sx, sx)])
    if rot is not None:
        v = v @ rot.T
    v = v + np.asarray(center)
    f = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]
    return v, f


def merge(*parts) -> tuple[np.ndarray, list]:
    vs, fs, off = [], [], 0
    for v, f in parts:
        vs.append(v)
        fs += [tuple(int(i) + off for i in q) for q in f]
        off += len(v)
    return np.vstack(vs), fs


def rounded_rect(w: float, h: float, r: float, n_corner: int = 5) -> np.ndarray:
    pts = []
    for cx, cy, a0 in ((w / 2 - r, h / 2 - r, 0), (-w / 2 + r, h / 2 - r, 90), (-w / 2 + r, -h / 2 + r, 180), (w / 2 - r, -h / 2 + r, 270)):
        for k in range(n_corner):
            a = math.radians(a0 + 90 * k / (n_corner - 1))
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return np.array(pts)


# ------------------------------------------------------------------ wheels (2B.3 preview)

def tyre(width: float, rim_r: float, outer_r: float, n: int = 192, grooves: int = 4, pattern: bool = True):
    """Tyre around the local +Y axis at the origin: sidewall bulge, shoulder radius, tread with
    circumferential grooves and a directional lateral block pattern."""
    hw = width / 2
    prof = []
    # inner bead (outboard side) -> sidewall -> shoulder -> tread -> shoulder -> sidewall -> bead
    side = np.linspace(0, 1, 9)
    bulge = 0.012
    for s in side:  # outboard sidewall, rim to shoulder
        r = rim_r + 0.006 + s * (outer_r - 0.02 - rim_r - 0.006)
        prof.append((r, hw * 0.92 + bulge * math.sin(math.pi * s)))
    for k in range(5):  # shoulder
        a = math.radians(90 * k / 4)
        prof.append((outer_r - 0.02 + 0.02 * math.sin(a), hw - 0.02 + 0.02 * math.cos(a) - 0.002))
    tread_y = np.linspace(hw - 0.025, -hw + 0.025, 4 * grooves + 1)
    gpos = np.linspace(-hw * 0.6, hw * 0.6, grooves)
    for y in tread_y:
        depth = 0.0075 if np.min(np.abs(gpos - y)) < 0.0055 else 0.0
        prof.append((outer_r - depth, y))
    for k in range(5):
        a = math.radians(90 - 90 * k / 4)
        prof.append((outer_r - 0.02 + 0.02 * math.sin(a), -hw + 0.02 - 0.02 * math.cos(a) + 0.002))
    for s in side[::-1]:
        r = rim_r + 0.006 + s * (outer_r - 0.02 - rim_r - 0.006)
        prof.append((r, -hw * 0.92 - bulge * math.sin(math.pi * s)))
    prof = np.array(prof)
    v, f = lathe(prof, n, np.zeros(3), np.array([0, 1.0, 0]), np.array([1.0, 0, 0]))
    if pattern:
        rows = len(prof)
        t0 = 9 + 5
        for r in range(t0, t0 + len(tread_y)):
            y = prof[r, 1]
            for c in range(n):
                ang = 2 * math.pi * c / n
                # Directional V lateral grooves.
                phase = (ang * 30 / (2 * math.pi) + abs(y) / width * 1.6) % 1.0
                if phase < 0.16 and abs(y) > 0.02:
                    idx = r * n + c
                    v[idx] = v[idx] * (1 - 0.006 / max(np.linalg.norm(v[idx][[0, 2]]), 1e-6) * np.array([1, 0, 1]))
    return v, f


def rim(rim_r: float, width: float, spokes: int = 10, dish: float = 0.03, n: int = 160, collapse_poles: bool = False):
    """Alloy wheel around local +Y: barrel, lip, split-Y spokes, hub, lug nuts, centre cap."""
    hw = width / 2
    barrel = np.array([(rim_r - 0.012, hw * 0.95), (rim_r + 0.006, hw * 0.95), (rim_r + 0.008, hw * 0.85),
                       (rim_r - 0.004, hw * 0.78), (rim_r - 0.012, hw * 0.4), (rim_r - 0.014, -hw * 0.9),
                       (rim_r - 0.002, -hw * 0.95), (rim_r - 0.004, -hw)])
    vb, fb = lathe(barrel, n, np.zeros(3), np.array([0, 1.0, 0]), np.array([1.0, 0, 0]))
    parts = [(vb, fb)]
    face_y = hw * 0.80
    hub_r = 0.085
    for k in range(spokes):
        a0 = 2 * math.pi * k / spokes
        for branch in (-1, 1):
            # Split-Y spoke: shared root at the hub, two arms spreading to the rim.
            n_s = 14
            u = np.linspace(0, 1, n_s)
            spread = branch * (math.pi / spokes) * 0.34 * u ** 1.6
            rr = hub_r + u * (rim_r - 0.016 - hub_r)
            yy = face_y - dish * np.sin(np.pi * u) * 0.9 - 0.01 * u
            path = np.stack([rr * np.cos(a0 + spread), yy, rr * np.sin(a0 + spread)], 1)
            wv = 0.020 - 0.006 * u
            dv = 0.030 - 0.012 * u
            sec = np.array([(-0.5, -0.5), (0.5, -0.5), (0.5, 0.5), (-0.5, 0.5)])
            verts = []
            for i in range(n_s):
                t = unit(path[min(i + 1, n_s - 1)] - path[max(i - 1, 0)])
                axial = np.array([0, 1.0, 0])
                side = unit(np.cross(axial, t))
                for a, b in sec:
                    verts.append(path[i] + a * wv[i] * side + b * dv[i] * axial)
            parts.append((np.array(verts), grid_faces(n_s, 4, wrap_c=True)))
    hub = np.array([(0.0, face_y + 0.012), (0.03, face_y + 0.012), (hub_r, face_y + 0.004), (hub_r + 0.004, face_y - 0.03), (hub_r, -0.02)])
    vh, fh = lathe(hub, 48, np.zeros(3), np.array([0, 1.0, 0]), np.array([1.0, 0, 0]), collapse_poles)
    parts.append((vh, fh))
    for k in range(5):
        a = 2 * math.pi * k / 5
        c = np.array([0.058 * math.cos(a), face_y + 0.016, 0.058 * math.sin(a)])
        vn, fn = lathe(np.array([(0.0, 0.012), (0.009, 0.012), (0.011, 0.0), (0.011, -0.012)]), 6, c, np.array([0, 1.0, 0]), np.array([1.0, 0, 0]), collapse_poles)
        parts.append((vn, fn))
    return merge(*parts)


def brake_disc(r_out: float, r_in: float, thick: float, n: int = 96, slots: int = 12):
    prof = np.array([(r_in, thick / 2), (r_out, thick / 2), (r_out, -thick / 2), (r_in, -thick / 2), (r_in - 0.03, -thick / 2), (r_in - 0.03, thick / 2 + 0.02), (0.06, thick / 2 + 0.02)])
    v, f = lathe(prof, n, np.zeros(3), np.array([0, 1.0, 0]), np.array([1.0, 0, 0]))
    return v, f


def caliper(r_disc: float, thick: float, span_deg: float = 62, centre_deg: float = 150):
    """Curved monoblock caliper straddling the disc edge (local frame, wheel axis +Y)."""
    n = 16
    ang = np.radians(np.linspace(centre_deg - span_deg / 2, centre_deg + span_deg / 2, n))
    sec = rounded_rect(thick + 0.05, 0.075, 0.012, 4)  # (axial, radial)
    verts = []
    for a in ang:
        radial = np.array([math.cos(a), 0, math.sin(a)])
        centre = radial * (r_disc - 0.022)
        for ax, rd in sec:
            verts.append(centre + np.array([0, ax, 0]) + radial * rd)
    v = np.array(verts)
    f = grid_faces(n, len(sec), wrap_c=True)
    m = len(sec)
    v, f1 = cap(v, list(range(m)), v[:m].mean(0), flip=True)
    v, f2 = cap(v, list(range((n - 1) * m, n * m)), v[(n - 1) * m:n * m].mean(0))
    return v, f + f1 + f2


def place(v: np.ndarray, centre: np.ndarray, mirror_y: bool) -> np.ndarray:
    out = v.copy()
    if mirror_y:
        out[:, 1] *= -1
    return out + centre


def flip_faces(f):
    return [tuple(reversed(q)) for q in f]


# ------------------------------------------------------------------ openings → inserts

def loops(pm: PanelMesh) -> list[list[int]]:
    be = boundary_edges(np.asarray(pm.faces))
    nxt = {a: b for a, b in be}
    seen, out = set(), []
    for a, _ in be:
        if a in seen:
            continue
        loop = [a]
        seen.add(a)
        cur = nxt[a]
        while cur != a and cur not in seen:
            loop.append(cur)
            seen.add(cur)
            cur = nxt.get(cur, a)
        out.append(loop)
    return out


def opening_insert(pm: PanelMesh, depth: float, lens_offset: float | None, shrink: float = 0.0035):
    """Bucket for an opening: side walls from the aperture rim down to a back surface, plus an
    optional lens surface (the aperture's own design surface pulled in by ``lens_offset``)."""
    v, f = pm.verts, np.asarray(pm.faces)
    n = vertex_normals(v, f)
    lp = max(loops(pm), key=len)
    c = v[lp].mean(0)
    # Pull the rim in by the panel gap so the bucket sits inside the surround's flange.
    inward = np.zeros_like(v)
    for k, i in enumerate(lp):
        a, b = v[lp[k - 1]], v[lp[(k + 1) % len(lp)]]
        inward[i] = unit(np.cross(n[i], b - a))
    rim = v[lp] + inward[lp] * shrink - n[lp] * 0.004
    back = v[lp] + inward[lp] * shrink * 3 - n[lp] * depth
    walls_v = np.vstack([rim, back])
    m = len(lp)
    walls_f = [(k, (k + 1) % m, m + (k + 1) % m, m + k) for k in range(m)]
    back_v = v - n * depth
    back_v = c + (back_v - c) * 0.97
    out = {"walls": (walls_v, walls_f), "back": (back_v, [tuple(q) for q in f])}
    if lens_offset is not None:
        lens_v = v - n * lens_offset + inward * shrink
        out["lens"] = (lens_v, [tuple(q) for q in f])
    return out


def strip_along(pm: PanelMesh, sw_points, depth: float, section: np.ndarray | None = None, radius: float = 0.004, n: int = 48,
                frame: str = "uv"):
    """Tube or blade following a path given in the aperture's normalised (s, w) coordinates,
    held ``depth`` behind the aperture surface (light guides, grille slats, intake fins)."""
    v, f = pm.verts, np.asarray(pm.faces)
    nrm = vertex_normals(v, f)
    # "uv": the aperture's own layout parameters; "yz": world lateral/vertical extent, used for
    # mirror-welded centre apertures whose uv only spans one half.
    uv = pm.uv if frame == "uv" else v[:, 1:3]
    s0, s1 = uv[:, 0].min(), uv[:, 0].max()
    w0, w1 = uv[:, 1].min(), uv[:, 1].max()
    su = (uv[:, 0] - s0) / max(s1 - s0, 1e-9)
    wv = (uv[:, 1] - w0) / max(w1 - w0, 1e-9)
    key = np.array(sw_points, float)
    d = np.linalg.norm(np.diff(key, axis=0), axis=1)
    cum = np.concatenate([[0], np.cumsum(d)])
    tq = np.linspace(0, cum[-1], n)
    sq = np.interp(tq, cum, key[:, 0])
    wq = np.interp(tq, cum, key[:, 1])
    pts = []
    for s_, w_ in zip(sq, wq):
        dd = (su - s_) ** 2 + (wv - w_) ** 2
        idx = np.argsort(dd)[:4]
        wt = 1.0 / (np.sqrt(dd[idx]) + 1e-4)
        p = (v[idx] * wt[:, None]).sum(0) / wt.sum()
        nn = unit((nrm[idx] * wt[:, None]).sum(0))
        pts.append(p - nn * depth)
    path = np.array(pts)
    if section is None:
        section = np.array([(radius * math.cos(a), radius * math.sin(a)) for a in np.linspace(0, 2 * math.pi, 8, endpoint=False)])
    nmean = unit(nrm.mean(0))
    return sweep(path, section, up=nmean)
