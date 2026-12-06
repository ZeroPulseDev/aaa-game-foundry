"""Bounded, deterministic terrain and crack-free mixed-resolution heightfield meshes."""
from __future__ import annotations

import math

import numpy as np

from .world import _value_noise
from .world_common import OBJECT, array, chunk_key, field, grid_json, integer, items, mapping, mesh, number, require, world_op


@world_op("terrain_generate", "Generate a seeded multi-octave elevation grid with an optional radial profile.",
          {"spec": OBJECT}, "{schema, type, origin, cell_m, heights}",
          ["seed and inputs reproduce identical samples", "elevation stays inside the specified range"])
def terrain_generate(spec):
    n = integer(spec.get("resolution", 33), "resolution", 2, 257)
    seed = integer(spec.get("seed", 0), "seed", 0, 2**32 - 1)
    octaves = integer(spec.get("octaves", 4), "octaves", 1, 8)
    cells = integer(spec.get("base_cells", min(3, n)), "base_cells", 1, min(64, n))
    persistence = number(spec.get("persistence", 0.5), "persistence", 0.05, 0.95)
    origin = array(spec.get("origin", [0, 0]), "origin", (2,))
    spacing = number(spec.get("cell_m", 1), "cell_m", 0.001, 10000)
    lo, hi = array(spec.get("elevation_m", [0, 12]), "elevation_m", (2,))
    require(hi >= lo, "elevation_m high must be at least its low")
    profile = mapping(spec.get("profile", {}), "profile")
    exponent = number(profile.get("exponent", 1), "profile.exponent", 0.1, 8)
    island = number(profile.get("island", 0), "profile.island", 0, 1)
    rng, data, weights = np.random.default_rng(seed), np.zeros((n, n)), 0
    for octave in range(octaves):
        amplitude = persistence**octave
        data += amplitude * _value_noise(n, min(2 * n, cells * 2**octave), rng)
        weights += amplitude
    axis = np.linspace(-1, 1, n)
    taper = np.maximum(0, 1 - np.hypot(axis[:, None], axis[None, :]))
    data = (data / weights)**exponent * (1 - island + island * taper)
    return grid_json(lo + (hi - lo) * data, origin, spacing)


@world_op("terrain_analyze", "Derive upward normals, slope, elevation and combined threshold masks.",
          {"heightfield": OBJECT, "mask": {"type": "object", "default": None}},
          "{elevation_m, slope_deg, normals, mask, dimensions, min_m, max_m}",
          ["axis order is [y,x]", "normals are normalized and share global samples with chunk meshes"])
def terrain_analyze(heightfield, mask=None):
    h, _, cell = field(heightfield)
    gy, gx = np.gradient(h, cell)
    norm = np.sqrt(1 + gx*gx + gy*gy)
    normals = np.stack((-gx / norm, -gy / norm, 1 / norm), axis=-1)
    slope = np.degrees(np.arctan(np.hypot(gx, gy)))
    selected = np.ones(h.shape, bool)
    for key, values in (("elevation_m", h), ("slope_deg", slope)):
        if key in (mask or {}):
            lo, hi = array(mask[key], key, (2,))
            require(lo <= hi, f"{key} mask range must increase")
            selected &= (values >= lo) & (values <= hi)
    return {"elevation_m": h.tolist(), "slope_deg": slope.tolist(), "normals": normals.tolist(),
            "mask": selected.tolist(), "dimensions": [h.shape[1], h.shape[0]],
            "min_m": float(h.min()), "max_m": float(h.max())}


def _transfers(values, threshold):
    """Pairwise east and north exchanges. No wraparound or open boundaries."""
    return (np.sign(d) * np.maximum(np.abs(d) - threshold, 0) for d in
            (values[:, :-1] - values[:, 1:], values[:-1, :] - values[1:, :]))


def _delta(shape, east, north):
    out = np.zeros(shape)
    out[:, :-1] -= east
    out[:, 1:] += east
    out[:-1, :] -= north
    out[1:, :] += north
    return out


def _hydraulic(h, water, rain, rate):
    water += rain
    east, north = _transfers(h + water, 0)
    outgoing = np.zeros_like(h)
    outgoing[:, :-1] += np.maximum(east, 0)
    outgoing[:, 1:] += np.maximum(-east, 0)
    outgoing[:-1, :] += np.maximum(north, 0)
    outgoing[1:, :] += np.maximum(-north, 0)
    scale = np.minimum(1, water / np.maximum(outgoing, 1e-12))
    east *= np.where(east >= 0, scale[:, :-1], scale[:, 1:])
    north *= np.where(north >= 0, scale[:-1, :], scale[1:, :])
    # Transport a small local bed load during this step and settle it at the receiving sample.
    return h + _delta(h.shape, east * rate, north * rate), (water + _delta(h.shape, east, north)) * 0.6


