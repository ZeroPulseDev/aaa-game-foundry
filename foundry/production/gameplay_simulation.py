"""Integrated fixed-step gameplay reference shared with the Three.js fixture."""
from __future__ import annotations

from copy import deepcopy
import math

from . import locomotion as locomotion
from .functional_assets import AXES, BUTTONS, displacement, inside, open_cell, overlaps, swept, vector
from .gameplay import World, hud_bind, resolve_input, save_roundtrip
from .intelligence_common import checked_receipt, intel, integer, mapping, require, rows
from .reference_intelligence import finite

DT=1/60
CAMERA={**locomotion.CAMERA_DEFAULTS,'distance':2.9,'pivot_height':1.3,'shoulder':0.}
PLAYER=locomotion.params_with_defaults({'radius':.23,'height':1.65,'run_speed':2.55,'strafe':True})


def pawn(position,yaw):
    return {**locomotion.new_state(position,yaw),'gait':'idle'}


def initial(scene):
    yaw=scene['camera_yaw']; npc=scene.get('npc')
    return {'tick':0,'player':pawn(scene['spawn'],yaw),'crouch':False,
            'camera':{'yaw':yaw,'pitch':.17,'dist':CAMERA['distance']},'view':'first',
            'held':{k:False for k in BUTTONS},'inventory':{},'equipment':{},'completed':[],
            'checkpoint':None,
            'objects':{o['id']:{'progress':0.,'target':0,'active':False,'spent':False,'hp':o.get('durability',0)}
                       for o in scene['objects']},
            'npc':{'pawn':pawn([*npc['route'][0],0],0),'index':1,'mode':'patrol','until':0,'goal':None} if npc else None}


def current_boxes(scene,state):
    boxes=list(scene['static_boxes'])
    for obj in scene['objects']:
        value=state['objects'][obj['id']]
        if 'collider' in obj and not (obj['kind']=='destructible' and value['hp']==0):
            delta=[p*value['progress'] for p in obj.get('motion',{}).get('delta_m',[0,0,0])]
            boxes.append({'id':obj['id'],**displacement(obj['collider'],delta)})
    return boxes


def contact_box(p,height):
    r=PLAYER['radius']
    return {'min':[p[0]-r,p[1]-r,p[2]],'max':[p[0]+r,p[1]+r,p[2]+height]}


def geometry_fault(scene,state):
    x,y,z=state['player']['pos']
    if not open_cell(scene['grid'],[x,y]):
        return 'outside-walkable-grid'
    ceiling=z+(1.05 if state['crouch'] else PLAYER['height'])
    for b in current_boxes(scene,state):
        if b['max'][2]<=z+1e-6 or b['min'][2]>=ceiling-1e-6:
            continue
        dx=x-max(b['min'][0],min(x,b['max'][0]))
        dy=y-max(b['min'][1],min(y,b['max'][1]))
        if dx*dx+dy*dy<(PLAYER['radius']-.00001)**2:
            return b['id']
    return None


def add_item(scene,state,item):
    count=state['inventory'].get(item,0)
    data=scene['items'][item]
    if count>=data['stack']:
        return False
    state['inventory'][item]=count+1
    if data.get('slot'):
        state['equipment'][data['slot']]=item
    return True


def mission(scene,state,obj,log):
    name=obj.get('mission')
    if name is None or name in state['completed']:
        return True
    row=next(r for r in scene['missions'] if r['id']==name)
    if not set(row.get('requires',[]))<=set(state['completed']):
        return False
    if row.get('reward') and not add_item(scene,state,row['reward']):
        return False
    state['completed'].append(name)
    if row.get('checkpoint'):
        state['checkpoint']=name
    log.append({'kind':'mission','object':obj['id'],'name':name})
    return True


def activate(scene,state,obj,log):
    name=obj['id']; kind=obj['kind']; value=state['objects'][name]
    if value['spent']:
        return
    if (obj.get('requires_item') and not state['inventory'].get(obj['requires_item'])) or (
            obj.get('requires_mission') and obj['requires_mission'] not in state['completed']):
        log.append({'kind':'denied','object':name})
        return
    # Inventory and objectives commit together if a reward cannot fit.
    inventory=state['inventory'].copy(); equipment=state['equipment'].copy()
    if kind in ('pickup','container') and not add_item(scene,state,obj['item']):
        log.append({'kind':'inventory_full','object':name})
        return
    if not mission(scene,state,obj,log):
        state['inventory']=inventory; state['equipment']=equipment
        log.append({'kind':'denied','object':name})
        return
    if obj.get('consume') and obj.get('requires_item'):
        item=obj['requires_item']; state['inventory'][item]-=1
        if not state['inventory'][item]:
            state['equipment']={k:v for k,v in state['equipment'].items() if v!=item}
    if kind=='destructible':
        value['hp']=max(0,value['hp']-int(obj.get('interaction_damage',10)))
        value['spent']=not value['hp']
    elif kind in ('pickup','container','trigger','machine') or obj.get('once'):
        value['spent']=True
        value['active']=True
    else:
        value['active']=not value['active']
    if 'motion' in obj:
        value['target']=1-value['target']
    if obj.get('drives'):
        driven=state['objects'][obj['drives']]
        driven['target']=1-driven['target']
    log.append({'kind':'activated','object':name,'name':obj.get('event',kind)})
    for channel in ('audio','animation'):
        if channel in obj:
            log.append({'kind':channel,'object':name,'name':obj[channel]})


