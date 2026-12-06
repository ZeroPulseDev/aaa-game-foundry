"""Tier 1 contracts for metric world engineering."""
import copy
import math

import numpy as np
import pytest

from foundry.modeling.examples import WORLD_EXAMPLES, run_example
from foundry.modeling.registry import OpError
from foundry.production.architecture import building_layout, street_grid, urban_layout
from foundry.production.environment import biome_map, scatter_instances
from foundry.production.ground import ray_boxes
from foundry.production.infrastructure import road_build, road_earthwork
from foundry.production.navigation import route
from foundry.production.schemas import validate
from foundry.production.spatial_world import performance_report, stream_tick, world_manifest, world_query, world_snapshot
from foundry.production.terrain import terrain_analyze, terrain_chunks, terrain_edit, terrain_generate, terrain_seams


@pytest.mark.parametrize('name', sorted(WORLD_EXAMPLES))
def test_each_world_operation_example(name):
    result = run_example(name)
    assert result['ok'], result.get('error')


def test_terrain_seed_elevation_masks_erosion_and_shared_boundaries():
    spec = dict(resolution=10, cell_m=3, origin=[-7, 11], elevation_m=[-4, 6], seed=8,
                profile={'exponent': 2, 'island': .2})
    first = terrain_generate(spec)
    assert first == terrain_generate(spec)
    assert first != terrain_generate({**spec, 'seed': 9})
    assert validate('terrain-grid', first)['valid']
    stats = terrain_analyze(first, {'slope_deg': [0, 30], 'elevation_m': [-4, 0]})
    h = np.asarray(first['heights'])
    normal = np.asarray(stats['normals'])
    assert stats['dimensions'] == [10, 10] and h.min() >= -4 and h.max() <= 6
    assert np.allclose(np.linalg.norm(normal, axis=2), 1)
    assert (normal[:, :, 2] > 0).all() and np.asarray(stats['mask']).any()
    raw = {'heights': [[4]*10]*10, 'origin': [-7, 11], 'cell_m': 3}
    blended = terrain_edit(first, {'heightfield': raw, 'mask': np.eye(10).tolist()})['heightfield']
    assert np.all(np.asarray(blended['heights']).diagonal() == 4)
    eroded = terrain_edit(blended, erosion={'thermal_steps': 3, 'hydraulic_steps': 3})
    assert eroded['metrics']['max_change_m'] > 0
    assert np.asarray(eroded['heightfield']['heights']).sum() == pytest.approx(np.asarray(blended['heights']).sum())
    tiled = terrain_chunks(eroded['heightfield'], 4)
    assert validate('terrain-chunks', tiled)['valid']
    assert tiled['chunks']['2_2']['bounds'] == [[17, 35], [20, 38]]
    assert terrain_seams(tiled) == {'valid': True, 'checked_pairs': 108, 'errors': []}
    for tile in tiled['chunks'].values():
        for m in tile['lods']:
            v, f = np.asarray(m['vertices']), np.asarray(m['triangles'])
            assert f.min() >= 0 and f.max() < len(v)
            assert np.all(np.cross(v[f[:, 1]]-v[f[:, 0]], v[f[:, 2]]-v[f[:, 0]])[:, 2] > 0)
            assert len(m['uv']) == len(m['normals']) == len(v)
    broken = copy.deepcopy(tiled)
    edge_x = broken['chunks']['0_0']['bounds'][1][0]
    m = broken['chunks']['0_0']['lods'][1]
    next(v for v in m['vertices'] if v[0] == edge_x)[2] += .1
    assert not terrain_seams(broken)['valid']


