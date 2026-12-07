"""Tier 2 recipe, portable checkpoint, planner and skill integration checks."""
from copy import deepcopy
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from foundry.agent.discovery import recipe_validate
from foundry.agent.planner import plan
from foundry.modeling.recipe import load, run
from foundry.production.functional_assets import compile_scene
from foundry.production.gameplay_acceptance import inspect
from foundry.production.gameplay_simulation import simulate
from foundry.production.schemas import validate

ROOT=Path(__file__).resolve().parents[1]
FIXTURE=ROOT/'examples/stage6-gameplay'
RECIPE=ROOT/'foundry/production/recipes/service_gameplay.json'
NEEDS={'mechanisms':['badge','gate_switch','pump','exit'],'travel':['service_gate','pump_slide'],
       'animation':['pump_engage']}


def test_service_bay_input_recipe_and_causal_failure():
    source=load(FIXTURE/'service-bay.json')
    timeline=load(FIXTURE/'service-run.json')
    assert validate('gameplay-scene',source)['valid']
    recipe=load(RECIPE)
    assert recipe_validate(recipe)['valid']
    result=run(recipe,{'scene':source,'timeline':timeline,**NEEDS})
    assert result['ok'],result.get('error')
    assert result['outputs']['inspection']['status']=='technical-review-ready'
    assert result['outputs']['hud']['count']==3 and not result['env']['simulation']['collision_faults']
    state=result['outputs']['save']['state']
    assert state['objects']['service_gate']['progress']==state['objects']['pump_slide']['progress']==1
    assert state['equipment']=={'belt':'service_badge'}
    assert state['inventory']['service_record']==1
    assert state['completed']==['open_gate','restore_pump','reach_exit']
    original=result['env']['scene']
    denied=simulate({'compiled':original,'timeline':[{'control':{'forward':1},'ticks':37},
                                                     {'control':{'interact':True}},{'control':{'forward':1},'ticks':230}]})
    assert denied['hud']['count']==0 and denied['state']['player']['pos'][0]<=5.12
    assert any(e['kind']=='denied' for segment in denied['history'] for e in segment['events'])
    assert not denied['collision_faults']
    assert inspect({'compiled':original,'timeline':timeline[:-2],**NEEDS})['status']=='repair-required'


def test_node_runs_identical_gameplay_and_can_restore_python_checkpoint():
    node=shutil.which('node')
    if not node: pytest.skip('Node is optional')
    scene=compile_scene(load(FIXTURE/'service-bay.json'))
    controls=load(FIXTURE/'service-run.json')
    split=8
    initial=simulate({'compiled':scene,'timeline':controls[:split]})
    js_code="""
import fs from 'node:fs';
import {run} from './runtime/threejs/foundry-gameplay.mjs';
const input=JSON.parse(fs.readFileSync(0,'utf8'));
console.log(JSON.stringify(run(input.scene,input.timeline,input.saved)));
"""
    job={'scene':scene['scene'],'timeline':controls[split:],'saved':initial['save']}
    javascript=subprocess.run([node,'--input-type=module','-e',js_code],cwd=ROOT,input=json.dumps(job),
                              text=True,capture_output=True,check=True,timeout=10)
    observed=json.loads(javascript.stdout)
    expected=simulate({'compiled':scene,'timeline':controls[split:],'restore':initial['save']})
    for h1,h2 in zip(observed['history'],expected['history']):
        assert h1['events']==h2['events'] and h1['hud']==h2['hud']
        assert h1['state']['player']['pos']==pytest.approx(h2['state']['player']['pos'],abs=1e-9)
        assert h1['state']['npc']['pawn']['pos']==pytest.approx(h2['state']['npc']['pawn']['pos'],abs=1e-9)
    assert observed['hud']['complete']


def test_planner_keeps_reference_implementation_below_production():
    for brief,node in [('open-world racing','opponent_route_reference'),('fighting games','animation_actions'),
                       ('third-person action','integrated_gameplay'),('survival','integrated_gameplay'),
                       ('first-person exploration','integrated_gameplay'),('tactical RPG','integrated_gameplay')]:
        game=plan(brief,quality='production')
        assert any(m['node']==node for m in game['missing'])
        trial=plan(brief,quality='prototype')
        assert not any(m['node']==node for m in trial['missing'])


def test_skill_runs_with_structured_failure(tmp_path):
    command=[sys.executable,'skills/gameplay-simulation-engineering/scripts/run.py']
    ok=subprocess.run(command,cwd=ROOT,capture_output=True,text=True,check=True,timeout=10)
    report=json.loads(ok.stdout)
    assert validate('gameplay-inspection',report)['valid'] and report['status']=='technical-review-ready'
    short=tmp_path/'timeline.json'
    short.write_text('[]',encoding='utf-8')
    failed=subprocess.run([*command,'--timeline',str(short)],cwd=ROOT,capture_output=True,text=True,timeout=10)
    assert failed.returncode==1 and json.loads(failed.stdout)['status']=='repair-required'
    invalid=tmp_path/'bad.json'
    invalid.write_text('{',encoding='utf-8')
    failed=subprocess.run([*command,'--scene',str(invalid)],cwd=ROOT,capture_output=True,text=True,timeout=10)
    assert failed.returncode==2 and json.loads(failed.stdout)['error']['code']=='E_SCENE_FILE'
