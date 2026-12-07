"""Shared metre-space contracts for visual assets with independent gameplay behavior."""
from __future__ import annotations

from copy import deepcopy
import math

from .asset_execution import interaction_check
from .gameplay import input_map_validate, mission_graph_validate
from .ground import check_terrain
from .intelligence_common import digest, intel, integer, key, mapping, receipt, require, rows, word
from .native_packages import package_validate
from .navigation import grid_path
from .reference_intelligence import finite

OBJECT_TYPES=('door','slider','switch','button','lever','lift','platform','machine',
              'pickup','container','trigger','destructible')
MOVERS={'door','slider','lift','platform'}
BUTTONS=('jump','sprint','crouch','interact','reset','camera')
AXES=('forward','strafe','turn')


def vector(value, label, dims=3, low=-128, high=128):
    result=rows(value,label,dims)
    require(len(result)==dims,f'{label} requires {dims} coordinates')
    return [finite(v,label,low,high) for v in result]


def box(raw):
    lo=vector(raw.get('min'),'box minimum')
    hi=vector(raw.get('max'),'box maximum')
    require(all(a<b for a,b in zip(lo,hi)),'collider extents must be positive')
    return {'min':lo,'max':hi}


def inside(p, bounds):
    return all(a<=v<=b for v,a,b in zip(p,bounds['min'],bounds['max']))


def overlaps(a,b):
    return all(min(x,y)-max(u,v)>1e-6 for x,y,u,v in zip(a['max'],b['max'],a['min'],b['min']))


def displacement(bounds, delta):
    return {k:[a+b for a,b in zip(coords,delta)] for k,coords in bounds.items() if k in ('min','max')}


def swept(a,b):
    return {'min':[min(p,q) for p,q in zip(a['min'],b['min'])],
            'max':[max(p,q) for p,q in zip(a['max'],b['max'])]}


def authored_box(raw, name, position):
    bounds=box(raw)
    require(all(a<=0<=b for a,b in zip(bounds['min'],bounds['max'])),'local collision bounds must contain the pivot')
    return {'id':name,**displacement(bounds,position)}