@world_op("terrain_edit", "Blend compatible grids using a mask and apply optional thermal and hydraulic erosion approximations.",
          {"heightfield": OBJECT, "blend": {"type": "object", "default": None},
           "erosion": {"type": "object", "default": None}},
          "{heightfield, metrics: {max_change_m, thermal_steps, hydraulic_steps, model}}",
          ["blends require matching coordinates", "closed boundaries conserve the approximate bed load"])
def terrain_edit(heightfield, blend=None, erosion=None):
    initial, origin, cell = field(heightfield)
    h = initial.copy()
    if blend is not None:
        other, other_origin, other_cell = field(blend.get("heightfield"))
        require(h.shape == other.shape and cell == other_cell and np.array_equal(origin, other_origin),
                "blend grid coordinates must match")
        weight = array(blend.get("mask", blend.get("weight", 0.5)), "blend weights")
        require(weight.shape in ((), h.shape) and ((0 <= weight) & (weight <= 1)).all(),
                "blend weights must be 0..1 and scalar or match the grid")
        h = h*(1-weight) + other*weight
    settings = erosion or {}
    thermal = integer(settings.get("thermal_steps", 0), "thermal_steps", 0, 64)
    hydraulic = integer(settings.get("hydraulic_steps", 0), "hydraulic_steps", 0, 64)
    rate = number(settings.get("rate", 0.13), "rate", 0, 0.24)
    talus = math.tan(math.radians(number(settings.get("talus_deg", 32), "talus_deg", 0, 85))) * cell
    rainfall = number(settings.get("rainfall_m", 0.04), "rainfall_m", 0, 0.5)
    before = float(h.sum())
    for _ in range(thermal):
        east, north = _transfers(h, talus)
        h += _delta(h.shape, east * rate, north * rate)
    water = np.zeros_like(h)
    for _ in range(hydraulic):
        h, water = _hydraulic(h, water, rainfall, rate)
    return {"heightfield": grid_json(h, origin, cell),
            "metrics": {"max_change_m": float(np.max(np.abs(h - initial))), "sample_mass_delta": float(h.sum()) - before,
                        "thermal_steps": thermal, "hydraulic_steps": hydraulic,
                        "model": "closed-grid relaxation and bed transport approximation"}}


def _tile(h, norms, origin, cell, x0, y0, x1, y1, stride):
    vertices, uv, normals, faces, lookup = [], [], [], [], {}

    def index(x, y):
        key = (x, y)
        if key not in lookup:
            lookup[key] = len(vertices)
            vertices.append([float(origin[0] + x * cell), float(origin[1] + y * cell), float(h[y, x])])
            uv.append([x / (h.shape[1] - 1), y / (h.shape[0] - 1)])
            normals.append(norms[y][x])
        return lookup[key]

    xs, ys = list(range(x0, x1, stride)) + [x1], list(range(y0, y1, stride)) + [y1]
    for b, t in zip(ys, ys[1:]):
        for l, r in zip(xs, xs[1:]):
            ring = ([(x, b) for x in range(l, r, 1 if b == y0 else r-l)]
                    + [(r, y) for y in range(b, t, 1 if r == x1 else t-b)]
                    + [(x, t) for x in range(r, l, -1 if t == y1 else l-r)]
                    + [(l, y) for y in range(t, b, -1 if l == x0 else b-t)])
            sides = [index(*p) for p in ring]
            if len(sides) == 4:
                faces.extend([[sides[0], sides[1], sides[2]], [sides[0], sides[2], sides[3]]])
            else:
                # A fractional center is allowed in rim cells one sample wide.
                mx, my = (l+r)/2, (b+t)/2
                tx, ty = mx % 1, my % 1
                ix, iy = int(mx), int(my)
                weights = [(1-tx)*(1-ty), tx*(1-ty), (1-tx)*ty, tx*ty]
                corners = [(ix, iy), (ix+1, iy), (ix, iy+1), (ix+1, iy+1)]
                z = sum(float(h[y, x])*w for (x, y), w in zip(corners, weights))
                normal = sum((np.asarray(norms[y][x])*w for (x, y), w in zip(corners, weights)), np.zeros(3))
                center = len(vertices)
                vertices.append([float(origin[0]+mx*cell), float(origin[1]+my*cell), z])
                normals.append((normal/np.linalg.norm(normal)).tolist())
                uv.append([mx/(h.shape[1]-1), my/(h.shape[0]-1)])
                faces.extend([a, b, center] for a, b in zip(sides, sides[1:] + sides[:1]))
    return mesh(vertices, faces, uv, normals)


