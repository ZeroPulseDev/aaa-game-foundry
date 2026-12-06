"""Stage 3 generalization, parameterized recipe, CLI and MCP checks."""
import json
from pathlib import Path
import subprocess
import sys

from foundry.agent import discovery, mcp_server
from foundry.modeling.recipe import load, run
from foundry.production.intelligence_repair import REPAIR_TOOLS
from foundry.production.schemas import validate


ROOT=Path(__file__).resolve().parents[1]
RECIPES=ROOT/'foundry'/'production'/'recipes'
FIXTURES=ROOT/'examples'/'reference-intelligence'


def test_four_references_share_pipeline_and_generate_distinct_dependency_graphs():
    pipeline=load(RECIPES/'reference_intelligence.json')
    assert discovery.recipe_validate(pipeline)['valid']
    expected={'vehicle':('vehicle_assets','precision_surface','unreal'),'architecture':('modular_architecture','blender_mesh','unity'),
              'character':('character_animation','subdivision','threejs'),'game':('first_person_camera','procedural','threejs')}
    signatures=set()
    for name,(node,method,engine) in expected.items():
        report=run(pipeline,json.loads((FIXTURES/f'{name}.json').read_text(encoding='utf-8')))
        assert report['ok'], report.get('error')
        out=report['outputs']
        assert out['brief']['engine']==engine and node in out['brief']['graph']['order']
        assert method in {x['method'] for x in out['brief']['components']}
        assert validate('compiled-brief',out['brief'])['valid']
        assert validate('quality-contract',out['quality'])['valid']
        assert out['quality']['reference_sha256']==out['reference']['sha256']
        assert out['quality']['creative_sha256']==out['direction']['sha256']
        assert not out['brief']['can_start_full_production']
        if name=='vehicle':
            check=next(check for check in out['quality']['pillars']['geometry']['requirements'][0]['checks'] if check['kind']=='axis_span')
            assert check['params']=={'axis':'y','tolerance':.02,'expected_m':4.0}
        if name=='game':
            assert all(row['pass'] for row in out['brief']['playable_slice']['offline_checks'].values())
            assert out['brief']['playable_slice']['runtime']=='pending'
        signatures.add(tuple(out['brief']['graph']['order']))
    assert len(signatures)==4


def test_offline_execution_repairs_route_preserves_hud_and_withholds_playtest_gate():
    recipe=load(RECIPES/'reference_intelligence_repair.json')
    assert discovery.recipe_validate(recipe)['valid']
    result=run(recipe)
    assert result['ok'], result.get('error')
    out=result['outputs']
    assert out['path']==[[0,0],[1,0],[2,0]] and out['cost']==2
    assert out['hud_value']=='1' and out['status']=='repaired' and out['runtime_gate']=='pending'
    assert out['kept']==['hud'] and out['invalidated']==['route-cache','beacon-cache']
    assert {x['code'] for x in result['env']['repair']['inspection']['deficiencies']}=={'missing_runtime_evidence'}
    assert out['before']!=out['after'] and len(out['ledger']['history'])==1
    assert result['env']['before']['functional']=='fail'
    assert all(discovery.op_contract(tool).get('name')==tool for tool,_ in REPAIR_TOOLS.values())


def test_cli_recipe_params_and_mcp_use_existing_interfaces(tmp_path):
    report=tmp_path/'report.json'
    args=[sys.executable,'-m','foundry','recipe','run',str(RECIPES/'reference_intelligence.json'),
          '--params',str(FIXTURES/'vehicle.json'),'--report',str(report)]
    actual=subprocess.run(args,cwd=ROOT,capture_output=True,check=True,text=True,timeout=15)
    assert json.loads(actual.stdout)['ok'] and json.loads(report.read_text())['ok']
    reply=mcp_server.handle({'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':'foundry_recipe_run',
        'arguments':{'recipe':load(RECIPES/'reference_intelligence.json'),'params':json.loads((FIXTURES/'game.json').read_text())}}})
    assert json.loads(reply['result']['content'][0]['text'])['ok']
    bad=discovery.recipe_run(load(RECIPES/'reference_intelligence.json'),overrides={'unregistered':0})
    assert bad['stage']=='parameters' and bad['error']['code']=='E_PARAM'
