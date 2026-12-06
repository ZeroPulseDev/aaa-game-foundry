"""Reference briefs, deterministic interchange math and independent acceptance records."""
from __future__ import annotations

from pathlib import PurePosixPath
import re

import numpy as np

from .native_engines import OBJ, ids, native_op, numeric, object_value, require

PILLARS = ('geometry','materials','motion','environment','gameplay','interface')
REFERENCE_KINDS = ('technical','appearance','gameplay','interface','quality_standard')
BASES = {
    'foundry':(np.eye(3),1.), 'blender':(np.eye(3),1.), 'native-cpp':(np.eye(3),1.),
    'unity':(np.asarray([[1,0,0],[0,0,1],[0,1,0]]),1.),
    'unreal':(np.asarray([[0,1,0],[1,0,0],[0,0,1]]),100.),
    'threejs':(np.asarray([[1,0,0],[0,0,1],[0,-1,0]]),1.),
}
CHANNELS = ('mesh_hierarchy','material_slots','textures','uv_channels','skeleton','skin_weights','animation_clips',
            'collision','lods','sockets','pivots','editable_source','normals','tangents')
OUTPUTS = {'blender':{'glb','gltf','fbx','blend'}, 'unity':{'glb','gltf','fbx'}, 'unreal':{'glb','gltf','fbx'},
           'threejs':{'glb','gltf'}, 'native-cpp':{'json'}}


def text(value,name,maximum=1024):
    require(isinstance(value,str) and 0<len(value.strip())<=maximum,f'{name} needs nonempty text of up to {maximum} characters')
    return value.strip()


def identifier(value,name):
    require(isinstance(value,str) and re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.:-]{0,119}',value),f'invalid {name}')
    return value


def records(value,name,maximum):
    require(isinstance(value,list) and len(value)<=maximum,f'{name} needs at most {maximum} items')
    return [object_value(item,name) for item in value]


def vector(value,name,n):
    require(isinstance(value,list) and len(value)==n,f'{name} needs {n} components')
    return np.asarray([numeric(v,name,-10**8,10**8) for v in value],float)


def provenance(value):
    value=object_value(value,'provenance')
    source=text(value.get('source'),'provenance source',400)
    rights=value.get('rights')
    require(rights in ('approved','reference_only','restricted','unknown'),'unrecognized usage rights')
    out={'source':source,'rights':rights}
    if 'license' in value:
        out['license']=text(value['license'],'license evidence',400)
    return out


@native_op('reference_spec','Compile a cold or warm reference brief with classified observations and explicit uncertainty.',{'spec':OBJ},
           '{schema,prompt,brief_kind,pillars,references}', ['only documented technical dimensions become measurements'])
def reference_spec(spec):
    spec=object_value(spec,'spec')
    prompt=text(spec.get('prompt'),'prompt',12000)
    kind=spec.get('brief_kind','cold')
    require(kind in ('cold','warm'),'brief kind is cold or warm')
    raw=object_value(spec.get('pillars',{}),'quality pillars')
    require(raw.keys()<=set(PILLARS),'unknown quality pillar')
    pillars={p:{'intent':text(raw[p],p,1500),'state':'specified'} if p in raw else {'state':'unspecified'} for p in PILLARS}
    seen=set(); references=[]
    for row in records(spec.get('references',[]),'references',48):
        key=identifier(row.get('id'),'reference id'); purpose=row.get('kind')
        require(key not in seen and purpose in REFERENCE_KINDS,'duplicate reference ID or unknown purpose')
        seen.add(key)
        concerns=ids(row.get('pillars',[]),'reference pillars')
        require(set(concerns)<=set(PILLARS),'reference uses an unknown pillar')
        measurements=[]
        for item in records(row.get('dimensions',[]),'dimension claims',24):
            require(purpose=='technical' and item.get('basis') in ('measured','manufacturer_drawing','user_dimensioned'),
                    'appearance references cannot establish physical dimensions', 'record an aesthetic observation or provide technical measurement evidence')
            measurements.append({'feature':text(item.get('feature'),'feature name',150),
                                 'metres':numeric(item.get('metres'),'physical dimension',1e-8,10**7),
                                 'basis':item['basis'],'evidence':text(item.get('evidence'),'dimension evidence',350)})
        reference={'id':key,'kind':purpose,'observation':text(row.get('observation'),'reference observation',2000),
                   'pillars':sorted(set(concerns)),'provenance':provenance(row.get('provenance')),'dimensions':measurements}
        if 'uncertainty' in row:
            reference['uncertainty']=text(row['uncertainty'],'uncertainty',1000)
        elif not measurements:
            reference['uncertainty']='appearance or intent only; exact dimensions and occluded construction are unknown'
        references.append(reference)
    return {'schema':'aaa-foundry/reference-production/1','prompt':prompt,'brief_kind':kind,'pillars':pillars,'references':references}


