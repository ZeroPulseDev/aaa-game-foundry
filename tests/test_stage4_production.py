"""Tier 1 checks for Stage 4 mesh construction, motion and gameplay references."""
import copy
import math

import pytest

from foundry.modeling.examples import run_example
from foundry.modeling.registry import OpError
from foundry.production.asset_execution import aperture_check, part
from foundry.production.character_production import bind_weights, import_clip, retarget_contacts
from foundry.production.native_packages import geometry
from foundry.production.playable_foundation import first_person, gameplay_events, npc_perception
from foundry.production.production_examples import EXAMPLES, LAYOUT, PART, SKELETON, embedded_clip
from foundry.production.schemas import validate


@pytest.mark.parametrize('name',EXAMPLES)
def test_stage4_operation_example_runs(name):
    assert run_example(name)['ok']


def test_beveled_aperture_and_recess_have_distinct_real_traversal():
    portal=part(PART)
    assert validate('manufactured-part-request',PART)['valid']
    assert geometry(portal['mesh'])['open_edges']==0
    report=aperture_check({'mesh':portal['mesh'],'min_m':[-.30,-.25],'max_m':[.30,.25]})
    assert report['status']=='clear'
    assert aperture_check({'mesh':portal['mesh'],'min_m':[-.45,-.32],'max_m':[.45,.32]})['status']=='blocked'
    recess=part({**PART,'opening':'recess','recess_m':.12})
    assert 'recess' in recess['features'] and recess['dimensions_m']==[1.2,1.1,.2]
    assert aperture_check({'mesh':recess['mesh'],'min_m':[-.1,-.1],'max_m':[.1,.1]})['status']=='blocked'


def test_continuous_stairs_and_tube_preserve_closed_dimensions():
    stair=part({'id':'stairs','kind':'stair','size_m':[1,1.8,.96],'steps':6,'regions':{'surface':'steel'}})
    assertions=geometry(stair['mesh'])
    assert assertions['dimensions_m']==pytest.approx([1,1.8,.96]) and not assertions['open_edges']
    with pytest.raises(OpError,match='tread/riser'):
        part({'id':'stairs','kind':'stair','size_m':[1,1.8,1.5],'steps':6,'regions':{'surface':'steel'}})
    tube=part({'id':'pipe','kind':'tube','path_m':[[0,0,0],[0,.4,0],[.3,.6,0]],'radius_m':.015,'regions':{'surface':'steel'}})
    assert tube['features']==['swept-route'] and geometry(tube['mesh'])['open_edges']==0


def test_weighting_limits_clothing_to_approved_joints_and_checks_landmarks():
    result=bind_weights({'skeleton':SKELETON,'positions':[[0,0,.6],[.1,0,1.8]],'allowed_joints':['tip'],
        'landmarks':[{'id':'kneecap','joint':'tip','position':[0,0,1.2],'tolerance_m':.02}]})
    assert result['validation']['valid']
    assert result['mesh']['joints']==[[1],[1]] and result['mesh']['weights']==[[1.],[1.]]
    assert result['landmarks']['kneecap']['within_tolerance']


def test_gltf_import_converts_axes_and_retarget_checks_contact_drift():
    report=import_clip({'gltf':embedded_clip(),'skeleton':SKELETON})
    assert report['validation']['valid']
    assert report['clip']['tracks']['root']['t']['values'][-1]==pytest.approx([0,.4,0])
    result=retarget_contacts({'source':SKELETON,'target':SKELETON,'clip':report['clip'],'mapping':{'root':'root','tip':'tip'},
                              'contacts':[{'joint':'tip','start_s':0,'end_s':1,'tolerance_m':.08}],
                              'facial_channels':{'blink':.7}})
    assert result['contacts'][0]['max_drift_m']==pytest.approx(.4) and not result['contacts'][0]['within_tolerance']
    assert result['facial_contract']=={'blink':.7}
    bad=copy.deepcopy(embedded_clip());bad['animations'][0]['channels'][0]['target']['path']='scale'
    with pytest.raises(OpError,match='supports sampled'):
        import_clip({'gltf':bad,'skeleton':SKELETON})


def test_first_person_obeys_collision_facing_one_shot_and_reset():
    spec={'layout':LAYOUT,'timeline':[{'interact':True},{'forward':1,'frames':58},{'interact':True},{'interact':True},{'reset':True}]}
    assert validate('first-person-reference-job',spec)['valid']
    result=first_person(spec)
    assert [s['objective'] for s in result['history']]==[0,0,1,1,0]
    assert result['state']['x']==.5 and not result['state']['active']
    wall=first_person({'layout':{'level_grid':['.#.'],'spawn':[0,0],'objective_cell':[2,0]},
                      'timeline':[{'forward':1,'frames':80},{'interact':True}]})
    assert wall['state']['x']<=.81 and not wall['state']['active']
    turned=first_person({'layout':LAYOUT,'timeline':[{'forward':1,'frames':58},{'look_x':math.pi/4,'frames':4},{'interact':True}]})
    assert not turned['state']['active']


def test_reference_event_ledger_and_npc_sight():
    events=[{'id':'p','kind':'pickup','target':'seal'},{'id':'e','kind':'equip','target':'seal','slot':'hand'},
            {'id':'h','kind':'hit','target':'player','damage':10},{'id':'c','kind':'contact','target':'foot'},
            {'id':'m','kind':'objective','target':'beacon'}]
    first=gameplay_events({'events':events})
    repeated=gameplay_events({'events':events,'state':first['state']})
    assert repeated['state']==first['state'] and repeated['duplicates']==[e['id'] for e in events]
    assert first['reactions'][0]['health']==90 and first['contacts'][0]['landmark']=='foot'
    assert first['state']['equipment']['hand']=='seal' and first['state']['objectives']['beacon']==1
    original={'layout':LAYOUT,'observer':[.5,.5],'target':[2.5,.5]}
    sight=npc_perception(original)
    assert sight['visible'] and sight['state']['mode']=='alert'
    lost=npc_perception({**original,'yaw':math.pi,'state':sight['state'],'dt':.8})
    assert not lost['visible'] and lost['state']['mode']=='investigate'
    assert npc_perception({**original,'layout':{'level_grid':['.#.'],'spawn':[0,0],'objective_cell':[2,0]}})['state']['mode']=='patrol'