@world_op("terrain_chunks", "Subdivide a heightfield into render LODs with full-resolution shared rims and collision grids.",
          {"heightfield": OBJECT, "chunk_cells": {"type": "integer", "min": 2, "max": 128},
           "lod_steps": {"type": "list", "default": [1, 2, 4]}},
          "{schema, origin, cell_m, chunk_size_m, chunks: {id: {bounds, grid, collision, lods}}}",
          ["all LODs retain the same boundary vertices and edges", "collision tiles include both shared edges"])
def terrain_chunks(heightfield, chunk_cells, lod_steps=(1, 2, 4)):
    h, origin, cell = field(heightfield)
    steps = [integer(s, "LOD stride", 1, 128) for s in items(lod_steps, "lod_steps", 8)]
    require(steps and steps[0] == 1 and steps == sorted(set(steps)), "lod_steps must increase from 1")
    require(h.size * len(steps) <= 100000, "terrain LOD request exceeds sample budget",
            "use smaller terrain regions or fewer LODs", "E_BUDGET")
    normals = terrain_analyze(heightfield)["normals"]
    chunks = {}
    for j, y0 in enumerate(range(0, h.shape[0]-1, chunk_cells)):
        for i, x0 in enumerate(range(0, h.shape[1]-1, chunk_cells)):
            x1, y1 = min(x0+chunk_cells, h.shape[1]-1), min(y0+chunk_cells, h.shape[0]-1)
            lower, upper = origin + cell*np.array([x0, y0]), origin + cell*np.array([x1, y1])
            data = h[y0:y1+1, x0:x1+1]
            chunks[chunk_key(i, j)] = {"grid": [i, j], "bounds": [lower.tolist(), upper.tolist()],
                                      "collision": grid_json(data, lower, cell),
                                      "lods": [_tile(h, normals, origin, cell, x0, y0, x1, y1, s) for s in steps]}
    return {"schema": "aaa-foundry/terrain-chunks/1", "origin": origin.tolist(), "cell_m": cell,
            "chunk_size_m": chunk_cells*cell, "chunks": chunks}


def _rim(m, axis, at, eps):
    verts = array(m["vertices"], "vertices")
    require(verts.ndim == 2 and verts.shape[1] == 3 and len(verts), "a terrain LOD requires XYZ vertices")
    edge_indices = set(np.flatnonzero(np.abs(verts[:, axis] - at) <= eps))
    other = 1-axis
    edges = []
    for tri in m["triangles"]:
        require(len(tri) == 3 and all(isinstance(k, int) and 0 <= k < len(verts) for k in tri),
                "terrain triangle contains invalid indices")
        for a, b in zip(tri, tri[1:] + tri[:1]):
            if a in edge_indices and b in edge_indices:
                edges.append(sorted([tuple(verts[a, [other, 2]]), tuple(verts[b, [other, 2]])]))
    return edges


@world_op("terrain_seams", "Compare actual boundary segments across every neighboring LOD pair and collision tile.",
          {"terrain": OBJECT, "tolerance_m": {"type": "number", "min": 1e-9, "max": 0.1, "default": 1e-6}},
          "{valid, checked_pairs, errors}", ["detect mismatched border heights and T-junctions"])
def terrain_seams(terrain, tolerance_m=1e-6):
    chunks = mapping(terrain.get("chunks"), "chunks")
    errors, checked = [], 0
    for key, tile in chunks.items():
        i, j = tile["grid"]
        for axis, (x, y) in enumerate(((i+1, j), (i, j+1))):
            other_key = chunk_key(x, y)
            if other_key not in chunks:
                continue
            neighbor = chunks[other_key]
            at = tile["bounds"][1][axis]
            ha, oa, ca = field(tile["collision"])
            hb, ob, cb = field(neighbor["collision"])
            a, b = (ha[:, -1], hb[:, 0]) if axis == 0 else (ha[-1], hb[0])
            collision_ok = (a.shape == b.shape and abs(ca-cb) <= tolerance_m
                            and abs(oa[1-axis]-ob[1-axis]) <= tolerance_m
                            and np.allclose(a, b, atol=tolerance_m, rtol=0))
            left = [sorted(_rim(m, axis, at, tolerance_m)) for m in tile["lods"]]
            right = [sorted(_rim(m, axis, at, tolerance_m)) for m in neighbor["lods"]]
            expected = len(a) - 1
            checked += len(left)*len(right)
            if (not collision_ok or not left or not right or any(len(seq) != expected for seq in left+right)
                    or any(not np.allclose(a, b, atol=tolerance_m, rtol=0) for a in left for b in right)):
                errors.append({"code": "E_SEAM", "chunks": [key, other_key], "axis": "xy"[axis],
                               "hint": "rebuild both chunks from the same full-resolution world grid"})
    return {"valid": not errors, "checked_pairs": checked, "errors": errors}
