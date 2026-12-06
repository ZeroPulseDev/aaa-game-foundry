"""Engineering geometry for rectilinear buildings and bounded street faces."""
from __future__ import annotations

import math

import numpy as np

from .world_common import OBJECT, array, bounds, identifier, integer, intersects, items, mesh, number, point_segment, require, world_op


def _inside(point, ring):
    x, y = point
    return sum((a[1] > y) != (b[1] > y) and x < (b[0]-a[0])*(y-a[1])/(b[1]-a[1])+a[0]
               for a, b in zip(ring, np.roll(ring, -1, axis=0))) % 2 == 1


def _faces(network):
    outgoing = {node: [] for node in network['nodes']}
    paths = {}
    for edge in network['edges']:
        a, b = edge['a'], edge['b']
        require((a, b) not in paths, 'urban faces need simple edges between junctions')
        path = np.asarray([network['nodes'][a], *edge.get('points', []), network['nodes'][b]])[:, :2]
        for start, finish, polyline in ((a, b, path), (b, a, path[::-1])):
            paths[start, finish] = polyline
            dx, dy = polyline[1]-polyline[0]
            outgoing[start].append((math.atan2(dy, dx), finish))
    rotation = {node: [end for _, end in sorted(edges)] for node, edges in outgoing.items()}
    used, faces = set(), []
    for initial in sorted(paths):
        if initial in used:
            continue
        edge, ring = initial, []
        while edge not in used:
            used.add(edge)
            ring.extend(paths[edge][:-1])
            a, b = edge
            order = rotation[b]
            edge = b, order[(order.index(a)-1) % len(order)]
        ring = np.asarray(ring)
        if len(ring) >= 3 and np.linalg.det(np.stack((ring, np.roll(ring, -1, axis=0)), axis=1)).sum() > 1e-6:
            faces.append(ring)
    return faces


@world_op('street_grid', 'Create a connected rectangular road specification with configurable metric spacing.',
          {'spec': OBJECT}, '{nodes,edges,lane_width_m,sidewalk_m,shoulder_m,sample_m}',
          ['positive spacing and connected orthogonal road topology'])
def street_grid(spec):
    region = bounds(spec.get('bounds'))
    cols = integer(spec.get('columns', 2), 'columns', 2, 10)
    rows = integer(spec.get('rows', 2), 'rows', 2, 10)
    require((cols-1)*rows+(rows-1)*cols <= 128, 'street grid exceeds 128 edges', code='E_BUDGET')
    x, y = [np.linspace(region[0, i], region[1, i], n) for i, n in enumerate((cols, rows))]
    nodes, edges = {}, []
    for j, py in enumerate(y):
        for i, px in enumerate(x):
            key = f'n{i}_{j}'
            nodes[key] = [float(px), float(py)]
            for a, b in ((i-1, j), (i, j-1)):
                if min(a, b) >= 0:
                    parent = f'n{a}_{b}'
                    edges.append({'id': f'{parent}_{key}', 'a': parent, 'b': key, 'elevation': 'linear'})
    params = {k: spec[k] for k in ('lane_width_m', 'shoulder_m', 'sidewalk_m', 'sample_m', 'max_grade') if k in spec}
    return {'nodes': nodes, 'edges': edges, **params}


def _clear_box(box, road_segments, gap):
    # Segment versus expanded axis-aligned rectangle, including crossing edges.
    low, high = box[0]-gap, box[1]+gap
    for a, b in road_segments:
        if (np.maximum(a, b) < low).any() or (np.minimum(a, b) > high).any():
            continue
        lo, hi = 0., 1.
        for axis in (0, 1):
            delta = b[axis]-a[axis]
            if abs(delta) < 1e-10:
                continue
            s, t = sorted(((low[axis]-a[axis])/delta, (high[axis]-a[axis])/delta))
            lo, hi = max(lo, s), min(hi, t)
        if lo <= hi:
            return False
    return True


@world_op('urban_layout', 'Subdivide closed street blocks into reserved land and accessible buildable parcels.',
          {'roads': OBJECT, 'spec': OBJECT}, '{schema,blocks,parcels,parks,corridors,pedestrian_routes,rejected}',
          ['derive bounded faces from authored planar road graphs', 'keep parcels inside road reserves and connect frontage'])
