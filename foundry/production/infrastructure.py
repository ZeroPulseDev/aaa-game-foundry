"""Road geometry, navigation and earthwork from a common centerline specification."""
from __future__ import annotations

import math

import numpy as np

from .ground import base_height
from .navigation import _trim, lane_graph
from .world import road_network_validate
from .world_common import OBJECT, array, field, grid_json, identifier, integer, items, mapping, mesh, number, require, world_op


def _curve(points, spacing, smooth):
    """Interpolate authored control points using metric Hermite tangents."""
    out = [points[0]]
    for i in range(len(points)-1):
        a, b = points[i:i+2]
        steps = math.ceil(np.linalg.norm(b-a)/spacing)
        require(len(out)+steps <= 512, "road needs more than 512 samples", "increase spacing or split the edge", "E_BUDGET")
        earlier, later = points[max(0, i-1)], points[min(len(points)-1, i+2)]
        if not smooth:
            out.extend(a+(b-a)*(j/steps) for j in range(1, steps+1))
            continue
        size = np.linalg.norm(b-a)
        da = (b-earlier) * size/max(np.linalg.norm(a-earlier)+size, 1e-9)
        db = (later-a) * size/max(np.linalg.norm(later-b)+size, 1e-9)
        for j in range(1, steps+1):
            t = j/steps
            out.append((2*t**3-3*t*t+1)*a + (t**3-2*t*t+t)*da
                       + (-2*t**3+3*t*t)*b + (t**3-t*t)*db)
    return np.asarray(out)


def _strip(points, offsets, elevations):
    vertices, faces = [], []
    points = np.asarray(points)
    distances = np.r_[0, np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))]
    for i, p in enumerate(points):
        tangent = points[min(len(points)-1, i+1), :2] - points[max(0, i-1), :2]
        tangent /= np.linalg.norm(tangent)
        right = np.array([tangent[1], -tangent[0]])
        for offset, height in zip(offsets, elevations):
            vertices.append([*(p[:2]+offset*right).tolist(), float(p[2]+height)])
    stride = len(offsets)
    for i in range(len(points)-1):
        for j in range(stride-1):
            a = i*stride+j
            faces.extend([[a, a+1, a+stride+1], [a, a+stride+1, a+stride]])
    uv = [[float(offset), float(s)] for s in distances for offset in offsets]
    return mesh(vertices, faces, uv)


def _cross(a, b):
    return float(a[0]*b[1] - a[1]*b[0])


def _hull(points):
    unique = sorted(set(tuple(p) for p in points))
    halves = []
    for order in (unique, reversed(unique)):
        ring = []
        for p in order:
            while len(ring) >= 2 and _cross(np.subtract(ring[-1], ring[-2]), np.subtract(p, ring[-1])) <= 1e-10:
                ring.pop()
            ring.append(p)
        halves += ring[:-1]
    return halves


def _crossing(roads):
    """Detect interior crossings, overlaps, and undeclared endpoints on another edge."""
    segments = []
    for edge in roads:
        points = np.asarray(edge["centerline"])[:, :2]
        for i, (a, b) in enumerate(zip(points, points[1:])):
            segments.append((edge["id"], i, a, b, edge["a"] if i == 0 else None,
                             edge["b"] if i == len(points)-2 else None))
    require(len(segments) <= 1600, "road crossing check exceeds segment budget",
            "partition the network or increase sample spacing", "E_BUDGET")
    hits = set()
    for index, (left, li, a, b, na, nb) in enumerate(segments):
        for right, ri, c, d, nc, nd in segments[index+1:]:
            if left == right and abs(ri-li) <= 1:
                continue
            if max(a[0], b[0])+1e-8 < min(c[0], d[0]) or max(c[0], d[0])+1e-8 < min(a[0], b[0]):
                continue
            if max(a[1], b[1])+1e-8 < min(c[1], d[1]) or max(c[1], d[1])+1e-8 < min(a[1], b[1]):
                continue
            v, w = b-a, d-c
            det = _cross(v, w)
            shared = ({na, nb} & {nc, nd}) - {None}
            if abs(det) <= 1e-10:
                if abs(_cross(c-a, v)) > 1e-8:
                    continue
                ts = sorted(((c-a).dot(v)/v.dot(v), (d-a).dot(v)/v.dot(v)))
                overlap = min(1, ts[1])-max(0, ts[0])
                intersects = overlap > 1e-8 or (overlap >= -1e-8 and not shared)
            else:
                s, t = _cross(c-a, w)/det, _cross(c-a, v)/det
                at_node = (na if abs(s) < 1e-8 else nb if abs(s-1) < 1e-8 else None)
                other_node = (nc if abs(t) < 1e-8 else nd if abs(t-1) < 1e-8 else None)
                intersects = (-1e-8 <= s <= 1+1e-8 and -1e-8 <= t <= 1+1e-8
                              and (at_node is None or at_node != other_node))
            if intersects:
                hits.add(tuple(sorted((left, right))))
    return [{"code": "E_ROAD_CROSSING", "edges": list(pair), "hint": "split both roads at a shared junction"}
            for pair in sorted(hits)]


