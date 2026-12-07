"""Tier 2 checks for authored asset execution, genuine export, and Python/JS parity."""
import json
from pathlib import Path
import shutil
import subprocess

from PIL import Image
import pytest

from foundry.agent import discovery
from foundry.modeling.recipe import load, run
from foundry.production import asset_delivery
from foundry.production.gltf import validate_doc
from foundry.production.playable_foundation import first_person
from foundry.production.production_examples import LAYOUT
from foundry.production.schemas import validate

ROOT=Path(__file__).resolve().parents[1]
RECIPE=ROOT/'foundry/production/recipes/reference_asset_execution.json'
FIXTURE=ROOT/'examples/stage4-service/sluice07.json'


def test_production_fixture_builds_patch_reuses_14_and_writes_validated_texture_export(monkeypatch,tmp_path):
    monkeypatch.setattr(asset_delivery,'ROOT',tmp_path)
    monkeypatch.setattr(asset_delivery,'DELIVERY',tmp_path/'deliveries')
    recipe=load(RECIPE)
    assert discovery.recipe_validate(recipe)['valid']
    params=load(FIXTURE)
    result=run(recipe,{**params,'write':True})
    assert result['ok'],result.get('error')
    data=result['outputs']
    assert data['initial_status']=='needs-repair' and data['final_status']=='constructed-offline'
    assert data['repair']['kept_part_count']==14 and data['repair']['component']==params['missing_component']
    assert data['repair_plan']['status']=='planned' and data['repair_plan']['operation']['operation']=='assembly.build'
    assert sum(row['status']=='built' for row in data['parts'])==1
    assert data['interaction']['status']=='offline-pass' and data['interaction']['travel_m']==.29
    assert data['stats']['triangles']<data['stats']['budget_triangles']
    assert validate('constructed-asset',result['env']['fixed'])['valid']
    assert validate('asset-delivery',data['delivery'])['valid']
    output=tmp_path/data['delivery']['path']
    doc=json.loads((output/'asset.gltf').read_text(encoding='utf-8'))
    structural=validate_doc(doc)
    assert structural['valid'] and structural['stats']['images_checked']==9
    assert structural['stats']['meshes']==15 and any('normalTexture' in m for m in doc['materials'])
    with Image.open(output/'review.png') as preview:
        assert preview.size==(840,620) and len(preview.getcolors(100000))>90
    assert data['delivery']['native']['status']=='pending'


def test_first_person_javascript_agrees_with_python_across_movement_interaction_and_reset():
    node=shutil.which('node')
    if not node: pytest.skip('Node is optional for cross-language conformance')
    request={'layout':LAYOUT,'timeline':[{'interact':True},{'forward':1,'frames':58},{'interact':True},
                                        {'strafe':1,'frames':5},{'reset':True}]}
    code="""import {config,initial,step} from './runtime/threejs/checkpoint-hall/sim.mjs';
const req=JSON.parse(process.argv[1]), c=config(req.layout), history=[];
let s=initial(c); for(const control of req.timeline) {
 for(let i=0;i<(control.frames??1);i++) s=step(c,s,control,1/60); history.push(s);
} console.log(JSON.stringify(history));"""
    output=subprocess.run([node,'--input-type=module','-e',code,json.dumps(request)],cwd=ROOT,timeout=8,text=True,capture_output=True,check=True)
    js=json.loads(output.stdout); python=first_person(request)['history']
    for a,b in zip(js,python):
        for k,v in a.items():
            assert v==pytest.approx(b[k],abs=1e-10) if type(v) in (int,float) else v==b[k]


def test_unavailable_graph_component_never_becomes_a_present_asset():
    recipe=load(RECIPE); p=load(FIXTURE)
    target=next(c for c in p['brief_components'] if c['id']=='guard_tube')
    target['methods']=['blender_mesh']
    r=run(recipe,p)
    assert not r['ok'] and r['failed_step']=='scoping'
    fixed=r['env']['fixed']
    assert fixed['status']=='needs-repair'
    assert 'guard_tube' not in {c['id'] for c in fixed['package']['components']}