def actuate(scene,state,height,log):
    p=state['player']['pos']
    for obj in scene['objects']:
        move=obj.get('motion'); row=state['objects'][obj['id']]
        if not move or row['target']==row['progress']:
            continue
        delta=move['delta_m']
        rate=move['speed_mps']*DT/math.sqrt(sum(v*v for v in delta))
        fraction=math.copysign(min(rate,abs(row['target']-row['progress'])),row['target']-row['progress'])
        distant=max(0.,min(1.,row['progress']+fraction))
        shift=[v*(distant-row['progress']) for v in delta]
        start=displacement(obj['collider'],[v*row['progress'] for v in delta]); stop=displacement(start,shift)
        rider=obj['kind'] in ('platform','lift') and state['player']['grounded'] and abs(p[2]-start['max'][2])<.025 and (
            all(a<=q<=b for a,q,b in zip(start['min'][:2],p[:2],start['max'][:2])))
        others=[b for b in current_boxes(scene,state) if b['id']!=obj['id']]
        carried=[a+b for a,b in zip(p,shift)]
        if any(overlaps(swept(start,stop),b) for b in others) or (
                rider and any(overlaps(contact_box(carried,height),b) for b in others)) or (
                not rider and overlaps(swept(start,stop),contact_box(p,height))):
            log.append({'kind':'obstructed','object':obj['id']})
            continue
        row['progress']=distant
        if rider:
            p[:]=carried
        if distant==row['target']:
            log.append({'kind':'travel_end','object':obj['id'],'name':'open' if distant else 'closed'})


def update_npc(scene,state,terrain,log):
    npc=scene.get('npc'); actor=state['npc']
    if not npc:
        return
    origin=actor['pawn']['pos']; target=state['player']['pos']
    dx,dy=target[0]-origin[0],target[1]-origin[1]
    distance=math.hypot(dx,dy)
    direction,_=locomotion.camera_basis(actor['pawn']['yaw'])
    eyes=[origin[0],origin[1],origin[2]+1.25]
    seen=distance<=npc['sight'] and direction[0]*dx+direction[1]*dy>=.42*distance and (
        locomotion._los(terrain,eyes,[target[0],target[1],target[2]+1.25]))
    heard=distance<=npc['hearing'] and any(e['kind']=='audio' for e in log)
    if seen or heard:
        actor['goal']=target[:2]
        actor['until']=state['tick']+120
    rest=state['tick']%npc['period_ticks']>=npc['period_ticks']-npc['rest_ticks']
    mode='alert' if seen else 'investigate' if state['tick']<actor['until'] else 'idle' if rest else 'patrol'
    if mode!=actor['mode']:
        log.append({'kind':'npc','object':'npc','name':mode})
    actor['mode']=mode
    route=npc['route']
    goal=route[actor['index']] if mode in ('patrol','idle') else actor['goal']
    if mode=='patrol' and math.dist(origin[:2],goal)<.13:
        actor['index']=(actor['index']+1)%len(route)
        goal=route[actor['index']]
    d=math.dist(origin[:2],goal)
    yaw=math.atan2(goal[0]-origin[0],origin[1]-goal[1])
    c={**PLAYER,'run_speed':npc['speed']}
    locomotion.controller_step(c,actor['pawn'],{'move':[0.,float(mode in ('patrol','investigate') and d>.13)]},terrain,DT,yaw)


def view(scene,state):
    pose=state['player']; completed=set(state['completed'])
    objective=next((m['label'] for m in scene['missions'] if m['id'] not in completed and
                    set(m.get('requires',[]))<=completed),'Service complete')
    return {'objective':objective,'count':len(completed),'total':len(scene['missions']),
            'stance':'Crouched' if state['crouch'] else pose['gait'].capitalize(),
            'npc':state['npc']['mode'] if state['npc'] else 'offline',
            'items':sum(state['inventory'].values()),'complete':len(completed)==len(scene['missions']),
            'checkpoint':state['checkpoint']}


