"""Parameterized prototype world assembly and reference runtime integration."""
from __future__ import annotations

import math

import numpy as np

from . import gameplay, locomotion, navigation, vehicle
from .architecture import building_layout, street_grid, urban_layout
from .environment import biome_map, scatter_instances
from .ground import base_height, ray_boxes
from .infrastructure import road_build, road_earthwork
from .spatial_world import performance_report, stream_tick, surface, world_manifest, world_snapshot
from .terrain import terrain_chunks, terrain_edit, terrain_generate, terrain_seams
from .traffic import TrafficSim
from .world_common import OBJECT, integer, require, world_op


@world_op('world_assemble', 'Build a small parameterized world with connected terrain, streets, architecture and environment placements.',
          {'spec': OBJECT}, '{quality,world,layout,buildings,seams,earthwork,runtime}',
          ['requires explicit prototype quality', 'use the same manifest for rendering and reference simulation'])
def world_assemble(spec):
    require(spec.get('quality') == 'prototype', 'this fixture assembles explicitly requested prototype assets',
            'assemble externally validated assets with world_manifest for production work')
    seed = integer(spec.get('seed', 0), 'seed', 0, 2**32-2)
    heights = terrain_generate({**spec.get('terrain', {}), 'seed': seed})
    if spec.get('erosion'):
        heights = terrain_edit(heights, erosion=spec['erosion'])['heightfield']
    require(('grid' in spec) != ('roads' in spec), 'provide exactly one grid or authored road specification')
    road_spec = street_grid(spec['grid']) if 'grid' in spec else spec['roads']
    roads = road_build(road_spec, heights)
    require(roads['valid'], f"invalid road design: {roads['errors'][:3]}", 'correct reported crossings, grades or curvature')
    earthwork = road_earthwork(heights, roads)
    heights = earthwork.pop('heightfield')
    terrain = terrain_chunks(heights, integer(spec.get('chunk_cells', 8), 'chunk cells', 2, 48))
    seams = terrain_seams(terrain)
    require(seams['valid'], 'chunk seams failed')
    layout = urban_layout(roads, {'seed': seed, **spec.get('districts', {})})
    architecture, entities, assets, collision = [], [], [], []
    ground = {'base': heights, 'boxes': []}
    parcels = layout['parcels'][:integer(spec.get('max_buildings', 6), 'max buildings', 0, 16)]
    entries = {r['parcel']: r['points'][0] for r in layout['pedestrian_routes']}
    # Anchor floor height at the approach, and omit sites beyond the fixture's walkable grade tolerance.
    for parcel in parcels:
        key = parcel['id']
        x, y = entries[key]
        entry_z = base_height(ground, x, y)
        foot = np.asarray(parcel['footprint'])
        corners = [*foot, [foot[0, 0], foot[1, 1]], [foot[1, 0], foot[0, 1]], foot.mean(axis=0)]
        if max(abs(base_height(ground, *p)-entry_z) for p in corners) > .28:
            continue
        config = {'id': key, 'footprint': parcel['footprint'], 'entrance_side': parcel['entrance_side'],
                  'base_m': entry_z, 'roof': 'gable' if len(architecture) % 2 else 'flat'}
        built = building_layout(config)
        if built['bounds'][1][2]-entry_z > parcel['max_height_m']:
            built = building_layout({**config, 'roof': 'flat', 'story_m': 2.75})
        architecture.append(built)
        collision += [{**box, 'id': f"{key}:{box['id']}"} for box in built['collision']]
        assets.append({'id': key, 'kind': 'building', 'provenance': 'prototype',
                       'lod_triangles': [12*len(built['parts'])+len((built['roof_mesh'] or {}).get('triangles', []))],
                       'draw_calls': len(built['parts'])+bool(built['roof_mesh'])})
        entities.append({'id': key, 'asset': key, 'position': [*foot.mean(axis=0).tolist(), entry_z], 'bounds': built['bounds'],
                         'parts': built['parts'], 'roof_mesh': built['roof_mesh']})
    for element in [*roads['surfaces'], *roads['junctions']]:
        key = ('road:' if 'sections' in element else 'junction:')+element['id']
        sections = element.get('sections', {'junction': element.get('mesh')})
        verts = np.asarray([p for part in sections.values() for p in part['vertices']])
        low, high = verts.min(axis=0)-.005, verts.max(axis=0)+.005
        assets.append({'id': key, 'kind': 'road', 'provenance': 'prototype',
                       'lod_triangles': [sum(len(x['triangles']) for x in sections.values())], 'draw_calls': len(sections)})
        entities.append({'id': key, 'asset': key, 'position': verts.mean(axis=0).tolist(), 'bounds': [low.tolist(), high.tolist()],
                         'sections': sections})
    biomes = biome_map(heights, spec.get('biomes', [{'name': 'meadow'}]), {'seed': seed, **spec.get('climate', {})})
    environment = [{'id': 'tree', 'kind': 'vegetation', 'provenance': 'prototype', 'lod_triangles': [12], 'instanced': True},
                   {'id': 'rock', 'kind': 'rock', 'provenance': 'prototype', 'lod_triangles': [8], 'instanced': True},
                   {'id': 'ground-detail', 'kind': 'ground_detail', 'provenance': 'prototype', 'lod_triangles': [4], 'instanced': True}]
    rules = spec.get('scatter_rules') or [{'asset': 'tree', 'distance_m': 3.6, 'density_per_m2': .004},
                                        {'asset': 'rock', 'distance_m': 2, 'density_per_m2': .002},
                                        {'asset': 'ground-detail', 'distance_m': 1.2, 'density_per_m2': .001}]
    exclusions = roads['road_zones']+[{'bounds': item['footprint']} for item in architecture]
    capacity = integer(spec.get('max_instances', 96), 'max instances', 0, 200)
    scatter = scatter_instances(heights, biomes, environment, rules, {'seed': seed, 'max_instances': capacity}, exclusions)
    for item in scatter['instances']:
        x, y, z = item['position']
        r = item['scale']*.45
        entities.append({**item, 'bounds': [[x-r, y-r, z-.01], [x+r, y+r, z+r*4]]})
    world = world_manifest({'id': spec['id'], 'seed': seed, 'collision': collision, 'roads': roads},
                           heights, terrain, entities, assets+environment)
    network = roads['network']
    first = network['edges'][0]
    backward = first['direction'] == 'reverse'
    start, finish = (first['b'], first['a']) if backward else (first['a'], first['b'])
    route = navigation.route(network, start, finish)
    near = first['points'][-1 if backward else 0] if first['points'] else network['nodes'][finish]
    p, q = np.asarray(network['nodes'][start]), np.asarray(near)
    delta = q-p
    actor = p+delta*.3
    traffic = [{'origin': e['a'] if e['direction'] == 'forward' else e['b'],
                'destination': e['b'] if e['direction'] == 'forward' else e['a'], 's': 1, 'v': 3}
               for e in network['edges'][:2]]
    runtime = {'spawn': actor.tolist(), 'yaw': math.atan2(delta[1], delta[0]), 'route': route, 'traffic': traffic,
               'policy': {'load_radius_m': terrain['chunk_size_m']*.25, 'active_limit': 3, 'prefetch_s': 1.5,
                          'hysteresis_m': terrain['chunk_size_m']*.12, 'load_per_tick': 1, 'unload_per_tick': 1}}
    return {'quality': 'prototype', 'world': world, 'layout': layout, 'buildings': architecture, 'seams': seams,
            'earthwork': earthwork, 'runtime': runtime}