def profile_world(spec):
    require(spec.get('schema')=='aaa-foundry/gameplay-scene/1','use the version 1 gameplay scene contract')
    result=deepcopy(spec)
    result['id']=key(spec.get('id'),'scene ID')
    result['revision']=integer(spec.get('revision',1),'scene revision',1,10000)
    base=mapping(spec.get('base',{'type':'plane','z':0.}),'ground surface')
    check_terrain({'base':base})
    if base['type']=='heightfield':
        heights=rows(base['heights'],'heightfield rows',64)
        result['base']={'type':'heightfield','heights':[vector(r,'heightfield row',len(heights[0])) for r in heights],
                        'origin':vector(base.get('origin',[0,0]),'heightfield origin',2),
                        'cell_m':finite(base['cell_m'],'heightfield step',.05,10)}
        require(len(heights[0])<=64,'heightfield column budget exceeded')
    else:
        result['base']={'type':'plane','z':finite(base.get('z',0.),'ground elevation',-4,4),
                        'slope':vector(base.get('slope',[0,0]),'grade',2,-2,2)}
    grid=rows(spec.get('grid'),'grid rows',32)
    require(grid and all(isinstance(s,str) and 1<=len(s)==len(grid[0])<=32 and set(s)<={'.','#'} for s in grid),
            'grid uses rectangular rows of . and #')
    require(all(c=='#' for c in grid[0]+grid[-1]) and all(row[0]==row[-1]=='#' for row in grid),
            'gameplay scene needs a closed collision boundary')
    result['static_boxes']=[{'id':f'wall-{x}-{y}','min':[x,y,0],'max':[x+1,y+1,3]}
                            for y,row in enumerate(grid) for x,cell in enumerate(row) if cell=='#']
    for b in rows(spec.get('fixtures',[]),'static colliders',64):
        result['static_boxes'].append({'id':key(b.get('id'),'static collider'),**box(b)})
    ids=[b['id'] for b in result['static_boxes']]
    require(len(ids)==len(set(ids)),'duplicate static collider ID')
    result['spawn']=vector(spec.get('spawn'),'spawn')
    result['camera_yaw']=finite(spec.get('camera_yaw',0),'camera yaw',-math.pi,math.pi)
    require(open_cell(grid,result['spawn']),'spawn must lie in a walkable cell')
    require(not any(inside([*result['spawn'][:2],result['spawn'][2]+.5],b) for b in result['static_boxes']),
            'spawn overlaps a static collider')
    check=input_map_validate(spec.get('input_map',{}),['keyboard'])
    require(check['valid'] and not check['coverage'].get('play',{}).get('keyboard') and
            set(spec['input_map']['actions'])==set(BUTTONS+AXES) and
            all(spec['input_map']['actions'][a].get('type')==('axis' if a in AXES else 'button')
                for a in BUTTONS+AXES),'the play context needs every registered keyboard action')
    items=mapping(spec.get('items',{}),'item definitions')
    require(len(items)<=16,'item budget exceeded')
    slots=rows(spec.get('slots',[]),'equipment slots',8)
    require(len(slots)==len(set(slots)) and all(key(k,'equipment slot') for k in slots),'equipment slots must be unique')
    for iid,item in items.items():
        key(iid,'item ID'); integer(item.get('stack'),'item stack',1,99)
        require(item.get('slot') is None or item['slot'] in slots,'item uses an unknown equipment slot')
    missions=rows(spec.get('missions'),'mission definitions',16)
    require(mission_graph_validate({'missions':missions,'items':list(items)})['valid'],'fix the mission graph dependencies')
    mids={key(m['id'],'mission ID') for m in missions}
    for m in missions:
        word(m.get('label'),'mission label',80)
        reward=m.get('reward')
        require(reward is None or reward in items,'mission reward is not declared')
    result['objects']=[]
    for o in rows(spec.get('objects'),'functional objects',48):
        name=key(o.get('id'),'object ID'); kind=o.get('kind')
        require(name not in ids and kind in OBJECT_TYPES,'duplicate ID or unsupported functional object kind')
        ids.append(name)
        pose=vector(o.get('position'),'object pivot')
        require(open_cell(grid,pose),'functional object pivot must lie in a walkable cell')
        position=vector(o.get('focus',pose),'interaction focus')
        require(open_cell(grid,position),'interaction focus must lie in a walkable cell')
        value={**o,'position':pose,'focus':position,'range':finite(o.get('range',1.15),'interaction reach',.15,3),
               'mass_kg':finite(o.get('mass_kg',1),'mass',.01,10000),
               'friction':finite(o.get('friction',.65),'friction',0,2)}
        if 'collider' in o:
            value['collider']=authored_box(o['collider'],name,pose)
        if 'sensor' in o:
            value['sensor']=authored_box(o['sensor'],name,pose)
        if kind=='trigger':
            require('sensor' in value,'trigger needs sensor extents')
        require(kind not in ('pickup','container') or o.get('item') in items,'pickup/container requires a declared item')
        require(o.get('requires_item') is None or o['requires_item'] in items,'interaction item condition is unknown')
        require(o.get('requires_mission') is None or o['requires_mission'] in mids,'interaction mission condition is unknown')
        require(o.get('mission') is None or o['mission'] in mids,'interaction emits an unknown mission')
        for k in ('audio','animation','event'):
            if k in o: key(o[k],k)
        if kind in MOVERS or 'motion' in o:
            data=mapping(o.get('motion'),'linear travel')
            travel=vector(data.get('delta_m'),'travel delta',low=-8,high=8)
            speed=finite(data.get('speed_mps'),'travel speed',.02,6)
            require(sum(abs(a)>1e-8 for a in travel)==1 and 'collider' in value,
                    'travel requires one axis and a collider')
            value['motion']={'delta_m':travel,'speed_mps':speed}
            end=displacement(value['collider'],travel)
            require(not any(overlaps(swept(value['collider'],end),b) for b in result['static_boxes']),
                    f'{name} travel crosses a static collider')
        if kind=='destructible':
            value['durability']=integer(o.get('durability',50),'durability',1,10000)
            value['interaction_damage']=integer(o.get('interaction_damage',10),'interaction damage',1,10000)
        result['objects'].append(value)
    objects={o['id']:o for o in result['objects']}
    for o in result['objects']:
        if 'drives' in o:
            require(o['drives'] in objects and o['drives']!=o['id'] and 'motion' in objects[o['drives']],
                    'control must drive another object with defined travel')
    require(set(mids)<={o.get('mission') for o in result['objects']},'a mission lacks a functional source')
    npc=mapping(spec.get('npc',{}),'NPC behavior')
    if npc:
        waypoints=rows(npc.get('patrol'),'patrol waypoints',12)
        require(len(waypoints)>=2,'patrol requires two locations')
        parsed=[vector(v,'patrol waypoint',2,0,31) for v in waypoints]
        require(all(all(float(c).is_integer() for c in p) and open_cell(grid,p) for p in parsed),
                'patrol requires open grid cells')
        path=[]
        for a,b in zip(parsed,parsed[1:]+parsed[:1]):
            segment=grid_path(grid,[int(v) for v in a],[int(v) for v in b],diagonal=False)
            path.extend([[x+.5,y+.5] for x,y in segment['path'][:-1]])
        require(len(path)>=2,'patrol route needs distinct waypoints')
        cycle=integer(npc.get('period_ticks',600),'NPC schedule period',60,3600)
        rest=integer(npc.get('rest_ticks',0),'NPC rest ticks',0,cycle-1)
        result['npc']={**npc,'route':path,'period_ticks':cycle,'rest_ticks':rest,'speed':finite(npc.get('speed',1.1),'NPC speed',.1,3),
                       'sight':finite(npc.get('sight',3),'NPC sight',.1,12),
                       'hearing':finite(npc.get('hearing',5),'NPC hearing',.1,12)}
    budget=mapping(spec.get('budget',{}),'scene budget')
    limit=integer(budget.get('colliders',160),'collider budget',1,200)
    require(len(result['static_boxes'])+sum('collider' in x for x in result['objects'])<=limit,'collider budget exceeded')
    origin=[math.floor(p) for p in result['spawn'][:2]]
    for o in result['objects']:
        if o.get('mission'):
            grid_path(grid,origin,[math.floor(v) for v in o['focus'][:2]],diagonal=False)
    return result


