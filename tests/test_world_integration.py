"""Tier 2: recipe worlds, existing controllers, and Python/JavaScript data conformance."""
import json
import math
from pathlib import Path
import shutil
import subprocess

import pytest

from foundry.agent import discovery, planner
from foundry.modeling.recipe import load, run
from foundry.production import locomotion, vehicle
from foundry.production.schemas import validate
from foundry.production.spatial_world import stream_tick, world_query
from foundry.production.world_fixture import FIXTURE, ROOT, fixture
from foundry.production.world_pipeline import advance_vehicle


@pytest.mark.parametrize(('name', 'road_edges', 'blocks'), [('crossroads', 12, 4), ('ridge', 6, 1)])
def test_world_recipes_use_identical_operations(name, road_edges, blocks):
    source = load(ROOT / f'foundry/production/recipes/world_{name}.json')
    assert discovery.recipe_validate(source)['valid']
    assert validate('world-spec', source['params']['spec'])['valid']
    result = run(source)
    assert result['ok'], result.get('error')
    assert [s['op'] for s in result['log']] == ['world.world_assemble', 'world.world_reference_sim']
    value, ref = [result['outputs'][k] for k in ('fixture', 'evidence')]
    world = value['world']
    assert value['quality'] == 'prototype' and validate('world-manifest', world)['valid']
    assert len(world['chunks']) == 4 and value['seams']['valid'] and value['seams']['checked_pairs'] == 36
    assert len(world['roads']['network']['edges']) == road_edges and len(value['layout']['blocks']) == blocks
    assert value['buildings'] and value['layout']['pedestrian_routes'] and ref['npc']['reached']
    assert math.dist(ref['character']['pos'][:2], value['runtime']['spawn'][:2]) > 2
    assert ref['vehicle']['odometer'] > 1 and len(ref['traffic']) >= 1
    assert ref['ecs']['surface']['2']['kind'] == 'road' and ref['ecs']['surface']['2']['friction'] == 1
    assert ref['hud']['unresolved'] == [] and ref['budget']['estimated'] and ref['runtime_save']['ok']
    if name == 'ridge':
        assert world['terrain']['origin'] == [-48, -48] and value['earthwork']['fill_m3_estimate'] > 0
        assert value['layout']['corridors'] and any(len(e['points']) > 12 for e in world['roads']['network']['edges'])
    else:
        assert value['layout']['parks']
        x, y, z = value['buildings'][0]['entrance']
        start = [x+2, y-1, z]
        car = vehicle.new_state(*start[:2], yaw=math.pi/2, vx=12)
        person = locomotion.new_state(start)
        vp, _ = vehicle.params_with_defaults(None)
        cp = locomotion.params_with_defaults(None)
        impacts = []
        for _ in range(20):
            impacts.append(advance_vehicle(world, vp, car, .8, 0, 0, .05)['collision'])
            locomotion.controller_step(cp, person, {'move': [0, 1]}, world['ground'], .05, math.pi)
        assert any(hit and ':exterior-' in hit for hit in impacts)
        assert car['y'] < y+.5 and person['pos'][1] < y+.5


def _json_approx(a, b):
    if isinstance(a, dict):
        assert a.keys() == b.keys()
        return all(_json_approx(a[k], b[k]) for k in a)
    if isinstance(a, list):
        assert len(a) == len(b)
        return all(_json_approx(x, y) for x, y in zip(a, b))
    if isinstance(a, float):
        return a == pytest.approx(b, abs=1e-9)
    return a == b


def test_node_stream_spatial_and_controllers_match_contract():
    node = shutil.which('node')
    if not node:
        pytest.skip('Node.js unavailable')
    source = Path(FIXTURE)
    value = json.loads(source.read_text(encoding='utf-8'))
    assert value == fixture('crossroads')
    result = subprocess.run([node, 'runtime/threejs/world/sim_selftest.mjs'], cwd=ROOT,
                            capture_output=True, text=True, check=True, timeout=20)
    evidence = json.loads(result.stdout)
    assert evidence['ok'] and evidence['evidence']['resource_disposals'] > 0
    actual, before = [], None
    for i, view in enumerate(evidence['views']):
        tick = stream_tick(value['world'], view, evidence['policy'], before, evidence['modifications'] if i == 0 else {})
        before = tick['state']
        actual.append(tick)
    assert actual == evidence['ticks']
    assert _json_approx([world_query(value['world'], q) for q in evidence['queries']], evidence['results'])


@pytest.mark.parametrize(('brief', 'required'), [
    ('open-world racing', 'road_network'), ('urban action', 'urban_layout'), ('survival game', 'world_streaming'),
    ('fantasy RPG', 'modular_architecture'), ('first-person exploration', 'first_person_camera'),
])
def test_world_dependency_profiles_keep_reference_assets_out_of_production(brief, required):
    proto = planner.plan(brief, 'prototype')
    prod = planner.plan(brief, 'production')
    assert required in {n['node'] for n in proto['nodes']}
    assert 'world.production_streaming_backend' in {gap['capability'] for gap in prod['missing']}
    assert not prod['prototype_substitutions']
