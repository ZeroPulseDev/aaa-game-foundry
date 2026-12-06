"""Shared world manifest, spatial index, streaming lifecycle and estimated budgets."""
from __future__ import annotations

import json
import math

import numpy as np

from .ground import base_height, ray_boxes
from .world_common import LIST, OBJECT, array, bounds, chunk_key, field, identifier, integer, intersects, items, mapping, number, require, signature, world_op


def coordinates(terrain, xy):
    x, y = np.floor((np.asarray(xy)-terrain['origin'])/terrain['chunk_size_m']).astype(int)
    return int(x), int(y)


def _chunk_ids(terrain, region):
    lo, hi = [coordinates(terrain, row[:2]) for row in region]
    if (hi[0]-lo[0]+1)*(hi[1]-lo[1]+1) <= len(terrain['chunks']):
        candidates = (chunk_key(x, y) for x in range(lo[0], hi[0]+1) for y in range(lo[1], hi[1]+1))
        return sorted(key for key in candidates if key in terrain['chunks'])
    return [key for key, tile in sorted(terrain['chunks'].items())
            if all(lo[i] <= tile['grid'][i] <= hi[i] for i in (0, 1))]


@world_op('world_manifest', 'Build the versioned spatial index, chunk ownership, and asset/dependency manifests.',
          {'spec': OBJECT, 'heightfield': OBJECT, 'terrain': OBJECT, 'entities': LIST, 'assets': LIST},
          '{schema,id,seed,coordinates,terrain,ground,roads,assets,entities,chunks,revision}',
          ['one metric Z-up world, one spawning owner, overlapping chunk references, validated dependency IDs'])
