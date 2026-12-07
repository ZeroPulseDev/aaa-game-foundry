"""Imported animation preparation, contact correction and staged gameplay binding."""
from __future__ import annotations

import math
import numpy as np

from .animation import events_between, fill_pose, root_motion, sample_clip, validate_clip
from .character_production import import_clip
from .gameplay_simulation import simulate
from .ik import limb_ik
from .intelligence_common import intel, integer, key, mapping, require, rows
from .organic_character import vector
from .reference_intelligence import finite
from .retarget import retarget
from .rig import Rig, apply_constraints_pose, qangle, qconj, qmul, vlerp


@intel('motion','Trim, retarget and sample a clip with foot-contact constraints and measured drift.',
       '{clip,baseline_root_delta_m,contacts,metrics,origin,scope}', ['preserve endpoints and authored events','measure corrected and uncorrected tracks'],
       namespace='stage7',lane='N')
def motion(spec):
    src=spec['source']; dst=spec['target']
    rig=Rig(dst)
    require(len(rig.names)<=96 and len(src['joints'])<=96,'motion rig budget exceeded')
    require(('gltf' in spec)!=('clip' in spec),'choose engine-neutral clip or embedded glTF source')
    origin=spec.get('origin')
    require(origin in ('procedural','authored','reconstructed'),'declare motion provenance class')
    if 'gltf' in spec:
        input_doc=mapping(spec.get('gltf'),'glTF source')
        idx=integer(spec.get('index',0),'clip index',0,max(0,len(input_doc.get('animations',[]))-1))
        original=import_clip({'gltf':input_doc,'skeleton':src,'index':idx,'events':spec.get('events',[]),
                             'joint_map':spec.get('joint_map',{})})['clip']
        if spec.get('root_joint'):
            require(spec['root_joint'] in original['tracks'],'declared animation root has no imported channel')
            original.update(root_joint=spec['root_joint'],root_motion=True)
    else:
        original=spec['clip']
    duration=finite(original.get('duration_s'),'motion duration',.04,20)
    require(validate_clip(original,Rig(src))['valid'],'invalid source clip')
    first,last=vector(spec.get('trim_s',[0,duration]),2,'clip trim',0,duration)
    require(last-first>=.03,'clip trim must retain a nonzero interval')
    fps=integer(spec.get('fps',24),'sample rate',8,60)
    require((last-first)*fps<=720,'clip sample budget exceeded')
    root_mode=spec.get('root_mode','scaled')
    require(root_mode in ('scaled','absolute','none'),'unsupported root policy')
    # Retargeting's existing path provides joint-rest correspondence and root conversion.
    baseline=retarget(src,dst,clip={**original,'loop':False},mapping=spec.get('mapping'),fps=fps,root_mode=root_mode)['clip']
    if root_mode=='none':
        root_track=baseline['tracks'].get(baseline.get('root_joint',rig.names[rig.root]),{})
        if 't' in root_track:
            translations=root_track['t']['values']
            root_track['t']['values']=[translations[0][:] for _ in translations]
        baseline['root_motion']=False
    delta,_=root_motion(baseline,first,last)
    contact=[]
    for c in rows(spec.get('contacts',[]),'authored contacts',12):
        start,end=vector(c['window_s'],2,'contact range',0,last-first)
        chain=rows(c.get('chain'),'contact joint chain',3)
        require(start<end and len(chain)==3 and all(n in rig.index for n in chain),'invalid contact chain or window')
        require(all(rig.parent[rig.index[b]]==rig.index[a] for a,b in zip(chain,chain[1:])), 'contact chain must be parent-connected')
        same=any(c['chain'][-1]==p['chain'][-1] and min(p['hi'],end)>max(p['lo'],start) for p in contact)
        require(not same,'overlapping locks on the same joint')
        pole=vector(c['pole'],3,'IK pole') if 'pole' in c else None
        anchor=rig.fk(sample_clip(baseline,first+start,rig))[rig.index[chain[2]]][1]
        contact.append({'chain':chain,'lo':start,'hi':end,'anchor':anchor,'pole':pole,
                        'blend':finite(c.get('blend_s',.08),'contact easing',0,1),
                        'before':[],'after':[],'hold':[],'ground_z_m':finite(c.get('ground_z_m',anchor[2]),'surface height',-10,10)})
    n=math.ceil((last-first)*fps)
    time=sorted(set([round((last-first)*k/n,9) for k in range(n+1)]+
                    [round(x,9) for c in contact for x in (c['lo'],c['hi'])]))
    tracks={j:{k:{'times':time,'values':[]} for k in ('r','t')} for j in rig.names}
    limits=0.; rotation_rates=[]; join_rates=[]; prior_pose=None; prior_time=None; prior_rate=None
    pelvis=finite(spec.get('pelvis_drop_m',0),'pelvis adjustment',0,.12)
    for t in time:
        pose=fill_pose(rig,sample_clip(baseline,first+t,rig))
        fk=rig.fk(pose)
        _,viol=apply_constraints_pose(rig,pose)
        limits=max(limits,max(viol.values(),default=0))
        active=[c for c in contact if c['lo']-1e-8<=t<=c['hi']+1e-8]
        if active and pelvis and 'hips' in pose:
            reach_floor=0.
            for c in active:
                progress=min(t-c['lo'],c['hi']-t)
                reach_floor=max(reach_floor,min(1.,max(0.,progress)/max(c['blend'],1e-9)) if c['blend'] else 1.)
            pose['hips']['t']=list(pose['hips']['t'])
            pose['hips']['t'][2]-=pelvis*reach_floor
        for c in active:
            i=rig.index[c['chain'][-1]]
            seed=fk[i][1]
            anchor=[*c['anchor'][:2],c['ground_z_m']]
            edge=min(t-c['lo'],c['hi']-t)
            w=min(1.,max(0.,edge)/c['blend']) if c['blend'] else 1.
            w=w*w*(3-2*w)
            if w:
                p0=rig.fk(pose)[i][1]
                result=limb_ik(rig,pose,*c['chain'],vlerp(p0,anchor,w),pole=c['pole'])
                pose=result['pose']
            c['before'].append(seed)
            c['hold'].append(w>=1.-1e-6)
        posed=rig.fk(pose)
        for c in active: c['after'].append(posed[rig.index[c['chain'][-1]]][1])
        if prior_pose is not None:
            dt=t-prior_time
            rates=[math.degrees(qangle(qmul(qconj(prior_pose[j]['r']),pose[j]['r'])))/dt for j in rig.names]
            rotation_rates.append(max(rates))
            if prior_rate is not None: join_rates.append(max(abs(a-b) for a,b in zip(prior_rate,rates)))
            prior_rate=rates
        prior_pose=pose; prior_time=t
        for j in rig.names:
            for k in ('r','t'): tracks[j][k]['values'].append(list(pose[j][k]))
    event_window=[{**e,'t':round(e['t']-first,9)} for e in baseline.get('events',[]) if first<=e['t']<=last]
    root=baseline.get('root_joint',rig.names[rig.root]); align=spec.get('align_loop',False)
    seam_angle=max(math.degrees(qangle(qmul(qconj(m['r']['values'][0]),m['r']['values'][-1]))) for m in tracks.values())
    seam_translation=max(math.dist(m['t']['values'][0],m['t']['values'][-1]) for j,m in tracks.items() if j!=root) if len(tracks)>1 else 0.
    if align:
        require(seam_angle<=finite(spec.get('loop_angle_deg',8),'loop angular tolerance',0,30) and seam_translation<=.03,
                'loop endpoints do not align after excluding root travel')
    clip={'name':baseline['name'],'duration_s':time[-1],'tracks':tracks,'events':event_window,
          'root_joint':root,'root_motion':bool(baseline.get('root_motion')),'loop':bool(align)}
    def metrics_path(values,c):
        p=np.asarray(values)
        errors=np.linalg.norm(p-np.array([*c['anchor'][:2],c['ground_z_m']]),axis=1)
        return {'drift_m':float(np.linalg.norm(p-p[0],axis=1).max()),'anchor_error_m':float(errors.max()),
                'hold_anchor_error_m':float(errors[c['hold']].max()) if any(c['hold']) else None,
                'penetration_m':max(0.,float(c['ground_z_m']-p[:,2].min()))}
    return {'clip':clip,'baseline_root_delta_m':delta,'contacts':[{'end':c['chain'][-1],
            'window_s':[c['lo'],c['hi']],'sample_count':len(c['before']),'hold_sample_count':sum(c['hold']),
            'before':metrics_path(c['before'],c),'after':metrics_path(c['after'],c)} for c in contact],
            'metrics':{'largest_input_joint_limit_deg':limits,'max_joint_velocity_deg_s':max(rotation_rates,default=0.),
                       'max_velocity_step_deg_s':max(join_rates,default=0.),'loop_max_angle_deg':seam_angle,
                       'loop_max_translation_m':seam_translation,
                       'root_delta_error_m':math.dist(delta,root_motion(clip,0,time[-1])[0]),
                       'event_count':len(event_window)},'origin':origin,
            'scope':'offline retarget with planted end-effector targets; authored contacts and ground reference required'}


