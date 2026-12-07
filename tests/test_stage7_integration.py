"""Tier 2 character production, interchange, event and planner evidence."""

import json
from pathlib import Path
import subprocess
import sys

import pytest

from foundry.agent import mcp_server
from foundry.agent.discovery import recipe_validate
from foundry.agent.planner import plan
from foundry.benchmarks import stage7_character as fixture
from foundry.modeling.recipe import load, run
from foundry.modeling.registry import OpError
from foundry.production.character_assembly import materials
from foundry.production.character_delivery import asset
from foundry.production.character_motion import gameplay
from foundry.production.character_stage7_examples import REFERENCE
from foundry.production.creative_intelligence import compile_brief
from foundry.production.functional_assets import compile_scene
from foundry.production.gameplay_examples import SCENE
from foundry.production.pbr import texture_manifest
from foundry.production.schemas import validate

JOB = fixture.ROOT/'examples/stage7-character/sectional.json'


def test_character_fixture_exports_two_distinct_rigs_and_retargets_loaded_clip(tmp_path,monkeypatch):
    monkeypatch.setattr(fixture,'ROOT',tmp_path)
    monkeypatch.setattr(fixture,'OUTPUT',tmp_path/'output')
    report = fixture.benchmark(load(JOB))
    assert report['status']=='passed'
    a,b=report['characters']
    assert all(m['geometry']['watertight'] and m['weights']['valid'] for m in (a,b))
    assert all(m['asset']['material_slots']==2 and m['asset']['max_skin_error_m']<1e-5 for m in (a,b))
    assert all(row['penetrating_vertices']==0 for m in (a,b) for row in m['garment'])
    assert report['artifacts'][0]['sha256']!=report['artifacts'][1]['sha256']
    assert report['motion']['metrics']['event_count']==2
    assert report['motion']['metrics']['root_delta_error_m']<1e-9
    contact=report['motion']['contacts'][0]
    assert contact['after']['hold_anchor_error_m']<.006 and contact['after']['drift_m']>.065
    assert report['gameplay']['changed_objectives']==['authorize']
    assert validate('character-inspection',report['quality'])['valid']
    assert report['quality']['pillars']['motion']=='review'
    assert report['quality']['artistic_acceptance']=='pending'
    assert report['parity']['status'] in {'passed','deferred'}
    if report['parity']['status']=='passed':
        assert report['parity']['vertices']==a['geometry']['vertices']
        assert report['parity']['max_difference_m']<1e-9


def test_recipe_exports_textured_material_without_dropping_declared_channels():
    recipe = load(fixture.RECIPE)
    assert recipe_validate(recipe)['valid']
    result = run(recipe,{'levels':0})
    assert result['ok'],result.get('error')
    result=result['env']
    material=materials({'regions':[{'id':'skin','kind':'skin','texture_period_m':.05,
                                    'parameters':{'textures':{'normal':'skin_normal'}}}]})
    normal={'width':1,'height':1,'encoding':'data','channels':3,'data':[.5,.5,1.]}
    manifest=texture_manifest({'textures':{'skin_normal':{'raster':normal,
                              'provenance':{'source':'synthetic normal swatch','license':'repository license'}}}})
    spec={'character':result['body']['character'],'body':result['weights']['mesh'],'materials':material}
    with pytest.raises(OpError,match='explicit texture manifest'):
        asset(spec)
    doc=asset({**spec,'texture_manifest':manifest})
    assert doc['validation']['valid'] and len(doc['gltf']['images'])==1
    assert doc['gltf']['materials'][0]['normalTexture']['index']==0
    assert any('subsurface' in limit for limit in doc['material_limits'])


def test_gameplay_does_not_dispatch_for_an_unreached_event():
    clip={'name':'actuate','duration_s':1.,'tracks':{},'events':[{'t':.64,'name':'press'}]}
    scene=compile_scene(SCENE)
    no_event=gameplay({'compiled':scene,'clip':clip,'interval_s':[.51,.62],'cue':'press'})
    assert not no_event['trace']['dispatched'] and not no_event['changed_objectives']
    passed=gameplay({'compiled':scene,'clip':clip,'interval_s':[.62,.69],'cue':'press'})
    assert passed['trace']['dispatched'] and passed['changed_objectives']==['authorize']


@pytest.mark.parametrize('brief',[
    'Open-world racing with a driver avatar and driver animation','Third-person action','First-person exploration',
    'Fighting game','Tactical RPG','Survival game',
])
def test_planner_requires_character_review_at_production_quality(brief):
    production=plan(brief,quality='production')
    assert {'organic_character','character_lookdev','contact_motion'}<={item['node'] for item in production['missing']}
    prototype=plan(brief,quality='prototype')
    assert 'organic_character' not in {item['node'] for item in prototype['missing']}


def test_skill_validates_authored_job(tmp_path):
    command=[sys.executable,'skills/organic-character-production/scripts/run.py']
    ok=subprocess.run(command+['--job',str(JOB),'--validate-only'],cwd=fixture.ROOT,capture_output=True,text=True,timeout=8)
    assert ok.returncode==0 and json.loads(ok.stdout)['valid']
    invalid=tmp_path/'invalid.json'
    invalid.write_text('{"character":{}}',encoding='utf-8')
    bad=subprocess.run(command+['--job',str(invalid)],cwd=fixture.ROOT,capture_output=True,text=True,timeout=8)
    assert bad.returncode==2 and not json.loads(bad.stdout)['valid']


def test_warm_character_brief_and_mcp_dispatch_use_shared_contracts():
    brief=compile_brief({'id':'wearable_character','prompt':'Design an original field mechanic',
                         'kind':'warm','scope':'character','profile':'production',
                         'requirements':{'engine':'threejs','platform':'desktop'}})
    assert {'character_lookdev','contact_motion'}<={row['node'] for row in brief['missing_capabilities']}
    reply=mcp_server.handle({'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':'foundry_op_run',
        'arguments':{'name':'stage7.reference','args':{'spec':REFERENCE},'full':True}}})
    payload=json.loads(reply['result']['content'][0]['text'])
    assert payload['ok'] and validate('character-reference',payload['result'])['valid']
