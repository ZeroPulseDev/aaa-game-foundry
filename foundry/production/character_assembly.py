"""Character reference intake, explicit method routing, and modular surface assembly."""
from __future__ import annotations

import math
import numpy as np

from ..modeling.mesh import PolyMesh
from .character_skin import deform_mesh, mesh_arrays, nearest, transfer
from .intelligence_common import checked_receipt, hash_value, intel, key, mapping, receipt, require, rows, word
from .native_assets import provenance
from .organic_character import canonical_export, vector
from .pbr import pbr_contract
from .reference_intelligence import finite, reconcile
from .rig import Rig, forward_kinematics, qaxis, qrot

OBSERVATIONS=('proportion','dimension','head','face','limb','torso','shoulder_hip','muscle',
              'clothing','hair','footwear','equipment','surface','style','silhouette','contact')


@intel('reference','Compile character observations with per-view visibility, evidence and provenance.',
       '{observations,multiview,uncertainties,scope}', ['occluded anatomy is never an observed measurement'],
       namespace='stage7',lane='R')
def reference(spec):
    identity=key(spec.get('id'),'character reference ID')
    entries=[]
    for doc in rows(spec.get('references'),'reference sources',12):
        d=dict(doc); d['category']=d.get('category','character')
        require(d['category'] in ('character','creature','motion'),'choose character, creature or motion')
        d['observations']=[]
        entries.append(d)
    shared=reconcile({'id':identity,'references':entries})
    source={d['id']:d for d in spec['references']}
    calibrated={(r['id'],v['id']):v for r in entries for v in r.get('views',[])}
    observed=[]
    for observation in rows(spec.get('observations',[]),'character observations',128):
        sid=key(observation.get('reference'),'observation reference ID')
        require(sid in source,'reference source was not declared')
        category=observation.get('category'); basis=observation.get('basis')
        require(category in OBSERVATIONS and basis in ('image_measurement','model_observation','design_assumption','unknown'),
                'unknown character observation evidence type')
        view=observation.get('view')
        require(view is None or (sid,view) in calibrated,'observation view is not registered')
        visibility=observation.get('visibility')
        require(visibility in ('visible','partial','occluded'),'declare visibility')
        require(visibility=='visible' or basis!='image_measurement','image measurement requires visible endpoints')
        feature=key(observation.get('feature'),'character feature')
        confidence=finite(observation.get('confidence',0),'observation confidence')
        row={'reference':sid,'view':view,'category':category,'basis':basis,'visibility':visibility,'feature':feature,
             'description':word(observation.get('description'),'observation note'),'confidence':confidence}
        if basis=='image_measurement':
            v=calibrated.get((sid,view))
            require(v is not None,'image measurement needs a view with pixel coordinates')
            size=v['size_px']
            pair=rows(observation.get('points_px'),'measurement endpoints',2)
            require(len(pair)==2 and all(len(p)==2 for p in pair),'measurement requires two pixel endpoints')
            pair=[[finite(c,'pixel coordinate',0,b-1) for c,b in zip(p,size)] for p in pair]
            row['length_px']=math.dist(*pair)
            if 'calibration' in observation:
                scale=mapping(observation['calibration'],'orthographic control scale')
                require(v['projection']=='orthographic' and scale.get('basis')=='surveyed' and source[sid]['purpose']=='technical',
                        'metre measurement needs independently surveyed, orthographic calibration')
                row['length_m']=row['length_px']*finite(scale.get('metres_per_pixel'),'survey scale',1e-6,.2)
                row['calibration_source']=word(scale.get('source'),'survey provenance')
        elif basis=='design_assumption' and 'length_m' in observation:
            row['assumed_length_m']=finite(observation['length_m'],'planned dimension',.001,20)
        else:
            require('length_m' not in observation,'metric dimension must be measured or identified as an assumption')
        observed.append(row)
    uncertain=rows(spec.get('uncertainties',[]),'character uncertainties',80)
    return receipt('character-reference',{'id':identity,'observations':observed,'multiview':shared,
           'uncertainties':[word(u,'reference uncertainty') for u in uncertain],
           'scope':'documented observations and authored measurements supplied to Foundry'})


@intel('route','Route authored character requirements among procedural, licensed, and reconstruction workflows.',
       '{routes,blocked,scope}', ['production requirements never use a prototype route silently'],
       namespace='stage7',lane='R')
