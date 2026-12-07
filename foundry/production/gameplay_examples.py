"""Small runnable registry examples for the Stage 6 contracts."""
from .fixtures import ROADS
from .production_examples import BASE, GOOD, SKELETON, embedded_clip

MAPPING={
    'forward':('KeyW','axis'),'strafe':('KeyD','axis'),'turn':('ArrowRight','axis'),
    'jump':('Space','button'),'sprint':('ShiftLeft','button'),'crouch':('ControlLeft','button'),
    'interact':('KeyE','button'),'reset':('KeyR','button'),'camera':('KeyV','button'),
}
SCENE={'schema':'aaa-foundry/gameplay-scene/1','id':'short_scene','grid':['#####','#...#','#####'],
       'spawn':[1.5,1.5,0],'camera_yaw':1.55,
       'missions':[{'id':'authorize','label':'Authorize power','checkpoint':True}],
       'objects':[{'id':'console','kind':'button','position':[2.0,1.5,.9],'mission':'authorize','animation':'press'}],
       'input_map':{'actions':{a:{'type':typ} for a,(_,typ) in MAPPING.items()},
                    'contexts':{'play':[{'action':a,'device':'keyboard','key':k,**({'scale':1} if typ=='axis' else {})}
                                       for a,(k,typ) in MAPPING.items()]}},
       'hud':[{'id':'objective','anchor':'top_left','size':[480,30],'bind':'objective'}]}
COMPILE={'id':'level','op':'stage6.compile','args':{'spec':SCENE}}
CONTROL=[{'keys':{'keyboard:KeyE':1}}]
CLIP={'name':'test_swing','duration_s':.27,'loop':False,'tracks':{},
      'events':[{'t':.065,'name':'hit_start'},{'t':.16,'name':'hit_end'}]}
ACTION={
    'attacker':{'skeleton':SKELETON},
    'defenders':[{'id':'training_target','skeleton':SKELETON,'position':[0,-.25,0],
                  'hurtboxes':[{'joint':'tip','radius':.17}]}],
    'actions':{'swing':{'clip':CLIP,'damage':12,'hitboxes':[{'joint':'tip','radius':.2}]}},
    'timeline':[{'action':'swing','ticks':18}],
}
DRIVING={'network':ROADS,'start':'a','goal':'c','lane':0,'lane_count':2,'speed_mps':11,
         'traffic':[{'lane':0,'offset_m':7},{'lane':1,'offset_m':45}]}
EXAMPLES={
    'stage6.compile':{'args':COMPILE['args']},
    'stage6.functional_asset':{'setup':BASE+[GOOD],
        'args':{'spec':{'package':'$good.package','component':'bolt','kind':'button','physics':{'mass_kg':.4},
                        'events':{'audio':'toggle','animation':'press'},'persistence':'checkpoint'}}},
    'stage6.simulate':{'setup':[COMPILE],'args':{'spec':{'compiled':'$level','timeline':CONTROL}}},
    'stage6.inspect':{'setup':[COMPILE],'args':{'spec':{'compiled':'$level','timeline':[{'control':{'forward':.8},'ticks':9},*CONTROL],
                                                      'mechanisms':['console'],'animation':['press']}}},
    'stage6.actions':{'args':{'spec':ACTION}},
    'stage6.motion':{'args':{'spec':{'skeleton':SKELETON,'import':{'gltf':embedded_clip(),'events':[{'t':.2,'name':'contact'}]},
                                    'time_s':.4,'sockets':[{'name':'tool','joint':'tip'}]}}},
    'stage6.vehicle':{'args':{'spec':{'inputs':[{'throttle':.8,'ticks':60},{'brake':.65,'grip':.6,'ticks':30}]}}},
    'stage6.driving_plan':{'args':{'spec':DRIVING}},
    'stage6.native_gameplay':{'args':{'spec':{'engine':'unreal','editor_version':'5.8.1','features':['character','mechanisms'],
                                             'packages':['EnhancedInput']}}},
}
