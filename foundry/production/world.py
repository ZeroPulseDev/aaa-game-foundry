"""World Foundry: terrain heightfields, biome specs, road-network graphs and chunk streaming contracts.

Deterministic and dependency-light (numpy). These are data contracts and small generators for planning and
validating a world; meshing, foliage scattering and engine streaming are separate (see departments.py gaps).
"""
from __future__ import annotations

import math

import numpy as np

from ..modeling.registry import OpError, op


def _value_noise(n, cells, rng):
    g = rng.random((cells + 1, cells + 1))
    t = np.linspace(0, cells, n)
    i = np.minimum(t.astype(int), cells - 1)
    f = t - i
    f = f * f * (3 - 2 * f)
    a = g[i][:, i] * (1 - f)[None, :] + g[i][:, i + 1] * f[None, :]
    b = g[i + 1][:, i] * (1 - f)[None, :] + g[i + 1][:, i + 1] * f[None, :]
    return a * (1 - f)[:, None] + b * f[:, None]


def heightfield_array(size_m, resolution, seed, octaves, base_cells, height_m, persistence=0.5):
    rng = np.random.default_rng(seed)
    H = np.zeros((resolution, resolution))
    amp, tot, cells = 1.0, 0.0, base_cells
    for _ in range(octaves):
        H += amp * _value_noise(resolution, cells, rng)
        tot += amp
        amp *= persistence
        cells *= 2
    return H / tot * height_m


@op("world.heightfield", "W", "Deterministic fractal value-noise terrain heightfield (seeded) with summary statistics and slope distribution; a planning / blockout generator, not a final terrain.",
    params={"size_m": {"type": "number", "min": 1.0, "max": 100000.0}, "resolution": {"type": "integer", "min": 2, "max": 2049},
            "seed": {"type": "integer", "default": 0}, "octaves": {"type": "integer", "min": 1, "max": 10, "default": 5},
            "base_cells": {"type": "integer", "min": 1, "max": 256, "default": 4}, "height_m": {"type": "number", "min": 0.0, "max": 10000.0, "default": 100.0},
            "persistence": {"type": "number", "min": 0.05, "max": 0.95, "default": 0.5},
            "return_heights": {"type": "boolean", "default": False, "doc": "include the full height grid (large)"}},
    returns={"type": "object", "doc": "{resolution, spacing_m, min_m, max_m, mean_m, slope_deg: {p50, p95, max}, checksum, heights?}"},
    validation=["same seed and parameters give the same checksum"])
def heightfield(size_m, resolution, seed=0, octaves=5, base_cells=4, height_m=100.0, persistence=0.5, return_heights=False):
    H = heightfield_array(size_m, resolution, seed, octaves, base_cells, height_m, persistence)
    dx = size_m / (resolution - 1)
    gy, gx = np.gradient(H, dx)
    sl = np.degrees(np.arctan(np.hypot(gx, gy)))
    out = {"resolution": resolution, "spacing_m": dx, "min_m": float(H.min()), "max_m": float(H.max()), "mean_m": float(H.mean()),
           "slope_deg": {"p50": float(np.percentile(sl, 50)), "p95": float(np.percentile(sl, 95)), "max": float(sl.max())},
           "checksum": round(float(H.sum()), 6)}
    if return_heights:
        out["heights"] = H.tolist()
    return out


@op("world.biome_validate", "W", "Validate a biome specification: each biome's altitude / slope / moisture ranges are well formed, the set covers the declared domain without gaps (sampled), and overlapping rules have explicit priorities.",
    params={"biomes": {"type": "list", "min_items": 1, "doc": "[{name, altitude_m: [lo, hi], slope_deg: [lo, hi], moisture: [lo, hi], priority, materials: [...], scatter: [...]}]"},
            "domain": {"type": "object", "doc": "{altitude_m: [lo, hi], slope_deg: [lo, hi], moisture: [lo, hi]}"},
            "samples": {"type": "integer", "min": 2, "max": 64, "default": 12}},
    returns={"type": "object", "doc": "{valid, uncovered_fraction, uncovered_examples, ambiguous_examples, errors}"},
    failure_modes=[{"code": "E_SCHEMA", "when": "a biome misses a range", "hint": "give altitude_m, slope_deg and moisture ranges"}])