def route(spec):
    ref=checked_receipt(spec.get('reference'),'character-reference')
    quality=spec.get('quality')
    target=spec.get('engine')
    require(quality in ('prototype','production','frontier') and target in ('threejs','unreal','unity','offline'),
            'select an explicit quality and engine')
    memory=finite(spec.get('memory_gib',2),'available memory',.1,1024)
    budget=finite(spec.get('budget_s',30),'authoring time budget',1,100000)
    candidates={}
    for item in rows(spec.get('licensed_assets',[]),'licensed inputs',32):
        rights=provenance(item.get('provenance'))
        license_id=word(rights.get('license',''),'documented asset license')
        code=key(item.get('id'),'asset input ID')
        require(code not in candidates,'duplicate licensed input ID')
        candidates[code]={'rights':rights['rights'],'license':license_id,'redistributable':item.get('redistributable') is True,
                          'engines':rows(item.get('engines',[]),'supported engines',4),
                          'sha256':hash_value(item.get('sha256'),'licensed file digest')}
    results={}
    for feature in rows(spec.get('features'),'requested character regions',32):
        code=key(feature.get('id'),'character region')
        require(code not in results,'duplicate requirement')
        method=feature.get('method','procedural'); asset=candidates.get(feature.get('asset'))
        require(method in ('procedural','licensed','reconstruction'),'unknown character route')
        reasons=[]
        if method=='licensed':
            if not asset or asset['rights']!='approved' or target not in asset['engines']: reasons.append('licensed source and target rights required')
            elif spec.get('distribution') and not asset['redistributable']: reasons.append('redistribution approval missing')
        elif method=='reconstruction':
            if len(ref['multiview']['references'])==0 or len({o['view'] for o in ref['observations'] if o['view']})<2:
                reasons.append('provide multiple characterized views')
            if spec.get('blender_ready') is not True or memory<3 or budget<90:
                reasons.append('requires qualified local specialist and resources')
            reasons.append('sculpt and assess authored reconstruction before delivery')
        elif quality!='prototype':
            reasons.append('closed sectional prototype needs independent production geometry and artistic approval')
        results[code]={'method':method,'status':'blocked' if reasons else 'available','reasons':reasons,
                       'asset':asset if method=='licensed' else None}
    return {'routes':results,'blocked':sorted(k for k,r in results.items() if r['status']=='blocked'),
            'scope':'routing and provenance check; eligibility does not verify mesh licensing independently'}


@intel('face','Map explicit facial landmarks and apply authored jaw and shape deltas on indexed geometry.',
       '{positions,landmarks,controls,eyes,validation,scope}', ['signed opening and retained face area checks'],
       namespace='stage7',lane='R')
def face(spec):
    mesh=spec['mesh']; p,t=mesh_arrays(mesh)
    landmarks={}
    for k,v in mapping(spec.get('landmarks'),'face landmark map').items():
        key(k,'landmark')
        require(type(v) is int and 0<=v<len(p),'face landmark vertex is outside mesh')
        landmarks[k]=v
    posed=p.copy()
    controls={}
    for raw in rows(spec.get('shapes',[]),'named expressions',48):
        name=key(raw.get('id'),'expression channel')
        require(name not in controls,'duplicate expression')
        amount=finite(raw.get('weight',0),'expression weight')
        controls[name]=amount
        for i,delta in mapping(raw.get('deltas'),'authored vertex deltas').items():
            require(i.isdigit() and int(i)<len(p),'shape delta vertex is outside mesh')
            posed[int(i)]+=np.asarray(vector(delta,3,'expression delta',-.10,.10))*amount
    jaw=spec.get('jaw')
    if jaw:
        hinge=np.asarray(vector(jaw['pivot_m'],3,'jaw pivot'))
        axis=vector(jaw.get('axis',[1,0,0]),3,'jaw axis',-1,1)
        require(np.linalg.norm(axis)>.9,'jaw axis needs direction')
        angle=finite(jaw.get('degrees',0),'jaw angle',-5,45)
        for raw,weight in mapping(jaw.get('weights'),'jaw influences').items():
            require(raw.isdigit() and int(raw)<len(p),'jaw weight references unknown vertex')
            i=int(raw)
            q=qaxis(axis,math.radians(angle*finite(weight,'jaw vertex influence')))
            posed[i]=hinge+qrot(q,(posed[i]-hinge).tolist())
        controls['jaw_degrees']=angle
    eyes={}
    for code,eye in mapping(spec.get('eyes',{}),'eye anchors').items():
        key(code,'eye identifier')
        a,b=landmarks[eye['inner']],landmarks[eye['outer']]
        width=float(np.linalg.norm(p[a]-p[b]))
        require(width>.001,'eye canthi have zero separation')
        depth=finite(eye.get('depth_m',.014),'authored eye depth',.001,.06)
        eyes[code]={'center_m':((p[a]+p[b])*.5+np.array([0,depth,0])).tolist(),
                    'radius_m':finite(eye.get('radius_m',.012),'authored ocular radius',.004,.04),'canthi_width_m':width}
    a,b,c=posed[t].transpose(1,0,2)
    area=np.linalg.norm(np.cross(b-a,c-a),axis=1)
    lips=spec.get('lip_pair',[])
    require(len(lips) in (0,2) and all(i in landmarks for i in lips),'lip pair requires upper and lower landmark names')
    gap=float(posed[landmarks[lips[0]],2]-posed[landmarks[lips[1]],2]) if lips else None
    lid_gaps={}
    for code,pair in mapping(spec.get('lid_pairs',{}),'eyelid landmarks').items():
        key(code,'eyelid region')
        require(len(pair)==2 and all(i in landmarks for i in pair),'lid pairs need upper and lower vertices')
        lid_gaps[code]=float(posed[landmarks[pair[0]],2]-posed[landmarks[pair[1]],2])
    symmetry=[]
    for a,b in rows(spec.get('symmetry_pairs',[]),'symmetry pairs',24):
        require(a in landmarks and b in landmarks,'symmetry pair has unknown landmark')
        symmetry.append(float(np.linalg.norm(p[landmarks[a]]-p[landmarks[b]]*[-1,1,1])))
    return {'positions':posed.tolist(),'landmarks':{n:posed[i].tolist() for n,i in landmarks.items()},'eyes':eyes,'controls':controls,
            'validation':{'collapsed_faces':int((area<1e-10).sum()),'lip_gap_m':gap,
                          'eyelid_gaps_m':lid_gaps,'max_rest_symmetry_error_m':max(symmetry,default=None),
                          'passed':bool((area>=1e-10).all() and all(x>=-.0005 for x in lid_gaps.values()) and (gap is None or gap>=-.0005))},
            'scope':'sparse authored likeness-independent shapes; anatomical eyelids, ARKit mapping and realistic facial reconstruction pending'}