@world_op("road_build", "Build metric splines, road sections, junctions and navigation lanes from one road specification.",
          {"spec": OBJECT, "heightfield": OBJECT},
          "{schema, valid, errors, network, lane_graph, surfaces, junctions, structures, road_zones, collision_boundaries}",
          ["one surface specification drives navigation and traffic lanes", "report grade, curvature and undeclared intersections",
           "bridge and tunnel entries are interface-only and absent from the traversable network"])
def road_build(spec, heightfield):
    h, origin, cell = field(heightfield)
    terrain = {"base": grid_json(h, origin, cell)}
    lane = number(spec.get("lane_width_m", 3.2), "lane_width_m", 2, 6)
    shoulder = number(spec.get("shoulder_m", 0.45), "shoulder_m", 0, 8)
    sidewalk = number(spec.get("sidewalk_m", 1.2), "sidewalk_m", 0, 8)
    curb = number(spec.get("curb_m", .12), "curb_m", 0, .35) if sidewalk else 0
    slope = number(spec.get("max_grade", .16), "max_grade", .001, 1)
    rate = number(spec.get("max_grade_change_per_m", .12), "max_grade_change_per_m", .0001, 1)
    spacing = number(spec.get("sample_m", 3), "sample_m", .35, 50)
    lower, upper = origin, origin + (np.asarray(h.shape[::-1])-1) * cell
    raw_nodes = mapping(spec.get("nodes"), "nodes")
    require(2 <= len(raw_nodes) <= 128, "roads need 2..128 nodes")
    nodes = {}
    for name, coord in sorted(raw_nodes.items()):
        identifier(name, "node id")
        point = array(coord, f"{name} coordinates")
        require(point.shape in ((2,), (3,)), f"{name} requires XY or XYZ")
        require(((point[:2] >= lower) & (point[:2] <= upper)).all(), f"{name} is outside terrain bounds")
        height = float(point[2]) if len(point) == 3 else base_height(terrain, *point[:2])
        nodes[name] = [*point[:2].tolist(), height]

    edges, evaluated, structures, errors = [], [], [], []
    seen = set()
    for item in items(spec.get("edges"), "edges", 128):
        item = mapping(item, "edge")
        key, a, b = [identifier(item.get(k), f"edge {k}") for k in ("id", "a", "b")]
        require(key not in seen and a != b and a in nodes and b in nodes, f"invalid or duplicated edge {key}")
        seen.add(key)
        curve = [nodes[a][:2]]
        for pt in items(item.get("points", []), "spline controls", 128):
            point = array(pt, "control point", (2,))
            require(((point >= lower) & (point <= upper)).all(), f"{key} control point is outside terrain")
            curve.append(point.tolist())
        curve.append(nodes[b][:2])
        require(np.all(np.linalg.norm(np.diff(curve, axis=0), axis=1) > 1e-5), f"{key} has duplicate spline controls")
        smooth = item.get("smooth", len(curve) > 2)
        require(isinstance(smooth, bool), "smooth must be boolean")
        xy = _curve(np.asarray(curve), spacing, smooth)
        require(((xy >= lower-1e-7) & (xy <= upper+1e-7)).all(), f"{key} spline overshoots terrain bounds")
        horizontal = np.linalg.norm(np.diff(xy, axis=0), axis=1)
        require(np.all(horizontal > 1e-6), f"{key} spline degenerates between samples")
        structure = item.get("structure", "surface")
        require(structure in ("surface", "bridge", "tunnel"), f"{key} has an unknown structure")
        mode = item.get("elevation", "terrain")
        require(mode in ("terrain", "linear"), f"{key} requires terrain or linear elevation")
        samples = np.r_[0, np.cumsum(horizontal)]
        grades = np.asarray([base_height(terrain, *p) for p in xy])
        if mode == "linear" or structure != "surface":
            z = np.interp(samples, [0, samples[-1]], [nodes[a][2], nodes[b][2]])
        else:
            z = grades.copy()
            # Relax sampled undulations while keeping identical grades at shared endpoints.
            for _ in range(3):
                z[1:-1] = z[1:-1]*.5 + (z[:-2]+z[2:])*.25
            z[0], z[-1] = nodes[a][2], nodes[b][2]
        points = np.column_stack((xy, z))
        count = integer(item.get("lanes", 1), "lanes per direction", 1, 4)
        direction = item.get("direction", "both")
        require(direction in ("both", "forward", "reverse"), f"{key} direction must be both, forward or reverse")
        half = count*lane*(1 if direction == "both" else 0.5)
        edge = {"id": key, "a": a, "b": b, "points": points[1:-1].tolist(), "lanes": count,
                "direction": direction, "speed_kph": number(item.get("speed_kph", 25), "speed_kph", 5, 130)}
        if structure != "surface":
            structures.append({"id": key, "type": structure, "status": "interface_only",
                               "portals": [nodes[a], nodes[b]], "clearance_m": number(item.get("clearance_m", 4.5),
                               "clearance_m", 1, 40), "half_width_m": half, "design_centerline": points.tolist()})
            continue
        grade = np.diff(z)/horizontal
        vertical = np.abs(np.diff(grade))/((horizontal[:-1]+horizontal[1:])*.5)
        heading = np.arctan2(np.diff(xy[:, 1]), np.diff(xy[:, 0]))
        curvature = np.diff(np.unwrap(heading))/((horizontal[:-1]+horizontal[1:])*.5)
        if len(vertical) and vertical.max() > rate:
            errors.append({"code": "E_VERTICAL_CURVE", "edge": key, "value": float(vertical.max()),
                           "hint": "smooth the road elevation or reduce the terrain relief"})
        crossfall = float(np.max(np.abs(z - grades)))
        edges.append(edge)
        evaluated.append({"id": key, "a": a, "b": b, "centerline": points.tolist(),
                          "stations_m": samples.tolist(), "half_width_m": half,
                          "formation_half_width_m": half+shoulder+sidewalk, "vertical_grade": grade.tolist(),
                          "horizontal_curvature_per_m": curvature.tolist(), "vertical_grade_change_per_m": vertical.tolist(),
                          "terrain_difference_m": crossfall})
    require(edges, "the road plan must include at least one traversable surface edge")
    use = {e[k] for e in edges for k in ("a", "b")}
    network = {"nodes": {k: v for k, v in nodes.items() if k in use}, "edges": edges}
    errors.extend(road_network_validate(network, max_grade=slope)["errors"])
    errors.extend(_crossing(evaluated))
    degrees = {k: sum(k in (e["a"], e["b"]) for e in edges) for k in use}
    proposed = max(x["formation_half_width_m"] for x in evaluated)*1.15
    radius = number(spec.get("junction_radius_m", proposed), "junction_radius_m", 0, 50)
    require(radius > 0 or max(degrees.values()) == 1, "connected intersections require a positive junction radius")
    junction_sections = {key: [] for key in degrees if degrees[key] > 1}
    surfaces, zones, boundaries = [], [], []
    for e in evaluated:
        trims = [radius if degrees[e[key]] > 1 else 0 for key in ("a", "b")]
        require(sum(trims) < e["stations_m"][-1]*.92, f"edge {e['id']} is too short for junction radii",
                "use longer blocks or a smaller junction radius")
        center = _trim(e["centerline"], *trims)
        hwidth, full = e["half_width_m"], e["formation_half_width_m"]
        ribbon = _strip(center, [-hwidth, hwidth], [0, 0])
        sections = {"road": ribbon}
        if shoulder:
            sections.update({f"shoulder_{s}": _strip(center, sorted((s*hwidth, s*(hwidth+shoulder))), [0, 0])
                             for s in (-1, 1)})
        if sidewalk:
            sections.update({f"sidewalk_{s}": _strip(center, sorted((s*(hwidth+shoulder), s*full)), [curb, curb])
                             for s in (-1, 1)})
            if curb:
                for s in (-1, 1):
                    at = s*(hwidth+shoulder)
                    sections[f"curb_{s}"] = _strip(center, [at, at], [0, curb] if s > 0 else [curb, 0])
        edges_mesh = _strip(center, [-full, full], [0, 0])["vertices"]
        for end, edge_key in ((0, "a"), (-2, "b")):
            if e[edge_key] in junction_sections:
                junction_sections[e[edge_key]].extend(ribbon['vertices'][end:end+2] if end == 0 else ribbon['vertices'][-2:])
        surfaces.append({"id": e["id"], "sections": sections})
        zones.append({"id": e["id"], "points": e["centerline"], "half_width_m": full})
        boundaries.append({"id": e["id"], "left": edges_mesh[::2], "right": edges_mesh[1::2]})
    junctions = []
    for key, coords in sorted(junction_sections.items()):
        outer = {tuple(p[:2]): p for p in coords}
        polygon = _hull(outer)
        if len(polygon) >= 3:
            vertices = [nodes[key], *(outer[xy] for xy in polygon)]
            junctions.append({"id": key, "mesh": mesh(vertices, [[0, i+1, (i+1) % len(polygon)+1] for i in range(len(polygon))])})
    return {"schema": "aaa-foundry/road-build/1", "valid": not errors, "errors": errors,
            "network": network, "lane_graph": lane_graph(network, lane, radius), "lane_width_m": lane,
            "junction_radius_m": radius, "profiles": evaluated, "surfaces": surfaces, "junctions": junctions,
            "road_zones": zones, "collision_boundaries": boundaries, "structures": structures}