def biome_validate(biomes, domain, samples=12):
    keys = ("altitude_m", "slope_deg", "moisture")
    err = []
    for b in biomes:
        for k in keys:
            r = b.get(k)
            if not (isinstance(r, (list, tuple)) and len(r) == 2 and r[0] <= r[1]):
                raise OpError("E_SCHEMA", f"biome {b.get('name')}: {k} must be [lo, hi] with lo <= hi", "give altitude_m, slope_deg and moisture ranges")
    names = [b.get("name") for b in biomes]
    if len(set(names)) != len(names):
        err.append({"code": "E_DUPLICATE", "message": "duplicate biome names", "hint": "name biomes uniquely"})
    grids = [np.linspace(domain[k][0], domain[k][1], samples) for k in keys]
    unc, amb, total = [], [], 0
    for a in grids[0]:
        for s in grids[1]:
            for m in grids[2]:
                total += 1
                hit = [b for b in biomes if all(b[k][0] <= v <= b[k][1] for k, v in zip(keys, (a, s, m)))]
                if not hit:
                    unc.append([round(a, 3), round(s, 3), round(m, 3)])
                elif len(hit) > 1:
                    pr = sorted((b.get("priority", 0) for b in hit), reverse=True)
                    if pr[0] == pr[1]:
                        amb.append({"at": [round(a, 3), round(s, 3), round(m, 3)], "biomes": [b["name"] for b in hit]})
    if amb:
        err.append({"code": "E_AMBIGUOUS", "message": f"{len(amb)} sampled points match several biomes with equal priority", "hint": "set distinct 'priority' values"})
    if unc:
        err.append({"code": "E_UNCOVERED", "message": f"{len(unc)} of {total} sampled points match no biome", "hint": "widen ranges or add a fallback biome"})
    return {"valid": not err, "uncovered_fraction": len(unc) / total, "uncovered_examples": unc[:5], "ambiguous_examples": amb[:5], "errors": err}


@op("world.road_network_validate", "W", "Validate a road graph: nodes / edges resolve, the network is connected, junction degrees are within limits, polyline segments meet a minimum curve radius for their design speed, and grades stay below a maximum.",
    params={"network": {"type": "object", "doc": "{nodes: {id: [x, y, z]}, edges: [{id, a, b, points: [[x,y,z]...] (interior), speed_kph, lanes}]}"},
            "max_grade": {"type": "number", "min": 0.0, "max": 1.0, "default": 0.12}, "max_degree": {"type": "integer", "min": 2, "max": 8, "default": 4},
            "friction": {"type": "number", "min": 0.05, "max": 1.5, "default": 0.15, "doc": "side friction factor for R_min = v^2 / (127 (e + f))"},
            "superelevation": {"type": "number", "min": 0.0, "max": 0.15, "default": 0.06}},
    returns={"type": "object", "doc": "{valid, nodes, edges, components, length_m, errors, warnings}"},
    failure_modes=[{"code": "E_SCHEMA", "when": "nodes / edges missing", "hint": "pass {'nodes': {...}, 'edges': [...]}"}])