@native_op('asset_plan','Validate a canonical asset and derive engine coordinate and import contracts for selected outputs.',{'spec':OBJ},
           '{schema,asset,source,channels,targets}', ['one metric source','component transforms and winding conversion are explicit'])
def asset_plan(spec):
    spec=object_value(spec,'spec'); key=identifier(spec.get('id'),'asset ID'); src=provenance(spec.get('provenance'))
    require(src['rights']=='approved','asset export requires approved use rights','record source and permitted output scope')
    requested=ids(spec.get('channels',[]),'asset channels')
    require(set(requested)<=set(CHANNELS) and len(set(requested))==len(requested),'unknown or duplicated asset channel')
    plans={}
    for row in records(spec.get('targets',[]),'targets',12):
        engine,fmt=row.get('engine'),row.get('format')
        require(engine in OUTPUTS and fmt in OUTPUTS[engine],'format is unsupported for the selected engine')
        name=f'{engine}:{fmt}'
        require(name not in plans,'duplicated output target')
        basis,factor=BASES[engine]
        mapped=set(requested)
        # Target-specific asset channels still require an editor check or a sidecar.
        sidecar=mapped & {'collision','lods','sockets','pivots','editable_source'}
        if fmt=='blend': sidecar=set()
        if fmt=='json': sidecar=mapped
        plans[name]={'engine':engine,'format':fmt,'basis':basis.tolist(),'length_scale':factor,
                     'reverse_winding':float(np.linalg.det(basis))<0,'sidecar_channels':sorted(sidecar),
                     'basis_scope':'direct_native_construction_only',
                     'payload_coordinates':'gltf-y-up-metres' if fmt in ('glb','gltf') else 'explicit-source-axis-and-unit-metadata',
                     'import_conversion_owner':'target_importer',
                     'payload_channels':sorted(mapped-sidecar),'import_status':'unverified',
                     'required_checks':['root scale and forward axis','mesh hierarchy, pivots and material slots','texture color space and normal convention',
                                        'UV, skeleton, skinning and playback where present','collision, LODs and sockets where present']}
    require(plans,'declare at least one target output')
    return {'schema':'aaa-foundry/native-asset/1','asset':key,'source':src,'coordinates':'right-handed-z-up-y-forward-metres',
            'channels':sorted(requested),'targets':plans}


@native_op('asset_transform','Convert flat transforms, directions, tangent signs and triangle winding between supported bases.',{'spec':OBJ},
           '{target,transforms,vertices,normals,tangents,triangles}', ['unit conversion applies to lengths only','reflection also reverses winding'])