def test_biomes_and_scatter_respect_provenance_and_world_exclusions():
    heights = terrain_generate({'seed': 4, 'resolution': 12, 'cell_m': 4, 'elevation_m': [0, 4]})
    rules = [{'name': 'rough', 'altitude_m': [2, 10], 'priority': 2}, {'name': 'plain'}]
    biomes = biome_map(heights, rules, {'seed': 17})
    assert set(np.ravel(biomes['labels'])) == {'rough', 'plain'}
    assert np.allclose(sum(np.asarray(x) for x in biomes['transitions'].values()), 1)
    supply = [{'id': 'oak', 'kind': 'vegetation', 'provenance': 'external', 'validation_ref': 'asset-review:oak-v2'}]
    rule = [{'asset': 'oak', 'density_per_m2': .2, 'distance_m': 4, 'max_slope_deg': 30}]
    zones = [{'points': [[22, 0], [22, 44]], 'half_width_m': 4}, {'bounds': [[0, 0], [8, 8]]}]
    settings = {'seed': 123, 'max_instances': 20, 'quality': 'production'}
    placed = scatter_instances(heights, biomes, supply, rule, settings, zones)
    assert placed == scatter_instances(heights, biomes, supply, rule, settings, zones)
    pts = [e['position'] for e in placed['instances']]
    assert len(pts) == 20 and all(abs(x-22) > 4 and (x > 8 or y > 8) for x, y, _ in pts)
    assert min(math.dist(p[:2], q[:2]) for i, p in enumerate(pts) for q in pts[i+1:]) >= 4
    with pytest.raises(OpError, match='cannot satisfy production'):
        scatter_instances(heights, biomes, [{**supply[0], 'provenance': 'prototype'}], rule, settings, zones)


def test_road_surfaces_lanes_earthwork_intersections_and_structure_limits():
    h = terrain_generate({'resolution': 17, 'cell_m': 4, 'elevation_m': [0, .5]})
    spec = street_grid({'bounds': [[8, 8], [56, 56]], 'lane_width_m': 3., 'rows': 3, 'columns': 2})
    spec['nodes'].update({'p': [4, 60], 'q': [60, 60]})
    spec['edges'].append({'id': 'river', 'a': 'p', 'b': 'q', 'structure': 'bridge'})
    roads = road_build(spec, h)
    assert roads['valid'], roads['errors']
    assert roads['structures'][0]['status'] == 'interface_only'
    assert 'river' not in {x['id'] for x in roads['network']['edges']}
    assert len(route(roads['network'], 'n0_0', 'n1_2')['edges']) == 3
    assert any('sidewalk_1' in item['sections'] and 'curb_1' in item['sections'] for item in roads['surfaces'])
    assert roads['collision_boundaries'] and roads['lane_graph']['connectors']
    junction = roads['junctions'][0]
    assert all(v in [p for s in roads['surfaces'] for p in s['sections']['road']['vertices']]
               for v in junction['mesh']['vertices'][1:])
    cut = road_earthwork(h, roads)
    assert cut['cut_m3_estimate'] > 0 and cut['fill_m3_estimate'] > 0 and cut['affected_samples'] > 0
    crossed = {'nodes': {'a': [10, 10], 'b': [54, 54], 'c': [10, 54], 'd': [54, 10]},
               'edges': [{'id': 'x', 'a': 'a', 'b': 'b'}, {'id': 'y', 'a': 'c', 'b': 'd'}]}
    assert 'E_ROAD_CROSSING' in {e['code'] for e in road_build(crossed, h)['errors']}


def test_urban_and_architecture_clearances():
    h = terrain_generate({'resolution': 17, 'cell_m': 6, 'elevation_m': [0, 0]})
    layout = urban_layout(road_build(street_grid({'bounds': [[8, 8], [88, 88]], 'rows': 3, 'columns': 3}), h),
                          {'park_every': 4, 'seed': 0, 'districts': [{'id': 'retail', 'density': 1, 'max_height_m': 5}]})
    assert len(layout['blocks']) == 4 and len(layout['parks']) == 1
    assert len(layout['parcels']) == len(layout['pedestrian_routes']) == 3
    assert all(x['district'] == 'retail' and x['max_height_m'] == 5 for x in layout['parcels'])
    building = building_layout({'id': 'annex', 'footprint': [[0, 0], [10, 12]], 'rooms_per_side': 2, 'roof': 'gable'})
    assert building['roof_mesh'] and len(building['nav']['links']) == 6
    solids = {'boxes': building['collision']}
    assert ray_boxes(solids, [5, -1, 1], [0, 1, 0], 2)[0] is None
    assert ray_boxes(solids, [3, -1, 1], [0, 1, 0], 2)[0] is not None
    assert ray_boxes(solids, [-1, 3, 1.5], [1, 0, 0], 2)[0] is None