def open_cell(grid,p):
    x,y=map(math.floor,p[:2])
    return 0<=y<len(grid) and 0<=x<len(grid[0]) and grid[y][x]=='.'


@intel('functional_asset','Validate physical and behavioral bindings to an existing visual package.',
       '{id,visual,physics,behavior,events,persistence,budget,sha256}',
       ['component and socket references resolve in the unmodified package','does not mutate rendering assets'],
       namespace='stage6',lane='G')
def functional_asset(spec):
    raw=mapping(spec.get('package'),'asset package')
    package=package_validate(raw)['package']
    components={c['id']:c for c in package['components']}
    part=key(spec.get('component'),'functional component')
    require(part in components,'functional component is missing from the visual package')
    kind=spec.get('kind')
    require(kind in OBJECT_TYPES,'unknown functional behavior')
    sock=spec.get('socket')
    require(sock is None or sock in components[part]['sockets'],'socket is missing from the chosen component')
    physical=mapping(spec.get('physics'),'physical properties')
    physics={'mass_kg':finite(physical.get('mass_kg'),'mass',.01,10000),
             'friction':finite(physical.get('friction',.65),'friction',0,2),
             'restitution':finite(physical.get('restitution',0),'restitution')}
    motion=spec.get('motion')
    if motion is not None:
        require(package.get('interaction') and package['interaction']['component']==part and
                package['interaction']['delta_m']==vector(motion,'requested travel'),
                'motion differs from the authored package travel and needs a new clearance check')
        clearance=spec.get('clearance')
        require(isinstance(clearance,dict) and clearance.get('status')=='offline-pass' and clearance.get('component')==part and
                abs(clearance.get('travel_m',0)-math.sqrt(sum(v*v for v in motion)))<1e-6,
                'motion requires matching Stage 4/5 clearance evidence')
        checked=interaction_check(package,rows(clearance.get('tested_colliders'),'clearance obstacles',32))
        require(checked==clearance,'clearance report differs from the current mesh and transform witnesses')
    require(kind not in MOVERS or motion is not None,'moving behavior requires verified travel')
    persistence=spec.get('persistence','checkpoint')
    require(persistence in ('checkpoint','transient'),'persistence must be checkpoint or transient')
    events={channel:key(name,'event ID') for channel,name in mapping(spec.get('events',{}),'event channels').items()}
    require(events.keys()<={'gameplay','audio','animation'},'unknown event channel')
    budget=integer(spec.get('budget_triangles',20000),'triangle budget',1,20000)
    count=sum(len(m['triangles']) for m in package['meshes'])
    require(count<=budget,'visual package exceeds the functional asset budget')
    slot=next(m['material_slots'] for m in package['meshes'] if m['id']==components[part]['mesh'])
    return receipt('functional-asset',{'id':package['id'],'visual':{'component':part,'socket':sock,'pivot_m':components[part]['pivot_m'],
        'collision':components[part]['collision'],'materials':slot,'package_sha256':digest(package)},'physics':physics,
        'behavior':{'kind':kind,'delta_m':motion,'initial_state':'rest','active_state':'active'},'events':events,
        'persistence':persistence,'budget':{'triangles':count,'limit':budget}})


@intel('compile','Validate a shared gameplay scene and compile authored paths and collision proxies.',
       '{scene,scope,sha256}', ['reject unsafe static travel, unreachable patrols, unbound inputs and missing mission sources'],
       namespace='stage6',lane='G')
def compile_scene(spec):
    return receipt('compiled-gameplay-scene',{'scene':profile_world(spec),'scope':'metres, fixed 60 Hz reference simulation'})