def asset_transform(spec):
    spec=object_value(spec,'spec')
    source,target=spec.get('source','foundry'),spec.get('target')
    require(source in BASES and target in BASES,'unknown coordinate source or target')
    a,s=BASES[source]; b,t=BASES[target]
    basis=b@a.T; factor=t/s; sign=1 if np.linalg.det(basis)>0 else -1

    def rows(key,fn):
        values=spec.get(key,[])
        require(isinstance(values,list) and len(values)<=20000,f'{key} exceeds the reference fixture budget')
        return [fn(v) for v in values]

    def transform(raw):
        raw=object_value(raw,'transform')
        q=vector(raw.get('rotation',[0,0,0,1]),'rotation quaternion',4)
        require(abs(np.linalg.norm(q)-1)<1e-6,'quaternion must have unit length')
        return {'position':(basis@vector(raw.get('position',[0,0,0]),'position',3)*factor).tolist(),
                'rotation':(sign*basis@q[:3]).tolist()+[float(q[3])],
                'scale':(abs(basis)@vector(raw.get('scale',[1,1,1]),'scale',3)).tolist()}

    vertices=rows('vertices',lambda v:(basis@vector(v,'vertex',3)*factor).tolist())

    def triangle(value):
        require(isinstance(value,list) and len(value)==3 and all(type(v) is int and 0<=v<len(vertices) for v in value)
                and len(set(value))==3,'invalid triangle indices')
        return value if sign>0 else [value[0],value[2],value[1]]

    def tangent(value):
        v=vector(value,'tangent',4)
        require(v[3] in (-1,1),'tangent handedness must be +1 or -1')
        return (basis@v[:3]).tolist()+[float(v[3]*sign)]

    normals=rows('normals',lambda v:(basis@vector(v,'normal',3)).tolist())
    tangents=rows('tangents',tangent)
    require((not normals or len(normals)==len(vertices)) and (not tangents or len(tangents)==len(vertices)),
            'normal and tangent attributes must align with mesh vertices')
    return {'target':target,'transforms':rows('transforms',transform),'vertices':vertices,'normals':normals,
            'tangents':tangents,'triangles':rows('triangles',triangle)}


@native_op('acceptance','Evaluate technical and artistic evidence records and limit repair to affected components.',{'spec':OBJ},
           '{schema,technical,artistic,ready_for_owner,repair_components,attempts_left}',
           ['artistic and technical gates stay independent','prototype assets cannot qualify as production'])
def acceptance(spec):
    spec=object_value(spec,'spec'); attempts=spec.get('attempt',0)
    require(type(attempts) is int and 0<=attempts<=3,'repair attempt must be an integer from zero to three')
    quality=spec.get('quality','production')
    require(quality in ('production','prototype'),'quality must be production or prototype')
    prototype=spec.get('prototype_asset',False)
    require(type(prototype) is bool,'prototype_asset needs an explicit boolean')
    channels={'technical':('geometry','import','runtime'),'artistic':PILLARS}
    output={}; components=set(); defect_codes={'primitive','missing_detail','generic_material','invalid_topology',
        'bad_proportions','stiff_motion','intersection','floating','broken_interaction','nonfunctional_ui','unsupported_graphics'}
    for group,required in channels.items():
        evidence=object_value(spec.get(group,{}),group)
        require(evidence.keys()<=set(required),f'unknown {group} acceptance check')
        missing=[]; failed=[]
        for item in required:
            record=evidence.get(item)
            if record is None:
                missing.append(item)
                continue
            record=object_value(record,item)
            require(record.get('status') in ('pass','fail','pending'),f'{item} needs a clear status')
            if record['status']=='pending':
                missing.append(item); continue
            artifact=text(record.get('artifact'),'evidence path',240)
            path=PurePosixPath(artifact)
            require(not path.is_absolute() and '..' not in path.parts and ':' not in artifact and '\\' not in artifact,
                    'evidence artifact must be a portable relative path')
            digest=record.get('sha256','')
            require(isinstance(digest,str) and re.fullmatch('[a-f0-9]{64}',digest),'evidence requires SHA-256')
            if record['status']=='fail':
                require(record.get('defect') in defect_codes,'record a recognized rejection reason')
                failed.append({'check':item,'defect':record['defect']})
                components.add(identifier(record.get('component'),'repair component'))
        output[group]={'ready':not missing and not failed,'missing':missing,'failed':failed}
    result=all(s['ready'] for s in output.values()) and (not prototype or quality=='prototype')
    return {'schema':'aaa-foundry/native-acceptance/1',**output,'ready_for_owner':result,
            'quality_blocker':'prototype asset requires approved production art' if quality=='production' and prototype else None,
            'repair_components':sorted(components) if attempts<3 else [],'attempts_left':3-attempts,
            'evidence_scope':'supplied evidence record validation; inspect actual files and native captures before acceptance'}
