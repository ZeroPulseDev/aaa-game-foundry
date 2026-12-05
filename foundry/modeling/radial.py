"""Valid radial and swept mechanical geometry (Lane A).

``radial.revolve`` revolves a (radius, axial) profile about an axis. A profile point on the axis
(radius 0) becomes ONE pole vertex closed by a triangle fan, never a ring of coincident vertices
(which yields zero-area quads). Consecutive duplicate profile points are dropped, and a profile that
crosses itself or the axis is refused.

``radial.sweep`` sweeps a closed or open 2-D section along a 3-D path with rotation-minimising frames
(double reflection). A closed path shares its first ring (no duplicate seam ring) and the frame's
closing twist is distributed along the path. An open path can be capped. The path's smallest
radius of curvature is checked against the section's extent: a tube whose section is wider than the
bend radius folds into itself, so the op refuses it with a repair hint instead of returning a
self-intersecting mesh.

Both ops are generic (wheels, lamps, pipes, handles, hinges), not vehicle specific.
"""
from __future__ import annotations

import math

import numpy as np

from .mesh import PolyMesh
from .registry import OpError, op


def _unit(v):
    v = np.asarray(v, float)
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.maximum(n, 1e-300)


def _seg_cross_2d(P, closed=False):
    """True if any two non-adjacent segments of a 2-D polyline cross."""
    Q = np.vstack([P, P[:1]]) if closed else P
    S = np.stack([Q[:-1], Q[1:]], 1)
    n = len(S)

    def orient(a, b, c):
        return np.sign((b[..., 0] - a[..., 0]) * (c[..., 1] - a[..., 1]) - (b[..., 1] - a[..., 1]) * (c[..., 0] - a[..., 0]))
    for i in range(n):
        j = np.arange(i + 2, n)
        if closed and i == 0:
            j = j[j != n - 1]
        if not len(j):
            continue
        a, b = S[i, 0], S[i, 1]
        c, d = S[j, 0], S[j, 1]
        o1, o2 = orient(a, b, c), orient(a, b, d)
        o3, o4 = orient(c, d, a[None]), orient(c, d, b[None])
        if np.any((o1 * o2 < 0) & (o3 * o4 < 0)):
            return True
    return False


def revolve_vf(profile, segments, origin=(0.0, 0.0, 0.0), axis=(0.0, 0.0, 1.0), ref=(1.0, 0.0, 0.0), closed_profile=False, pole_tol=1e-9):
    """Pure-array form of ``radial.revolve``: returns (verts, faces, report)."""
    prof = np.asarray(profile, float)
    if prof.ndim != 2 or prof.shape[1] != 2 or len(prof) < 2:
        raise OpError("E_PARAM", "profile must be >= 2 (radius, axial) pairs", "give the half-section as [[r, a], ...]")
    if np.any(prof[:, 0] < -pole_tol):
        raise OpError("E_GEOMETRY", "profile crosses the axis (negative radius)", "keep the half-section on one side of the axis (r >= 0)")
    keep = np.r_[True, np.linalg.norm(np.diff(prof, axis=0), axis=1) > 1e-12]
    dropped = int((~keep).sum())
    prof = prof[keep]
    if closed_profile and np.linalg.norm(prof[0] - prof[-1]) <= 1e-12:
        prof = prof[:-1]
        dropped += 1
    pole = prof[:, 0] <= pole_tol
    if np.any(pole[1:] & pole[:-1]) or (closed_profile and pole[0] and pole[-1]):
        raise OpError("E_GEOMETRY", "two consecutive profile points lie on the axis", "a profile meets the axis at single points only; drop the axial run")
    if closed_profile and pole.any():
        raise OpError("E_GEOMETRY", "a closed profile touches the axis", "a closed (torus-like) profile must stay off the axis")
    if _seg_cross_2d(prof, closed_profile):
        raise OpError("E_GEOMETRY", "profile crosses itself", "reorder the profile points so the half-section is a simple polyline")
    ax = _unit(axis)
    r0 = np.asarray(ref, float) - np.dot(ref, ax) * ax
    if np.linalg.norm(r0) < 1e-9:
        raise OpError("E_PARAM", "ref is parallel to axis", "pick a reference direction perpendicular to the axis")
    r0 = _unit(r0)
    third = np.cross(ax, r0)
    o = np.asarray(origin, float)
    th = np.linspace(0, 2 * math.pi, int(segments), endpoint=False)
    ring_dir = np.cos(th)[:, None] * r0 + np.sin(th)[:, None] * third
    verts, start = [], []
    for (r, a), p in zip(prof, pole):
        start.append(len(verts))
        if p:
            verts.append(o + ax * a)
        else:
            verts.extend(o + ax * a + r * ring_dir)
    n = int(segments)
    faces = []
    rows = len(prof) if closed_profile else len(prof) - 1
    for i in range(rows):
        j = (i + 1) % len(prof)
        si, sj = start[i], start[j]
        for k in range(n):
            k1 = (k + 1) % n
            if pole[i]:  # same winding as the quad (r,c) (r,c+1) (r+1,c+1) (r+1,c) with the pole row collapsed
                faces.append((si, sj + k1, sj + k))
            elif pole[j]:
                faces.append((si + k, si + k1, sj))
            else:
                faces.append((si + k, si + k1, sj + k1, sj + k))
    rep = {"profile_points": int(len(prof)), "poles": int(pole.sum()), "duplicate_points_dropped": dropped, "segments": n,
           "closed_profile": bool(closed_profile)}
    return np.asarray(verts, float), faces, rep