@intel('garment','Fit a modular garment from selected regions or an independent supplied mesh and transfer its skin.',
       '{mesh,clearance,component,sockets,scope}', ['posed point-to-surface clearance and body penetration estimate'],
       namespace='stage7',lane='R')
def garment(spec):
    source=spec['body']; p,t=mesh_arrays(source)
    rig=Rig(spec['skeleton'])
    offset=finite(spec.get('clearance_m',.014),'garment clearance',.002,.10)
    if 'garment' in spec:
        supplied=spec['garment']; verts,faces=mesh_arrays(supplied)
        near,_,dist,normal=nearest(p,t,verts)
        require(dist.max()<=.16,'garment is outside fit range')
        depth=((verts-near)*normal).sum(axis=1)
        fitted=verts+np.maximum(offset-depth,0)[:,None]*normal
        region=PolyMesh(fitted,faces)
    else:
        selection=set(rows(spec.get('regions'),'source body regions',24))
        require(selection and selection<=set(source['face_regions']),'unknown garment region')
        ref=PolyMesh(p,source['faces'],face_tags=source['face_regions'])
        normals=ref.vertex_normals()
        faces=[f for f,tag in zip(ref.faces,ref.face_tags) if tag in selection]
        region=PolyMesh(p+normals*offset,faces).compact()
    for _ in range(2):
        near,_,_,normal=nearest(p,t,region.verts)
        depth=((region.verts-near)*normal).sum(axis=1)
        region.verts+=np.maximum(offset-depth,0)[:,None]*normal
    target=canonical_export(region,'PROTOTYPE — garment clearance fixture')
    skin,maximum=transfer(rig,source,target,.19)
    checks=[]
    for item in [{'id':'rest','pose':{}}]+rows(spec.get('poses',[]),'garment qualification poses',6):
        pose=item['pose']
        verts=deform_mesh(rig,skin,pose,0)
        body=deform_mesh(rig,source,pose,0)
        closest,_,_,n=nearest(body,t,verts)
        signed=((verts-closest)*n).sum(axis=1)
        checks.append({'id':item['id'],'min_clearance_m':float(signed.min()),
                       'penetrating_vertices':int((signed<-.001).sum())})
    return {'mesh':skin,'clearance':checks,'component':{'role':spec.get('role','garment'),
             'material_region':key(spec.get('material_region','fabric'),'garment material'),
             'max_transfer_distance_m':maximum,'secondary_motion':'optional engine-native cloth contract pending'},
            'sockets':forward_kinematics(spec['skeleton'],{},spec.get('sockets',[]))['sockets'],
            'scope':'vertex clearance on closed body with local surface normals; edge crossings and cloth simulation pending'}


MATERIALS={
    'skin':{'base_color':'#996d55','roughness':.49,'subsurface':.21,'subsurface_color':'#be7a68'},
    'eye':{'base_color':'#486a69','roughness':.16,'ior':1.38,'clearcoat':.62},
    'hair':{'base_color':'#302820','roughness':.40,'anisotropy':.57},
    'fabric':{'base_color':'#37565b','roughness':.82,'sheen':.40},
    'leather':{'base_color':'#4f3d32','roughness':.66},
    'equipment':{'base_color':'#6f777d','roughness':.35,'metallic':.52}
}


@intel('materials','Validate character-specific PBR regions and physical detail scale.',
       '{regions,scope}', ['renderer limitations carried from the shared material contract'],
       namespace='stage7',lane='M')
def materials(spec):
    regions={}
    for raw in rows(spec.get('regions'),'character material regions',32):
        name=key(raw.get('id'),'material slot')
        kind=raw.get('kind')
        require(name not in regions and kind in MATERIALS,'duplicate or unsupported character material')
        model=pbr_contract({'id':name,**MATERIALS[kind],**mapping(raw.get('parameters',{}),'PBR edits')})
        period=finite(raw.get('texture_period_m'),'physical texture period',.002,4)
        regions[name]={'category':kind,'texture_period_m':period,'model':model}
    return {'regions':regions,'scope':'authored material values; subsurface, hair and eye shading need renderer qualification'}
