"""Tier 1 organic character operations and acceptance boundaries."""

from copy import deepcopy

import numpy as np
import pytest

from foundry.modeling.examples import run_example
from foundry.modeling.registry import OpError
from foundry.production.character_assembly import reference, route
from foundry.production.character_delivery import inspect, native_character
from foundry.production.character_motion import motion
from foundry.production.character_skin import deformation, transfer_weights, weights
from foundry.production.character_stage7_examples import CHARACTER, EXAMPLES, MOTION, ORIGIN, REFERENCE, TETRA, poses
from foundry.production.organic_character import body, surface
from foundry.production.schemas import validate


@pytest.mark.parametrize('name', EXAMPLES)
def test_registered_character_op_examples(name):
    report = run_example(name)
    assert report['ok'], report.get('error')


def test_reference_distinguishes_measured_inferred_occluded_and_unlicensed_inputs():
    source = deepcopy(REFERENCE)
    source['observations'].append(
        dict(source['observations'][0], basis='design_assumption', feature='unknown_back_depth',
             length_m=.20, visibility='occluded'))
    result = reference(source)
    assert validate('character-reference', result)['valid']
    measured, semantic, assumed = result['observations']
    assert measured['length_px'] == 46 and 'length_m' not in measured
    assert 'length_px' not in semantic and assumed['assumed_length_m'] == .20
    source['observations'][0]['visibility'] = 'occluded'
    with pytest.raises(OpError, match='visible endpoints'):
        reference(source)

    licensed = {'id':'boots','provenance':ORIGIN,'redistributable':False,'engines':['unreal'],'sha256':'0'*64}
    spec = {'reference':result,'quality':'frontier','engine':'unreal','licensed_assets':[licensed],
            'features':[{'id':'boots','method':'licensed','asset':'boots'},{'id':'body','method':'procedural'},
                        {'id':'face','method':'reconstruction'}]}
    assert route(spec)['blocked'] == ['body','face']
    assert route({**spec,'distribution':True})['blocked'] == ['body','boots','face']


def test_closed_subdivision_rejects_open_seams_and_off_edge_paths():
    result = surface({'cage':{**TETRA,'landmark_paths':{'edge':[1,2]}},'levels':1,'volume_preservation':.3})
    assert result['geometry']['watertight'] and result['geometry']['triangles'] == 24
    with pytest.raises(OpError, match='open seam'):
        surface({'cage':{**TETRA,'faces':TETRA['faces'][:-1]}})
    with pytest.raises(OpError, match='connected cage edges'):
        surface({'cage':{**TETRA,'landmark_paths':{'invalid':[1,1]}}})


def test_tapered_shape_pins_weight_caps_and_pose_correction():
    product = body({'character':CHARACTER})
    assert validate('organic-cage',product['cage'])['valid']
    mesh = surface({'cage':product['cage'],'levels':1})['mesh']
    character = product['character']
    skeleton = character['skeleton']
    names = [j['name'] for j in skeleton['joints']]
    vertex = max(range(len(mesh['positions'])),key=lambda i: mesh['positions'][i][0])
    base = {'skeleton':skeleton,'mesh':mesh,'mirror':True}
    bound = weights({**base,'pins':[{'vertex':vertex,'joint':'hand_L'}],
                     'barriers':[mesh['indices'][:2]],'max_influences':3})
    weighted = bound['mesh']
    assert bound['validation']['valid'] and bound['diagnostics']['barriers']==1
    assert {names[i]:w for i,w in zip(weighted['joints'][vertex],weighted['weights'][vertex]) if w}=={'hand_L':1.}
    for position, joints, values in zip(weighted['positions'],weighted['joints'],weighted['weights']):
        assert sum(w>0 for w in values)<=3
        assert sum(values)==pytest.approx(1.0)
        if position[0]>.028:
            assert not any(w and names[j].endswith('_R') for j,w in zip(joints,values))
    invalid = {**mesh,'positions':(np.asarray(mesh['positions'])+[2,0,0]).tolist()}
    with pytest.raises(OpError, match='transfer'):
        transfer_weights({'skeleton':skeleton,'source':weighted,'target':invalid})

    original = weights(base)['mesh']
    bend = deformation({'mesh':original,'skeleton':skeleton,'poses':poses(character)[-1:]})['poses'][0]
    assert bend['corrected']['edge_ratio_p05']>bend['linear']['edge_ratio_p05']
    assert bend['corrected']['collapsed_triangles']==0


def test_contact_metrics_keep_easing_drift_and_in_place_root_distinct():
    report = motion(MOTION)
    assert validate('character-motion-report',report)['valid']
    contact = report['contacts'][0]
    assert contact['after']['hold_anchor_error_m']<contact['before']['hold_anchor_error_m']
    assert contact['after']['drift_m']>contact['after']['hold_anchor_error_m']
    assert report['metrics']['root_delta_error_m']<1e-6
    in_place = motion({**MOTION,'root_mode':'none','contacts':[]})
    assert not in_place['clip']['root_motion'] and in_place['baseline_root_delta_m']==[0.,0.,0.]


def test_production_and_native_review_stay_open():
    report = inspect({'quality':'frontier','reference':True,'geometry':{'watertight':True,'components':1}})
    assert validate('character-inspection',report)['valid']
    assert report['status']=='repair-required' and report['artistic_acceptance']=='pending'
    assert report['pillars']['skinning']=='review'
    unreal = native_character({'engine':'unreal','features':['retarget'],'editor_version':'5.8.1','packages':['IKRig']})
    unity = native_character({'engine':'unity','features':['control']})
    assert unreal['status']=='configured-offline' and unity['status']=='blocked'
    assert unreal['maturity']==unity['maturity']=='L1'
