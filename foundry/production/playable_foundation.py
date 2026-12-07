"""Small first-person and gameplay reference operations used by isolated fixtures."""
from __future__ import annotations

import math

from .intelligence_common import intel, integer, key, mapping, require, rows
from .reference_intelligence import finite


def hall_config(raw):
    grid=rows(raw.get('level_grid'),'layout rows',64)
    require(grid and all(isinstance(r,str) and 1<=len(r)==len(grid[0])<=64 and set(r)<={'.','#'} for r in grid),
            'first-person grid requires equal-length rows of . and #')
    def cell(k):
        xy=rows(raw.get(k),'layout cell',2)
        require(len(xy)==2 and type(xy[0]) is int and type(xy[1]) is int and 0<=xy[0]<len(grid[0]) and 0<=xy[1]<len(grid)
                and grid[xy[1]][xy[0]]=='.',f'{k} requires a traversable cell')
        return [x+.5 for x in xy]
    return {'grid':grid,'spawn':cell('spawn'),'beacon':cell('objective_cell')}


def initial(config):
    return {'x':config['spawn'][0],'y':config['spawn'][1],'yaw':0.,'pitch':0.,'objective':0,'active':False,'interact_down':False,'elapsed_s':0.}


def walkable(grid,x,y,radius):
    for iy in range(math.floor(y-radius),math.floor(y+radius)+1):
        for ix in range(math.floor(x-radius),math.floor(x+radius)+1):
            wall=iy<0 or iy>=len(grid) or ix<0 or ix>=len(grid[0]) or grid[iy][ix]=='#'
            if wall:
                nx=max(ix,min(ix+1,x)); ny=max(iy,min(iy+1,y))
                if (nx-x)**2+(ny-y)**2<radius**2: return False
    return True


def visible(grid,x,y,a,b):
    length=math.hypot(x-a,y-b)
    count=max(1,math.ceil(length*16))
    return all(walkable(grid,x+(a-x)*i/count,y+(b-y)*i/count,.005) for i in range(1,count+1))


def frame(config,state,control,dt):
    if control.get('reset'): return initial(config)
    yaw=state['yaw']+control.get('look_x',0.)
    pitch=max(-1.18,min(1.18,state['pitch']+control.get('look_y',0.)))
    forward=control.get('forward',0.); side=control.get('strafe',0.)
    speed=2.0*dt/max(1.,math.hypot(forward,side))
    dx=(math.cos(yaw)*forward-math.sin(yaw)*side)*speed
    dy=(math.sin(yaw)*forward+math.cos(yaw)*side)*speed
    x,y=state['x'],state['y']; grid=config['grid']
    if walkable(grid,x+dx,y,.19): x+=dx
    if walkable(grid,x,y+dy,.19): y+=dy
    pressed=control.get('interact',False); active=state['active']
    bx,by=config['beacon']; distance=math.hypot(bx-x,by-y)
    if pressed and not state['interact_down'] and not active and distance<=.72:
        facing=(math.cos(yaw)*(bx-x)+math.sin(yaw)*(by-y))
        active=(distance<1e-8 or facing/distance>=.50) and visible(grid,x,y,bx,by)
    return {'x':x,'y':y,'yaw':yaw,'pitch':pitch,'objective':int(active),'active':active,
            'interact_down':pressed,'elapsed_s':state['elapsed_s']+dt}


@intel('first_person','Simulate bounded first-person camera, collision, real input intent, beacon interaction and reset.',
       '{state,history,camera,scope}', ['input edges, visibility and proximity are required for activation'],
       namespace='production')
def first_person(spec):
    config=hall_config(mapping(spec.get('layout'),'level layout'))
    dt=finite(spec.get('dt',1/60),'fixed first-person step',1/240,1/30)
    state=initial(config); history=[]
    for segment in rows(spec.get('timeline',[]),'control timeline',64):
        control=mapping(segment,'control')
        for name in ('forward','strafe','look_x','look_y'):
            finite(control.get(name,0),name,-1,1)
        for name in ('interact','reset'):
            require(type(control.get(name,False)) is bool,f'{name} requires boolean')
        count=integer(control.get('frames',1),'input frames',1,600)
        for _ in range(count): state=frame(config,state,control,dt)
        history.append(state)
    return {'state':state,'history':history,'camera':{'position':[state['x'],state['y'],1.62],
         'yaw':state['yaw'],'pitch':state['pitch']},'scope':'deterministic-reference'}


