"""Biomes and placement of supplied environment assets."""
from __future__ import annotations

import math

import numpy as np

from .terrain import terrain_analyze, terrain_generate
from .world_common import LIST, OBJECT, array, bounds, field, identifier, integer, items, mapping, number, require, world_op


@world_op("biome_map", "Select elevation, temperature, moisture and slope biomes with transition weights.",
          {"heightfield": OBJECT, "rules": LIST, "climate": {"type": "object", "default": None}},
          "{origin, cell_m, biomes, labels[y][x], temperature_c, moisture, transitions: {biome: grid}}",
          ["priority resolves overlap", "transition weights sum to one", "uncovered cells require a fallback"])
def biome_map(heightfield, rules, climate=None):
    h, origin, cell = field(heightfield)
    slope = np.asarray(terrain_analyze(heightfield)["slope_deg"])
    c = climate or {}
    seed = integer(c.get("seed", 0), "climate.seed", 0, 2**32-2)
    mean = number(c.get("temperature_c", 19), "climate.temperature_c")
    lapse = number(c.get("lapse_c_per_m", 0.0065), "climate.lapse_c_per_m", 0, 1)
    amplitude = number(c.get("variation_c", 5), "climate.variation_c", 0, 100)
    moisture_bias = number(c.get("moisture_bias", 0), "climate.moisture_bias", -1, 1)
    extent = max(h.shape)
    noise = [np.asarray(terrain_generate({"resolution": extent, "seed": seed+i, "elevation_m": [0, 1]})["heights"])
             [:h.shape[0], :h.shape[1]] for i in (0, 1)]
    temp = mean - lapse*h + amplitude*(noise[0]*2-1)
    moisture = np.clip(noise[1] + moisture_bias, 0, 1)
    domains = {"altitude_m": (h, 50), "slope_deg": (slope, 20),
               "moisture": (moisture, 0.2), "temperature_c": (temp, 8)}
    transition = number(c.get("transition", 0.4), "climate.transition", 0, 1)
    require(bool(rules), "provide at least one biome rule")
    names, priorities, matches, scores = [], [], [], []
    for raw in items(rules, "rules", 32):
        rule = mapping(raw, "biome")
        name = identifier(rule.get("name"), "biome name")
        require(name not in names, f"duplicate biome {name}")
        names.append(name)
        priorities.append(integer(rule.get("priority", 0), "priority", -1000, 1000))
        match, score = np.ones(h.shape, bool), np.ones(h.shape)
        for key, (grid, width) in domains.items():
            if key not in rule:
                continue
            lo, hi = array(rule[key], key, (2,))
            require(lo <= hi, f"{name}.{key} must increase")
            gap = np.maximum(np.maximum(lo-grid, grid-hi), 0)
            match &= gap == 0
            score *= np.clip(1 - gap / (width * transition), 0, 1) if transition else (gap == 0)
        matches.append(match)
        scores.append(score)
    hits = np.asarray(matches)
    require(hits.any(axis=0).all(), "biome rules have uncovered samples", "add an unrestricted low-priority fallback")
    ranked = np.where(hits, np.asarray(priorities)[:, None, None], -1001)
    best = np.max(ranked, axis=0)
    require(((ranked == best).sum(axis=0) == 1).all(), "equal-priority biome overlap",
            "use distinct priorities for overlapping ranges")
    winner = np.argmax(ranked, axis=0)
    weight = np.asarray(scores)
    # Once two hard ranges overlap, give the winning fill priority over fallback rules.
    weight[hits & (ranked < best)] = 0
    weight /= weight.sum(axis=0)
    return {"schema": "aaa-foundry/biome-map/1", "origin": origin.tolist(), "cell_m": cell,
            "biomes": names, "labels": np.asarray(names)[winner].tolist(),
            "temperature_c": temp.tolist(), "moisture": moisture.tolist(),
            "transitions": {name: value.tolist() for name, value in zip(names, weight)}}


def _exclusions(zones):
    rectangles, segments = [], []
    for raw in items(zones, "exclusions", 512):
        zone = mapping(raw, "exclusion")
        if "bounds" in zone:
            rectangles.append(bounds(zone["bounds"], "exclusion.bounds"))
        else:
            points = array(zone.get("points"), "exclusion.points")
            require(points.ndim == 2 and points.shape[1] in (2, 3) and 2 <= len(points) <= 1024,
                    "road exclusion needs an XY or XYZ polyline")
            radius = number(zone.get("half_width_m"), "half_width_m", 0, 1000)
            segments.extend((a[:2], b[:2], radius) for a, b in zip(points, points[1:]))
    require(len(segments) <= 4096, "exclusion geometry exceeds segment budget",
            "simplify road polylines or partition the region", "E_BUDGET")
    return rectangles, segments


@world_op("scatter_instances", "Scatter supplied vegetation, rocks and ground detail with metric spacing, masks and exclusion zones.",
          {"heightfield": OBJECT, "biomes": OBJECT, "assets": LIST, "rules": LIST,
           "params": {"type": "object", "default": None}, "exclusions": {"type": "list", "default": []}},
          "{instances:[{id,asset,kind,position,yaw_rad,scale}], assets, budget, rejected, quality}",
          ["deterministic transforms", "honors minimum separation, exclusion geometry and instance limits",
           "external asset evidence is carried through as supplied"])
