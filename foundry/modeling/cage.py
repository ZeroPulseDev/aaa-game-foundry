"""Lane B: feature-driven control-cage construction and editing.

A cage is a low-density quad :class:`PolyMesh` whose rows and columns are placed on purpose:
feature lines (shoulder, belt, arch, crown) are *edge loops* of the cage, not displacements, and
creases / support loops are explicit. Every operation keeps ``uv`` (the construction domain) and
``landmarks`` current, so later steps can address geometry by name instead of index.

Edge-ring convention (all-quad regions): in a quad (v0, v1, v2, v3) the edge v0->v1 is opposite
v3->v2. :func:`edge_ring` walks such opposite edges in both directions until it reaches a boundary,
a non-quad or closes on itself; :func:`insert_loop` splits every edge of a ring at the same
fraction (measured from the ring's consistent "start" side) and splits each quad in two.
"""

from __future__ import annotations

import math

import numpy as np

from .mesh import INF_SHARP, PolyMesh, edge_key
from .registry import OpError, op
from .subd import evaluate, fit_to_targets


# ---------------------------------------------------------------------------------------- curves
def resample_polyline(p: np.ndarray, n: int, closed: bool = False) -> np.ndarray:
    p = np.asarray(p, float)
    if closed:
        p = np.vstack([p, p[:1]])
    seg = np.linalg.norm(np.diff(p, axis=0), axis=1)
    s = np.concatenate([[0], np.cumsum(seg)])
    if s[-1] <= 0:
        raise OpError("E_DEGENERATE", "polyline has zero length")
    t = np.linspace(0, s[-1], n + (1 if closed else 0))
    out = np.stack([np.interp(t, s, p[:, k]) for k in range(p.shape[1])], 1)
    return out[:-1] if closed else out


def polyline_at(p: np.ndarray, fr: np.ndarray) -> np.ndarray:
    """Points at arc-length fractions ``fr`` of a polyline."""
    p = np.asarray(p, float)
    seg = np.linalg.norm(np.diff(p, axis=0), axis=1)
    s = np.concatenate([[0], np.cumsum(seg)]) / max(seg.sum(), 1e-30)
    return np.stack([np.interp(fr, s, p[:, k]) for k in range(p.shape[1])], 1)


def _ref(m: PolyMesh, x) -> int:
    if isinstance(x, str):
        if x not in m.landmarks and x.isdigit():  # JSON object keys are strings: "151" addresses vertex 151
            x = int(x)
        elif x not in m.landmarks:
            raise OpError("E_LANDMARK", f"unknown landmark {x!r}", f"known: {sorted(m.landmarks)[:12]}...")
        else:
            return m.landmarks[x]
    i = int(x)
    if not 0 <= i < len(m.verts):
        raise OpError("E_INDEX", f"vertex {i} out of range")
    return i


# ---------------------------------------------------------------------------------------- build
@op("cage.from_rows", "B", "Quad cage from rows of control points (each row a polyline with the same count).",
    params={"rows": {"type": "list", "min_items": 2, "doc": "list of rows; row = list of [x,y,z]; all rows the same length"},
            "row_names": {"type": "list", "default": None, "doc": "optional names; landmarks '<row>@<column>' are created"},
            "closed_u": {"type": "boolean", "default": False, "doc": "rows are closed loops (cylinder topology)"},
            "tag": {"type": "string", "default": "panel", "doc": "face tag"}},
    returns={"type": "mesh", "doc": "cage with uv = (column / (n-1), row / (m-1))"},
    validation=["all rows have equal point counts", "no zero-area cage faces"],
    failure_modes=[{"code": "E_SHAPE", "when": "rows have different counts or < 2 points", "hint": "resample rows to one count"},
                   {"code": "E_DEGENERATE", "when": "a cage face has zero area", "hint": "separate coincident control points"}],
    examples=[{"op": "cage.from_rows", "args": {"rows": [[[0, 0, 0], [1, 0, 0]], [[0, 0, 1], [1, 0, 1]]]}}])
def from_rows(rows, row_names=None, closed_u=False, tag="panel"):
    R = [np.asarray(r, float) for r in rows]
    n = len(R[0])
    if n < 2 or any(r.shape != (n, 3) for r in R):
        raise OpError("E_SHAPE", "every row needs the same number (>= 2) of [x, y, z] points")
    m = len(R)
    V = np.vstack(R)
    faces = []
    cols = n if closed_u else n - 1
    for j in range(m - 1):
        for i in range(cols):
            i2 = (i + 1) % n
            faces.append((j * n + i, j * n + i2, (j + 1) * n + i2, (j + 1) * n + i))
    uv = np.array([[i / (n - 1 if not closed_u else n), j / (m - 1)] for j in range(m) for i in range(n)])
    pm = PolyMesh(V, faces, uv=uv, face_tags=[tag] * len(faces))
    for j in range(m):
        nm = row_names[j] if row_names and j < len(row_names) and row_names[j] else f"r{j}"
        for i in range(n):
            pm.landmarks[f"{nm}@{i}"] = j * n + i
    areas = [np.linalg.norm(np.cross(V[f[2]] - V[f[0]], V[f[3]] - V[f[1]])) for f in faces]
    if min(areas) < 1e-12:
        raise OpError("E_DEGENERATE", "a cage face has zero area")
    pm.meta.update(lane="B", op="cage.from_rows", closed_u=bool(closed_u))
    return pm


@op("cage.from_sections", "B", "Feature-aligned cage from cross-section curves: each section is resampled at named arc-length stations, so every feature (shoulder, belt...) becomes one cage row.",
    params={"sections": {"type": "list", "min_items": 2, "doc": "ordered cross-section polylines (each list of [x,y,z]); the cage columns"},
            "stations": {"type": "object", "doc": "{feature_name: fraction or [fraction per section]}; fractions of section arc length, 0..1"},
            "tag": {"type": "string", "default": "panel"}},
    returns={"type": "mesh", "doc": "cage; rows = stations sorted by mean fraction; landmarks '<feature>@<section>'"},
    validation=["station fractions strictly increase along every section"],
    failure_modes=[{"code": "E_ORDER", "when": "stations cross on some section", "hint": "make station fractions monotonic"}],
    examples=[{"op": "cage.from_sections", "args": {"sections": [[[0, 0, 0], [0, 0, 1]], [[1, 0, 0], [1, 0, 1]]], "stations": {"bottom": 0, "mid": 0.5, "top": 1}}}])
def from_sections(sections, stations, tag="panel"):
    S = [np.asarray(s, float) for s in sections]
    names = list(stations)
    fr = np.array([[stations[k][i] if isinstance(stations[k], (list, tuple)) else stations[k] for i in range(len(S))] for k in names], float)
    order = np.argsort(fr.mean(1))
    names = [names[i] for i in order]
    fr = fr[order]
    if np.any(np.diff(fr, axis=0) <= 0):
        raise OpError("E_ORDER", "station fractions must strictly increase on every section")
    rows = [np.stack([polyline_at(S[i], fr[j, i:i + 1])[0] for i in range(len(S))]) for j in range(len(names))]
    pm = from_rows(rows, row_names=names, tag=tag)
    pm.meta.update(op="cage.from_sections", stations=names)
    return pm


# ---------------------------------------------------------------------------------------- rings / loops
def _quad_faces_by_edge(m: PolyMesh):
    ef = {}
    for fi, f in enumerate(m.faces):
        for k in range(len(f)):
            ef.setdefault(edge_key(f[k], f[(k + 1) % len(f)]), []).append((fi, k))
    return ef


def edge_ring(m: PolyMesh, a: int, b: int) -> list:
    """Directed edges (p, q) of the ring through edge a-b; ``p`` sides are consistent."""
    ef = _quad_faces_by_edge(m)
    key = edge_key(a, b)
    if key not in ef:
        raise OpError("E_EDGE", f"{a}-{b} is not an edge")
    fs = [fi for fi, _ in ef[key]]
    o1, closed = walk_from(m, ef, a, b, fs[1] if len(fs) > 1 else None)
    if closed:
        return [(a, b)] + o1
    o2 = walk_from(m, ef, a, b, fs[0])[0] if len(fs) > 1 else []
    return list(reversed(o2)) + [(a, b)] + o1


def walk_from(m, ef, a, b, exclude_face):
    out = []
    p, q, came = a, b, exclude_face
    seen = {edge_key(a, b)}
    while True:
        nxt = None
        for fi, k in ef.get(edge_key(p, q), []):
            if fi == came:
                continue
            f = m.faces[fi]
            if len(f) != 4:
                return out, False
            ip = f.index(p)
            pp = f[(ip - 1) % 4] if f[(ip - 1) % 4] != q else f[(ip + 1) % 4]
            qq = [x for x in f if x not in (p, q, pp)][0]
            nxt = (pp, qq, fi)
            break
        if nxt is None:
            return out, False
        p, q, came = nxt
        if edge_key(p, q) in seen:
            return out, True
        seen.add(edge_key(p, q))
        out.append((p, q))


@op("cage.insert_loop", "B", "Insert an edge loop across the edge ring through edge a-b, at fraction t from a's side.",
    params={"mesh": {"type": "mesh"}, "a": {"type": "any", "doc": "vertex index or landmark name"},
            "b": {"type": "any", "doc": "vertex index or landmark name (a-b must be an edge)"},
            "t": {"type": "number", "min": 0.01, "max": 0.99, "default": 0.5, "doc": "split fraction from the a side"},
            "name": {"type": "string", "default": "", "doc": "landmark prefix for the new loop vertices"}},
    returns={"type": "mesh", "doc": "new mesh; new vertices appended; creases on split edges are inherited"},
    validation=["every ring face is a quad", "face count grows by the ring length"],
    failure_modes=[{"code": "E_EDGE", "when": "a-b is not an edge", "hint": "pick two adjacent cage vertices"},
                   {"code": "E_LANDMARK", "when": "a landmark name is unknown", "hint": "inspect mesh.landmarks"}],
    examples=[{"op": "cage.insert_loop", "args": {"mesh": "$cage", "a": "r0@0", "b": "r1@0", "t": 0.5}}])