@intel('secondary','Integrate bounded accessory angular response under motion or impact.',
       '{angles,velocities,scope}', ['fixed step and stable spring stiffness budget'],
       namespace='stage7',lane='N')
def secondary(spec):
    hz=finite(spec.get('frequency_hz',3),'natural frequency',.1,10)
    damping=finite(spec.get('damping_ratio',.75),'damping ratio',.09,2.3)
    dt=1/240
    limit=finite(spec.get('limit_deg',35),'angle limit',1,100)
    x=v=0.; samples=[]; velocity=[]
    for target in rows(spec.get('targets_deg'),'accessory input',600):
        wanted=finite(target,'target angle',-limit,limit)
        omega=math.tau*hz
        for _ in range(4):
            v+=(omega**2*(wanted-x)-2*damping*omega*v)*dt
            nx=x+v*dt
            if abs(nx)>limit: v=0.
            x=max(-limit,min(limit,nx))
        samples.append(x); velocity.append(v)
    return {'angles':samples,'velocities':velocity,'scope':'single-axis spring-damper at 60 Hz sampling; native hair, cloth and ragdolls pending'}


@intel('gameplay','Apply an authored animation cue to real Stage 6 interaction input.',
       '{state,changed_objectives,trace,scope}', ['only cues crossed on the playback interval dispatch interaction'],
       namespace='stage7',lane='G')
def gameplay(spec):
    scene=spec['compiled']; clip=spec['clip']
    require(validate_clip(clip)['valid'],'invalid gameplay clip')
    t0,t1=vector(spec.get('interval_s'),2,'playback interval',0,clip['duration_s'])
    require(t1>=t0,'playback interval must advance')
    cue=key(spec.get('cue'),'interaction cue')
    events=events_between(clip,t0,t1)
    dispatched=cue in events
    setup={'compiled':scene}
    if 'restore' in spec: setup['restore']=spec['restore']
    before=simulate(setup)
    control=[{'control':{'interact':False}}]+([{'control':{'interact':True}}] if dispatched else [])
    after=simulate({'compiled':scene,'restore':before['save'],'timeline':control})
    return {'state':after['state'],'changed_objectives':sorted(set(after['state']['completed'])-set(before['state']['completed'])),
            'trace':{'cue_events':events,'dispatched':dispatched,'gameplay_events':[e for frame in after['history'] for e in frame['events']]},
            'scope':'deterministic Stage 6 interaction with input conditions, reach and collision; native playback pending'}