def scatter_instances(heightfield, biomes, assets, rules, params=None, exclusions=()):
    h, origin, cell = field(heightfield)
    labels = np.asarray(biomes.get("labels"))
    biome_origin = array(biomes.get("origin"), "biomes.origin", (2,))
    require(labels.shape == h.shape and cell == biomes.get("cell_m") and np.array_equal(origin, biome_origin),
            "biomes and heightfield must use the same sample grid")
    settings = params or {}
    seed = integer(settings.get("seed", 1), "seed", 0, 2**32-1)
    capacity = integer(settings.get("max_instances", 128), "max_instances", 0, 2000)
    quality = settings.get("quality", "prototype")
    require(quality in ("prototype", "production"), "quality must be prototype or production")
    catalog = {}
    for raw in items(assets, "assets", 128):
        asset = mapping(raw, "asset")
        aid = identifier(asset.get("id"), "asset.id")
        require(aid not in catalog and asset.get("kind") in ("vegetation", "rock", "ground_detail"),
                f"asset {aid} needs a unique id and a supported kind")
        provenance = asset.get("provenance")
        if provenance == "external":
            require(isinstance(asset.get("validation_ref"), str) and bool(asset["validation_ref"].strip()),
                    f"external asset {aid} requires supplied validation evidence")
        else:
            require(provenance == "prototype", f"asset {aid} needs external or prototype provenance")
        if quality == "production":
            require(provenance == "external", f"asset {aid} cannot satisfy production placement",
                    "provide an externally validated asset and evidence")
        catalog[aid] = asset
    rule_list = []
    for raw in items(rules, "rules", 32):
        rule = mapping(raw, "scatter rule")
        aid = identifier(rule.get("asset"), "scatter asset")
        require(aid in catalog, f"unknown scatter asset {aid}")
        coverage = rule.get("biomes", biomes.get("biomes"))
        require(isinstance(coverage, list) and coverage and all(isinstance(b, str) and b in biomes.get("biomes", [])
                for b in coverage), f"scatter asset {aid} references unknown biomes")
        distance = number(rule.get("distance_m", 1.5), "distance_m", 0.05, 1000)
        density = number(rule.get("density_per_m2", 0.08), "density_per_m2", 0, 20)
        slope = number(rule.get("max_slope_deg", 34), "max_slope_deg", 0, 90)
        scale = array(rule.get("scale", [0.7, 1.25]), "scale", (2,))
        require(0 < scale[0] <= scale[1] <= 20, "scatter scale must increase within (0,20]")
        rule_list.append((aid, coverage, distance, density, slope, scale))
    rectangles, segments = _exclusions(exclusions)
    # Vectorized rejection against supplied road polylines and building bounds.
    starts = np.asarray([v[0] for v in segments]).reshape(-1, 2)
    offsets = np.asarray([v[1] - v[0] for v in segments]).reshape(-1, 2)
    denominators = np.maximum((offsets*offsets).sum(axis=1), 1e-15)
    widths = np.asarray([v[2] for v in segments])
    steepness = np.asarray(terrain_analyze(heightfield)["slope_deg"])
    rng, placed, rejected = np.random.default_rng(seed), [], {"mask": 0, "exclusion": 0, "spacing": 0}
    extent = (np.asarray(h.shape[::-1])-1)*cell
    bucket_size = max((rule[2] for rule in rule_list), default=1)
    buckets = {}
    for aid, allowed, distance, density, slope, scale in rule_list:
        coverage = np.isin(labels, allowed) & (steepness <= slope)
        goal = min(capacity-len(placed), math.ceil(float(extent.prod())*density*float(coverage.mean())))
        accepted = 0
        for _ in range(goal*20):
            if accepted == goal:
                break
            point = origin + rng.random(2)*extent
            local = (point-origin)/cell
            i, j = np.rint(local).astype(int)
            if not coverage[j, i]:
                rejected["mask"] += 1
                continue
            t = np.clip(((point-starts)*offsets).sum(axis=1)/denominators, 0, 1)
            if (any(np.all(b[0] <= point) and np.all(point <= b[1]) for b in rectangles)
                    or np.any(np.linalg.norm(point-starts-offsets*t[:, None], axis=1) <= widths)):
                rejected["exclusion"] += 1
                continue
            x, y = np.floor(point/bucket_size).astype(int)
            if any(np.linalg.norm(point-p) < max(distance, d) for yy in range(y-1, y+2)
                   for xx in range(x-1, x+2) for p, d in buckets.get((xx, yy), ())):
                rejected["spacing"] += 1
                continue
            u, v = local.astype(int)
            fx, fy = local-[u, v]
            z = ((h[v,u]*(1-fx)+h[v,u+1]*fx)*(1-fy) + (h[v+1,u]*(1-fx)+h[v+1,u+1]*fx)*fy)
            placed.append({"id": f"{aid}:{len(placed)}", "asset": aid, "kind": catalog[aid]["kind"],
                           "position": [*point.tolist(), float(z)], "yaw_rad": float(rng.uniform(-math.pi, math.pi)),
                           "scale": float(rng.uniform(*scale)), "minimum_distance_m": distance})
            buckets.setdefault((x, y), []).append((point, distance))
            accepted += 1
    return {"schema": "aaa-foundry/scatter/1", "instances": placed, "assets": catalog,
            "budget": capacity, "rejected": rejected, "quality": quality}