def insert_loop(mesh, a, b, t=0.5, name=""):
    m = mesh.copy()
    a, b = _ref(m, a), _ref(m, b)
    ring = edge_ring(m, a, b)
    newv = {}
    V = list(m.verts)
    UV = list(m.uv) if m.uv is not None else None
    for k, (p, q) in enumerate(ring):
        newv[edge_key(p, q)] = len(V)
        V.append(m.verts[p] * (1 - t) + m.verts[q] * t)
        if UV is not None:
            UV.append(m.uv[p] * (1 - t) + m.uv[q] * t)
        if name:
            m.landmarks[f"{name}@{k}"] = len(V) - 1
    ringset = set(newv)
    faces, tags = [], []
    for fi, f in enumerate(m.faces):
        cut = [k for k in range(len(f)) if edge_key(f[k], f[(k + 1) % len(f)]) in ringset]
        if len(f) == 4 and len(cut) == 2 and (cut[1] - cut[0]) == 2:
            k0, k1 = cut
            e0 = newv[edge_key(f[k0], f[k0 + 1])]
            e1 = newv[edge_key(f[k1], f[(k1 + 1) % 4])]
            faces.append((f[k0], e0, e1, f[(k1 + 1) % 4]))
            faces.append((e0, f[k0 + 1], f[k1], e1))
            tags += [m.face_tags[fi]] * 2
        elif cut:
            # a non-quad or a face touched once (ring end at a boundary/pole): split its edge only
            g = []
            for k in range(len(f)):
                g.append(f[k])
                ek = edge_key(f[k], f[(k + 1) % len(f)])
                if ek in newv:
                    g.append(newv[ek])
            faces.append(tuple(g))
            tags.append(m.face_tags[fi])
        else:
            faces.append(f)
            tags.append(m.face_tags[fi])
    cre = {}
    for (x, y), s in m.creases.items():
        if (x, y) in newv:
            mid = newv[(x, y)]
            cre[edge_key(x, mid)] = s
            cre[edge_key(mid, y)] = s
        else:
            cre[(x, y)] = s
    out = PolyMesh(np.array(V), faces, cre, m.landmarks, None if UV is None else np.array(UV), tags, m.corners, m.meta)
    return out


@op("cage.crease", "B", "Mark an edge path (landmarks or indices) with a crease sharpness (OpenSubdiv: >= 10 infinite, 1..9 semi-sharp).",
    params={"mesh": {"type": "mesh"}, "path": {"type": "list", "min_items": 2, "doc": "consecutive vertices (names or indices) along mesh edges"},
            "sharpness": {"type": "number", "min": 0, "max": 10, "default": 10}},
    returns={"type": "mesh", "doc": "copy with creases set"},
    failure_modes=[{"code": "E_PATH", "when": "two consecutive path vertices are not joined by an edge", "hint": "use cage.path_between to route the path"}],
    examples=[{"op": "cage.crease", "args": {"mesh": "$cage", "path": ["shoulder@0", "shoulder@1"], "sharpness": 10}}])
def crease(mesh, path, sharpness=10.0):
    m = mesh.copy()
    idx = [_ref(m, x) for x in path]
    try:
        m.set_crease(idx, sharpness)
    except ValueError as e:
        raise OpError("E_PATH", str(e)) from None
    return m


@op("cage.corner", "B", "Declare cage vertices as corners (OpenSubdiv vertex sharpness, infinite): the limit surface interpolates them and a boundary curve keeps a sharp turn there, as at a panel-border corner.",
    params={"mesh": {"type": "mesh"}, "vertices": {"type": "list", "min_items": 1, "doc": "vertex names or indices"}},
    returns={"type": "mesh", "doc": "copy with the vertices added to mesh.corners"},
    failure_modes=[{"code": "E_LANDMARK", "when": "a landmark name is unknown", "hint": "inspect mesh.landmarks"}],
    examples=[{"op": "cage.corner", "args": {"mesh": "$cage", "vertices": ["top@4"]}}])
def corner(mesh, vertices):
    m = mesh.copy()
    m.corners = set(m.corners) | {_ref(m, x) for x in vertices}
    return m


@op("cage.row_path", "B", "Vertex path of a named cage row (landmarks '<row>@0..n').",
    params={"mesh": {"type": "mesh"}, "row": {"type": "string"}},
    returns={"type": "list", "doc": "vertex indices in column order"},
    failure_modes=[{"code": "E_LANDMARK", "when": "no landmarks for that row", "hint": "row names come from cage.from_sections stations"}])
def row_path(mesh, row):
    ks = sorted((int(k.split("@")[1]), v) for k, v in mesh.landmarks.items() if k.split("@")[0] == row and k.split("@")[1].isdigit())
    if not ks:
        raise OpError("E_LANDMARK", f"no landmarks for row {row!r}")
    return [v for _, v in ks]


@op("cage.support_loops", "B", "Insert support loops on one or both sides of a row path at a fractional offset, tightening the subdivided surface along that line (a controlled radius, not a sharp crease).",
    params={"mesh": {"type": "mesh"}, "row": {"type": "string", "doc": "row name whose path gets support"},
            "offset": {"type": "number", "min": 0.02, "max": 0.45, "default": 0.15, "doc": "fraction of the neighbouring row spacing"},
            "sides": {"type": "enum", "enum": ["both", "above", "below"], "default": "both"}},
    returns={"type": "mesh", "doc": "mesh with 1-2 new loops; landmarks '<row>_sup_above/below@i'"},
    failure_modes=[{"code": "E_EDGE", "when": "the row has no neighbour on the requested side", "hint": "use sides='above' or 'below'"}],
    examples=[{"op": "cage.support_loops", "args": {"mesh": "$cage", "row": "shoulder", "offset": 0.15}}])
def support_loops(mesh, row, offset=0.15, sides="both"):
    m = mesh
    path = row_path(m, row)
    p0 = path[0]
    nbrs = [e for e in m.edges() if p0 in e]
    out = m
    done = 0
    for side in (("above", 1), ("below", -1)):
        if sides not in ("both", side[0]):
            continue
        # neighbour of p0 not on the row, on the requested side in uv v
        cand = []
        for e in nbrs:
            q = e[0] if e[1] == p0 else e[1]
            if q in path:
                continue
            dv = (m.uv[q, 1] - m.uv[p0, 1]) if m.uv is not None else side[1]
            if np.sign(dv) == side[1]:
                cand.append(q)
        if not cand:
            if sides != "both":
                raise OpError("E_EDGE", f"row {row} has no neighbour {side[0]}")
            continue
        q = cand[0]
        pidx = out.landmarks[f"{row}@0"]
        out = insert_loop(out, pidx, q if out is m else _same_vertex(m, out, q), offset, f"{row}_sup_{side[0]}")
        done += 1
    if not done:
        raise OpError("E_EDGE", f"row {row} has no neighbours")
    return out


def _same_vertex(old, new, q):
    return q  # vertex indices are preserved by insert_loop (new vertices are appended)


# ---------------------------------------------------------------------------------------- editing
@op("cage.move", "B", "Boundary-constrained local edit: move vertices (names/indices) by a delta; neighbours within a radius follow with a C2 falloff; locked vertices never move.",
    params={"mesh": {"type": "mesh"}, "vertices": {"type": "list", "min_items": 1},
            "delta": {"type": "vec3", "doc": "metres"}, "radius": {"type": "number", "min": 0, "default": 0.0, "doc": "falloff radius in metres (0 = only the listed vertices)"},
            "lock_boundary": {"type": "boolean", "default": True}, "lock": {"type": "list", "default": [], "doc": "extra locked vertices"}},
    returns={"type": "mesh", "doc": "edited copy; meta.last_edit reports moved-vertex count"},
    failure_modes=[{"code": "E_LOCKED", "when": "every listed vertex is locked", "hint": "unlock the boundary or choose interior vertices"}],
    examples=[{"op": "cage.move", "args": {"mesh": "$cage", "vertices": ["shoulder@2"], "delta": [0, 0.01, 0], "radius": 0.2}}])
def move(mesh, vertices, delta, radius=0.0, lock_boundary=True, lock=()):
    m = mesh.copy()
    sel = [_ref(m, v) for v in vertices]
    locked = set(_ref(m, v) for v in lock)
    if lock_boundary:
        locked |= set(i for e in m.boundary_edges() for i in e)
    if all(s in locked for s in sel):
        raise OpError("E_LOCKED", "all selected vertices are locked")
    w = np.zeros(len(m.verts))
    if radius > 0:
        d = np.min(np.linalg.norm(m.verts[:, None] - m.verts[sel][None], axis=2), axis=1)
        x = np.clip(d / radius, 0, 1)
        w = (1 - x * x) ** 3
    w[sel] = 1
    w[list(locked)] = 0
    m.verts = m.verts + w[:, None] * np.asarray(delta, float)[None]
    m.meta["last_edit"] = {"moved_vertices": int(np.sum(w > 1e-6)), "of": int(len(w))}
    return m


@op("cage.set_positions", "B", "Place named landmarks at absolute positions (reference alignment); other vertices unchanged.",
    params={"mesh": {"type": "mesh"}, "positions": {"type": "object", "doc": "{landmark or index: [x,y,z]}"}},
    returns={"type": "mesh", "doc": "copy"},
    failure_modes=[{"code": "E_LANDMARK", "when": "unknown landmark", "hint": "inspect mesh.landmarks"}])
def set_positions(mesh, positions):
    m = mesh.copy()
    for k, p in positions.items():
        m.verts[_ref(m, k)] = np.asarray(p, float)
    return m


@op("cage.fit_limit", "B", "Fit the cage so its limit surface interpolates target points (one per cage vertex, or the current cage positions) - turns a feature-curve cage into an interpolating surface.",
    params={"mesh": {"type": "mesh"}, "targets": {"type": "any", "default": None, "doc": "(n,3) list or null = current cage vertices"},
            "levels": {"type": "integer", "min": 1, "max": 5, "default": 3}, "iterations": {"type": "integer", "min": 1, "max": 60, "default": 20},
            "fix_boundary": {"type": "boolean", "default": False}},
    returns={"type": "mesh", "doc": "fitted cage; meta.fit has the residual history (measured)"},
    validation=["max residual reported; a residual above 1 mm raises E_FIT"],
    failure_modes=[{"code": "E_FIT", "when": "the iteration does not reach 1 mm", "hint": "add cage rows near high curvature or reduce creases"}])
