"""Small parameterized inputs for Stage 7 operation discovery and recipes."""
from __future__ import annotations

import math

from .characters import build
from .gameplay_examples import COMPILE
from .rig import qaxis

CHARACTER={'name':'sectional_prototype','height_m':1.78,'build':1.0,'rest_pose':'A','a_pose_deg':38}
ORIGIN={'source':'Original analytic engineering fixture','rights':'approved','license':'repository license'}
REFERENCE={'id':'sectional_character','references':[{'id':'author_spec','purpose':'technical','category':'character','provenance':ORIGIN,
       'views':[{'id':'front','projection':'orthographic','orientation':'front','size_px':[100,200]},
                {'id':'side','projection':'orthographic','orientation':'side','size_px':[100,200]}]}],
      'observations':[{'reference':'author_spec','view':'front','category':'shoulder_hip','basis':'image_measurement','visibility':'visible',
                      'feature':'shoulder_span','points_px':[[27,51],[73,51]],'confidence':1.,
                      'description':'Authored measurement endpoints in the synthetic frontal fixture.'},
                      {'reference':'author_spec','view':'side','category':'silhouette','basis':'model_observation','visibility':'partial',
                       'feature':'side_silhouette','confidence':.7,'description':'Pelvis and knees are distinct in profile.'}],
      'uncertainties':['The drawing has no real-world scale and does not establish unseen anatomy.']}
MAT={'regions':[{'id':'skin','kind':'skin','texture_period_m':.081},
                {'id':'vest','kind':'fabric','texture_period_m':.15,'parameters':{'base_color':'#335b61'}}]}
TETRA={'positions':[[0,0,0],[.18,0,0],[0,.19,0],[0,0,.23]],
       'faces':[[0,2,1],[0,1,3],[1,2,3],[2,0,3]]}


def poses(character):
    skeleton=character['skeleton']
    constraints={j['name']:j.get('constraint',{}) for j in skeleton['joints']}
    r=lambda axis,deg:{'r':qaxis(axis,math.radians(deg))}
    arm={'upperarm_L':r([0,0,1],-20),'forearm_L':r(constraints['forearm_L']['axis'],108),'hand_L':r([0,1,0],26)}
    legs={'thigh_L':r([1,0,0],-32),'shin_L':r([1,0,0],82),'foot_L':r([1,0,0],-14)}
    return [{'id':'shoulder-elbow-wrist','pose':arm},{'id':'hip-knee','pose':legs},
            {'id':'combined','pose':{**arm,**legs}}]


def authored_clip(character):
    joints={j['name']:j for j in character['skeleton']['joints']}
    q=lambda a,d:qaxis(a,math.radians(d))
    h=character['spec']['height_m']
    hip=joints['hips']['head']
    root=[[0,0,0],[0,-.027,0],[0,-.069,0],[0,-.116,0],[0,-.15,0]]
    t=[0,.25,.5,.75,1.]
    return {'name':'authored-service-step','duration_s':1.,'root_motion':True,'root_joint':'root','loop':False,
            'events':[{'t':.25,'name':'foot_contact'},{'t':.64,'name':'press'}],
            'tracks':{'root':{'t':{'times':t,'values':root}},
                      'hips':{'t':{'times':t,'values':[[0,0,hip[2]-.02*h] for _ in t]}},
                      'thigh_L':{'r':{'times':t,'values':[q([1,0,0],i) for i in (-8,-4,-1,-8,-12)]}},
                      'shin_L':{'r':{'times':t,'values':[q([1,0,0],i) for i in (16,15,16,19,26)]}}}}


BASE=build(CHARACTER)
J=[j['name'] for j in BASE['skeleton']['joints'] if j['name'] not in ('root','clavicle_L','clavicle_R')]
REF={'id':'ref','op':'stage7.reference','args':{'spec':REFERENCE}}
BODY={'id':'body','op':'stage7.body','args':{'spec':{'character':CHARACTER}}}
SURF={'id':'surf','op':'stage7.surface','args':{'spec':{'cage':'$body.cage','levels':1}}}
SKIN={'id':'skin','op':'stage7.weights','args':{'spec':{'mesh':'$surf.mesh','skeleton':'$body.character.skeleton','allowed_joints':J,'mirror':True}}}
GARMENT={'id':'garment','op':'stage7.garment','args':{'spec':{'body':'$skin.mesh','skeleton':'$body.character.skeleton',
          'regions':['torso'],'material_region':'vest'}}}
MATERIAL={'id':'material','op':'stage7.materials','args':{'spec':MAT}}
MOTION={'source':BASE['skeleton'],'target':build({**CHARACTER,'height_m':1.91,'build':1.08})['skeleton'],
        'clip':authored_clip(BASE),'origin':'authored','trim_s':[.04,.96],
        'contacts':[{'chain':['thigh_L','shin_L','foot_L'],'window_s':[.14,.52],'blend_s':.05}]}
SMALL_MESH={'positions':TETRA['positions'],'indices':[i for f in TETRA['faces'] for i in f]}
EXAMPLES={
    'stage7.reference':{'args':REF['args']},
    'stage7.route':{'setup':[REF],'args':{'spec':{'reference':'$ref','quality':'prototype','engine':'threejs',
                                                 'features':[{'id':'body','method':'procedural'}]}}},
    'stage7.body':{'args':BODY['args']},
    'stage7.surface':{'args':{'spec':{'cage':TETRA,'levels':1,'volume_preservation':.3}}},
    'stage7.weights':{'setup':[BODY,SURF],'args':SKIN['args']},
    'stage7.transfer':{'setup':[BODY,SURF,SKIN],'args':{'spec':{'source':'$skin.mesh','target':'$surf.mesh','skeleton':'$body.character.skeleton'}}},
    'stage7.deform':{'setup':[BODY,SURF,SKIN],'args':{'spec':{'mesh':'$skin.mesh','skeleton':'$body.character.skeleton',
                                                          'poses':poses(BASE)[:1]}}},
    'stage7.face':{'args':{'spec':{'mesh':SMALL_MESH,'landmarks':{'chin':0,'lip_top':3,'lip_bottom':0},
                                     'lip_pair':['lip_top','lip_bottom'],
                                     'jaw':{'pivot_m':[0,.06,.04],'degrees':10,'weights':{'0':1}}}}},
    'stage7.garment':{'setup':[BODY,SURF,SKIN],'args':GARMENT['args']},
    'stage7.materials':{'args':MATERIAL['args']},
    'stage7.motion':{'args':{'spec':MOTION}},
    'stage7.secondary':{'args':{'spec':{'targets_deg':[0,8,15,0,-14,0,0],'limit_deg':24}}},
    'stage7.gameplay':{'setup':[COMPILE],'args':{'spec':{'compiled':'$level','clip':authored_clip(BASE),'interval_s':[.60,.70],'cue':'press'}}},
    'stage7.asset':{'setup':[BODY,SURF,SKIN,GARMENT,MATERIAL],
                    'args':{'spec':{'character':'$body.character','body':'$skin.mesh','materials':'$material',
                                    'parts':[{'mesh':'$garment.mesh','slot':'vest'}]}}},
    'stage7.inspect':{'setup':[REF,BODY,SURF,MATERIAL],'args':{'spec':{'reference':'$ref','geometry':'$surf.geometry','materials':'$material'}}},
    'stage7.native_character':{'args':{'spec':{'engine':'unreal','features':['skeletal','retarget'],'editor_version':'5.8.1','packages':['IKRig']}}},
}
