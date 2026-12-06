"""Tier 2 recipe, portable fixture and real Three.js object construction in Node."""
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from foundry.agent import discovery, planner
from foundry.modeling.recipe import load, run
from foundry.production.graphics import weather_step, wet_surface
from foundry.production.graphics_fixture import OUT, ROOT, build
from foundry.production.runtime_fixture import in_sync


def test_recipes_emit_complete_reference_results():
    paths=ROOT/'foundry/production/recipes'
    for name in ('graphics_surface_library','graphics_wet_lighting'):
        recipe=load(paths/f'{name}.json')
        assert discovery.recipe_validate(recipe)['valid']
        result=run(recipe)
        assert result['ok'],result.get('error')
        outputs=result['outputs']
        if name.endswith('library'):
            assert len(outputs)==10 and all({'base_color','normal','orm'}<=s['maps'].keys() for s in outputs.values())
        else:
            assert outputs['wet_surface']['wetness']>0 and outputs['backend']['features']['bloom']=='bound'


def test_graphics_skill_emits_png_and_gltf(tmp_path):
    command=[sys.executable,'skills/graphics-engineering/scripts/run.py','--preset','painted-metal','--size','8','--out',str(tmp_path)]
    p=subprocess.run(command,cwd=ROOT,capture_output=True,text=True,timeout=30)
    data=json.loads(p.stdout)
    if data['status']=='deferred':
        pytest.skip(data['reason'])
    assert p.returncode==0,data
    assert len(data['outputs'])==9 and (tmp_path/'normal.png').read_bytes().startswith(b'\x89PNG')
    assert len(json.loads((tmp_path/'material.gltf').read_text())['images'])==3


def test_existing_mesh_receives_explicit_texture_assignments():
    from foundry.production.pbr import pbr_gltf, surface_preset, texture_manifest
    source=json.loads((ROOT/'runtime/threejs/character/data/mannequin.gltf').read_text(encoding='utf-8'))
    swatch=surface_preset({'preset':'concrete','size':8})
    tex=texture_manifest({'textures':{id_: {'raster':swatch['maps'][slot],'provenance':swatch['provenance']}
                                     for slot,id_ in swatch['material']['textures'].items()}})
    result=pbr_gltf(swatch['material'],tex,{'gltf':source,'primitives':[[0,0]]})
    assert result['validation']['valid'] and len(result['gltf']['images'])==len(source['images'])+3
    target=result['gltf']['meshes'][0]['primitives'][0]['material']
    assert target==len(source['materials']) and result['gltf']['materials'][target]['name']=='concrete'


def test_fixture_parity_and_async_lifecycle():
    fixture=json.loads(Path(OUT).read_text(encoding='utf-8'))
    # Regenerating PNGs may use a different valid deflate encoder. Compare their full
    # decoded data / metadata and check each fixture payload against its own digest.
    from foundry.production.png_contract import same_texture_manifest
    generated=build()
    assert same_texture_manifest(fixture.pop('manifest'),generated.pop('manifest'))
    assert fixture==generated and in_sync()
    node=shutil.which('node')
    if not node:
        pytest.skip('Node not installed; no runtime verification')
    proc=subprocess.run([node,'runtime/threejs/graphics/sim_selftest.mjs'],capture_output=True,text=True,cwd=ROOT,timeout=30)
    assert proc.returncode==0,proc.stderr
    result=json.loads(proc.stdout)
    assert result['ok'] and result['stream']['disposals']==2 and result['resources']['disposed']==140
    for sample,x,y in zip(result['entries'],result['states'],result['wet']):
        actual=weather_step(sample['state'],sample['target'],sample['dt'])
        for key,value in actual.items():
            assert x[key] == (value if isinstance(value,str) else pytest.approx(value,abs=1e-12))
        assert y==pytest.approx(wet_surface(fixture['materials']['asphalt'],actual),abs=1e-12)


@pytest.mark.parametrize('game',['racing','urban action','fantasy RPG','survival','first-person exploration'])
def test_planner_separates_reference_graphics_from_production(game):
    reference=planner.plan(f'{game} with realistic rain and high-fidelity PBR','prototype')
    production=planner.plan(f'{game} with realistic rain and high-fidelity PBR','production')
    assert 'graphics_effects' in {x['node'] for x in reference['nodes']}
    assert 'graphics.production_visual_acceptance' in {gap['capability'] for gap in production['missing']}