def fit_limit(mesh, targets=None, levels=3, iterations=20, fix_boundary=False):
    T = mesh.verts.copy() if targets is None else np.asarray(targets, float)
    fixed = None
    if fix_boundary:
        fixed = np.array(sorted(set(i for e in mesh.boundary_edges() for i in e)), int)
    c, rep = fit_to_targets(mesh, T, levels, iterations, fixed)
    if rep["max_residual_m"] > 1e-3:
        raise OpError("E_FIT", f"fit residual {rep['max_residual_m']:.4f} m > 1 mm")
    c.meta["fit"] = rep
    return c


@op("cage.extrude_boundary", "B", "Extrude an open boundary loop (e.g. wheel-arch edge) by a vector or along the surface normal: returns, flanges and lips as real topology.",
    params={"mesh": {"type": "mesh"}, "path": {"type": "list", "min_items": 2, "doc": "boundary vertices in order (names/indices)"},
            "offset": {"type": "any", "doc": "[dx,dy,dz] for all, or a number = distance along the inward surface normal (negative = outward)"},
            "segments": {"type": "integer", "min": 1, "max": 4, "default": 1}, "name": {"type": "string", "default": "ext"},
            "crease_root": {"type": "number", "min": 0, "max": 10, "default": 0}},
    returns={"type": "mesh", "doc": "mesh with segments rows of new quads along the path; landmarks '<name>{k}@i'"},
    failure_modes=[{"code": "E_PATH", "when": "path is not along boundary edges", "hint": "use mesh boundary vertices in order"}])
def extrude_boundary(mesh, path, offset, segments=1, name="ext", crease_root=0.0):
    m = mesh.copy()
    idx = [_ref(m, x) for x in path]
    bset = set(m.boundary_edges())
    for a, b in zip(idx[:-1], idx[1:]):
        if edge_key(a, b) not in bset:
            raise OpError("E_PATH", f"{a}-{b} is not a boundary edge")
    vn = m.vertex_normals()
    if isinstance(offset, (int, float)):
        D = -vn[idx] * float(offset)
    else:
        D = np.repeat(np.asarray(offset, float)[None], len(idx), 0)
    # orientation: new faces must agree with the existing face using each boundary edge
    ef = m.edge_faces()
    f0 = m.faces[ef[edge_key(idx[0], idx[1])][0]]
    k = f0.index(idx[0])
    forward = f0[(k + 1) % len(f0)] == idx[1]
    V = list(m.verts)
    prev = idx
    faces = list(m.faces)
    tags = list(m.face_tags)
    for s in range(1, segments + 1):
        cur = []
        for j, i in enumerate(idx):
            V.append(m.verts[i] + D[j] * s / segments)
            cur.append(len(V) - 1)
            m.landmarks[f"{name}{s}@{j}"] = len(V) - 1
        for j in range(len(idx) - 1):
            a, b, c, d = prev[j], prev[j + 1], cur[j + 1], cur[j]
            faces.append((b, a, d, c) if forward else (a, b, c, d))
            tags.append(name)
        prev = cur
    UV = None
    if m.uv is not None:
        UV = np.vstack([m.uv] + [m.uv[idx] for _ in range(segments)])
    out = PolyMesh(np.array(V), faces, m.creases, m.landmarks, UV, tags, m.corners, m.meta)
    if crease_root > 0:
        out.set_crease(idx, crease_root)
    return out


@op("cage.solidify", "B", "Give a panel thickness: offset along vertex normals and close the rim (closed shell for game export or wall parts).",
    params={"mesh": {"type": "mesh"}, "thickness": {"type": "number", "min": 1e-4, "max": 0.2, "doc": "metres, applied inward (against normals)"},
            "crease_rim": {"type": "number", "min": 0, "max": 10, "default": 0, "doc": "crease on the rim edges (0 = rounded rim after subdivision)"}},
    returns={"type": "mesh", "doc": "closed shell (outer, inner reversed, rim quads)"},
    failure_modes=[{"code": "E_TOPOLOGY", "when": "input has no boundary", "hint": "solidify needs an open panel"}])
def solidify(mesh, thickness, crease_rim=0.0):
    m = mesh
    loops = m.boundary_loops()
    if not loops:
        raise OpError("E_TOPOLOGY", "solidify needs an open panel")
    n = len(m.verts)
    vn = m.vertex_normals()
    V = np.vstack([m.verts, m.verts - vn * thickness])
    faces = list(m.faces) + [tuple(n + i for i in reversed(f)) for f in m.faces]
    tags = list(m.face_tags) + [t + "_inner" for t in m.face_tags]
    for L in loops:
        for a, b in zip(L, L[1:] + L[:1]):
            faces.append((b, a, n + a, n + b))
            tags.append("rim")
    cre = dict(m.creases)
    cre.update({edge_key(n + a, n + b): s for (a, b), s in m.creases.items()})
    out = PolyMesh(V, faces, cre, dict(m.landmarks), None, tags, set(m.corners), dict(m.meta))
    if crease_rim > 0:
        for L in loops:
            out.set_crease(L + L[:1], crease_rim)
            out.set_crease([n + i for i in L] + [n + L[0]], crease_rim)
    return out


@op("cage.shrinkwrap", "B", "Project vertices onto a target mesh (closest point): conform a cage or a candidate to a reference / precision surface.",
    params={"mesh": {"type": "mesh"}, "target": {"type": "mesh"}, "vertices": {"type": "list", "default": None, "doc": "subset (names/indices); default all"},
            "offset": {"type": "number", "default": 0.0, "doc": "keep this distance along the target normal"}},
    returns={"type": "mesh", "doc": "copy; meta.shrinkwrap reports max displacement"},
    failure_modes=[{"code": "E_EMPTY", "when": "target has no faces", "hint": "evaluate the target first"}])
def shrinkwrap(mesh, target, vertices=None, offset=0.0):
    from .geom import closest_points
    m = mesh.copy()
    if not target.faces:
        raise OpError("E_EMPTY", "target has no faces")
    sel = np.arange(len(m.verts)) if vertices is None else np.array([_ref(m, v) for v in vertices], int)
    q, nrm = closest_points(target, m.verts[sel])
    new = q + nrm * offset
    m.meta["shrinkwrap"] = {"max_move_m": float(np.linalg.norm(new - m.verts[sel], axis=1).max())}
    m.verts[sel] = new
    return m


# ---------------------------------------------------------------------------------------- openings
def _inside(poly2: np.ndarray, pts: np.ndarray) -> np.ndarray:
    x, y = pts[:, 0], pts[:, 1]
    ins = np.zeros(len(pts), bool)
    n = len(poly2)
    for i in range(n):
        x0, y0 = poly2[i]
        x1, y1 = poly2[(i + 1) % n]
        c = ((y0 > y) != (y1 > y)) & (x < (x1 - x0) * (y - y0) / np.where(y1 != y0, y1 - y0, 1e-30) + x0)
        ins ^= c
    return ins


def _chains(edges):
    adj = {}
    for a, b in edges:
        adj.setdefault(a, []).append(b)
        adj.setdefault(b, []).append(a)
    seen, out = set(), []
    starts = [v for v, n in adj.items() if len(n) == 1] + list(adj)
    for s0 in starts:
        if s0 in seen:
            continue
        chain = [s0]
        seen.add(s0)
        cur = s0
        while True:
            nxt = [n for n in adj[cur] if n not in seen]
            if not nxt:
                break
            cur = nxt[0]
            seen.add(cur)
            chain.append(cur)
        closed = len(chain) > 2 and chain[0] in adj[chain[-1]] and all(len(adj[v]) == 2 for v in chain)
        out.append((chain, closed))
    return out


def _snap_params(run: np.ndarray, cur: np.ndarray, closed: bool, smooth_iter: int = 30) -> np.ndarray:
    """Arc-length parameters for routing a staircase chain onto a curve: closest-point parameter
    of each vertex, made monotonic, then Laplacian-smoothed (ends fixed) so neighbours never
    collapse onto the same point. A closed chain is spread evenly instead."""
    n = len(cur)
    if closed:
        return np.arange(n) / n
    seg = np.linalg.norm(np.diff(run, axis=0), axis=1)
    sl = np.concatenate([[0], np.cumsum(seg)]) / max(seg.sum(), 1e-30)
    dense = run
    t = np.array([sl[int(np.argmin(np.linalg.norm(dense - p, axis=1)))] for p in cur])
    t = np.maximum.accumulate(t)
    t[0], t[-1] = 0.0, 1.0
    for _ in range(smooth_iter):
        t[1:-1] = 0.5 * t[1:-1] + 0.25 * (t[:-2] + t[2:])
    return t


def _untangle(m: PolyMesh, hole: list, outline: np.ndarray, rings: int = 3) -> None:
    """Push vertices near the routed boundary that ended up inside the outline back outside it
    (half a local edge length beyond the outline), so no face folds over the trim."""
    nb = {}
    for a, b in m.edges():
        nb.setdefault(a, []).append(b)
        nb.setdefault(b, []).append(a)
    hs = set(hole)
    near = set(hole)
    for _ in range(rings):
        near |= set(k for j in near for k in nb.get(j, []))
    cand = np.array(sorted(near - hs), int)
    if not len(cand):
        return
    dense = resample_polyline(outline, 4000, closed=True)
    ins = _inside(outline, m.uv[cand])
    for i in cand[ins]:
        d = np.linalg.norm(dense - m.uv[i], axis=1)
        k = int(np.argmin(d))
        el = np.mean([np.linalg.norm(m.uv[j] - m.uv[i]) for j in nb[i]])
        out_dir = m.uv[i] - dense[k]
        nrm = np.linalg.norm(out_dir)
        tang = dense[(k + 1) % len(dense)] - dense[k - 1]
        normal = np.array([tang[1], -tang[0]])
        normal /= max(np.linalg.norm(normal), 1e-30)
        test = dense[k] + normal * 1e-4
        if _inside(outline, test[None])[0]:
            normal = -normal
        m.uv[i] = dense[k] + normal * 0.5 * el


