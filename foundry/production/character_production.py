"""Bounded offline skin weighting, sampled glTF clip import and contact checks."""
from __future__ import annotations

import base64
import math

from .animation import anim_sample_clip, anim_validate_clip
from .gltf import _read, validate_doc
from .intelligence_common import intel, integer, key, mapping, require, rows
from .native_assets import asset_transform
from .reference_intelligence import finite
from .retarget import retarget
from .rig import Rig, _seg_dist, apply_constraints, forward_kinematics, skin_weights_validate


@intel('bind_weights','Compute bounded inverse-distance skin weights for a body or garment with authored anatomical landmarks.',
       '{mesh,landmarks,validation,quality}', ['validated influences and semantic joint whitelist','reference weights require deformation review'],
       namespace='production')
def bind_weights(spec):
    sk=mapping(spec.get('skeleton'),'skeleton'); rig=Rig(sk)
    limit=integer(spec.get('max_influences',4),'influences',1,4)
    require(len(rig.names)<=150,'skeleton exceeds the reference fit budget')
    eligible=rows(spec.get('allowed_joints',rig.names),'weighting joints',150)
    require(eligible and len(set(eligible))==len(eligible) and set(eligible)<=rig.index.keys(),'unknown or duplicate weighting joint')
    ids=[rig.index[j] for j in eligible]
    def point(raw):
        row=rows(raw,'position',3);require(len(row)==3,'position needs three axes')
        return [finite(v,'metric point',-100,100) for v in row]
    positions=[point(v) for v in rows(spec.get('positions'),'rest-pose vertices',4096)]
    require(positions,'weighting needs vertices')
    landmarks={}
    for row in rows(spec.get('landmarks',[]),'anatomical landmarks',64):
        name=key(row.get('id'),'landmark'); joint=row.get('joint')
        require(name not in landmarks and joint in rig.index,'landmark names unknown or duplicate joint')
        xyz=point(row['position']); bone=rig.joints[rig.index[joint]]
        error=_seg_dist(xyz,bone['head'],bone['tail'])
        tolerance=finite(row.get('tolerance_m'),'landmark tolerance',0,5)
        landmarks[name]={'joint':joint,'distance_m':round(error,7),'within_tolerance':error<=tolerance}
    joint_lists=[]; weight_lists=[]
    for xyz in positions:
        nearest=sorted((_seg_dist(xyz,rig.joints[j]['head'],rig.joints[j]['tail']),j) for j in ids)[:limit]
        weighted=[(1/max(distance,.006)**2,j) for distance,j in nearest]
        total=sum(w for w,_ in weighted)
        selected=[(w,j) for w,j in weighted if w/total>=.0001]
        wsum=sum(w for w,_ in selected)
        joint_lists.append([j for _,j in selected]);weight_lists.append([w/wsum for w,_ in selected])
    mesh={'positions':positions,'joints':joint_lists,'weights':weight_lists}
    return {'mesh':mesh,'landmarks':landmarks,'validation':skin_weights_validate(sk,mesh,limit),
            'quality':'Euclidean reference weighting for supplied rest meshes; check garment deformation and joint seams'}


@intel('import_clip','Import named glTF 2.0 rotation and translation tracks from bounded embedded buffers and verify skeleton mapping.',
       '{clip,validation,limitations}', ['reject unsupported interpolation and channel paths','convert metres and axes explicitly'],
       namespace='production')