def urban_layout(roads, spec):
    require(roads.get('valid'), 'urban layout requires a validated planar road network')
    reserve = max(z['half_width_m'] for z in roads['road_zones'])
    parcel_size = number(spec.get('parcel_size_m', 18), 'parcel_size_m', 6, 100)
    setback = number(spec.get('setback_m', 2), 'setback_m', .5, parcel_size*.3)
    margin = number(spec.get('parcel_inset_m', 0), 'parcel_inset_m', 0, parcel_size*.4)
    max_count = integer(spec.get('max_parcels', 64), 'max_parcels', 1, 256)
    seed = integer(spec.get('seed', 0), 'seed', 0, 2**32-1)
    districts = items(spec.get('districts', [{'id': 'mixed', 'density': .8, 'max_height_m': 9}]), 'districts', 16)
    require(districts, 'define at least one district')
    for district in districts:
        identifier(district.get('id'), 'district id')
        number(district.get('density'), 'district density', 0, 1)
        number(district.get('max_height_m'), 'district height', 3, 150)
    corridors = [bounds(b, 'reserved corridor') for b in items(spec.get('corridors', []), 'corridors', 32)]
    park_every = integer(spec.get('park_every', 0), 'park_every', 0, 100)
    segments = []
    for z in roads['road_zones']:
        points = np.asarray(z['points'])[:, :2]
        segments.extend(zip(points, points[1:]))
    rng = np.random.default_rng(seed)
    blocks, parcels, parks, rejected = [], [], [], 0
    candidates = 0
    for idx, ring in enumerate(_faces(roads['network'])):
        district = districts[idx % len(districts)]
        block_id = f'block-{idx}'
        blocks.append({'id': block_id, 'ring': ring.tolist(), 'district': district['id']})
        if park_every and (idx+1) % park_every == 0:
            parks.append({'block': block_id, 'ring': ring.tolist()})
            continue
        low, high = ring.min(axis=0)+reserve+.1, ring.max(axis=0)-reserve-.1
        count = np.maximum(1, np.floor((high-low)/parcel_size).astype(int))
        candidates += int(np.prod(count))
        require(candidates <= 2000, 'urban parcel candidate budget exceeded', code='E_BUDGET')
        size = (high-low)/count
        if (size < 5).any():
            continue
        for iy in range(count[1]):
            for ix in range(count[0]):
                if len(parcels) >= max_count or rng.random() >= district['density']:
                    continue
                a = low+size*[ix, iy]+margin
                b = a+size-2*margin
                if np.min(b-a) < 5:
                    continue
                parcel = np.array([a, b])
                corners = [a, [a[0], b[1]], b, [b[0], a[1]]]
                if (not all(_inside(p, ring) for p in corners) or not _clear_box(parcel, segments, reserve)
                        or any(intersects(parcel, zone) for zone in corridors)
                        or any(np.all(np.maximum(a, p['bounds'][0]) < np.minimum(b, p['bounds'][1])-1e-8) for p in parcels)):
                    rejected += 1
                    continue
                footprint = np.array([a+setback, b-setback])
                if np.min(footprint[1]-footprint[0]) < 4:
                    continue
                (x0, y0), (x1, y1) = footprint
                entrances = [(0, np.array([(x0+x1)/2, y0])), (1, np.array([x1, (y0+y1)/2])),
                             (2, np.array([(x0+x1)/2, y1])), (3, np.array([x0, (y0+y1)/2]))]
                options = []
                for side, entry in entrances:
                    outward = np.asarray(((0, -1), (1, 0), (0, 1), (-1, 0)))[side]
                    for p, q in segments:
                        distance, t = point_segment(entry, p, q)
                        delta = p+t*(q-p)-entry
                        if distance > reserve and delta.dot(outward) > 0:
                            options.append((distance, side, entry, entry+delta*(1-reserve/distance)))
                if options:
                    key = f'{block_id}-{ix}-{iy}'
                    parcels.append({'id': key, 'bounds': parcel.tolist(), 'footprint': footprint.tolist(),
                                    'pedestrian_options': sorted(options, key=lambda o: (o[0], o[1])),
                                    'district': district['id'], 'max_height_m': district['max_height_m']})
    accepted, routes = [], []
    for p in parcels:
        options = p.pop('pedestrian_options')
        blocked = [other['footprint'] for other in parcels if other is not p]+corridors
        for _, side, entry, frontage in options:
            if all(_clear_box(np.asarray(box), [(entry, frontage)], .05) for box in blocked):
                p.update({'entrance_side': side, 'orientation_rad': side*math.pi/2})
                routes.append({'parcel': p['id'], 'points': [entry.tolist(), frontage.tolist()]})
                accepted.append(p)
                break
    return {'schema': 'aaa-foundry/urban-layout/1', 'blocks': blocks, 'parcels': accepted, 'parks': parks,
            'corridors': [x.tolist() for x in corridors], 'pedestrian_routes': routes,
            'rejected': rejected+len(parcels)-len(accepted)}


def _box(out, label, low, high):
    out.append({'id': f'{label}-{len(out)}', 'kind': label, 'min': list(low), 'max': list(high)})


def _wall(out, label, axis, low, high, center, z, height, width, openings):
    spans = [(low, high, 0, height)]
    for left, right, bottom, top in sorted(openings):
        next_spans = []
        for a, b, c, d in spans:
            lo, hi = max(a, left), min(b, right)
            if lo >= hi or c >= top or d <= bottom:
                next_spans.append((a, b, c, d))
                continue
            next_spans.extend(((a, lo, c, d), (hi, b, c, d), (lo, hi, c, min(d, bottom)), (lo, hi, max(c, top), d)))
        spans = [span for span in next_spans if span[0] < span[1] and span[2] < span[3]]
    for a, b, c, d in spans:
        lo, hi = [a, center-width/2, z+c], [b, center+width/2, z+d]
        if axis == 1:
            lo[0], lo[1], hi[0], hi[1] = lo[1], lo[0], hi[1], hi[0]
        _box(out, label, lo, hi)