def advance_vehicle(world, params, state, throttle, brake, steer, dt):
    x, y = state['x'], state['y']
    before = surface(world, [x, y])
    vehicle.step(params, state, throttle, brake, steer, before['friction'], dt)
    dx, dy = state['x']-x, state['y']-y
    distance, hit = ray_boxes(world['ground'], [x, y, before['height_m']+.55], [dx, dy, 0], 1)
    if distance is not None:
        state.update({'x': x, 'y': y, 'vx': 0., 'vy': 0.})
    return {**surface(world, [state['x'], state['y']]), 'collision': hit}


@world_op('world_reference_sim', 'Exercise a shared world with vehicle, character, NPC navigation, traffic and lifecycle systems.',
          {'fixture': OBJECT, 'steps': {'type': 'integer', 'min': 1, 'max': 160, 'default': 30}},
          '{character,vehicle,camera,npc,traffic,stream,save,runtime_save,hud,ecs,budget}',
          ['both reference controllers consume shared terrain and collision', 'runs without rendering'])
def world_reference_sim(fixture, steps=30):
    world, run = fixture['world'], fixture['runtime']
    dt = .05
    cp = locomotion.params_with_defaults(None)
    vp, _ = vehicle.params_with_defaults(None)
    character = locomotion.new_state(run['spawn'])
    car = vehicle.new_state(*run['spawn'][:2], yaw=run['yaw'])
    camera = {'yaw': run['yaw']+math.pi/2, 'pitch': .2, 'dist': 4.}
    traffic = TrafficSim(world['roads']['network'], initial_vehicles=run['traffic'], seed=world['seed'], dt=dt,
                         lane_graph_data=world['roads']['lane_graph'])
    ecs = gameplay.World()
    pc = ecs.spawn(transform={}, surface={})
    vc = ecs.spawn(transform={}, surface={})

    def sample_surface(store, entity, _dt):
        position = store.components['transform'][entity]['position']
        store.components['surface'][entity].update(surface(world, position[:2]))

    ecs.add_system('sample_world_surface', ('transform', 'surface'), sample_surface)
    controls = {'actions': {'forward': {'type': 'button'}}, 'contexts': {'play': [
        {'device': 'keyboard', 'key': 'W', 'action': 'forward'}]}}
    forward = gameplay.resolve_input(controls, 'play', {'keyboard:W': 1})['forward']
    lifecycle = None
    for tick in range(steps):
        ground = world['ground']
        locomotion.controller_step(cp, character, {'move': [0, float(bool(forward))]}, ground, dt, camera['yaw'])
        vehicle_surface = advance_vehicle(world, vp, car, .55, 0., 0., dt)
        camera_pose = locomotion.orbit_camera_step(locomotion.CAMERA_DEFAULTS, camera, character['pos'], [0, 0], ground, dt)
        traffic.step()
        ecs.components['transform'][pc]['position'] = list(character['pos'])
        ecs.components['transform'][vc]['position'] = [car['x'], car['y'], vehicle_surface['height_m']]
        ecs.components['surface'][vc]['collision'] = vehicle_surface['collision']
        ecs.step(dt)
        if tick % 5 == 0:
            lifecycle = stream_tick(world, {'position': [car['x'], car['y']], 'velocity':
                                    [math.cos(car['yaw'])*car['vx'], math.sin(car['yaw'])*car['vx']]},
                                    run['policy'], lifecycle['state'] if lifecycle else None)
    npc = None
    if fixture['buildings']:
        building = fixture['buildings'][0]
        nodes = building['nav']['nodes']
        path = [nodes['entry'], nodes['0:hall:0'], nodes['0:room:1:0']]
        npc = locomotion.follow_path(cp, path, world['ground'], dt=dt, max_steps=750, speed_scale=.7, lookahead=.2)
    saved = world_snapshot(world, lifecycle['state'])
    runtime_save = gameplay.save_roundtrip({'stream': saved['state'], 'character': character, 'vehicle': car}, 1,
                                          ('stream', 'character', 'vehicle'))
    hud = gameplay.hud_bind([{'id': 'stream', 'bind': 'active_chunks', 'format': '{value}',
                              'anchor': 'top_left', 'size': [120, 24], 'relative': False}], lifecycle['metrics'])
    report = performance_report(world, {'position': ecs.components['transform'][vc]['position'],
                                        'active': lifecycle['state']['active']}, {})
    return {'character': character, 'vehicle': car, 'camera': camera_pose, 'npc': npc, 'traffic': traffic.vehicles(),
            'stream': lifecycle, 'save': saved, 'runtime_save': runtime_save,
            'budget': report, 'hud': hud, 'ecs': ecs.snapshot()}