@op("radial.revolve", "A", "Revolve a (radius, axial) half-section about an axis into a valid mesh: on-axis profile points become single pole vertices with triangle fans (no zero-area faces), duplicates are dropped, self-crossing profiles are refused.",
    params={"profile": {"type": "polyline2", "doc": "[[radius, axial], ...] half-section; radius >= 0"},
            "segments": {"type": "integer", "min": 3, "max": 1024, "default": 32},
            "origin": {"type": "vec3", "default": [0.0, 0.0, 0.0]}, "axis": {"type": "vec3", "default": [0.0, 0.0, 1.0]},
            "ref": {"type": "vec3", "default": [1.0, 0.0, 0.0], "doc": "angle-zero direction (projected perpendicular to the axis)"},
            "closed_profile": {"type": "boolean", "default": False, "doc": "join the last profile point to the first (torus-like sections)"},
            "tag": {"type": "string", "default": "revolve"}},
    returns={"type": "mesh", "doc": "PolyMesh; meta.radial reports poles, dropped duplicates and segments"},
    validation=["0 degenerate faces by construction (pole fans)", "profile simple and r >= 0"],
    failure_modes=[{"code": "E_GEOMETRY", "when": "profile crosses itself or the axis, two consecutive points lie on the axis, or a closed profile touches the axis",
                    "hint": "make the half-section a simple polyline on one side of the axis, meeting the axis only at single points"}])
def revolve(profile, segments=32, origin=(0.0, 0.0, 0.0), axis=(0.0, 0.0, 1.0), ref=(1.0, 0.0, 0.0), closed_profile=False, tag="revolve"):
    v, f, rep = revolve_vf(profile, segments, origin, axis, ref, closed_profile)
    m = PolyMesh(v, f, face_tags=[tag] * len(f))
    m.meta = {"lane": "A", "radial": rep}
    return m


def rmf_frames(path, up=None, closed=False):
    """Rotation-minimising frames (double reflection, Wang et al. 2008) along a polyline.
    Returns tangents T, normals U, binormals V (n, 3) and, for a closed path, the closing twist (rad)
    that has been distributed along the path."""
    P = np.asarray(path, float)
    n = len(P)
    if closed:
        T = _unit(np.roll(P, -1, 0) - np.roll(P, 1, 0))
    else:
        T = np.empty_like(P)
        T[1:-1] = _unit(P[2:] - P[:-2])
        T[0] = _unit(P[1] - P[0])
        T[-1] = _unit(P[-1] - P[-2])
    u0 = np.asarray(up if up is not None else (0.0, 0.0, 1.0), float)
    u0 = u0 - np.dot(u0, T[0]) * T[0]
    if np.linalg.norm(u0) < 1e-8:
        alt = np.array([1.0, 0, 0]) if abs(T[0][0]) < 0.9 else np.array([0, 1.0, 0])
        u0 = alt - np.dot(alt, T[0]) * T[0]
    U = np.empty_like(P)
    U[0] = _unit(u0)
    m = n if closed else n - 1
    for i in range(m):
        j = (i + 1) % n
        v1 = P[j] - P[i]
        c1 = v1 @ v1
        rL = U[i] - (2 / c1) * (v1 @ U[i]) * v1
        tL = T[i] - (2 / c1) * (v1 @ T[i]) * v1
        v2 = T[j] - tL
        c2 = v2 @ v2
        Uj = rL - (2 / c2) * (v2 @ rL) * v2 if c2 > 1e-30 else rL
        if j == 0:
            Uc = Uj
            break
        U[j] = _unit(Uj - np.dot(Uj, T[j]) * T[j])
    twist = 0.0
    if closed:
        Uc = _unit(Uc - np.dot(Uc, T[0]) * T[0])
        V0 = np.cross(T[0], U[0])
        twist = math.atan2(float(np.dot(Uc, V0)), float(np.dot(Uc, U[0])))
        s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(np.vstack([P, P[:1]]), axis=0), axis=1))]
        frac = s[:-1] / s[-1]
        ang = -twist * frac
        Vt = np.cross(T, U)
        U = np.cos(ang)[:, None] * U + np.sin(ang)[:, None] * Vt
    V = np.cross(T, U)
    return T, U, V, twist


def min_bend_radius(path, closed=False):
    P = np.asarray(path, float)
    if closed:
        A, B, C = np.roll(P, 1, 0), P, np.roll(P, -1, 0)
    else:
        A, B, C = P[:-2], P[1:-1], P[2:]
    if not len(B):
        return math.inf
    a, b, c = np.linalg.norm(B - C, axis=1), np.linalg.norm(A - C, axis=1), np.linalg.norm(A - B, axis=1)
    R = a * b * c / np.maximum(2 * np.linalg.norm(np.cross(B - A, C - A), axis=1), 1e-300)
    return float(R.min())