def road_network_validate(network, max_grade=0.12, max_degree=4, friction=0.15, superelevation=0.06):
    N, E = network.get("nodes"), network.get("edges")
    if not N or E is None:
        raise OpError("E_SCHEMA", "network needs nodes and edges", "pass {'nodes': {...}, 'edges': [...]}")
    err, warn, deg, adj, total = [], [], {k: 0 for k in N}, {k: set() for k in N}, 0.0
    for e in E:
        if e.get("a") not in N or e.get("b") not in N:
            err.append({"code": "E_NODE", "message": f"edge {e.get('id')}: unknown node", "hint": "reference existing node ids"})
            continue
        deg[e["a"]] += 1
        deg[e["b"]] += 1
        adj[e["a"]].add(e["b"])
        adj[e["b"]].add(e["a"])
        P = np.array([N[e["a"]]] + list(e.get("points", [])) + [N[e["b"]]], float)
        seg = np.diff(P, axis=0)
        L = np.linalg.norm(seg, axis=1)
        total += float(L.sum())
        horiz = np.maximum(np.linalg.norm(seg[:, :2], axis=1), 1e-9)
        gr = np.abs(seg[:, 2]) / horiz
        if gr.max() > max_grade:
            err.append({"code": "E_GRADE", "message": f"edge {e.get('id')}: grade {gr.max():.3f} > {max_grade}", "hint": "add switchbacks or lower the gradient"})
        v = float(e.get("speed_kph", 50))
        rmin = v * v / (127 * (superelevation + friction))
        for k in range(1, len(P) - 1):
            a, b, c = P[k - 1, :2], P[k, :2], P[k + 1, :2]
            ab, bc, ac = np.linalg.norm(b - a), np.linalg.norm(c - b), np.linalg.norm(c - a)
            cr = abs((b - a)[0] * (c - a)[1] - (b - a)[1] * (c - a)[0])
            if cr > 1e-9:
                R = ab * bc * ac / (2 * cr)
                if R < rmin:
                    err.append({"code": "E_RADIUS", "message": f"edge {e.get('id')} point {k}: radius {R:.1f} m < {rmin:.1f} m for {v:.0f} km/h",
                                "hint": "smooth the curve or lower the design speed"})
                    break
    for k, d in deg.items():
        if d > max_degree:
            err.append({"code": "E_DEGREE", "message": f"node {k}: {d} roads meet (max {max_degree})", "hint": "split into two junctions"})
        if d == 0:
            warn.append({"code": "W_ISOLATED", "message": f"node {k} has no roads", "hint": "remove it or connect it"})
    seen, comps = set(), 0
    for s in N:
        if s in seen or deg[s] == 0:
            continue
        comps += 1
        st = [s]
        while st:
            x = st.pop()
            if x in seen:
                continue
            seen.add(x)
            st += list(adj[x] - seen)
    if comps > 1:
        err.append({"code": "E_DISCONNECTED", "message": f"{comps} disconnected road components", "hint": "connect them or split into separate networks"})
    return {"valid": not err, "nodes": len(N), "edges": len(E), "components": comps, "length_m": round(total, 3), "errors": err, "warnings": warn}


@op("world.chunk_stream_set", "W", "World streaming contract: which square chunks (and at which LOD ring) should be resident for a viewer position, with load / unload sets relative to a previous resident set.",
    params={"position": {"type": "vec3"}, "chunk_size_m": {"type": "number", "min": 1.0, "max": 100000.0},
            "lod_radii_m": {"type": "list", "min_items": 1, "doc": "increasing radii; ring i = LOD i"},
            "world_bounds_m": {"type": "list", "default": None, "doc": "[[xmin, ymin], [xmax, ymax]] (optional clamp)"},
            "resident": {"type": "list", "default": [], "doc": "previously resident chunk keys 'i_j'"}},
    returns={"type": "object", "doc": "{chunks: {key: lod}, load: [...], unload: [...], count}"},
    validation=["every chunk within lod_radii_m[-1] of the viewer (nearest point of the chunk) is listed"],
    failure_modes=[{"code": "E_PARAM", "when": "radii not increasing", "hint": "sort lod_radii_m ascending"}])
def chunk_stream_set(position, chunk_size_m, lod_radii_m, world_bounds_m=None, resident=()):
    R = [float(r) for r in lod_radii_m]
    if any(b <= a for a, b in zip(R, R[1:])):
        raise OpError("E_PARAM", "lod_radii_m must increase", "sort lod_radii_m ascending")
    x, y = float(position[0]), float(position[1])
    n = int(math.ceil(R[-1] / chunk_size_m)) + 1
    ci, cj = int(math.floor(x / chunk_size_m)), int(math.floor(y / chunk_size_m))
    out = {}
    for i in range(ci - n, ci + n + 1):
        for j in range(cj - n, cj + n + 1):
            x0, y0 = i * chunk_size_m, j * chunk_size_m
            if world_bounds_m and not (world_bounds_m[0][0] <= x0 < world_bounds_m[1][0] and world_bounds_m[0][1] <= y0 < world_bounds_m[1][1]):
                continue
            dx = max(x0 - x, 0, x - (x0 + chunk_size_m))
            dy = max(y0 - y, 0, y - (y0 + chunk_size_m))
            d = math.hypot(dx, dy)
            for lod, r in enumerate(R):
                if d <= r:
                    out[f"{i}_{j}"] = lod
                    break
    res = set(resident or ())
    return {"chunks": out, "load": sorted(set(out) - res), "unload": sorted(res - set(out)), "count": len(out)}
