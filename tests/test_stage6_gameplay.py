"""Tier 1 checks for authored mechanics, gameplay actions, and vehicle reference math."""
from copy import deepcopy
import math

import pytest

from foundry.modeling.examples import run_example
from foundry.modeling.registry import OpError
from foundry.production import driving_reference, functional_assets, gameplay_acceptance, gameplay_actions
from foundry.production.characters import build as build_character
from foundry.production.gameplay_examples import ACTION, DRIVING, EXAMPLES, SCENE
from foundry.production.gameplay_simulation import actuate, current_boxes, initial, restore, simulate
from foundry.production.schemas import validate


@pytest.mark.parametrize('name',EXAMPLES)
def test_new_examples(name):
    result=run_example(name)
    assert result['ok'],result.get('error')


def test_closed_boundary_and_authored_platform():
    bad={**SCENE,'grid':['#####','....#','#####']}
    with pytest.raises(OpError,match='closed collision'):
        functional_assets.compile_scene(bad)
    lift={'id':'lift','kind':'lift','position':[2.48,1.5,.12],
          'collider':{'min':[-.28,-.3,-.12],'max':[.28,.3,.12]},
          'motion':{'delta_m':[0,0,.4],'speed_mps':.4}}
    c=functional_assets.compile_scene({**SCENE,'spawn':[2.48,1.5,.24],'objects':[*SCENE['objects'],lift]})['scene']
    s=initial(c)
    s['objects']['lift']['target']=1
    events=[]
    for _ in range(61): actuate(c,s,1.65,events)
    assert s['player']['pos'][2]==pytest.approx(.64)
    assert sum(e['kind']=='travel_end' for e in events)==1
    assert next(b for b in current_boxes(c,s) if b['id']=='lift')['max'][2]==pytest.approx(.64)
    s['player']['pos']=[2.25,1.5,.38]
    s['player']['grounded']=False
    s['objects']['lift']['target']=0
    actuate(c,s,1.65,events)
    assert s['objects']['lift']['progress']==1 and events[-1]['kind']=='obstructed'


def test_camera_crouch_jump_hud_and_rejected_save():
    c=functional_assets.compile_scene(SCENE)
    timeline=[{'control':{'camera':True,'crouch':True,'jump':True}}, {'control':{}},
              {'control':{'jump':True},'ticks':90},{'control':{'forward':1},'ticks':120}]
    result=simulate({'compiled':c,'timeline':timeline})
    assert result['history'][0]['state']['crouch'] and result['state']['view']=='third'
    assert result['history'][0]['state']['player']['grounded']
    movement={e.get('name') for segment in result['history'] for e in segment['events'] if e['kind']=='movement'}
    assert {'jump','land','wall'}<=movement
    assert result['state']['player']['pos'][0]<=3.77
    assert result['entities']['identity']['1']=={'id':'player'}
    assert validate('gameplay-checkpoint',result['save'])['valid']
    edit=deepcopy(result['save'])
    edit['state']['completed']=['unregistered']
    with pytest.raises(OpError,match='mission sequence'):
        restore(c['scene'],edit)


def test_combat_defense_clip_window_and_interruption():
    normal=gameplay_actions.actions(ACTION)
    guarded=gameplay_actions.actions({**ACTION,'timeline':[{'action':'swing','ticks':18,
                                                           'defense':{'training_target':'block'}}]})
    dodged=gameplay_actions.actions({**ACTION,'timeline':[{'action':'swing','ticks':18,
                                                          'defense':{'training_target':'dodge'}}]})
    interrupted=gameplay_actions.actions({**ACTION,'timeline':[{'action':'swing','ticks':2},{'interrupt':True,'ticks':22}]})
    assert [r['health']['training_target'] for r in (normal,guarded,dodged,interrupted)]==[88,97,100,100]
    assert [e['name'] for e in normal['events'] if e['kind']=='clip_event']==['hit_start','hit_end']
    assert len([e for e in normal['events'] if e['kind']=='stagger'])==1
    assert [e['kind'] for e in interrupted['events']]==['action_start','interrupt']
    frame=run_example('stage6.motion')['outputs']['result']
    assert frame['events']==[{'layer':'base','name':'contact'}] and 'tool' in frame['sockets']
    stance={'name':'stance','duration_s':.4,'tracks':{}}
    planted=gameplay_actions.motion({'skeleton':build_character({})['skeleton'],'clip':stance,'time_s':.2,'grounded':True,
        'terrain':{'base':{'type':'plane','z':0}},'feet':[{'thigh':'thigh_L','shin':'shin_L','foot':'foot_L'}],
        'layers':[{'clip':stance,'mask':'upper_body','weight':.4}],'sockets':[{'name':'tool','joint':'hand_R'}]})
    assert planted['contacts'][0]['reached'] and planted['contacts'][0]['error_m']<.001
    assert 'tool' in planted['sockets']


def test_advanced_tire_load_conservation_impact_and_lane_yield():
    data={'inputs':[{'ticks':100,'throttle':1.,'steer':.20},{'ticks':45,'brake':1.,'grip':.48}]}
    result=driving_reference.simulate(data)
    assert result==driving_reference.simulate(data)
    rear_at_rest=1400*9.81*1.15/2.6
    during=result['samples'][0]['contact']
    assert during['axle_load_n'][1]>rear_at_rest
    for sample in result['samples']:
        report=sample['contact']
        assert sum(report['axle_load_n'])==pytest.approx(1400*9.81)
        assert all(math.hypot(x,y)<=s*sample['grip']+1e-8 for x,y,s in zip(report['long_force_n'],
                   report['lateral_force_n'],report['axle_load_n']))
    stopped=driving_reference.simulate({'inputs':[{'ticks':240,'throttle':1}],
                                        'obstacles':[{'min':[3,-2,0],'max':[3.4,2,2]}]})
    assert stopped['state']['x']<=2.2 and stopped['damage']>0 and stopped['collision_events']
    passing=driving_reference.driving_plan(DRIVING)
    blocked=driving_reference.driving_plan({**DRIVING,'traffic':[*DRIVING['traffic'],{'lane':1,'offset_m':-2}]})
    assert passing['decision']['mode']=='request_pass' and blocked['decision']['mode']=='yield'
    assert passing['line'][-1]['target_mps']==0


def test_quality_and_native_status_never_imply_playtest():
    c=functional_assets.compile_scene(SCENE)
    i=gameplay_acceptance.inspect({'compiled':c,'timeline':[],'mechanisms':['console'],'animation':['press']})
    assert i['status']=='repair-required' and 'objectives' in i['missing']
    assert i['experience']=='pending human playtest'
    unity=gameplay_acceptance.native_gameplay({'engine':'unity','features':['npc'],'editor_version':'6000.0.25f1'})
    assert unity['status']=='blocked' and unity['maturity']=='L1'
    assert 'com.unity.ai.navigation' in unity['routes']['npc']['missing']