@intel('gameplay_events','Apply idempotent inventory, equipment, animation-contact, combat reaction and mission events.',
       '{state,applied,duplicates,scope}', ['events are ordered and deduplicated by ID','health and equipment invariants hold'],
       namespace='production')
def gameplay_events(spec):
    saved=mapping(spec.get('state',{}),'gameplay state')
    inventory={key(k):integer(v,'inventory count',0,1000) for k,v in mapping(saved.get('inventory',{}),'inventory').items()}
    equipment=mapping(saved.get('equipment',{}),'equipment').copy()
    objectives=mapping(saved.get('objectives',{}),'objectives').copy()
    hp=integer(saved.get('health',100),'health',0,100)
    seen=[key(x,'prior event') for x in rows(saved.get('seen',[]),'prior events',512)]
    require(len(set(seen))==len(seen),'duplicate event in persisted state')
    applied=[]; duplicates=[]; contacts=[]; reactions=[]
    for raw in rows(spec.get('events',[]),'gameplay events',128):
        item=mapping(raw,'event'); eid=key(item.get('id'),'event ID')
        kind=item.get('kind'); target=key(item.get('target'),'event target')
        require(kind in ('pickup','consume','equip','unequip','contact','hit','objective'),'unknown gameplay event')
        if eid in seen:
            duplicates.append(eid); continue
        if kind in ('pickup','consume'):
            amount=integer(item.get('count',1),'item count',1,1000)
            n=inventory.get(target,0)+(amount if kind=='pickup' else -amount)
            require(0<=n<=1000,'inventory underflow or overflow')
            inventory[target]=n
            if n==0: equipment={slot:v for slot,v in equipment.items() if v!=target}
        elif kind=='equip':
            require(inventory.get(target,0)>0,'cannot equip an absent item')
            equipment[key(item.get('slot'),'equipment slot')]=target
        elif kind=='unequip':
            equipment.pop(target,None)
        elif kind=='hit':
            hp=max(0,hp-integer(item.get('damage'),'reaction damage',1,100))
            reactions.append({'event':eid,'kind':'down' if hp==0 else 'hit','health':hp})
        elif kind=='contact':
            contacts.append({'event':eid,'landmark':target})
        else:
            previous=integer(objectives.get(target,0),'objective progress',0,1000)
            objectives[target]=min(1000,previous+integer(item.get('count',1),'objective delta',1,1000))
        seen.append(eid); applied.append(eid)
        require(len(seen)<=512,'checkpoint event IDs before starting a new mission session')
    return {'state':{'inventory':inventory,'equipment':equipment,'objectives':objectives,'health':hp,'seen':seen},
            'applied':applied,'duplicates':duplicates,'contacts':contacts,'reactions':reactions,
            'scope':'reference event reducer; combat timing and hit geometry are supplied'}


@intel('npc_perception','Classify a grid-based NPC sight cone and progress patrol, alert and investigate timers.',
       '{state,visible,scope}', ['range, cone and occlusion all apply','lost sight has bounded persistence'],
       namespace='production')
def npc_perception(spec):
    config=hall_config(mapping(spec.get('layout'),'level layout'))
    position=rows(spec.get('observer'),'observer coordinates',2); target=rows(spec.get('target'),'target coordinates',2)
    require(len(position)==2 and len(target)==2,'observer and target need two coordinates')
    x,y=[finite(v,'observer coordinate',0,64) for v in position]
    tx,ty=[finite(v,'target coordinate',0,64) for v in target]
    yaw=finite(spec.get('yaw',0),'observer yaw',-100,100)
    radius=finite(spec.get('range',5),'sight range',.1,30)
    cone=math.cos(math.radians(finite(spec.get('half_angle_deg',50),'sight half-angle',1,180)))
    dt=finite(spec.get('dt',.1),'perception interval',0,1)
    linger=finite(spec.get('linger_s',2),'investigation duration',0,30)
    distance=math.hypot(tx-x,ty-y)
    facing=(math.cos(yaw)*(tx-x)+math.sin(yaw)*(ty-y))
    sees=distance<=radius and (distance<1e-8 or facing/distance>=cone) and visible(config['grid'],x,y,tx,ty)
    prior=mapping(spec.get('state',{}),'NPC state')
    remaining=max(0.,finite(prior.get('remaining_s',0),'remaining investigation',0,30)-dt)
    state={'mode':'alert' if sees else 'investigate' if remaining else 'patrol','remaining_s':linger if sees else remaining,
           'last_seen':target if sees else prior.get('last_seen')}
    return {'state':state,'visible':sees,'scope':'grid sight reference; no native runtime or behavior tree'}
