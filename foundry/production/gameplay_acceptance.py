"""Evidence-backed gameplay checks and explicit native engine handoff."""
from __future__ import annotations

from .gameplay_simulation import initial, restore, simulate
from .intelligence_common import checked_receipt, intel, key, receipt, require, rows
from .native_engines import _at_least, catalog


@intel('inspect','Check mechanics, gameplay events, movement, objective reachability, HUD and state recovery.',
       '{status,checks,missing,runtime,experience,sha256}', ['executes the supplied input instead of trusting a claimed result',
        'offline evidence and experiential acceptance stay separate'],namespace='stage6',lane='G')
def inspect(spec):
    compiled=checked_receipt(spec.get('compiled'),'compiled-gameplay-scene')
    scene=compiled['scene']
    run=simulate({'compiled':compiled,'timeline':spec['timeline']})
    events=[e for seg in run['history'] for e in seg['events']]
    activated={e['object'] for e in events if e['kind']=='activated'}
    completed=set(run['state']['completed'])
    needed=set(rows(spec.get('mechanisms',[]),'required mechanisms',32))
    require(needed<={o['id'] for o in scene['objects']},'inspection refers to an undeclared mechanic')
    travel=set(rows(spec.get('travel',[]),'required end stops',32))
    require(travel<={o['id'] for o in scene['objects'] if 'motion' in o},'inspection refers to a nonexistent end stop')
    animation=set(rows(spec.get('animation',[]),'required animation events',24))
    checks={
        'mechanics':needed<=activated,
        'collision_and_travel':not run['collision_faults'] and travel<={e['object'] for e in events if e['kind']=='travel_end'},
        'movement':any(seg['state']['player']['pos']!=scene['spawn'] for seg in run['history']),
        'animation':animation<={e.get('name') for e in events if e['kind']=='animation'},
        'objectives':completed=={m['id'] for m in scene['missions']},
        'hud':bool(run['widgets']['widgets']) and not run['widgets']['unresolved'],
        'persistence':restore(scene,run['save'])==run['state'],
    }
    reset=simulate({'compiled':compiled,'restore':run['save'],'timeline':[{'control':{'reset':True}}]})['state']
    baseline=initial(scene)
    checks['reset']=all(reset[k]==baseline[k] for k in ('player','inventory','objects','npc','completed','checkpoint'))
    missing=[k for k,v in checks.items() if not v]
    return receipt('gameplay-inspection',{'status':'repair-required' if missing else 'technical-review-ready',
                   'checks':checks,'missing':missing,'runtime':'separate engine or browser capture required',
                   'experience':'pending human playtest'})


NATIVE={
    'unreal': {
        'character':{'api':'UCharacterMovementComponent','packages':['EnhancedInput']},
        'actions':{'api':'Gameplay Ability System and Animation Montages','packages':['GameplayAbilities']},
        'vehicle':{'api':'UChaosVehicleMovementComponent','packages':['ChaosVehiclesPlugin']},
        'npc':{'api':'Navigation System, Behavior Tree or StateTree','packages':[]},
        'mechanisms':{'api':'Physics Constraint or swept Movement Component','packages':[]}},
    'unity':{
        'character':{'api':'CharacterController, Physics queries and Cinemachine','packages':['com.unity.inputsystem','com.unity.cinemachine']},
        'actions':{'api':'Animator and Animation Rigging','packages':['com.unity.animation.rigging']},
        'vehicle':{'api':'Rigidbody, WheelCollider and driving controls','packages':['com.unity.inputsystem']},
        'npc':{'api':'NavMeshAgent or authored behavior component','packages':['com.unity.ai.navigation']},
        'mechanisms':{'api':'Rigidbody, Collider and ConfigurableJoint','packages':[]}},
}


@intel('native_gameplay','Map verified reference mechanics to version-aware native API and dependency routes.',
       '{engine,maturity,status,routes,blockers,sha256}', ['dependency presence only qualifies project preparation',
        'native build, collision, animation, packaging and playtest require isolated evidence'],namespace='stage6',lane='G')
def native_gameplay(spec):
    engine=spec.get('engine')
    require(engine in NATIVE,'select Unity or Unreal')
    packages=rows(spec.get('packages',[]),'project packages',64)
    require(all(isinstance(p,str) and p for p in packages),'package names must be strings')
    asked=rows(spec.get('features',list(NATIVE[engine])),'native gameplay routes',5)
    require(asked and len(set(asked))==len(asked),'provide distinct native gameplay routes')
    minimum=catalog()['providers'][engine]['editor_min']
    blockers=[] if _at_least(spec.get('editor_version'),minimum) else ['compatible editor version unavailable']
    routes={}
    for name in asked:
        key(name,'native route')
        require(name in NATIVE[engine],'unsupported native gameplay route')
        data=NATIVE[engine][name]
        missing=[p for p in data['packages'] if p not in packages]
        routes[name]={**data,'missing':missing,'native_evidence':'pending'}
        blockers.extend(f'{name}: missing {p}' for p in missing)
    return receipt('native-gameplay-preflight',{'engine':engine,'maturity':'L1',
        'status':'blocked' if blockers else 'configured-offline','routes':routes,'blockers':blockers,
        'coordinate_note':'reuse native.asset_transform for dimensions, directions and handedness',
        'required_evidence':['isolated editor build','functional input and physical collision','animation and save roundtrip','native playtest']})