def sample_world():
    h = terrain_generate({'resolution': 9, 'cell_m': 2, 'origin': [-8, -8], 'elevation_m': [0, 0]})
    terrain = terrain_chunks(h, 4)
    assets = [{'id': 'shared', 'lod_triangles': [120, 40], 'instanced': True,
               'textures': [{'width': 16, 'height': 16, 'levels': 2}]}, {'id': 'remote'}]
    entities = [{'stable_key': 'edge-tree', 'asset': 'shared', 'position': [-.1, -4, 0],
                 'bounds': [[-1, -5, -1], [1, -3, 1]], 'references': ['waypoint']},
                {'id': 'waypoint', 'asset': 'remote', 'position': [4, 4, 0], 'bounds': [[3, 3, -1], [5, 5, 1]]}]
    return world_manifest({'id': 'example'}, h, terrain, entities, assets)


def test_shared_spatial_state_streaming_lifecycle_and_lod_budgets():
    world = sample_world()
    assert world == sample_world() and validate('world-manifest', world)['valid']
    eid = next(k for k in world['entities'] if k.startswith('ent-'))
    assert world['chunks']['0_0']['owned'] == [eid] and world['chunks']['1_0']['overlap'] == [eid]
    assert world['chunks']['1_0']['assets'] == ['remote', 'shared']
    query = world_query(world, {'xy': [.5, -4], 'bounds': [[.2, -4.5, -.5], [.8, -3.5, .5]]})
    assert query['entities'] == [eid] and query['chunk'] == [1, 0]
    assert world_query(world, {'chunk': query['chunk'], 'local_xy': query['local_xy']})['world_xy'] == [.5, -4]
    policy = {'active_limit': 2, 'load_radius_m': .2, 'hysteresis_m': 1, 'prefetch_s': 1, 'load_per_tick': 1}
    first = stream_tick(world, {'position': [-4, -4]}, policy, modifications={eid: {'visits': 2}})
    next_tick = stream_tick(world, {'position': [-4, -4], 'velocity': [8, 0]}, policy, first['state'])
    assert next_tick['events']['load'] == ['1_0'] and next_tick['metrics']['asset_refs']['shared'] == 2
    move = stream_tick(world, {'position': [.5, -4]}, policy, next_tick['state'])
    assert not move['events']['deactivate'] and move['metrics']['active_chunks'] == 2
    far = stream_tick(world, {'position': [4, 4]}, policy, move['state'])
    assert far['events']['dispose_assets'] == ['shared'] and far['events']['deactivate'] == [eid]
    raw = world_snapshot(world, far['state'])
    assert validate('world-state', raw['state'])['valid']
    assert world_snapshot(world, {'json': raw['json']}) == raw
    back = stream_tick(world, {'position': [-4, -4]}, policy, raw['state'])
    assert back['events']['activate'] == [{'id': eid, 'restore': {'visits': 2}}]
    view = {'position': [6, -4, 0], 'lod_distances_m': [5], 'active': ['0_0'], 'hysteresis_m': 2}
    old = performance_report(world, view, {'texture_bytes': 100, 'triangles_per_asset': 80})
    assert old['estimated'] and old['lods']['entity:'+eid] == 1
    assert old['counts']['texture_bytes'] == 1280
    assert {x['budget'] for x in old['violations']} == {'texture_bytes', 'triangles_per_asset'}
    kept = performance_report(world, {**view, 'previous_lods': {'entity:'+eid: 0}}, {})
    assert kept['lods']['entity:'+eid] == 0
    assert not performance_report(world, {**view, 'bounds': [[30,30,-1],[31,31,1]]}, {})['visible']


def test_invalid_nested_contract_fails_actionably():
    with pytest.raises(OpError) as exc:
        urban_layout({'valid': True, 'network': {}}, {})
    assert exc.value.as_dict()['code'] == 'E_WORLD'