@world_op('building_layout', 'Assemble metric floor plates, walls with actual openings, room access and roof geometry.',
          {'spec': OBJECT}, '{schema,footprint,parts,facade,roof_mesh,collision,nav,entrance,bounds}',
          ['entry and every ground-floor room connect to a walkable corridor', 'upper-floor vertical circulation is outside this contract'])
def building_layout(spec):
    footprint = bounds(spec.get('footprint'), 'footprint')
    width, depth = footprint[1]-footprint[0]
    require(min(width, depth) >= 4, 'building footprint must be at least 4 m on both axes')
    key = identifier(spec.get('id', 'building'), 'building id')
    floors = integer(spec.get('floors', 1), 'floors', 1, 20)
    rooms = integer(spec.get('rooms_per_side', 1), 'rooms_per_side', 1, 10)
    story = number(spec.get('story_m', 3), 'story_m', 2.5, 8)
    z0 = number(spec.get('base_m', 0), 'base_m')
    side = integer(spec.get('entrance_side', 0), 'entrance_side', 0, 3)
    roof = spec.get('roof', 'flat')
    require(roof in ('flat', 'gable'), 'roof must be flat or gable')
    length, across = (depth, width) if side % 2 == 0 else (width, depth)
    require(length/rooms >= 2.4, 'rooms need 2.4 m along corridor per room')
    axis_x = np.asarray(((1, 0), (0, 1), (-1, 0), (0, -1)))[side]
    axis_y = np.asarray(((0, 1), (-1, 0), (0, -1), (1, 0)))[side]
    center = footprint.mean(axis=0)

    def transform(point):
        return [*(center+point[0]*axis_x+(point[1]-length/2)*axis_y).tolist(), point[2]]

    parts, nav, links, facade = [], {}, [], []
    half, corridor = across/2, 0.8
    for f in range(floors):
        z = z0+f*story
        _box(parts, 'floor', [-half, 0, z-.12], [half, length, z])
        _wall(parts, 'exterior', 0, -half, half, 0, z, story, .18, [(-.65, .65, 0, 2.12)] if not f else [])
        _wall(parts, 'exterior', 0, -half, half, length, z, story, .18, [])
        for sign in (-1, 1):
            cuts = []
            windows = []
            for r in range(rooms):
                lo, hi = r*length/rooms, (r+1)*length/rooms
                mid = (lo+hi)/2
                cuts.append((mid-.48, mid+.48, 0, 2.08))
                windows.append((mid-.58, mid+.58, .86, 2.05))
                facade.append({'kind': 'window', 'center': transform([sign*half, mid, z+1.455]), 'width_m': 1.16, 'height_m': 1.19})
                if r:
                    a, b = sorted((sign*corridor, sign*half))
                    _wall(parts, 'partition', 0, a, b, lo, z, story, .13, [])
                hub, room = f'{f}:hall:{r}', f'{f}:room:{sign}:{r}'
                nav[hub] = transform([0, mid, z])
                nav[room] = transform([sign*(half+corridor)/2, mid, z])
                links.append([hub, room])
            _wall(parts, 'corridor', 1, 0, length, sign*corridor, z, story, .13, cuts)
            _wall(parts, 'exterior', 1, 0, length, sign*half, z, story, .18, windows)
        links.extend([[f'{f}:hall:{r-1}', f'{f}:hall:{r}'] for r in range(1, rooms)])
    roof_z = z0+floors*story
    _box(parts, 'roof', [-half, 0, roof_z], [half, length, roof_z+.12])
    ridge = min(2., half*.35) if roof == 'gable' else 0
    roof_mesh = None
    if ridge:
        base = roof_z+.12
        vertices = [[-half, 0, base], [half, 0, base], [half, length, base], [-half, length, base],
                    [0, 0, base+ridge], [0, length, base+ridge]]
        roof_mesh = mesh([transform(p) for p in vertices], [[0, 1, 4], [2, 3, 5], [0, 4, 5], [0, 5, 3], [4, 1, 2], [4, 2, 5]])
    for part in parts:
        lo, hi = sorted_pair(transform(part['min']), transform(part['max']))
        part.update({'min': lo, 'max': hi})
    nav['entry'] = transform([0, -.5, z0])
    links.append(['entry', '0:hall:0'])
    facade.append({'kind': 'door', 'center': transform([0, 0, z0+1.06]), 'width_m': 1.3, 'height_m': 2.12})
    lo, hi = footprint.copy()
    return {'schema': 'aaa-foundry/building-layout/1', 'id': key, 'footprint': footprint.tolist(), 'parts': parts,
            'facade': facade, 'roof_mesh': roof_mesh, 'collision': parts, 'nav': {'nodes': nav, 'links': links},
            'bounds': [[*(lo-.09).tolist(), z0-.12], [*(hi+.09).tolist(), roof_z+.12+ridge]], 'entrance': nav['entry']}


def sorted_pair(a, b):
    return [min(x, y) for x, y in zip(a, b)], [max(x, y) for x, y in zip(a, b)]