def entities(scene,state):
    """Project the authoritative gameplay snapshot into existing ECS component channels."""
    world=World()
    player=state['player']
    world.spawn(identity={'id':'player'},transform={'position':player['pos'],'yaw':player['yaw']},
                velocity={'mps':player['vel']},inventory=state['inventory'],equipment=state['equipment'])
    for o in scene['objects']:
        s=state['objects'][o['id']]
        offset=o.get('motion',{}).get('delta_m',[0,0,0])
        world.spawn(identity={'id':o['id']},transform={'position':[a+b*s['progress'] for a,b in zip(o['position'],offset)]},
                    mechanism=s)
    if state['npc']:
        npc=state['npc']
        world.spawn(identity={'id':'npc'},transform={'position':npc['pawn']['pos'],'yaw':npc['pawn']['yaw']},
                    ai={'mode':npc['mode'],'route_index':npc['index']})
    return world.snapshot()


def tick(scene,state,control):
    if control.get('reset') and not state['held']['reset']:
        replacement=initial(scene); replacement['held']['reset']=True; state.clear(); state.update(replacement)
        return [{'kind':'reset','object':'scene'}]
    state['tick']+=1
    p=state['player']['pos']; held=state['held']; log=[]
    if control.get('camera') and not held['camera']:
        state['view']='third' if state['view']=='first' else 'first'
    yaw=state['camera']['yaw']+control.get('turn',0)*DT*2.2
    yaw=locomotion._wrap(yaw); state['camera']['yaw']=yaw
    height=1.05 if control.get('crouch') else PLAYER['height']
    boxes=current_boxes(scene,state)
    if state['crouch'] and height>1.05 and any(
            overlaps(contact_box(p,height),b) and not overlaps(contact_box(p,1.05),b) for b in boxes):
        height=1.05
    state['crouch']=height==1.05
    terrain={'base':scene['base'],'boxes':boxes}
    config={**PLAYER,'height':height,'walk_speed':1.15}
    gait=state['player']['gait']
    motion=locomotion.controller_step(config,state['player'],{'move':[control.get('strafe',0),control.get('forward',0)],
        'jump':bool(control.get('jump') and not state['crouch']),'walk':state['crouch'],
        'sprint':bool(control.get('sprint') and not state['crouch'])},terrain,DT,yaw)
    log.extend({'kind':'movement','object':'player','name':x} for x in motion)
    p=state['player']['pos']
    if gait!=state['player']['gait']:
        log.append({'kind':'animation','object':'player','name':state['player']['gait']})
    candidates=[{'id':o['id'],'position':o['focus'],'radius':o['range'],'max_height_diff':2.0}
                for o in scene['objects'] if 'sensor' not in o and not o.get('remote_only') and not state['objects'][o['id']]['spent']]
    if control.get('interact') and not held['interact']:
        target=locomotion.interaction(p,yaw,candidates,terrain,height-.12)['available']
        if target:
            activate(scene,state,next(o for o in scene['objects'] if target['id']==o['id']),log)
    for obj in scene['objects']:
        if 'sensor' in obj and inside(p,obj['sensor']):
            activate(scene,state,obj,log)
    actuate(scene,state,height,log)
    terrain['boxes']=current_boxes(scene,state)
    update_npc(scene,state,terrain,log)
    if state['view']=='third':
        locomotion.orbit_camera_step(CAMERA,state['camera'],[p[0],p[1],p[2]+height-PLAYER['height']],[0,0],terrain,DT)
    state['held']={k:bool(control.get(k)) for k in BUTTONS}
    return log


def save(scene,state):
    require(save_roundtrip(state,1,('player','inventory','equipment','objects','completed'))['ok'],'state does not roundtrip')
    return {'schema':'aaa-foundry/gameplay-checkpoint/1','scene':scene['id'],'revision':scene.get('revision',1),'state':deepcopy(state)}