def _clean_selection(m: PolyMesh, sel: np.ndarray, max_iter: int = 20) -> np.ndarray:
    """Make the selected face region's border a simple curve: fill pinch vertices (selected faces
    around a vertex that touch only diagonally) and one-face notches, so the new boundary is a
    single non-self-touching chain or loop."""
    sel = sel.copy()
    vf = {}
    for fi, f in enumerate(m.faces):
        for v in f:
            vf.setdefault(v, []).append(fi)
    fe = [set(edge_key(f[k], f[(k + 1) % len(f)]) for k in range(len(f))) for f in m.faces]
    for _ in range(max_iter):
        changed = False
        for v, fs in vf.items():
            s_ = [f for f in fs if sel[f]]
            k_ = [f for f in fs if not sel[f]]
            if len(s_) >= 2 and k_:
                # selected faces around v must form one edge-connected fan
                comp = [s_[0]]
                rest = set(s_[1:])
                grow = True
                while grow:
                    grow = False
                    for f in list(rest):
                        if any(fe[f] & fe[g] for g in comp):
                            comp.append(f)
                            rest.discard(f)
                            grow = True
                if rest:
                    # pinch: select the unselected face sharing the most edges with selected faces
                    best = max(k_, key=lambda f: sum(1 for g in s_ if fe[f] & fe[g]))
                    sel[best] = True
                    changed = True
        if not changed:
            break
    return sel


def _inside_run(outline: np.ndarray, eps: float = 1e-9) -> np.ndarray:
    """Part of a closed uv outline inside the unit square, clipped to the square's border."""
    P = resample_polyline(outline, 4000, closed=True)
    ins = np.all((P > eps) & (P < 1 - eps), axis=1)
    if ins.all():
        return P
    k = int(np.argmax(~ins))
    P, ins = np.roll(P, -k, axis=0), np.roll(ins, -k)
    i0 = int(np.argmax(ins))
    i1 = i0 + int(np.argmax(~ins[i0:])) if (~ins[i0:]).any() else len(P)
    run = P[i0:i1]

    def clip(a, b):  # a inside, b outside: point on the border between
        lo, hi = 0.0, 1.0
        for _ in range(40):
            m = 0.5 * (lo + hi)
            q = a + (b - a) * m
            if np.all((q > eps) & (q < 1 - eps)):
                lo = m
            else:
                hi = m
        return np.clip(a + (b - a) * lo, 0, 1)
    start = clip(P[i0], P[i0 - 1])
    end = clip(P[i1 - 1], P[i1 % len(P)])
    return np.vstack([start, run, end])


def _uv_centroid(uv: np.ndarray) -> np.ndarray:
    """Face uv centroid on a cage closed in u (meta closed_u; u in [0, 1) by column): a face across
    the seam has u values near 0 and near 1; no face spans half the domain, so a u spread > 0.5
    means the seam and the small values are lifted by 1 before averaging (result wrapped to [0, 1))."""
    u = uv[:, 0]
    if np.ptp(u) > 0.5:
        u = np.where(u < 0.5, u + 1.0, u)
        return np.array([u.mean() % 1.0, uv[:, 1].mean()])
    return uv.mean(0)