def import_clip(spec):
    doc=mapping(spec.get('gltf'),'embedded glTF document')
    skeleton=mapping(spec.get('skeleton'),'target skeleton'); rig=Rig(skeleton)
    blobs=[]
    for buf in rows(doc.get('buffers',[]),'embedded buffers',8):
        uri=buf.get('uri','')
        require(uri.startswith('data:application/octet-stream;base64,') and len(uri)<=3*1024**2,'provide bounded embedded glTF buffers')
        blobs.append(base64.b64decode(uri.partition(',')[2],validate=True))
    require(blobs and validate_doc(doc)['valid'],'glTF structure or accessors failed validation')
    animations=rows(doc.get('animations',[]),'animation catalogue',64)
    require(animations,'glTF has no animations')
    index=integer(spec.get('index',0),'animation index',0,len(animations)-1)
    source=animations[index]
    names=mapping(spec.get('joint_map',{}),'joint aliases')
    used={}; duration=0.
    for channel in rows(source.get('channels',[]),'clip channels',300):
        target=channel['target']; path=target['path']
        require(path in ('translation','rotation'),'clip import supports sampled translation and rotation only')
        raw=doc['nodes'][target['node']].get('name')
        joint=names.get(raw,raw)
        require(joint in rig.index,'animation node lacks a compatible joint mapping')
        sample=source['samplers'][channel['sampler']]
        interpolation=sample.get('interpolation','LINEAR')
        require(interpolation in ('LINEAR','STEP'),'bake cubic animation to linear or step before import')
        a,b=(doc['accessors'][sample[k]] for k in ('input','output'))
        require(a['type']=='SCALAR' and b['type']==('VEC3' if path=='translation' else 'VEC4') and
                a['componentType']==b['componentType']==5126 and 0<a['count']==b['count']<=4096 and
                'sparse' not in a and 'sparse' not in b,'animation inputs need bounded dense float accessors')
        times=[finite(row[0],'key time',0,3600) for row in _read(doc,sample['input'],blobs)]
        values=_read(doc,sample['output'],blobs)
        tag='t' if path=='translation' else 'r'
        mapped=asset_transform({'source':'threejs','target':'foundry',
                                'transforms':[{'position' if tag=='t' else 'rotation':v} for v in values]})['transforms']
        tracks=used.setdefault(joint,{})
        require(tag not in tracks,'two channels map to the same target joint property')
        tracks[tag]={'times':times,'values':[r['position' if tag=='t' else 'rotation'] for r in mapped],'interpolation':interpolation}
        duration=max(duration,times[-1])
    require(used and duration>0,'animation needs nonempty timed tracks')
    clip={'name':source.get('name',f'clip_{index}'),'duration_s':duration,'loop':False,'tracks':used,
          'events':rows(spec.get('events',[]),'authored events',64)}
    validation=anim_validate_clip(clip,skeleton)
    require(validation['valid'],f"converted clip did not validate: {validation['errors'][:2]}")
    return {'clip':clip,'validation':validation,'limitations':['no morph target, scale, sparse or cubic import','events are supplied by the author']}


@intel('retarget_contacts','Retarget a supplied clip and test authored planted-contact intervals and joint limits.',
       '{clip,contacts,quality}', ['contact drift is measured in metres','checks flag violations without inventing a fix'],
       namespace='production')
def retarget_contacts(spec):
    source=spec['source']; target=spec['target']
    require(finite(spec['clip'].get('duration_s'),'retarget clip duration',.001,20) and
            max(len(source['joints']),len(target['joints']))<=96,'retarget reference budget is 20 seconds and 96 joints')
    root_mode=spec.get('root_mode','absolute')
    require(root_mode in ('absolute','scaled','none'),'select absolute, scaled or no root translation')
    result=retarget(source,target,clip=spec['clip'],mapping=spec.get('mapping'),root_mode=root_mode,
                    fps=integer(spec.get('fps',24),'resampling rate',5,60))
    clip=result['clip']; checks=[]
    for raw in rows(spec.get('contacts',[]),'contact windows',24):
        name=key(raw.get('joint'),'contact joint')
        start=finite(raw.get('start_s'),'contact start',0,clip['duration_s'])
        stop=finite(raw.get('end_s'),'contact end',start,clip['duration_s'])
        tolerance=finite(raw.get('tolerance_m'),'contact drift budget',0,1)
        points=[]; violations=[]
        for i in range(7):
            pose=anim_sample_clip(clip,start+(stop-start)*i/6,skeleton=target)['pose']
            joints=forward_kinematics(target,pose)['joints']
            require(name in joints,'verified contact joint does not exist')
            points.append(joints[name]['tail'])
            violations.extend(apply_constraints(target,pose)['violations'].values())
        drift=max(math.dist(points[0],p) for p in points)
        checks.append({'joint':name,'max_drift_m':round(drift,7),'within_tolerance':drift<=tolerance,
                       'largest_joint_violation_deg':max(violations,default=0)})
    facial={}
    for channel,value in mapping(spec.get('facial_channels',{}),'facial contract').items():
        facial[key(channel,'facial morph label')]=finite(value,'normalized facial value')
    return {**result,'contacts':checks,'facial_contract':facial,'root_mode':root_mode,
            'quality':'retarget and quantify contact drift; contact locking and facial deformation pending'}