@world_op("road_earthwork", "Grade the terrain along road formation and feather the cut or fill into adjacent ground.",
          {"heightfield": OBJECT, "roads": OBJECT,
           "transition_m": {"type": "number", "min": .05, "max": 100, "default": 3}},
          "{heightfield, cut_m3_estimate, fill_m3_estimate, affected_samples, max_change_m}",
          ["ground centerline is projected from the same sampled profile as the road", "earthwork filters interface-only structures"])
def road_earthwork(heightfield, roads, transition_m=3):
    h, origin, spacing = field(heightfield)
    require(roads.get("valid"), "earthwork requires validated roads", "fix reported geometry and grade errors")
    y, x = np.indices(h.shape, float)
    grid = np.stack((origin[0]+x*spacing, origin[1]+y*spacing), axis=-1)
    result, influence, nearest = h.copy(), np.zeros(h.shape), np.full(h.shape, np.inf)
    segment_count = sum(len(profile["centerline"])-1 for profile in roads["profiles"])
    require(h.size*segment_count <= 8000000, "road earthwork exceeds grid/segment budget",
            "partition the terrain or simplify the edge samples", "E_BUDGET")
    for profile in roads["profiles"]:
        points = np.asarray(profile["centerline"])
        core = profile["formation_half_width_m"]
        for a, b in zip(points, points[1:]):
            d = b[:2]-a[:2]
            t = np.clip(((grid-a[:2])*d).sum(axis=-1)/d.dot(d), 0, 1)
            dist = np.linalg.norm(grid-a[:2]-t[:, :, None]*d, axis=-1)
            mix = np.clip(1-(dist-core)/transition_m, 0, 1)
            mask = (mix > 0) & ((mix > influence) | ((mix == influence) & (dist < nearest)))
            result[mask] = (h+(a[2]+t*(b[2]-a[2])-h)*mix)[mask]
            influence[mask], nearest[mask] = mix[mask], dist[mask]
    delta = result-h
    weights = np.ones(h.shape)
    weights[[0, -1]] *= .5
    weights[:, [0, -1]] *= .5
    return {"heightfield": grid_json(result, origin, spacing), "affected_samples": int(np.count_nonzero(influence)),
            "cut_m3_estimate": float((np.maximum(-delta, 0)*weights).sum()*spacing**2),
            "fill_m3_estimate": float((np.maximum(delta, 0)*weights).sum()*spacing**2),
            "max_change_m": float(np.abs(delta).max())}