def open_region(m: PolyMesh, outline_uv: np.ndarray, relax: int = 8, band: int = 2):
    """Delete faces whose uv centroid is inside ``outline_uv`` and route the new boundary onto the
    outline. A hole (outline inside the panel) gives a closed loop placed at equal arc length,
    aligned to the nearest start; a notch (outline crossing the panel border, e.g. a wheel arch)
    gives an open chain mapped onto the part of the outline inside the panel, its two ends on the
    border. Returns (mesh, loop_or_chain, removed_faces); ``mesh.meta['opening_closed']`` tells
    which. Requires ``uv``."""
    if m.uv is None:
        raise OpError("E_UV", "opening by outline needs a cage with uv")
    wrap = bool(m.meta.get("closed_u"))
    cen = np.array([_uv_centroid(m.uv[list(f)]) if wrap else m.uv[list(f)].mean(0) for f in m.faces])
    inside = _inside(outline_uv, cen)
    if not inside.any():
        raise OpError("E_EMPTY", "outline contains no cage faces", "enlarge the outline or add loops (cage.insert_loop) there")
    inside = _clean_selection(m, inside)
    keep = [f for f, i in zip(m.faces, inside) if not i]
    tags = [t for t, i in zip(m.face_tags, inside) if not i]
    removed = [f for f, i in zip(m.faces, inside) if i]
    out = PolyMesh(m.verts.copy(), keep, dict(m.creases), dict(m.landmarks), m.uv.copy(), tags, set(m.corners), dict(m.meta))
    old_b = set(m.boundary_edges())
    new_e = [e for e in out.boundary_edges() if e not in old_b]
    ch = _chains(new_e)
    if len(ch) != 1:
        raise OpError("E_TOPOLOGY", f"opening produced {len(ch)} separate new boundaries", "the outline must cut one connected face region")
    hole, closed = ch[0]
    if closed:
        # follow face orientation
        loops = [L for L in out.boundary_loops() if set(L) == set(hole)]
        hole = loops[0] if loops else hole
        cur = out.uv[hole]
        ring_ = resample_polyline(np.asarray(outline_uv, float), 4000, closed=True)
        # orient the outline like the loop, start it at the loop's first vertex
        k0 = int(np.argmin(np.linalg.norm(ring_ - cur[0], axis=1)))
        ring_ = np.roll(ring_, -k0, axis=0)
        k1 = int(np.argmin(np.linalg.norm(ring_ - cur[len(cur) // 4], axis=1)))
        if k1 > len(ring_) // 2:
            ring_ = np.vstack([ring_[:1], ring_[1:][::-1]])
        closed_run = np.vstack([ring_, ring_[:1]])
        out.uv[hole] = polyline_at(closed_run, _snap_params(closed_run, cur, closed=True))
    else:
        run = _inside_run(np.asarray(outline_uv, float))
        cur = out.uv[hole]
        if np.linalg.norm(run[0] - cur[0]) > np.linalg.norm(run[-1] - cur[0]):
            run = run[::-1]
        out.uv[hole] = polyline_at(run, _snap_params(run, cur, closed=False))
    out.meta["opening_closed"] = bool(closed)
    _untangle(out, hole, np.asarray(outline_uv, float))
    bset = set(i for e in out.boundary_edges() for i in e)
    nb = {}
    for a, b in out.edges():
        nb.setdefault(a, []).append(b)
        nb.setdefault(b, []).append(a)
    # relax only a band of ``band`` rings around the new boundary, never vertices on creased (feature) edges
    creased = set(i for k, sv in out.creases.items() if sv > 0 for i in k)
    ring = set(hole)
    for _ in range(max(band, 1)):
        ring |= set(k for j in ring for k in nb.get(j, []))
    near = [i for i in ring if i not in bset and i not in creased]
    for _ in range(relax):
        new = out.uv.copy()
        for i in near:
            new[i] = 0.5 * out.uv[i] + 0.5 * out.uv[nb[i]].mean(0)
        out.uv = new
    return out, hole, removed


def _uv_metric(m: PolyMesh) -> np.ndarray:
    """Metres per unit u and per unit v (least squares over edges: |dx|^2 ~ su^2 du^2 + sv^2 dv^2)."""
    E = np.array(m.edges())
    d_uv = m.uv[E[:, 1]] - m.uv[E[:, 0]]
    d_x = np.linalg.norm(m.verts[E[:, 1]] - m.verts[E[:, 0]], axis=1)
    A = d_uv ** 2
    sol, *_ = np.linalg.lstsq(A, d_x ** 2, rcond=None)
    return np.sqrt(np.maximum(sol, 1e-12))


def _closed_snap(ring: np.ndarray, cur: np.ndarray, smooth_iter: int = 6) -> np.ndarray:
    """Arc-length fractions on a closed curve (``ring`` starts near cur[0] and runs the same way)
    for a closed staircase loop: each vertex's closest-point fraction, unwrapped, made monotonic,
    then lightly smoothed (periodic) so vertices that project onto the same spot (stair steps)
    spread out instead of collapsing. No even-spacing blend: that slides the rim away from the
    staircase and shears the band quads."""
    n = len(cur)
    closed_run = np.vstack([ring, ring[:1]])
    seg = np.linalg.norm(np.diff(closed_run, axis=0), axis=1)
    sl = np.concatenate([[0], np.cumsum(seg)])[:-1] / seg.sum()
    t = np.array([sl[int(np.argmin(np.linalg.norm(ring - p, axis=1)))] for p in cur])
    t = np.mod(t - t[0], 1.0)
    t[t > 0.98] -= 1.0  # vertices just before the start
    t[0] = 0.0
    for i in range(1, n):
        if t[i] < t[i - 1] - 0.5:
            t[i] += 1.0
    t = np.maximum.accumulate(t)
    for _ in range(smooth_iter):
        tp = np.concatenate([[t[-1] - 1.0], t, [t[0] + 1.0]])
        t = 0.5 * t + 0.25 * (tp[:-2] + tp[2:])
    t = np.maximum.accumulate(t)
    # strictly increasing: give coincident vertices a minimum spacing
    eps = 0.15 / n
    for i in range(1, n):
        t[i] = max(t[i], t[i - 1] + eps)
    t = t * min(1.0, (1.0 - eps) / max(t[-1], 1e-12)) if t[-1] > 1.0 - eps else t
    return np.mod(t, 1.0)


def open_band(m: PolyMesh, outline_uv: np.ndarray, margin_cells: float = 0.35):
    """Trim by a conforming band (precision-surface trims): faces touching the outline grown by a
    margin are removed, the surface grid itself is left untouched (no sliding of tessellation
    vertices), a new edge loop is placed exactly on the outline and joined to the grid's staircase
    border by one quad strip. Returns (mesh, rim_loop, removed_faces, staircase) with
    ``staircase[i]`` matched to ``rim_loop[i]``. Requires ``uv``; closed outlines only."""
    if m.uv is None:
        raise OpError("E_UV", "opening by outline needs a cage with uv")
    outline = np.asarray(outline_uv, float)
    S = _uv_metric(m)
    E = np.array(m.edges())
    cell = float(np.median(np.linalg.norm(m.verts[E[:, 1]] - m.verts[E[:, 0]], axis=1)))
    dense = resample_polyline(outline, 4000, closed=True)
    # vertex distance to the outline in metres (scaled uv), inside flag
    dv = np.full(len(m.verts), np.inf)
    for s0 in range(0, len(m.verts), 2000):
        q = m.uv[s0:s0 + 2000]
        dv[s0:s0 + 2000] = np.min(np.linalg.norm(((q[:, None] - dense[None]) * S), axis=2), axis=1)
    ins_v = _inside(outline, m.uv) | (dv < margin_cells * cell)
    sel = np.array([bool(ins_v[list(f)].any()) for f in m.faces])
    if not sel.any():
        raise OpError("E_EMPTY", "outline contains no faces", "lower max_edge")
    sel = _clean_selection(m, sel)
    keep = [f for f, i in zip(m.faces, sel) if not i]
    tags = [t for t, i in zip(m.face_tags, sel) if not i]
    removed = [f for f, i in zip(m.faces, sel) if i]
    out = PolyMesh(m.verts.copy(), keep, dict(m.creases), dict(m.landmarks), m.uv.copy(), tags, set(m.corners), dict(m.meta))
    old_b = set(m.boundary_edges())
    new_e = [e for e in out.boundary_edges() if e not in old_b]
    ch = _chains(new_e)
    if len(ch) != 1 or not ch[0][1]:
        raise OpError("E_TOPOLOGY", "a band trim needs one closed outline inside the surface", "keep the outline inside (0,1)^2")
    loops = [L for L in out.boundary_loops() if set(L) == set(ch[0][0])]
    stair = list(loops[0] if loops else ch[0][0])
    cur = out.uv[stair]
    ring = resample_polyline(outline, 4000, closed=True)
    k0 = int(np.argmin(np.linalg.norm((ring - cur[0]) * S, axis=1)))
    ring = np.roll(ring, -k0, axis=0)
    k1 = int(np.argmin(np.linalg.norm((ring - cur[len(cur) // 4]) * S, axis=1)))
    if k1 > len(ring) // 2:
        ring = np.vstack([ring[:1], ring[1:][::-1]])
    fr = _closed_snap(ring * S, cur * S)
    rim_uv = polyline_at(np.vstack([ring, ring[:1]]) * S, fr) / S  # fractions are of the scaled (metric) curve
    n0 = len(out.verts)
    out.verts = np.vstack([out.verts, np.zeros((len(stair), 3))])
    out.uv = np.vstack([out.uv, rim_uv])
    rim = list(range(n0, n0 + len(stair)))
    # band quads, wound opposite to the panel faces on the staircase edges
    ef = out.edge_faces()
    a, b = stair[0], stair[1]
    f0 = out.faces[ef[(min(a, b), max(a, b))][0]]
    k = f0.index(a)
    panel_ab = f0[(k + 1) % len(f0)] == b
    N = len(stair)
    for i in range(N):
        h0, h1, r0, r1 = stair[i], stair[(i + 1) % N], rim[i], rim[(i + 1) % N]
        out.faces.append((h1, h0, r0, r1) if panel_ab else (h0, h1, r1, r0))
        out.face_tags.append(tags[0] if tags else "panel")
    out.meta["opening_closed"] = True
    out.meta["opening_band"] = {"staircase_vertices": N, "margin_cells": margin_cells}
    return out, rim, removed, stair


@op("cage.open", "B", "Controlled opening: cut the cage faces inside a uv outline, route the new edge loop exactly onto the outline, add a support ring and optionally a recess (walls with draft + floor) - all quads.",
    params={"mesh": {"type": "mesh"}, "shape": {"type": "any", "doc": "callable or mesh-evaluator name used to place uv -> xyz; use 'cage' to re-place by the cage's own bilinear map"},
            "outline_uv": {"type": "polyline2", "min_points": 3, "doc": "closed outline in the cage uv domain"},
            "depth": {"type": "number", "min": 0, "max": 0.5, "default": 0.0, "doc": "recess depth in metres along the inward normal (0 = through hole)"},
            "draft_deg": {"type": "number", "min": 0, "max": 45, "default": 6.0, "doc": "wall draft (opening narrows with depth)"},
            "lip": {"type": "number", "min": 0, "max": 0.05, "default": 0.006, "doc": "support ring width in metres (tight edge at the aperture)"},
            "floor": {"type": "boolean", "default": True}, "name": {"type": "string", "default": "open"},
            "crease_rim": {"type": "number", "min": 0, "max": 10, "default": 0.0, "doc": "crease on the aperture rim loop and the floor loop (crisp outline after subdivision)"},
            "wall_mode": {"type": "enum", "enum": ["mean", "local"], "default": "mean",
                          "doc": "'mean': walls along one mean inward normal, shrinking toward the centroid (flat-ish panels); 'local': every rim vertex steps along its own inward normal and its in-surface inward direction, and the floor follows the panel (openings that wrap round a curved shell)"}},
    returns={"type": "mesh", "doc": "mesh with landmarks '<name>_rim@i', '<name>_wall@i', '<name>_floor@i'; meta.opening reports measured depth"},
    validation=["new boundary loop lies on the outline (uv max error reported)", "recess depth measured from rim to floor"],
    failure_modes=[{"code": "E_EMPTY", "when": "outline contains no faces", "hint": "insert loops so the outline covers >= 1 face"},
                   {"code": "E_TOPOLOGY", "when": "outline touches the panel border or splits the region", "hint": "keep the outline inside the panel"},
                   {"code": "E_UV", "when": "mesh has no uv", "hint": "build the cage with cage.from_rows / from_sections"}])
def open_(mesh, shape, outline_uv, depth=0.0, draft_deg=6.0, lip=0.006, floor=True, name="open", crease_rim=0.0, wall_mode="mean"):
    out, hole, removed = open_region(mesh, np.asarray(outline_uv, float))
    if depth > 0 and not out.meta.get("opening_closed"):
        raise OpError("E_TOPOLOGY", "a recess needs an outline inside the panel (this one crosses the border)", "use depth 0 for a notch")
    place = _placer(mesh, shape)
    # re-place every vertex whose uv moved
    moved = np.linalg.norm(out.uv - mesh.uv[: len(out.uv)], axis=1) > 1e-12
    if moved.any():
        out.verts[moved] = place(out.uv[moved])
    vn = out.vertex_normals()
    rim = hole
    for j, i in enumerate(rim):
        out.landmarks[f"{name}_rim@{j}"] = i
    if depth <= 0:
        out.meta["opening"] = {"kind": "hole", "loop": len(rim)}
        return out
    cen = out.verts[rim].mean(0)
    nrm = vn[rim].mean(0)
    nrm /= np.linalg.norm(nrm)
    inward = -nrm
    # lip ring (support), then wall rows, then floor
    rows = []
    tan = np.tan(np.radians(draft_deg))

    if wall_mode not in ("mean", "local"):
        raise OpError("E_PARAM", f"wall_mode must be 'mean' or 'local', got {wall_mode!r}")
    local = wall_mode == "local"
    if local:  # per-vertex inward normal; in-surface step toward the centroid within each vertex's tangent plane
        P0 = out.verts[rim]
        n_loc = vn[rim] / np.maximum(np.linalg.norm(vn[rim], axis=1, keepdims=True), 1e-30)
        t_in = cen - P0
        t_in -= (t_in * n_loc).sum(1, keepdims=True) * n_loc
        r_loc = np.linalg.norm(t_in, axis=1, keepdims=True)
        t_in /= np.maximum(r_loc, 1e-30)

    def ring_at(dist, shrink):
        P = out.verts[rim]
        if local:
            return P - n_loc * dist + t_in * np.minimum(shrink, 0.45 * r_loc)
        radial = P - cen
        radial -= np.outer(radial @ nrm, nrm)
        r = np.linalg.norm(radial, axis=1, keepdims=True)
        u = radial / np.maximum(r, 1e-12)
        return P + inward * dist - u * np.minimum(shrink, 0.45 * r)
    lip_d = min(lip, depth * 0.3)
    rows.append(ring_at(lip_d, lip_d * 0.6))
    rows.append(ring_at(depth - lip_d, (depth - lip_d) * tan + lip_d * 0.6))
    rows.append(ring_at(depth, depth * tan + lip_d * 0.6))
    V = list(out.verts)
    faces = list(out.faces)
    tags = list(out.face_tags)
    ef = out.edge_faces()
    f0 = out.faces[ef[edge_key(rim[0], rim[1])][0]]
    k = f0.index(rim[0])
    forward = f0[(k + 1) % len(f0)] == rim[1]
    prev = list(rim)
    for r_i, R in enumerate(rows):
        cur = []
        for j, p in enumerate(R):
            V.append(p)
            cur.append(len(V) - 1)
            out.landmarks[f"{name}_wall{r_i}@{j}"] = len(V) - 1
        n = len(rim)
        for j in range(n):
            a, b, c, d = prev[j], prev[(j + 1) % n], cur[(j + 1) % n], cur[j]
            faces.append((b, a, d, c) if forward else (a, b, c, d))
            tags.append(f"{name}_wall")
        prev = cur
    floor_loop = prev
    if floor:
        # floor: removed region topology re-used, flattened onto the floor plane and mapped into the floor loop
        fc = np.array(V)[floor_loop].mean(0)
        old = sorted(set(i for f in removed for i in f) - set(hole))
        if old:
            # inner floor vertices: shrink their uv offsets into the floor ring (mean value style)
            uvc = out.uv[hole].mean(0)
            scale_ref = np.linalg.norm(out.uv[hole] - uvc, axis=1).mean()
            fr = np.linalg.norm(np.array(V)[floor_loop] - fc, axis=1).mean()
            remap = {h: fl for h, fl in zip(hole, floor_loop)}
            u_ax = np.array(V)[floor_loop[0]] - fc
            u_ax -= (u_ax @ nrm) * nrm
            u_ax /= np.linalg.norm(u_ax)
            v_ax = np.cross(nrm, u_ax)
            # map uv offsets to the floor plane through a least-squares affine fit of hole uv -> floor xyz
            A = np.hstack([out.uv[hole] - uvc, np.ones((len(hole), 1))])
            B = np.array(V)[floor_loop]
            X, *_ = np.linalg.lstsq(A, B, rcond=None)
            if local:
                disp = np.array(V)[floor_loop] - out.verts[hole]
            for i in old:
                remap[i] = len(V)
                if local:  # the floor follows the panel: interior vertices take an inverse-distance blend of the rim -> floor displacements
                    w = 1.0 / np.maximum(np.linalg.norm(out.uv[hole] - out.uv[i], axis=1), 1e-9) ** 2
                    V.append(mesh.verts[i] + (w[:, None] * disp).sum(0) / w.sum())
                else:
                    V.append(np.hstack([out.uv[i] - uvc, 1.0]) @ X)
                out.landmarks[f"{name}_floor@{i}"] = remap[i]
            for f in removed:
                faces.append(tuple(remap[i] for i in f))
                tags.append(f"{name}_floor")
        else:
            faces.append(tuple(reversed(floor_loop)) if forward else tuple(floor_loop))
            tags.append(f"{name}_floor")
    nuv = len(V) - len(out.uv)
    UV = np.vstack([out.uv, np.repeat(out.uv[hole].mean(0)[None], nuv, 0)])
    res = PolyMesh(np.array(V), faces, dict(out.creases), out.landmarks, UV, tags, out.corners, out.meta)
    if crease_rim > 0:
        res.set_crease(list(rim) + [rim[0]], crease_rim)
        res.set_crease(list(floor_loop) + [floor_loop[0]], crease_rim)
    # orientation fix: make floor/walls consistent with the panel (flip any face whose normal points outward of the recess)
    res = _orient_consistent(res).compact()
    floor_loop = [int(i) for i in range(len(res.verts)) if False] or [res.landmarks.get(f"{name}_wall2@{j}") for j in range(len(rim))]
    rim = [res.landmarks.get(f"{name}_rim@{j}") for j in range(len(rim))]
    if local:
        d_meas = float(np.mean(((res.verts[rim] - res.verts[floor_loop]) * n_loc).sum(1)))
    else:
        d_meas = float(np.max((res.verts[floor_loop] - res.verts[rim].mean(0)) @ inward))
    res.meta["opening"] = {"kind": "recess", "loop": len(rim), "depth_m": round(d_meas, 5), "draft_deg": draft_deg}
    return res


def _orient_consistent(m: PolyMesh) -> PolyMesh:
    """Flood-fill face orientation from face 0 so that every shared edge is traversed in opposite
    directions by its two faces."""
    ef = {}
    for fi, f in enumerate(m.faces):
        for k in range(len(f)):
            ef.setdefault(edge_key(f[k], f[(k + 1) % len(f)]), []).append(fi)
    faces = [list(f) for f in m.faces]
    done = np.zeros(len(faces), bool)
    for seed in range(len(faces)):
        if done[seed]:
            continue
        done[seed] = True
        stack = [seed]
        while stack:
            fi = stack.pop()
            f = faces[fi]
            for k in range(len(f)):
                a, b = f[k], f[(k + 1) % len(f)]
                for g in ef[edge_key(a, b)]:
                    if g == fi or done[g]:
                        continue
                    h = faces[g]
                    j = h.index(a)
                    if h[(j + 1) % len(h)] == b:  # same direction -> flip
                        faces[g] = h[::-1]
                    done[g] = True
                    stack.append(g)
    out = m.copy()
    out.faces = [tuple(f) for f in faces]
    return out


def _placer(m: PolyMesh, shape):
    if callable(shape):
        return lambda q: np.asarray(shape(np.atleast_2d(q)[:, 0], np.atleast_2d(q)[:, 1]), float)
    if shape == "cage":
        # bilinear re-placement from the cage's own (u, v) -> xyz scatter: inverse-distance on the
        # four nearest cage vertices in uv (sufficient for small routing moves)
        uv, P = m.uv, m.verts

        def f(q):
            q = np.atleast_2d(q)
            d = np.linalg.norm(uv[None] - q[:, None], axis=2)
            idx = np.argsort(d, axis=1)[:, :4]
            w = 1.0 / np.maximum(np.take_along_axis(d, idx, 1), 1e-9) ** 2
            return (P[idx] * w[..., None]).sum(1) / w.sum(1, keepdims=True)
        return f
    raise OpError("E_PARAM", "shape must be a callable (u,v)->xyz or 'cage'")


# ---------------------------------------------------------------------------------------- panels
@op("cage.split_panels", "B", "Split a cage along a row path into two panels with a shut-line gap; each side gets a support loop so the subdivided edge stays tight.",
    params={"mesh": {"type": "mesh"}, "row": {"type": "string"}, "gap": {"type": "number", "min": 0.0, "max": 0.02, "default": 0.004},
            "support": {"type": "number", "min": 0.0, "max": 0.45, "default": 0.12, "doc": "support loop offset fraction (0 = none)"}},
    returns={"type": "mesh", "doc": "one mesh, two face-connected components tagged '<tag>_a' / '<tag>_b'"},
    failure_modes=[{"code": "E_LANDMARK", "when": "row unknown", "hint": "rows come from cage stations"}])
def split_panels(mesh, row, gap=0.004, support=0.12):
    m = mesh
    if support > 0:
        m = support_loops(m, row, support, "both")
    path = row_path(m, row)
    pset = set(path)
    # faces above (uv v greater than row) keep original verts; faces below get duplicated path verts
    vrow = m.uv[path, 1].mean() if m.uv is not None else 0
    dup = {}
    V = list(m.verts)
    UV = list(m.uv) if m.uv is not None else None
    faces, tags = [], []
    for fi, f in enumerate(m.faces):
        cen_v = m.uv[list(f), 1].mean() if m.uv is not None else 0
        below = cen_v < vrow
        if below and any(i in pset for i in f):
            g = []
            for i in f:
                if i in pset:
                    if i not in dup:
                        dup[i] = len(V)
                        V.append(m.verts[i].copy())
                        if UV is not None:
                            UV.append(m.uv[i].copy())
                    g.append(dup[i])
                else:
                    g.append(i)
            faces.append(tuple(g))
        else:
            faces.append(f)
        tags.append(m.face_tags[fi] + ("_b" if below else "_a"))
    V = np.array(V)
    out = PolyMesh(V, faces, {k: s for k, s in m.creases.items() if not (k[0] in pset and k[1] in pset)}, dict(m.landmarks),
                   None if UV is None else np.array(UV), tags, set(m.corners), dict(m.meta))
    # open the gap: move each side's path copy away from the line along the surface, by gap/2
    nb = {}
    for a, b in out.edges():
        nb.setdefault(a, []).append(b)
        nb.setdefault(b, []).append(a)
    pushed = 0
    for i in path:
        for vi, sign in ((i, 1), (dup.get(i), -1)):
            if vi is None:
                continue
            others = [q for q in nb[vi] if q not in pset and q not in dup.values()]
            if not others:
                continue
            d = out.verts[others].mean(0) - out.verts[vi]
            dist = float(np.linalg.norm(d))
            d /= max(dist, 1e-12)
            # keep the support loop beyond the moved edge: if half the gap would reach past 60 % of
            # the spacing (small parts, tight rows), push the support vertices out by the excess
            # instead of folding the strip between them
            push = max(0.0, gap / 2 - 0.6 * dist)
            if push > 0:
                out.verts[others] = out.verts[others] + d * push
                pushed += 1
            out.verts[vi] = out.verts[vi] + d * gap / 2
    for k, i in enumerate(path):
        if i in dup:
            out.landmarks[f"{row}_b@{k}"] = dup[i]
    out.meta["split"] = {"row": row, "gap_m": gap, "support_vertices_pushed": pushed}
    return out


# ---------------------------------------------------------------------------------------- evaluation
@op("subd.evaluate", "B", "Evaluate a cage: Catmull-Clark with creases to the given level, limit surface on by default (matches Blender Subdivision Surface, Keep Corners).",
    params={"mesh": {"type": "mesh"}, "levels": {"type": "integer", "min": 0, "max": 6, "default": 3},
            "limit": {"type": "boolean", "default": True}},
    returns={"type": "mesh", "doc": "evaluated quad mesh; cage vertices keep their indices"},
    validation=["face count = cage faces x 4^levels (for an all-quad cage)"],
    failure_modes=[{"code": "E_BUDGET", "when": "result would exceed 2,000,000 faces", "hint": "lower levels"}])
def subd_evaluate(mesh, levels=3, limit=True):
    est = sum(len(f) for f in mesh.faces) * 4 ** max(levels - 1, 0)
    if est > 2_000_000:
        raise OpError("E_BUDGET", f"~{est} faces at level {levels}")
    return evaluate(mesh, levels, limit)


# ---------------------------------------------------------------------------------------- opening-aligned cages
def _reparam(n: int, breaks):
    """Column fractions on the outer curve for evenly spaced inner fractions, piecewise linear
    through (inner_fraction, outer_fraction) alignment pairs."""
    s = np.linspace(0, 1, n)
    if not breaks:
        return s, s
    b = np.array(sorted([(0.0, 0.0)] + [tuple(x) for x in breaks] + [(1.0, 1.0)]))
    return s, np.interp(s, b[:, 0], b[:, 1])


@op("cage.radial_band", "B", "Opening-aligned cage: rows run concentric to an opening curve (arch, cut-out) and blend out to the panel border; columns radiate. Edge loops follow the opening by construction.",
    params={"inner_uv": {"type": "polyline2", "doc": "opening curve in the design (u,v) domain, ordered; row 0"},
            "outer_uv": {"type": "polyline2", "doc": "panel border path in (u,v) from the column-0 end to the last column end; last row"},
            "columns": {"type": "integer", "min": 3, "max": 200, "default": 13},
            "row_fracs": {"type": "list", "min_items": 2, "doc": "blend fractions 0..1 for each row (0 = opening, 1 = border), increasing"},
            "shape": {"type": "any", "doc": "callable (u,v)->xyz design shape (from recipe context), evaluated at every cage vertex"},
            "breaks": {"type": "list", "default": [], "doc": "[[inner_fraction, outer_fraction], ...] column alignment (e.g. border corners)"},
            "row_names": {"type": "list", "default": None}, "tag": {"type": "string", "default": "panel"}},
    returns={"type": "mesh", "doc": "cage; uv set; landmarks '<row>@<column>'"},
    failure_modes=[{"code": "E_ORDER", "when": "row_fracs not increasing in [0,1]", "hint": "e.g. [0, 0.05, 0.15, 0.4, 1]"},
                   {"code": "E_DEGENERATE", "when": "inner and outer touch", "hint": "separate the opening from the border"}])
def radial_band(inner_uv, outer_uv, row_fracs, shape, columns=13, breaks=(), row_names=None, tag="panel"):
    f = np.asarray(row_fracs, float)
    if f[0] != 0 or f[-1] != 1 or np.any(np.diff(f) <= 0):
        raise OpError("E_ORDER", "row_fracs must start at 0, end at 1 and increase")
    si, so = _reparam(columns, breaks)
    A = polyline_at(np.asarray(inner_uv, float), si)
    B = polyline_at(np.asarray(outer_uv, float), so)
    if np.min(np.linalg.norm(A - B, axis=1)[1:-1]) < 1e-6:
        raise OpError("E_DEGENERATE", "opening curve touches the border")
    rows_uv = [(1 - t) * A + t * B for t in f]
    if not callable(shape):
        raise OpError("E_PARAM", "shape must be a callable (u, v) -> xyz from the recipe context")
    rows = [np.asarray(shape(r[:, 0], r[:, 1]), float) for r in rows_uv]
    m = from_rows(rows, row_names=row_names, tag=tag)
    m.uv = np.vstack(rows_uv)
    # border corners (column ends and alignment breaks on the last row) keep their corners
    n = columns
    last = (len(f) - 1) * n
    cols = {0, n - 1} | {int(round(b[0] * (n - 1))) for b in breaks}
    m.corners = {last + c for c in cols} | {0, n - 1}
    m.meta.update(op="cage.radial_band")
    return m


@op("cage.offset_rows", "B", "Offset named cage rows along a direction (e.g. an arch-lip flare or a haunch crown pushed outward) with optional per-column scaling.",
    params={"mesh": {"type": "mesh"}, "rows": {"type": "list", "min_items": 1}, "delta": {"type": "vec3"},
            "profile": {"type": "list", "default": None, "doc": "per-column factors (len = columns); default all 1"}},
    returns={"type": "mesh", "doc": "copy"},
    failure_modes=[{"code": "E_LANDMARK", "when": "row unknown", "hint": "row names come from the cage builder"}])
def offset_rows(mesh, rows, delta, profile=None):
    m = mesh.copy()
    for r in rows:
        p = row_path(m, r)
        w = np.ones(len(p)) if profile is None else np.asarray(profile, float)
        m.verts[p] = m.verts[p] + np.outer(w, delta)
    return m


@op("cage.set_uv", "B", "Attach construction-domain (u, v) coordinates to a cage (one pair per vertex) so outline-based ops (openings, notches) can address it.",
    params={"mesh": {"type": "mesh"}, "uv": {"type": "polyline2", "doc": "(n, 2) values, n = vertex count"}},
    returns={"type": "mesh", "doc": "copy with uv"},
    failure_modes=[{"code": "E_SHAPE", "when": "count differs from the vertex count", "hint": "one (u, v) per vertex, in vertex order"}])
def set_uv(mesh, uv):
    m = mesh.copy()
    uv = np.asarray(uv, float)
    if uv.shape != (len(m.verts), 2):
        raise OpError("E_SHAPE", f"uv has {len(uv)} rows for {len(m.verts)} vertices")
    m.uv = uv
    return m


@op("cage.fit_surface", "B", "Approximating least-squares fit of the subdivision limit surface to a design shape (with a cage-fairness term), over chosen face tags. Preferred over cage.fit_limit when rows are close together: it does not ripple.",
    params={"mesh": {"type": "mesh"}, "shape": {"type": "any", "doc": "callable (u,v)->xyz (recipe context)"},
            "levels": {"type": "integer", "min": 1, "max": 4, "default": 3}, "smooth": {"type": "number", "min": 0, "max": 10, "default": 0.02},
            "fit_tags": {"type": "list", "default": [], "doc": "face tags to fit (empty = all)"}},
    returns={"type": "mesh", "doc": "fitted cage; meta.fit has max / rms deviation (measured)"},
    failure_modes=[{"code": "E_UV", "when": "cage has no uv", "hint": "use cage.set_uv"}])
def fit_surface(mesh, shape, levels=3, smooth=0.02, fit_tags=()):
    from .subd import fit_least_squares
    if mesh.uv is None:
        raise OpError("E_UV", "cage.fit_surface needs uv")
    out, rep = fit_least_squares(mesh, shape, levels, smooth, list(fit_tags) or None)
    out.meta["fit"] = rep
    return out


@op("cage.orient", "B", "Make face winding consistent and pointing towards an outward direction (openings recess against the normal).",
    params={"mesh": {"type": "mesh"}, "outward": {"type": "vec3"}},
    returns={"type": "mesh", "doc": "copy, possibly flipped"})
def orient(mesh, outward):
    m = _orient_consistent(mesh)
    if float((m.face_normals().mean(0)) @ np.asarray(outward, float)) < 0:
        m.faces = [tuple(reversed(f)) for f in m.faces]
    return m


# ---------------------------------------------------------------------------------------- feature control (2B.2.3)
def _falloff(m: PolyMesh, i: int, radius: float, locked: set) -> np.ndarray:
    w = np.zeros(len(m.verts))
    if radius > 0:
        x = np.clip(np.linalg.norm(m.verts - m.verts[i], axis=1) / radius, 0, 1)
        w = (1 - x * x) ** 3
    w[i] = 1.0
    if locked:
        w[list(locked)] = 0.0
    return w


def _limit_response(m: PolyMesh, basis: np.ndarray, idx: list, levels: int) -> np.ndarray:
    """A[r, k] = limit position (any one coordinate) of cage vertex idx[r] when the cage is the
    scalar field basis[k]. Catmull-Clark with fixed creases is linear in the vertex positions, so
    this is the exact limit stencil applied to each basis displacement."""
    probe = m.copy()
    A = np.zeros((len(idx), len(basis)))
    for k in range(0, len(basis), 3):
        cols = min(3, len(basis) - k)
        E = np.zeros((len(m.verts), 3))
        E[:, :cols] = basis[k:k + cols].T
        probe.verts = E
        A[:, k:k + cols] = evaluate(probe, levels, True).verts[idx, :cols]
    return A


@op("cage.move_to_target", "B", "Target-constrained edit: move cage landmarks so the evaluated surface (limit-projected, at the export level) passes exactly through target points (solves the linear limit stencils), with a C2 falloff for local influence. Fixes the undershoot of cage.move, where moving a control point by d moves the surface by less than d.",
    params={"mesh": {"type": "mesh"}, "targets": {"type": "object", "doc": "{landmark or index: [x,y,z]} limit-surface positions in metres"},
            "radius": {"type": "number", "min": 0, "default": 0.0, "doc": "falloff radius in metres (0 = only the listed vertices carry the edit)"},
            "levels": {"type": "integer", "min": 1, "max": 5, "default": 3,
                       "doc": "the export level: the evaluated mesh at this level passes through the targets. Near darts and semi-sharp creases the evaluated position depends on the level (measured up to 0.06 mm between levels 2 and 3), so use the level you export"},
            "lock_boundary": {"type": "boolean", "default": True}, "lock": {"type": "list", "default": [], "doc": "extra locked vertices"}},
    returns={"type": "mesh", "doc": "edited copy; meta.last_edit reports the measured target error, moved-vertex count and displacement gain"},
    validation=["the limit position of every target vertex is re-evaluated after the edit; an error above 1e-7 m raises E_FIT"],
    failure_modes=[{"code": "E_LOCKED", "when": "a target vertex is locked (boundary or lock list)", "hint": "set lock_boundary=False or target an interior landmark"},
                   {"code": "E_FIT", "when": "the stencil system is singular (targets share all their influence) or the residual exceeds 1e-7 m",
                    "hint": "use fewer or farther-apart targets, or reduce the falloff radius"}])
def move_to_target(mesh, targets, radius=0.0, levels=3, lock_boundary=True, lock=()):
    m = mesh.copy()
    sel = [_ref(m, k) for k in targets]
    T = np.array([np.asarray(p, float) for p in targets.values()])
    locked = set(_ref(m, v) for v in lock)
    if lock_boundary:
        locked |= set(i for e in m.boundary_edges() for i in e)
    bad = [i for i in sel if i in locked]
    if bad:
        raise OpError("E_LOCKED", f"target vertices {bad} are locked", "set lock_boundary=False or target an interior landmark")
    if len(set(sel)) != len(sel):
        raise OpError("E_FIT", "a vertex is targeted twice", "give each landmark one target")
    L0 = evaluate(m, levels, True).verts[sel]
    basis = np.array([_falloff(m, i, radius, locked) for i in sel])
    A = _limit_response(m, basis, sel, levels)
    if np.linalg.cond(A) > 1e10:
        raise OpError("E_FIT", "target stencils are linearly dependent", "use fewer or farther-apart targets, or reduce the falloff radius")
    a = np.linalg.solve(A, T - L0)
    m.verts = m.verts + basis.T @ a
    L1 = evaluate(m, levels, True).verts[sel]
    err = float(np.linalg.norm(L1 - T, axis=1).max())
    if err > 1e-7:
        raise OpError("E_FIT", f"limit target error {err:.2e} m", "use fewer or farther-apart targets")
    req = np.linalg.norm(T - L0, axis=1)
    moved = np.linalg.norm(basis.T @ a, axis=1)
    m.meta["last_edit"] = {"kind": "move_to_target", "targets": len(sel), "target_error_max_m": err,
                           "requested_limit_displacement_m": [round(float(x), 7) for x in req],
                           "cage_displacement_m": [round(float(x), 7) for x in moved[sel]],
                           "displacement_gain": [round(float(c / r), 4) if r > 0 else 1.0 for c, r in zip(moved[sel], req)],
                           "moved_vertices": int(np.sum(moved > 1e-9)), "of": int(len(m.verts)), "note": "measured"}
    return m


def _path_tangent(m: PolyMesh, idx: list, k: int) -> np.ndarray:
    a, b = idx[max(k - 1, 0)], idx[min(k + 1, len(idx) - 1)]
    t = m.verts[b] - m.verts[a]
    return t / max(np.linalg.norm(t), 1e-30)


def crease_line_dihedral(cage: PolyMesh, path: list, levels: int = 3) -> dict:
    """Measured dihedral angle (degrees, 0 = flat) of the evaluated mesh across the crease line, at
    the interior path vertices: for each one, the evaluated edge leaving it along the path is
    found and the angle between its two faces is taken. This is a MESH quantity at the given level
    (what shading sees), not a property of the limit surface."""
    idx = [_ref(cage, x) for x in path]
    ev = evaluate(cage, levels, True)
    fn = ev.face_normals()
    ef = ev.edge_faces()
    nb = {}
    for a, b in ev.edges():
        nb.setdefault(int(a), []).append(int(b))
        nb.setdefault(int(b), []).append(int(a))
    vals = []
    for k in range(1, len(idx) - 1):
        i = idx[k]
        t = _path_tangent(cage, idx, k)
        for sgn in (1, -1):
            best, bj = -1.0, None
            for j in nb.get(i, []):
                d = ev.verts[j] - ev.verts[i]
                c = sgn * float(d @ t) / max(np.linalg.norm(d), 1e-30)
                if c > best:
                    best, bj = c, j
            fs = ef.get(edge_key(i, bj), []) if bj is not None else []
            if len(fs) == 2:
                c = float(np.clip(fn[fs[0]] @ fn[fs[1]], -1, 1))
                vals.append(math.degrees(math.acos(c)))
    if not vals:
        raise OpError("E_PATH", "crease path has no interior vertices with two faces", "use a path of >= 3 vertices across the surface")
    return {"mean_deg": float(np.mean(vals)), "min_deg": float(np.min(vals)), "max_deg": float(np.max(vals)), "samples": len(vals), "levels": levels}


@op("cage.crease_to_angle", "B", "Crease control: solve the crease sharpness (fractional, 0..10) so the evaluated mesh reaches a target dihedral angle across the crease line at the output level. Reports when the cage cannot reach it.",
    params={"mesh": {"type": "mesh"}, "path": {"type": "list", "min_items": 3, "doc": "consecutive vertices (names or indices) along mesh edges"},
            "target_deg": {"type": "number", "min": 0.0, "max": 120.0, "doc": "dihedral across the crease line at `levels` (0 = flat)"},
            "levels": {"type": "integer", "min": 1, "max": 5, "default": 3, "doc": "the export subdivision level the angle is measured at"},
            "tol_deg": {"type": "number", "min": 0.01, "max": 5.0, "default": 0.1},
            "quantize": {"type": "enum", "enum": ["none", "integer"], "default": "none",
                         "doc": "'integer' picks the nearest whole sharpness (0..levels or 10): matches Blender/OpenSubdiv to < 1 um when the cage is exported with a live subdivision modifier; fractional values differ from Blender's crease mapping by up to ~0.8 mm (measured, Phase 2B.2.3)"}},
    returns={"type": "mesh", "doc": "copy with the solved crease; meta.crease_control has sharpness, achieved angle and the reachable range (measured)"},
    validation=["achieved angle measured on the evaluated mesh; |achieved - target| <= tol_deg or E_GEOMETRY"],
    failure_modes=[{"code": "E_GEOMETRY", "when": "the target is outside the angles reachable by sharpness 0..10 for this cage",
                    "hint": "a sharper fold needs the cage rows either side bent further (cage.offset_rows); a softer one needs support loops removed or cage.move"},
                   {"code": "E_PATH", "when": "consecutive path vertices are not joined by an edge", "hint": "use cage.row_path"}])
def crease_to_angle(mesh, path, target_deg, levels=3, tol_deg=0.1, quantize="none"):
    idx = [_ref(mesh, x) for x in path]

    def with_s(s):
        m = mesh.copy()
        try:
            m.set_crease(idx, float(s))
        except ValueError as e:
            raise OpError("E_PATH", str(e)) from None
        if s <= 0:
            for a, b in zip(idx, idx[1:]):
                m.creases.pop(edge_key(a, b), None)
        return m

    def ang(s):
        return crease_line_dihedral(with_s(s), idx, levels)["mean_deg"]

    # The dihedral rises continuously for sharpness 0..levels, is flat for levels..levels+1 and
    # steps to the fully sharp value at levels+1 (the limit stencil applies the crease rule only
    # when the residual sharpness is >= 1). The subdivision rules are not altered to close the gap.
    a_lo, a_c, a_hi = ang(0.0), ang(float(levels)), ang(10.0)
    it = 0
    if quantize == "integer":
        if not min(a_lo, a_hi) - tol_deg <= target_deg <= max(a_lo, a_hi) + tol_deg:
            raise OpError("E_GEOMETRY", f"target {target_deg:.2f} deg is outside the reachable range {min(a_lo, a_hi):.2f}..{max(a_lo, a_hi):.2f} deg at level {levels}",
                          "bend the cage rows either side (cage.offset_rows) or use support loops")
        cand = [(abs(ang(float(k)) - target_deg), float(k)) for k in range(0, levels + 1)] + [(abs(a_hi - target_deg), 10.0)]
        _, s = min(cand)
        a = ang(s)
    elif abs(a_hi - target_deg) <= tol_deg and abs(a_c - target_deg) > tol_deg:
        s, a = 10.0, a_hi
    elif min(a_lo, a_c) - tol_deg <= target_deg <= max(a_lo, a_c) + tol_deg:
        lo, hi = 0.0, float(levels)
        s, a = hi, a_c
        for it in range(1, 60):
            s = 0.5 * (lo + hi)
            a = ang(s)
            if abs(a - target_deg) <= tol_deg:
                break
            if (a < target_deg) == (a_c >= a_lo):
                lo = s
            else:
                hi = s
        if abs(a - target_deg) > tol_deg:
            raise OpError("E_GEOMETRY", f"crease angle did not converge ({a:.3f} vs {target_deg:.3f} deg)", "increase tol_deg")
    elif min(a_c, a_hi) < target_deg < max(a_c, a_hi):
        raise OpError("E_GEOMETRY", f"target {target_deg:.2f} deg falls in the gap {a_c:.2f}..{a_hi:.2f} deg that sharpness cannot reach at level {levels} "
                      f"(semi-sharp up to {a_c:.2f}, fully sharp {a_hi:.2f})",
                      "use the fully sharp crease plus cage.support_loops to soften it, or bend the cage rows either side (cage.offset_rows)")
    else:
        raise OpError("E_GEOMETRY", f"target {target_deg:.2f} deg is outside the reachable range {min(a_lo, a_hi):.2f}..{max(a_lo, a_hi):.2f} deg for this cage at level {levels}",
                      "a sharper fold needs the cage rows either side bent further (cage.offset_rows); a softer one needs support loops removed or cage.move")
    out = with_s(s)
    out.meta["crease_control"] = {"sharpness": round(s, 5), "achieved_deg": round(a, 4), "target_deg": target_deg, "levels": levels,
                                  "reachable_deg": {"semi_sharp": [round(a_lo, 4), round(a_c, 4)], "fully_sharp": round(a_hi, 4)}, "iterations": it, "quantize": quantize,
                                  "error_deg": round(abs(a - target_deg), 4),
                                  "note": "measured mesh dihedral at the export level, not a limit-surface continuity claim"}
    return out


@op("cage.project_uv", "B", "Construction-domain (u, v) of 3D points: nearest point on the cage's evaluated limit surface, uv interpolated barycentrically. Lets outlines authored in 3D drive cage.open.",
    params={"mesh": {"type": "mesh"}, "points": {"type": "list", "min_items": 1, "doc": "[[x,y,z], ...]"},
            "levels": {"type": "integer", "min": 1, "max": 4, "default": 2}, "tol": {"type": "number", "min": 1e-6, "max": 0.1, "default": 0.003}},
    returns={"type": "polyline2", "doc": "uv per point (cage uv convention)"},
    validation=["max point-to-limit-surface distance <= tol or E_GEOMETRY"],
    failure_modes=[{"code": "E_UV", "when": "mesh has no uv", "hint": "build the cage with cage.from_rows / from_sections"},
                   {"code": "E_GEOMETRY", "when": "a point lies farther than tol from the surface", "hint": "fit the cage first (cage.fit_limit) or raise tol"}])
def project_uv(mesh, points, levels=2, tol=0.003):
    from .geom import TriGrid
    if mesh.uv is None:
        raise OpError("E_UV", "mesh has no uv")
    ev = evaluate(mesh, levels, True)
    T = ev.triangles()
    q, ti, d = TriGrid(ev.verts, T).nearest(np.asarray(points, float))
    if float(d.max()) > tol:
        raise OpError("E_GEOMETRY", f"a point is {d.max() * 1000:.2f} mm from the cage surface (tol {tol * 1000:.2f} mm)", "fit the cage first (cage.fit_limit) or raise tol")
    A, B, C = ev.verts[T[ti, 0]], ev.verts[T[ti, 1]], ev.verts[T[ti, 2]]
    v0, v1, v2 = B - A, C - A, q - A
    d00, d01, d11 = (v0 * v0).sum(1), (v0 * v1).sum(1), (v1 * v1).sum(1)
    d20, d21 = (v2 * v0).sum(1), (v2 * v1).sum(1)
    den = np.maximum(d00 * d11 - d01 * d01, 1e-30)
    b1, b2 = (d11 * d20 - d01 * d21) / den, (d00 * d21 - d01 * d20) / den
    b0 = 1 - b1 - b2
    U = ev.uv
    return (b0[:, None] * U[T[ti, 0]] + b1[:, None] * U[T[ti, 1]] + b2[:, None] * U[T[ti, 2]]).tolist()


@op("cage.cap", "B", "Close a ring-shaped boundary loop (e.g. the crown of a dome built from closed rows) with a strip of quads across it; the two strip ends become valence-3 vertices.",
    params={"mesh": {"type": "mesh"}, "row": {"type": "string", "doc": "name of a closed row whose vertices form a boundary loop"}, "tag": {"type": "string", "default": ""}},
    returns={"type": "mesh", "doc": "copy with (n/2 - 1) cap quads, winding consistent with the rest"},
    failure_modes=[{"code": "E_TOPOLOGY", "when": "the row is not a boundary loop or has an odd vertex count", "hint": "use an even number of columns and a closed row at the open end"}])
def cap(mesh, row, tag=""):
    m = mesh.copy()
    ring = row_path(m, row)
    n = len(ring)
    loops = [set(L) for L in m.boundary_loops()]
    if n % 2 or n < 4 or set(ring) not in loops:
        raise OpError("E_TOPOLOGY", f"row {row!r} is not an even boundary loop", "use an even number of columns and a closed row at the open end")
    faces = [(ring[k], ring[k + 1], ring[n - 2 - k], ring[n - 1 - k]) for k in range(n // 2 - 1)]
    ef = m.edge_faces()
    f0 = m.faces[ef[edge_key(ring[0], ring[1])][0]]
    i = f0.index(ring[0])
    if f0[(i + 1) % len(f0)] == ring[1]:  # the neighbour already runs ring[0] -> ring[1]: reverse the cap
        faces = [tuple(reversed(f)) for f in faces]
    m.faces = list(m.faces) + faces
    m.face_tags = list(m.face_tags) + [tag or m.face_tags[0]] * len(faces)
    return m
