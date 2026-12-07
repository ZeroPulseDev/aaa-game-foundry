"""Deterministic fictional action timing over the existing clip and skeletal hit systems."""
from __future__ import annotations

import math

from .animation import anim_blend_poses, anim_sample_clip, validate_clip
from .character_production import import_clip
from .intelligence_common import intel, integer, key, mapping, require, rows
from .ik import foot_placement
from .locomotion import hit_query
from .reference_intelligence import finite
from .rig import Rig, forward_kinematics


@intel('motion','Sample gameplay motion with optional glTF import, body layering, grounded IK and equipment sockets.',
       '{clip,pose,root_delta,events,contacts,sockets,scope}', ['uses existing import and solver contracts',
        'IK runs only for declared grounded feet in the supplied pose-space terrain'],
       namespace='stage6',lane='N')
def motion(spec):
    skeleton=mapping(spec.get('skeleton'),'skeleton')
    require(('clip' in spec)!=('import' in spec),'choose a clip or glTF import')
    clip=spec['clip'] if 'clip' in spec else import_clip({**spec['import'],'skeleton':skeleton})['clip']
    now=finite(spec.get('time_s'),'current clip time',0,3600)
    before=finite(spec.get('previous_time_s',0),'previous clip time',0,now)
    base=anim_sample_clip(clip,now,before,skeleton,in_place=True)
    layers=[]
    events=[{'layer':'base','name':e} for e in base['events']]
    for layer in rows(spec.get('layers',[]),'animation layers',4):
        a=anim_sample_clip(layer['clip'],now,before,skeleton,in_place=True)
        group=layer.get('mask')
        require(group in ('upper_body','lower_body','full') or isinstance(group,list),'choose a joint mask')
        layers.append({'pose':a['pose'],'weight':finite(layer.get('weight',1),'animation blend weight'),
                       'mask':group,'mode':layer.get('mode','override')})
        if layer.get('emit') is True:
            events.extend({'layer':key(layer.get('id'),'layer ID'),'name':e} for e in a['events'])
    pose=anim_blend_poses(skeleton,[base['pose']],layers=layers)['pose'] if layers else base['pose']
    feet=rows(spec.get('feet',[]),'grounded contact chains',2)
    contacts=[]
    if feet and spec.get('grounded') is True:
        placed=foot_placement(skeleton,spec['terrain'],feet,pose,pelvis=spec.get('pelvis','hips'))
        pose=placed['pose']; contacts=placed['feet']
    sockets=forward_kinematics(skeleton,pose,spec.get('sockets',[]))['sockets']
    return {'clip':clip['name'],'pose':pose,'root_delta':base['root_delta'],'events':events,'contacts':contacts,
            'sockets':sockets,'scope':'pose-space grounding and timed attachment samples; runtime contact locking remains pending'}


@intel('actions','Execute animation-timed fictional actions, capsule queries and defense/recovery state.',
       '{health,events,action,phase,scope}', ['clip hit window validated before using existing skeletal collision',
        'one hit per action and target; defense, interruption and recovery are explicit'],
       namespace='stage6',lane='N')