def restore(scene,data):
    require(data.get('schema')=='aaa-foundry/gameplay-checkpoint/1' and data.get('scene')==scene['id'] and
            data.get('revision')==scene.get('revision',1),'checkpoint belongs to another scene or revision')
    state=mapping(data.get('state'),'saved state'); ref=initial(scene)
    def same_shape(value,template):
        if type(template) is dict:
            return type(value) is dict and value.keys()==template.keys() and all(same_shape(value[k],v) for k,v in template.items())
        if type(template) is list:
            return type(value) is list and len(value)==len(template) and all(same_shape(a,b) for a,b in zip(value,template))
        if type(template) in (float,int):
            return type(value) in (int,float) and math.isfinite(value)
        return type(value) is type(template)
    require(state.keys()==ref.keys() and all(same_shape(state[k],ref[k]) for k in
            ('tick','player','crouch','camera','view','held','objects')),'malformed checkpoint state')
    integer(state['tick'],'saved tick',0,20_000_000)
    def pawn_valid(value):
        return open_cell(scene['grid'],value['pos']) and abs(value['pos'][2])<=128 and (
            abs(value['yaw'])<=math.pi and max(abs(v) for v in value['vel'])<=128 and value['t']>=0)
    require(pawn_valid(state['player']) and state['view'] in ('first','third'),'invalid player checkpoint')
    require(abs(state['camera']['yaw'])<=math.pi and abs(state['camera']['pitch'])<=1.31 and
            CAMERA['min_distance']<=state['camera']['dist']<=CAMERA['distance'],'invalid camera checkpoint')
    for obj in scene['objects']:
        o=state['objects'][obj['id']]
        finite(o['progress'],'saved travel')
        integer(o['target'],'saved travel target',0,1)
        integer(o['hp'],'saved durability',0,obj.get('durability',0))
    items=mapping(state['inventory'],'saved inventory')
    for name,count in items.items():
        require(name in scene['items'],'unknown saved item')
        integer(count,'saved count',0,scene['items'][name]['stack'])
    require(all(slot in scene.get('slots',[]) and items.get(item,0)>0 and scene['items'][item].get('slot')==slot
                for slot,item in mapping(state['equipment'],'saved equipment').items()),'invalid saved equipment')
    completed=rows(state['completed'],'saved missions',len(scene['missions']))
    mission_data={m['id']:m for m in scene['missions']}
    prior=set()
    for name in completed:
        require(name in mission_data and name not in prior and set(mission_data[name].get('requires',[]))<=prior,
                'invalid saved mission sequence')
        prior.add(name)
    require(state['checkpoint'] is None or (state['checkpoint'] in prior and mission_data[state['checkpoint']].get('checkpoint')),
            'invalid saved checkpoint trigger')
    if ref['npc']:
        npc=mapping(state['npc'],'saved NPC')
        require(npc.keys()==ref['npc'].keys() and same_shape(npc['pawn'],ref['npc']['pawn']) and pawn_valid(npc['pawn']) and
                npc['mode'] in ('alert','investigate','patrol','idle'),'invalid saved NPC')
        integer(npc['index'],'NPC route index',0,len(scene['npc']['route'])-1)
        integer(npc['until'],'NPC expiry',0,20_000_120)
        if npc['goal'] is not None: vector(npc['goal'],'saved NPC goal',2)
    else:
        require(state['npc'] is None,'unexpected NPC in checkpoint')
    return deepcopy(state)


@intel('simulate','Run a validated fixed-step interactive scene with actual input, motion, mission state and typed events.',
       '{state,hud,widgets,entities,history,save,scope}', ['uses existing character motor, camera, input and HUD contracts',
        'save and restore keep mission, equipment, mechanisms and NPC state'],namespace='stage6',lane='G')
def simulate(spec):
    scene=checked_receipt(spec.get('compiled'),'compiled-gameplay-scene')['scene']
    state=restore(scene,spec['restore']) if 'restore' in spec else initial(scene)
    history=[]
    collisions=[]
    remaining=12000
    for segment in rows(spec.get('timeline',[]),'input segments',128):
        control=resolve_input(scene['input_map'],'play',segment['keys']) if 'keys' in segment else mapping(segment.get('control',{}),'control')
        require(control.keys()<=set(AXES+BUTTONS),'unknown input action')
        require(all(type(control.get(k,False)) is bool for k in BUTTONS),'button input requires boolean')
        for k in AXES: finite(control.get(k,0),k,-1,1)
        events=[]
        count=integer(segment.get('ticks',1),'segment ticks',1,360)
        remaining-=count
        require(remaining>=0,'simulation budget exceeded; resume in a separate checkpoint job')
        for _ in range(count):
            events.extend({'tick':state['tick'],**event} for event in tick(scene,state,control))
            fault=geometry_fault(scene,state)
            if fault is not None and len(collisions)<16:
                collisions.append({'tick':state['tick'],'collider':fault})
        history.append({'state':deepcopy(state),'events':events,'hud':view(scene,state)})
    hud=view(scene,state)
    return {'state':state,'history':history,'hud':hud,'widgets':hud_bind(scene.get('hud',[]),hud),
            'entities':entities(scene,state),'collision_faults':collisions,'save':save(scene,state),
            'scope':'deterministic engineering reference; experience and native acceptance separate'}
