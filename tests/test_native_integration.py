"""Tier 2 native planning through skills, the CLI, recipes and the MCP adapter."""
import json
from pathlib import Path
import subprocess
import sys

import pytest

from foundry.agent import discovery, mcp_server, planner
from foundry.modeling.recipe import load, run
from foundry.production.native_examples import ENV, PROJECT, REQUEST

ROOT=Path(__file__).resolve().parents[1]


def test_native_skill_entrypoints():
    for engine,project in [('unity',PROJECT),('unreal','tests/fixtures/native/unreal/FoundryAudit.uproject')]:
        args=[sys.executable,f'skills/{engine}-project-preflight/scripts/run.py','--project',project]
        result=subprocess.run(args,cwd=ROOT,capture_output=True,text=True,check=True,timeout=15)
        data=json.loads(result.stdout)
        assert data['engine']==engine and data['observed']=='project-metadata-only'


def test_native_recipe_and_mcp_surface():
    recipe=load(ROOT/'foundry/production/recipes/native_engine_preflight.json')
    assert discovery.recipe_validate(recipe)['valid']
    record=run(recipe)
    assert record['ok'] and record['outputs']['action']['status']=='deferred'
    assert record['outputs']['route']['candidates'][0]['blockers'][0]['code']=='E_NATIVE_GATE'
    reply=mcp_server.handle({'jsonrpc':'2.0','id':4,'method':'tools/call','params':{'name':'foundry_plan',
        'arguments':{'brief':'Unity first-person exploration','quality':'production','native_context':{'request':REQUEST,'environment':ENV}}}})
    result=json.loads(reply['result']['content'][0]['text'])
    assert result['engine']=='engine_unity' and result['native_route']['requested_engine']=='unity' and not result['executable']


@pytest.mark.parametrize(('brief','engine'),[('Unity action','engine_unity'),('Unreal RPG','engine_unreal'),('native C++ game','engine_native_cpp')])
def test_planner_keeps_selected_native_engine(brief,engine):
    plan=planner.plan(brief,'production')
    assert plan['engine']==engine and not plan['executable'] and not plan['prototype_substitutions']


def test_cli_compact_plan_retains_native_qualification(tmp_path):
    context=tmp_path/'context.json'
    context.write_text(json.dumps({'request':REQUEST,'environment':ENV}),encoding='utf-8')
    p=subprocess.run([sys.executable,'-m','foundry','plan','Explore in Unity','--quality','production','--compact','--native-context',str(context)],
                     cwd=ROOT,capture_output=True,text=True,check=True,timeout=20)
    result=json.loads(p.stdout)
    assert result['engine']=='engine_unity' and result['native_route']['selected_engine']=='unity'