def actions(spec):
    definitions=mapping(spec.get('actions'),'action definitions')
    require(0<len(definitions)<=12,'action budget is 1–12')
    actor=mapping(spec.get('attacker'),'attacker')
    rig=Rig(actor['skeleton'])
    targets=rows(spec.get('defenders'),'defenders',8)
    actors={key(a.get('id'),'defender ID'):a for a in targets}
    require(len(actors)==len(targets)>0,'defender IDs must be unique')
    health={i:integer(a.get('health',100),'fictional health',1,10000) for i,a in actors.items()}
    active={}; available={}
    for name,d in definitions.items():
        key(name,'action ID')
        clip=d['clip']
        require(validate_clip(clip,rig)['valid'] and not clip.get('loop'),'action requires a valid non-looping clip')
        duration=finite(clip['duration_s'],'clip duration',.06,6)
        event_ids=[(e.get('name'),e.get('t')) for e in clip.get('events',[])]
        start=[t for n,t in event_ids if n=='hit_start']; end=[t for n,t in event_ids if n=='hit_end']
        require(len(start)==len(end)==1 and 0<=start[0]<end[0]<=duration,'clip needs one ordered hit window')
        follow=rows(d.get('combo',[]),'combo continuations',8)
        require(set(follow)<=definitions.keys(),'combo refers to an unknown action')
        boxes=rows(d.get('hitboxes'),'joint hitboxes',8)
        require(boxes and all(finite(h.get('radius'),'hitbox radius',.01,1) and h.get('joint') in rig.index for h in boxes),
                'hitboxes need existing joints and bounded radii')
        active[name]={'window':[start[0],end[0]],'damage':integer(d.get('damage'),'fictional damage',1,1000),'hitboxes':boxes}
        available[name]=-1
    dt=1/60
    name=None; elapsed=0.; done=set(); events=[]; root=[0.,0.,0.]; until={i:0 for i in actors}
    pending=None; stagger=0; tick=0
    for row in rows(spec.get('timeline'),'action input timeline',240):
        command=row.get('action')
        require(command is None or command in definitions,'unknown requested action')
        defense=mapping(row.get('defense',{}),'defense states')
        require(defense.keys()<=actors.keys() and all(d in ('neutral','block','dodge') for d in defense.values()),
                'unsupported defender state')
        for f in range(integer(row.get('ticks',1),'frames',1,120)):
            tick+=1
            if f==0 and row.get('interrupt') is True and name and definitions[name].get('interruptible',True):
                events.append({'tick':tick,'kind':'interrupt','action':name})
                name=None; pending=None; stagger=tick+8
            if f==0 and command:
                if name and command in definitions[name].get('combo',[]) and elapsed>=active[name]['window'][1]:
                    pending=command
                elif name is None and tick>=max(stagger,available[command]):
                    name=command; elapsed=0.; done=set()
                    events.append({'tick':tick,'kind':'action_start','action':name})
            if name is None:
                continue
            d=definitions[name]; prior=elapsed; elapsed+=dt
            sampled=anim_sample_clip(d['clip'],elapsed,prior,actor['skeleton'],in_place=True)
            x,y,_=sampled['root_delta']; yaw=actor.get('yaw',0)
            root[0]+=x*math.cos(yaw)-y*math.sin(yaw)
            root[1]+=x*math.sin(yaw)+y*math.cos(yaw)
            for e in sampled['events']:
                events.append({'tick':tick,'kind':'clip_event','action':name,'name':e})
            a,b=active[name]['window']
            current=[x for x in targets if x['id'] not in done and health[x['id']]>0]
            if current and elapsed>=a and prior<=b:
                query_time=max(a,min(b,elapsed))
                at_root=root
                pose=sampled['pose']
                if query_time!=elapsed:
                    at_sample=anim_sample_clip(d['clip'],query_time,prior,actor['skeleton'],in_place=True)
                    ax,ay,_=at_sample['root_delta']
                    ox,oy=ax-x,ay-y
                    at_root=[root[0]+ox*math.cos(yaw)-oy*math.sin(yaw),root[1]+ox*math.sin(yaw)+oy*math.cos(yaw),0.]
                    pose=at_sample['pose']
                at={**actor,'position':[p+q for p,q in zip(actor.get('position',[0,0,0]),at_root)]}
                scanned=hit_query(at,current,active[name],[{'t':query_time,'attacker_pose':pose}])
                for hit in scanned['hits']:
                    target=hit['defender']; stance=defense.get(target,'neutral') if tick>=until[target] else 'stagger'
                    done.add(target)
                    damage=0 if stance=='dodge' else math.ceil(hit['damage']*.25) if stance=='block' else hit['damage']
                    health[target]=max(0,health[target]-damage)
                    if stance not in ('dodge','block'): until[target]=tick+10
                    event='dodged' if stance=='dodge' else 'blocked' if stance=='block' else 'stagger'
                    events.append({'tick':tick,'kind':event,'action':name,'defender':target,'damage':damage,
                                   'hitbox':hit['hitbox'],'hurtbox':hit['hurtbox']})
            if elapsed+1e-9>=d['clip']['duration_s']:
                available[name]=tick+integer(d.get('cooldown_ticks',0),'action cooldown',0,600)
                events.append({'tick':tick,'kind':'action_end','action':name})
                name=pending if pending and tick>=available[pending] else None
                if name: events.append({'tick':tick,'kind':'action_start','action':name})
                pending=None; done=set(); elapsed=0.
    phase='idle' if name is None else 'startup' if elapsed<active[name]['window'][0] else (
        'active' if elapsed<=active[name]['window'][1] else 'recovery')
    return {'health':health,'events':events,'action':name,'phase':phase,'root_translation_m':root,
            'scope':'offline fictional action and animation contact timing; game feel, networking and native motion pending'}