def sweep_vf(path, section, closed_path=False, closed_section=True, up=None, caps=False, scale=None, check_bend=True):
    P = np.asarray(path, float)
    if P.ndim != 2 or P.shape[1] != 3 or len(P) < 2:
        raise OpError("E_PARAM", "path must be >= 2 3-D points", "")
    keep = np.r_[True, np.linalg.norm(np.diff(P, axis=0), axis=1) > 1e-9]
    P = P[keep]
    sc = None if scale is None else np.asarray(scale, float)[keep]
    if closed_path and np.linalg.norm(P[0] - P[-1]) <= 1e-9:
        P = P[:-1]
        sc = None if sc is None else sc[:-1]
    if len(P) < (3 if closed_path else 2):
        raise OpError("E_GEOMETRY", "path collapses to fewer points than a sweep needs", "")
    S = np.asarray(section, float)
    extent = float(np.max(np.linalg.norm(S, axis=1))) * (1.0 if sc is None else float(sc.max()))
    rmin = min_bend_radius(P, closed_path)
    if check_bend and rmin <= extent:
        raise OpError("E_GEOMETRY", f"path bend radius {rmin * 1000:.2f} mm <= section extent {extent * 1000:.2f} mm: the sweep would fold into itself",
                      "smooth or enlarge the path's tightest bend, or reduce the section")
    T, U, V, twist = rmf_frames(P, up, closed_path)
    n, k = len(P), len(S)
    s_ = np.ones(n) if sc is None else sc
    verts = (P[:, None] + s_[:, None, None] * (S[None, :, 0, None] * U[:, None] + S[None, :, 1, None] * V[:, None])).reshape(-1, 3)
    faces = []
    rows = n if closed_path else n - 1
    cols = k if closed_section else k - 1
    for i in range(rows):
        i1 = (i + 1) % n
        for j in range(cols):
            j1 = (j + 1) % k
            faces.append((i * k + j, i * k + j1, i1 * k + j1, i1 * k + j))
    capped = 0
    if caps and not closed_path and closed_section:
        S2 = S - S.mean(0)
        ang = np.unwrap(np.arctan2(S2[:, 1], S2[:, 0]))
        if not (np.all(np.diff(ang) > 0) or np.all(np.diff(ang) < 0)):
            raise OpError("E_GEOMETRY", "caps need a star-shaped section about its centroid", "cap a convex section, or cap with a dedicated fill")
        verts = np.vstack([verts, P[0] + s_[0] * (S.mean(0)[0] * U[0] + S.mean(0)[1] * V[0]), P[-1] + s_[-1] * (S.mean(0)[0] * U[-1] + S.mean(0)[1] * V[-1])])
        c0, c1 = len(verts) - 2, len(verts) - 1
        last = (n - 1) * k
        for j in range(k):
            j1 = (j + 1) % k
            faces.append((c0, j1, j))
            faces.append((c1, last + j, last + j1))
        capped = 2
    rep = {"path_points": int(n), "section_points": int(k), "closed_path": bool(closed_path), "min_bend_radius_m": rmin,
           "section_extent_m": extent, "closing_twist_deg": math.degrees(twist), "caps": capped}
    return verts, faces, rep


@op("radial.sweep", "A", "Sweep a 2-D section along a 3-D path with rotation-minimising frames; closed paths share their seam ring (closing twist distributed), open paths can be capped; refuses bends tighter than the section.",
    params={"path": {"type": "polyline3"}, "section": {"type": "polyline2", "doc": "section points (u, v) in the frame normal plane"},
            "closed_path": {"type": "boolean", "default": False}, "closed_section": {"type": "boolean", "default": True},
            "up": {"type": "vec3", "default": [0.0, 0.0, 1.0], "doc": "initial frame normal hint (projected off the first tangent)"},
            "caps": {"type": "boolean", "default": False, "doc": "close both ends of an open path (star-shaped sections)"},
            "tag": {"type": "string", "default": "sweep"}},
    returns={"type": "mesh", "doc": "PolyMesh; meta.sweep reports bend radius vs section extent and the closing twist"},
    validation=["min path bend radius > section extent", "closed path: no duplicate seam ring"],
    failure_modes=[{"code": "E_GEOMETRY", "when": "the path bends tighter than the section extent, or caps requested on a non star-shaped section",
                    "hint": "smooth or enlarge the tightest bend (or shrink the section); cap convex sections only"}])
def sweep(path, section, closed_path=False, closed_section=True, up=(0.0, 0.0, 1.0), caps=False, tag="sweep"):
    v, f, rep = sweep_vf(path, section, closed_path, closed_section, up, caps)
    m = PolyMesh(v, f, face_tags=[tag] * len(f))
    m.meta = {"lane": "A", "sweep": rep}
    return m