def world_manifest(spec, heightfield, terrain, entities, assets):
    data, origin, spacing = field(heightfield)
    catalog, indexed = {}, {}
    require(terrain.get('origin') == origin.tolist() and terrain.get('cell_m') == spacing,
            'terrain and collision heightfield coordinates differ')
    source = mapping(terrain.get('chunks'), 'terrain.chunks')
    require(0 < len(source) <= 1024, 'manifest requires 1..1024 terrain chunks', code='E_BUDGET')
    chunk_size = number(terrain.get('chunk_size_m'), 'chunk_size_m', spacing, 128*spacing)
    cells = round(chunk_size/spacing)
    require(abs(cells*spacing-chunk_size) <= 1e-8, 'chunk size must be an integer multiple of grid spacing')
    ny, nx = data.shape
    expected = {chunk_key(x, y) for y in range(math.ceil((ny-1)/cells)) for x in range(math.ceil((nx-1)/cells))}
    require(expected == source.keys(), 'chunk coverage differs from the collision heightfield')
    for k, tile in source.items():
        col, row = tile['grid']
        require(k == chunk_key(col, row), 'chunk ID does not match the grid index')
        x, y = col*cells, row*cells
        z, corner, tile_spacing = field(tile['collision'])
        require(tile_spacing == spacing and np.allclose(corner, origin+np.array([x, y])*spacing, rtol=0, atol=1e-8)
                and np.array_equal(z, data[y:min(y+cells+1, ny), x:min(x+cells+1, nx)]),
                f'chunk {k} uses different collision samples from the world grid')
    key = identifier(spec.get('id'), 'world id')
    seed = integer(spec.get('seed', 0), 'world seed', 0, 2**32-1)
    friction = [number(spec.get(k, d), k, .01, 5) for k, d in (('ground_friction', .8), ('road_friction', 1))]
    for raw in items(assets, 'assets', 128):
        item = mapping(raw, 'asset').copy()
        aid = identifier(item.get('id'), 'asset id')
        require(aid not in catalog, f'duplicated asset {aid}')
        tris = [integer(k, 'LOD triangles', 0, 10**8) for k in items(item.get('lod_triangles', [0]), 'lod_triangles', 8)]
        require(tris and tris == sorted(tris, reverse=True), f'asset {aid} needs nonincreasing LOD triangle counts')
        item['lod_triangles'] = tris
        item['draw_calls'] = integer(item.get('draw_calls', 1), 'asset draw calls', 0, 10000)
        item['textures'] = []
        for tex in items(raw.get('textures', []), 'asset textures', 32):
            tex = mapping(tex, 'texture')
            item['textures'].append({k: integer(tex.get(k, default), f'texture {k}', 1, maximum)
                                     for k, default, maximum in (('width', 1, 32768), ('height', 1, 32768),
                                                                 ('bytes_per_pixel', 4, 16), ('levels', 1, 16))})
        catalog[aid] = item
    chunks = {k: {'grid': tile['grid'], 'bounds': tile['bounds'], 'owned': [], 'overlap': [], 'assets': []}
              for k, tile in sorted(source.items())}
    for raw in items(entities, 'entities', 4000):
        entity = mapping(raw, 'entity').copy()
        eid = entity.get('id')
        if eid is None:
            name = identifier(entity.get('stable_key'), 'entity stable_key')
            eid = 'ent-'+signature([key, name])[:24]
        eid = identifier(eid, 'entity id')
        asset = identifier(entity.get('asset'), 'asset reference')
        require(eid not in indexed and asset in catalog, f'duplicate entity or unknown asset on {eid}')
        pos = array(entity.get('position'), 'entity.position', (3,))
        box = bounds(entity.get('bounds'), 'entity bounds', 3)
        require(((box[0] <= pos) & (pos <= box[1])).all(), f'entity position {eid} is outside its bounds')
        owner = chunk_key(*coordinates(terrain, pos[:2]))
        require(owner in chunks, f'entity {eid} anchor falls outside the chunk domain')
        overlap = _chunk_ids(terrain, box)
        for kid in overlap:
            chunks[kid]['owned' if kid == owner else 'overlap'].append(eid)
        entity.update({'id': eid, 'position': pos.tolist(), 'bounds': box.tolist(), 'owner': owner,
                       'references': sorted(set(identifier(x, 'entity reference') for x in
                                                items(entity.get('references', []), 'entity references', 32)))})
        indexed[eid] = entity
    for eid, entity in indexed.items():
        require(all(ref in indexed and ref != eid for ref in entity['references']), f'{eid} has a dangling or self reference')
    for tile in chunks.values():
        for group in ('owned', 'overlap'):
            tile[group].sort()
        ids = tile['owned']+tile['overlap']
        dependency_ids = ids+[r for eid in ids for r in indexed[eid]['references']]
        tile['assets'] = sorted({indexed[eid]['asset'] for eid in dependency_ids})
    boxes = []
    for i, box in enumerate(items(spec.get('collision', []), 'collision boxes', 12000)):
        valid = bounds([box.get('min'), box.get('max')], 'collision box', 3)
        boxes.append({'id': box.get('id', f'box-{i}'), 'min': valid[0].tolist(), 'max': valid[1].tolist()})
    roads = spec.get('roads', {})
    require(not roads or roads.get('valid'), 'world roads must pass network validation')
    manifest = {'schema': 'aaa-foundry/world-manifest/1', 'id': key, 'seed': seed, 'coordinates': 'metric-z-up-xy',
                'terrain': terrain, 'ground': {'base': {'type': 'heightfield', 'heights': data.tolist(),
                'origin': origin.tolist(), 'cell_m': spacing}, 'boxes': boxes},
                'friction': {'ground': friction[0], 'road': friction[1]}, 'roads': roads,
                'assets': catalog, 'entities': indexed, 'chunks': chunks}
    manifest['revision'] = signature(manifest)
    return manifest


def surface(world, xy):
    x, y = xy
    height = base_height(world['ground'], x, y)
    closest = math.inf
    for profile in world['roads'].get('profiles', []):
        points = profile['centerline']
        for a, b in zip(points, points[1:]):
            dx, dy = b[0]-a[0], b[1]-a[1]
            t = min(1, max(0, ((x-a[0])*dx+(y-a[1])*dy)/(dx*dx+dy*dy)))
            distance = math.hypot(x-a[0]-t*dx, y-a[1]-t*dy)
            if distance <= profile['half_width_m'] and distance < closest:
                closest, height = distance, float(a[2]+(b[2]-a[2])*t)
    kind = 'road' if math.isfinite(closest) else 'ground'
    return {'kind': kind, 'height_m': height, 'friction': world['friction'][kind]}


