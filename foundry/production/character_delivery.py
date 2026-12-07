"""Stage 7 asset delivery and evidence gates without native claims."""
from __future__ import annotations

import math

from .character_skin import mesh_arrays
from .gltf import validate_doc
from .gltf_character import export_character, gltf_skinning_reference, conv_v
from .intelligence_common import intel, key, mapping, receipt, require, rows
from .native_engines import _at_least,catalog
from .pbr import pbr_gltf
from .reference_intelligence import finite
from .rig import Rig,lbs,weights_report
from .animation import sample_clip


@intel('asset','Export and independently validate a skinned modular prototype with qualified material slots.',
       '{gltf,metrics,validation,scope}', ['existing glTF independent skin evaluator','named material and garment slots'],
       namespace='stage7',lane='R')
def asset(spec):
    character=spec['character']; rig=Rig(character['skeleton'])
    body=spec['body']
    bundle={k:[] for k in ('positions','normals','uvs','weights','joints','indices')}
    bundle['label']='PROTOTYPE — organic character engineering; artistic acceptance pending'
    parts=[{'mesh':body,'slot':'skin'},*rows(spec.get('parts',[]),'character parts',8)]
    definitions=mapping(spec.get('materials'),'character materials')['regions']
    groups=[]
    bound=[]
    material_limits={'glTF has no standard skin subsurface model',
                     'UV charts and tangent consistency require asset-specific qualification'}
    for part in parts:
        mesh=part['mesh']; xyz,_=mesh_arrays(mesh)
        require(weights_report(rig,mesh)['valid'],'character part has invalid skin weights')
        require(all(len(mesh[k])==len(xyz) for k in ('normals','uvs')),'character part needs normal and UV coordinates')
        offset=len(bundle['positions'])
        triangle_indices=[i+offset for i in mesh['indices']]
        for k in ('positions','normals','uvs','weights','joints'):
            bundle[k].extend(mesh[k])
        bundle['indices'].extend(triangle_indices)
        slot=key(part.get('slot'),'material slot')
        require(slot in definitions,'part material slot is absent from the character material record')
        model=definitions[slot]['model']
        m=model['material']
        material_limits.update(model['compatibility']['gltf']['limitations'])
        bound.append(m)
        mat={'name':slot,'base_color':m['base_color'],'metallic':m['metallic'],'roughness':m['roughness']}
        groups.append((triangle_indices,mat))
    clips=rows(spec.get('clips',[]),'export clips',8)
    require(len(bundle['positions'])<=16000,'character asset budget exceeded')
    result=export_character(character,bundle,clips,texture='none',groups=groups)
    doc=result['gltf']
    texture_manifest=spec.get('texture_manifest')
    require(texture_manifest is not None or not any(m['textures'] for m in bound),
            'bind the declared material texture IDs to an explicit texture manifest')
    if texture_manifest is not None:
        available=mapping(texture_manifest.get('textures'),'texture manifest entries')
        for i,m in enumerate(bound):
            require(set(m['textures'].values())<=available.keys(),'a declared character texture is absent from the manifest')
            doc=pbr_gltf(m,texture_manifest,{'gltf':doc,'primitives':[[0,i]]})['gltf']
            doc['materials'][i]=doc['materials'].pop()
            doc['meshes'][0]['primitives'][i]['material']=i
    else:
        material_limits.add('untextured export carries base color, metalness and roughness only')
    validation=validate_doc(doc)
    require(validation['valid'],'character export did not validate')
    sample_time=(clips[0]['duration_s']*.4) if clips else 0.
    pose=sample_clip(clips[0],sample_time,rig) if clips else {}
    gold=lbs(rig,bundle,pose)[0]
    check=gltf_skinning_reference(doc,0 if clips else None,sample_time)
    residual=max(math.dist(conv_v(p),q) for p,q in zip(gold,check))
    require(len(check)==len(gold) and residual<1e-5,'glTF independent skin evaluator differs from authored pose')
    return {'gltf':doc,'metrics':{'vertices':result['vertices'],'triangles':result['triangles'],'joints':result['joints'],
                    'animation_names':result['animations'],'material_slots':len(groups),'max_skin_error_m':residual},
            'validation':validation,'material_limits':sorted(material_limits),
            'scope':'engineering export, LBS interchange and qualified PBR bindings; native and artistic verification pending'}