@world_op('world_query', 'Query world and chunk coordinates, broad-phase bounds, and shared ground, friction and collision.',
          {'world': OBJECT, 'query': OBJECT}, '{chunk,local_xy,world_xy,surface,entities,hit}',
          ['bounds include overlapping chunk references', 'collision uses the established ground and ray proxy contract'])
def world_query(world, query):
    terrain = world['terrain']
    stride, origin = terrain['chunk_size_m'], np.asarray(terrain['origin'])
    if 'xy' in query:
        position = array(query['xy'], 'query.xy', (2,))
        grid = coordinates(terrain, position)
        local = position-origin-np.asarray(grid)*stride
    else:
        grid = tuple(integer(i, 'chunk index', -1000000, 1000000) for i in items(query.get('chunk'), 'chunk', 2))
        require(len(grid) == 2, 'query.chunk needs two axes')
        local = array(query.get('local_xy'), 'query.local_xy', (2,))
        require(((0 <= local) & (local < stride)).all(), 'local coordinates must fall in the half-open chunk')
        position = origin+np.asarray(grid)*stride+local
    key = chunk_key(*grid)
    hits = []
    if 'bounds' in query:
        region = bounds(query['bounds'], 'query bounds', 3)
        candidates = set()
        for name in _chunk_ids(terrain, region):
            tile = world['chunks'][name]
            candidates.update(tile['owned']+tile['overlap'])
        hits = [eid for eid in sorted(candidates) if intersects(region, np.asarray(world['entities'][eid]['bounds']))]
    hit = None
    if 'ray' in query:
        ray = mapping(query['ray'], 'ray')
        start = array(ray.get('origin'), 'ray origin', (3,))
        direction = array(ray.get('direction'), 'ray direction', (3,))
        require(np.linalg.norm(direction) > 0, 'ray has zero direction')
        t, bid = ray_boxes(world['ground'], start, direction/np.linalg.norm(direction), number(ray.get('distance_m', 100), 'ray distance', 0))
        if t is not None:
            hit = {'distance_m': float(t), 'entity': bid}
    return {'chunk': list(grid), 'chunk_id': key, 'inside': key in world['chunks'], 'world_xy': position.tolist(),
            'local_xy': local.tolist(), 'surface': surface(world, position), 'entities': hits, 'hit': hit}


def _changes(world, modifications):
    values = mapping(modifications, 'persistent entity changes')
    require(all(eid in world['entities'] and isinstance(data, dict) for eid, data in values.items()),
            'entity changes must be objects keyed by known entities')
    require(len(values) <= 4000, 'entity changes exceed persistence budget', code='E_BUDGET')
    signature(values)
    return {eid: values[eid] for eid in sorted(values)}


@world_op('stream_tick', 'Plan and apply one deterministic distance-driven world lifecycle tick.',
          {'world': OBJECT, 'viewer': OBJECT, 'policy': OBJECT, 'state': {**OBJECT, 'default': None},
           'modifications': {**OBJECT, 'default': None}},
          '{state,queues,events,metrics}', ['bounded residency, directional prefetch and hysteresis',
           'state survives unload and assets release only when the last chunk lets go'])
def stream_tick(world, viewer, policy, state=None, modifications=None):
    state = state or {}
    require(not state or state.get('revision') == world['revision'], 'stream state belongs to a different world revision')
    at = array(viewer.get('position'), 'viewer.position', (2,))
    velocity = array(viewer.get('velocity', [0, 0]), 'viewer.velocity', (2,))
    radius = number(policy.get('load_radius_m', world['terrain']['chunk_size_m']), 'load radius', 0, 100000)
    slack = number(policy.get('hysteresis_m', radius*.25), 'hysteresis', 0, 100000)
    prediction = number(policy.get('prefetch_s', 1.5), 'prefetch horizon', 0, 30)
    capacity = integer(policy.get('active_limit', 8), 'active chunk limit', 1, 1024)
    loads = integer(policy.get('load_per_tick', 2), 'loads per tick', 0, 1024)
    unloads = integer(policy.get('unload_per_tick', 2), 'unloads per tick', 0, 1024)
    active = set(items(state.get('active', []), 'active chunks', 1024))
    require(active <= world['chunks'].keys() and len(active) <= capacity, 'invalid active chunks or new capacity below current residency')
    changes = _changes(world, {**state.get('modifications', {}), **(modifications or {})})

    def distance(p, tile):
        box = np.asarray(tile['bounds'])[:, :2]
        return float(np.linalg.norm(p-np.clip(p, *box)))

    now, future = ({key: distance(p, tile) for key, tile in world['chunks'].items()}
                   for p in (at, at+velocity*prediction))
    inside = chunk_key(*coordinates(world['terrain'], at))
    priority = lambda key: (key != inside, now[key] > radius, min(now[key], future[key]), now[key], key)
    eligible = [key for key in now if (now[key] <= radius+(slack if key in active else 0) or future[key] <= radius)]
    # Retain current chunks through the hysteresis band unless another candidate is inside the load radius.
    eligible.sort(key=lambda key: (key != inside, now[key] > radius and key not in active,
                                   now[key] > radius, min(now[key], future[key]), now[key], key))
    desired = set(eligible[:capacity])
    remove = sorted(active-desired, key=lambda key: (-now[key], key))
    add = sorted(desired-active, key=priority)
    evicted = remove[:unloads]
    retained = active-set(evicted)
    admitted = add[:max(0, min(loads, capacity-len(retained)))]
    updated = retained | set(admitted)

    def residency(keys):
        refs, entities = {}, set()
        for key in sorted(keys):
            tile = world['chunks'][key]
            entities.update(tile['owned']+tile['overlap'])
            for asset in tile['assets']:
                refs[asset] = refs.get(asset, 0)+1
        return refs, entities

    old_refs, old_entities = residency(active)
    refs, entities = residency(updated)
    result = {'schema': 'aaa-foundry/world-state/1', 'revision': world['revision'],
              'tick': integer(state.get('tick', 0), 'tick', 0, 2**53-2)+1,
              'active': sorted(updated), 'modifications': changes}
    return {'state': result, 'queues': {'load': add[len(admitted):], 'unload': remove[len(evicted):]},
            'events': {'load': admitted, 'unload': evicted, 'acquire_assets': sorted(refs.keys()-old_refs.keys()),
                       'dispose_assets': sorted(old_refs.keys()-refs.keys()), 'deactivate': sorted(old_entities-entities),
                       'activate': [{'id': eid, 'restore': changes.get(eid, {})} for eid in sorted(entities-old_entities)]},
            'metrics': {'active_chunks': len(updated), 'active_entities': len(entities), 'asset_refs': refs,
                        'queued_load': len(add)-len(admitted), 'queued_unload': len(remove)-len(evicted)}}


@world_op('world_snapshot', 'Serialize or restore a versioned world lifecycle snapshot with revision validation.',
          {'world': OBJECT, 'snapshot': OBJECT}, '{state,json,digest}',
          ['canonical JSON, active references validated, restoration bound to the world revision'])
def world_snapshot(world, snapshot):
    if 'json' in snapshot:
        value = snapshot['json']
        require(isinstance(value, str) and len(value) <= 2_000_000, 'snapshot JSON is invalid or too large')
        try:
            snapshot = json.loads(value)
        except ValueError:
            require(False, 'snapshot is not valid JSON')
    snapshot = mapping(snapshot, 'snapshot')
    require(snapshot.get('schema') == 'aaa-foundry/world-state/1' and snapshot.get('revision') == world['revision'],
            'snapshot schema or world revision mismatch')
    active = items(snapshot.get('active'), 'active', 1024)
    require(all(isinstance(k, str) and k in world['chunks'] for k in active) and len(set(active)) == len(active),
            'snapshot contains invalid or duplicated active chunks')
    state = {'schema': snapshot['schema'], 'revision': snapshot['revision'], 'active': sorted(active),
             'tick': integer(snapshot.get('tick'), 'snapshot tick', 0, 2**53-1),
             'modifications': _changes(world, snapshot.get('modifications', {}))}
    result = json.dumps(state, sort_keys=True, separators=(',', ':'), allow_nan=False)
    return {'state': state, 'json': result, 'digest': signature(state)}


def _lod(distance, levels, thresholds, previous, hysteresis):
    if previous is None:
        return sum(distance >= t for t in thresholds[:levels-1])
    index = min(previous, levels-1)
    while index < min(len(thresholds), levels-1) and distance >= thresholds[index]+hysteresis:
        index += 1
    while index and distance < thresholds[index-1]-hysteresis:
        index -= 1
    return index