@intel('inspect','Collect six-pillar character evidence with distinct technical and artistic gates.',
       '{status,pillars,blocking,scope}', ['open measurements stay open','prototype cannot qualify production art'],
       namespace='stage7',lane='R')
def inspect(spec):
    geo=mapping(spec.get('geometry',{}),'geometry evidence')
    skin=mapping(spec.get('deformation',{}),'deformation evidence')
    motion=mapping(spec.get('motion',{}),'motion evidence')
    cloth=rows(spec.get('clearance',[]),'garment clearances',8)
    required=spec.get('quality','prototype')
    require(required in ('prototype','production','frontier'),'select intended quality')
    drift=finite(spec.get('max_drift_m',.035),'planted drift threshold',.001,.5)
    pillars={
        'anatomy':'review' if spec.get('reference') else 'missing',
        'organic_geometry':'verified' if geo.get('watertight') and geo.get('components')==1 else 'missing',
        'skinning':'verified' if skin.get('poses') and all(p['corrected']['collapsed_triangles']==0 and
            p['corrected']['self_intersections']==0 for p in skin['poses']) else 'review',
        'clothing':'verified' if cloth and all(r['penetrating_vertices']==0 for r in cloth) else 'review',
        'motion':'verified' if motion.get('contacts') and all(c['after']['drift_m']<=drift for c in motion['contacts']) else 'review',
        'material':'review' if spec.get('materials') else 'missing',
        'gameplay':'verified' if (spec.get('gameplay') or {}).get('changed_objectives') else 'review',
    }
    six={'geometry':pillars['organic_geometry'],'materials':pillars['material'],'motion':pillars['motion'],
         'environment':'not-evaluated','gameplay':pillars['gameplay'],'interface':'not-evaluated'}
    blocking=[n for n,v in pillars.items() if v=='missing']
    if required!='prototype': blocking.append('production likeness, materials, deformation and runtime need independent acceptance')
    return receipt('character-inspection',{'status':'repair-required' if blocking else 'technical-review-ready',
          'pillars':pillars,'six_pillar_summary':six,'blocking':blocking,'artistic_acceptance':'pending',
          'scope':'bounded engineering evidence with review still required wherever indicated'})


TARGETS={
    'unreal':{
        'skeletal':['Skeletal Mesh and Skeleton asset',[]],'retarget':['IK Rig and IK Retargeter',['IKRig']],
        'control':['Control Rig and pose-driven correctives',['ControlRig']],
        'motion':['Animation Blueprint, montage and Character Movement',[]],
        'cloth':['Chaos Cloth asset and constraints',['ChaosClothAsset']],
        'hair':['Groom binding',['HairStrands']]
    },
    'unity':{
        'skeletal':['SkinnedMeshRenderer and imported Generic or Humanoid Avatar',[]],
        'retarget':['Humanoid Avatar or explicit Generic mapping',[]],
        'control':['Animation Rigging and SkinnedMeshRenderer blend shapes',['com.unity.animation.rigging']],
        'motion':['Animator, blend trees, root motion and CharacterController',[]],
        'cloth':['Cloth with authored constraints',[]],'camera':['Cinemachine',['com.unity.cinemachine']]
    }
}


@intel('native_character','Resolve versioned character API routes and project dependencies.',
       '{engine,status,routes,maturity,blockers}', ['native compilation and playtest require isolated verification'],
       namespace='stage7',lane='R')
def native_character(spec):
    engine=spec.get('engine')
    require(engine in TARGETS,'select Unity or Unreal')
    configured=rows(spec.get('packages',[]),'detected editor packages',64)
    wanted=rows(spec.get('features',list(TARGETS[engine])),'character requests',7)
    require(wanted and len(wanted)==len(set(wanted)) and set(wanted)<=TARGETS[engine].keys(),'unknown or duplicate character route')
    version=catalog()['providers'][engine]['editor_min']
    missing=[] if _at_least(spec.get('editor_version'),version) else ['editor version unavailable or below supported minimum']
    routes={}
    for name in wanted:
        api,deps=TARGETS[engine][name]
        gaps=[p for p in deps if p not in configured]
        missing.extend(gaps)
        routes[name]={'api':api,'packages':deps,'missing':gaps,'execution':'pending'}
    return {'engine':engine,'status':'blocked' if missing else 'configured-offline','maturity':'L1',
            'routes':routes,'blockers':sorted(set(missing)),
            'evidence_needed':['isolated project import','bind and animated pose comparison','native input and clip event check']}