@world_op('performance_report', 'Select LODs and report triangle, instance, texture and draw-call budget estimates.',
          {'world': OBJECT, 'view': OBJECT, 'budget': OBJECT}, '{estimated,visible,lods,counts,chunks,violations}',
          ['hysteresis stabilizes distance LOD, bounds filter visibility, figures are estimates'])
def performance_report(world, view, budget):
    pos = array(view.get('position'), 'view.position', (3,))
    visible_box = bounds(view['bounds'], 'view bounds', 3) if 'bounds' in view else None
    thresholds = [number(t, 'LOD distance', 0, 1e7) for t in items(view.get('lod_distances_m', [25, 60]), 'distances', 7)]
    require(thresholds == sorted(set(thresholds)), 'LOD distances must strictly increase')
    hysteresis = number(view.get('hysteresis_m', 2), 'LOD hysteresis', 0)
    previous = mapping(view.get('previous_lods', {}), 'previous LODs')
    active = sorted(set(items(view.get('active', sorted(world['chunks'])), 'active chunks', 1024)))
    require(set(active) <= world['chunks'].keys(), 'performance report references unknown chunks')
    caps = {k: integer(budget.get(k, default), k, 0, 10**13) for k, default in
            (('triangles_per_asset', 100000), ('triangles_per_chunk', 500000), ('instances', 10000),
             ('draw_calls', 2000), ('texture_bytes', 512*1024**2))}
    lods, chunks, seen, violations, used, draws = {}, {}, set(), [], set(), set()
    total_terrain_draws = 0

    def select(key, count, distance):
        old = integer(previous[key], 'previous LOD', 0, 7) if key in previous else None
        levels = min(count, len(thresholds)+1)
        return _lod(distance, levels, thresholds, old, hysteresis)

    def check(kind, key, actual, cap):
        if actual > cap:
            violations.append({'budget': kind, 'id': key, 'count': actual, 'limit': cap})

    for key in active:
        tile = world['terrain']['chunks'][key]
        horizontal = array(tile['bounds'], 'tile bounds', (2, 2))
        heights = np.asarray(tile['collision']['heights'])
        b = np.column_stack((horizontal, [heights.min(), heights.max()]))
        terrain_visible = visible_box is None or intersects(b, visible_box)
        triangles = 0
        if terrain_visible:
            level = select('chunk:'+key, len(tile['lods']), math.dist(pos, b.mean(axis=0)))
            lods['chunk:'+key] = level
            triangles = len(tile['lods'][level]['triangles'])
            total_terrain_draws += 1
        record = world['chunks'][key]
        for eid in sorted(record['owned']+record['overlap']):
            e = world['entities'][eid]
            if eid in seen or (visible_box is not None and not intersects(np.asarray(e['bounds']), visible_box)):
                continue
            seen.add(eid)
            used.add(e['asset'])
            asset = world['assets'][e['asset']]
            tris = asset['lod_triangles']
            level = select('entity:'+eid, len(tris), math.dist(pos, e['position']))
            lods['entity:'+eid] = level
            triangles += tris[level]
            draws.add((key, e['asset'], level, '' if asset.get('instanced') else eid))
        chunks[key] = triangles
        check('triangles_per_chunk', key, triangles, caps['triangles_per_chunk'])
    texture_total = 0
    for aid in sorted(used):
        asset = world['assets'][aid]
        check('triangles_per_asset', aid, asset['lod_triangles'][0], caps['triangles_per_asset'])
        for tex in asset['textures']:
            texture_total += sum(max(1, tex['width'] >> i)*max(1, tex['height'] >> i)*tex['bytes_per_pixel'] for i in range(tex['levels']))
    entity_draws = sum(world['assets'][aid]['draw_calls'] for _, aid, _, _ in draws)
    counts = {'triangles': sum(chunks.values()), 'instances': len(seen), 'draw_calls': entity_draws+total_terrain_draws,
              'texture_bytes': texture_total, 'visible_chunks': total_terrain_draws}
    for key in ('instances', 'draw_calls', 'texture_bytes'):
        check(key, 'world', counts[key], caps[key])
    return {'estimated': True, 'visible': sorted(seen), 'lods': lods, 'counts': counts, 'chunks': chunks, 'violations': violations}
