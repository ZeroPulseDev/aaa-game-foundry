"""Validated asset payloads, portable native material bindings and quality evidence."""
from __future__ import annotations

from pathlib import PurePosixPath

import numpy as np

from .native_assets import identifier, provenance, records, text, vector
from .native_engines import OBJ, ids, native_op, numeric, object_value, require
from .pbr import pbr_contract


def portable(value):
    value=text(value,'portable path',230); p=PurePosixPath(value)
    require(not p.is_absolute() and '..' not in p.parts and '\\' not in value and ':' not in value and p.name,
            'asset paths must be portable relatives')
    return value


@native_op('material_bindings','Map a common PBR specification to native binding names and explicit engine gaps.',{'spec':OBJ},
           '{schema,engine,profile,parameters,textures,unsupported}', ['linear color at the native boundary','unsupported fields never disappear'])
def material_bindings(spec):
    spec=object_value(spec,'spec'); engine=spec.get('engine'); profile=spec.get('profile','urp' if engine=='unity' else 'opaque')
    require((engine=='unreal' and profile=='opaque') or (engine=='unity' and profile in ('urp','hdrp')),'invalid material engine or profile')
    raw=object_value(spec.get('material'),'material'); opacity=numeric(raw.get('opacity',1),'opacity',0,1)
    data=pbr_contract({k:v for k,v in raw.items() if k not in ('opacity','uv_scale')})['material']
    uv=vector(raw.get('uv_scale',[1,1]),'UV scale',2)
    require(min(uv)>0,'UV scale must be positive')
    if engine=='unreal':
        names={'base_color':'BaseColor','metallic':'Metallic','roughness':'Roughness','emissive':'EmissiveColor'}
        slots={'base_color':'BaseColorMap','normal':'NormalMap','orm':'ORMMap','emissive':'EmissiveMap'}
    elif profile=='urp':
        names={'base_color':'_BaseColor','metallic':'_Metallic','roughness':'_Smoothness','emissive':'_EmissionColor'}
        slots={'base_color':'_BaseMap','normal':'_BumpMap','emissive':'_EmissionMap'}
    else:
        names={'base_color':'_BaseColor','metallic':'_Metallic','roughness':'_Smoothness','emissive':'_EmissiveColor'}
        slots={'base_color':'_BaseColorMap','normal':'_NormalMap','emissive':'_EmissiveColorMap'}
    params={v:data[k] for k,v in names.items()}
    params[names['emissive']]=[v*data['emissive_strength'] for v in data['emissive']]
    if engine=='unity':
        params['_Smoothness']=1-data['roughness']
    else:
        params.update({'AO':1.,'UVScaleU':float(uv[0]),'UVScaleV':float(uv[1])})
    unsupported=[]
    effects=('clearcoat','anisotropy','transmission','thickness_m','sheen','subsurface')
    unsupported.extend(k for k in effects if data[k])
    if opacity!=1: unsupported.append('transparency requires a qualified shader and render state')
    for k,d in (('ior',1.5),('specular_intensity',1),('normal_strength',1),('occlusion_strength',1)):
        if data[k]!=d: unsupported.append(k)
    if data['specular_color']!=[1,1,1]: unsupported.append('specular_color')
    expected_normal='directx' if engine=='unreal' else 'opengl'
    if data['normal_orientation']!=expected_normal and 'normal' in data['textures']:
        unsupported.append(f'normal orientation requires green-channel conversion to {expected_normal}')
    textures=[]
    for role,tid in data['textures'].items():
        if role not in slots:
            unsupported.append(f'{role} texture requires engine-specific packing or a specialized shader'); continue
        textures.append({'role':role,'parameter':slots[role],'id':tid,'space':'srgb' if role in ('base_color','emissive') else 'data',
                         **({'channels':{'occlusion':'r','roughness':'g','metallic':'b'}} if role=='orm' else {})})
    for key in ('wet_response','wet_darkening'):
        if key in raw: unsupported.append(f'{key} requires a runtime weather binding')
    return {'schema':'aaa-foundry/native-material/1','engine':engine,'profile':profile,'id':data['id'],
            'parameters':params,'textures':textures,'uv_scale':uv.tolist(),'unsupported':unsupported,
            'binding_status':'requires-editor-verification'}


def geometry(item):
    vertices=item.get('vertices'); triangles=item.get('triangles')
    require(isinstance(vertices,list) and 3<=len(vertices)<=20000,'geometry requires 3..20000 vertices')
    verts=np.asarray([vector(v,'vertex',3) for v in vertices])
    require(isinstance(triangles,list) and 1<=len(triangles)<=20000,'geometry requires 1..20000 faces')
    edges={}; faces=set()
    for face_id,face in enumerate(triangles):
        require(isinstance(face,list) and len(face)==3 and all(type(i) is int and 0<=i<len(verts) for i in face)
                and len(set(face))==3,'invalid triangle indices')
        key=tuple(sorted(face)); require(key not in faces,'duplicate triangle'); faces.add(key)
        a,b,c=verts[face]; require(np.linalg.norm(np.cross(b-a,c-a))>1e-9,'zero-area triangle')
        for i,j in zip(face,face[1:]+face[:1]):
            key=tuple(sorted((i,j))); edges.setdefault(key,[]).append((face_id,i,j))
    require(all(len(v)==1 or len(v)==2 and v[0][1:]==v[1][1:][::-1] for v in edges.values()),
            'non-manifold or inconsistent triangle winding')
    links=[[] for _ in triangles]; open_faces=set()
    for pair in edges.values():
        if len(pair)==1:
            open_faces.add(pair[0][0])
        else:
            a,b=pair[0][0],pair[1][0]
            links[a].append(b); links[b].append(a)
    unseen=set(range(len(triangles))); all_faces=np.asarray(triangles)
    while unseen:
        island=[]; stack=[unseen.pop()]
        while stack:
            index=stack.pop(); island.append(index)
            for i in links[index]:
                if i in unseen:
                    unseen.remove(i); stack.append(i)
        if not open_faces.intersection(island):
            faces_=verts[all_faces[island]]
            faces_=faces_-faces_[0,0]
            require(np.einsum('ij,ij->',faces_[:,0],np.cross(faces_[:,1],faces_[:,2]))>0,
                    'closed mesh island has reversed winding or zero volume')
    uv=[]
    for channel in item.get('uv_channels',[]):
        require(isinstance(channel,list) and len(channel)==len(verts),'UV count must match vertices')
        uv.append([vector(v,'UV coordinate',2).tolist() for v in channel])
    require(len(uv)<=8,'at most eight UV channels')
    return {'vertices':vertices,'triangles':triangles,'uv_channels':uv,'dimensions_m':(verts.max(0)-verts.min(0)).tolist(),
            'open_edges':sum(len(v)==1 for v in edges.values())}


def transform(raw):
    raw=object_value(raw,'transform'); q=vector(raw.get('rotation',[0,0,0,1]),'rotation',4)
    require(abs(np.linalg.norm(q)-1)<1e-6,'rotation quaternion must be normalized')
    scale=vector(raw.get('scale',[1,1,1]),'scale',3); require(min(scale)>0,'component scales must be positive')
    return {'position':vector(raw.get('position',[0,0,0]),'position',3).tolist(),'rotation':q.tolist(),'scale':scale.tolist()}


@native_op('package_validate','Validate a bounded asset package including hierarchy, meshes, material slots and evidence fields.',{'spec':OBJ},
           '{schema,id,package,metrics,native_acceptance}', ['invalid mesh, references and hierarchy fail before writing'])
def package_validate(spec):
    spec=object_value(spec,'package'); key=identifier(spec.get('id'),'package ID'); origin=provenance(spec.get('provenance'))
    require(origin['rights']=='approved' and origin.get('license'),'package needs approved use and a known license')
    require(spec.get('coordinates','foundry')=='foundry','author in Foundry right-handed metres')
    require(spec.get('unit_scale_m',1)==1,'package unit scale must be metres')
    materials={}; textures={}; meshes={}; metrics={}
    for entry in records(spec.get('textures',[]),'texture manifest',64):
        tid=identifier(entry.get('id'),'texture ID'); sha=entry.get('sha256'); rights=provenance(entry.get('provenance'))
        require(tid not in textures and entry.get('space') in ('data','srgb'),'duplicate texture or missing color space')
        require(rights['rights']=='approved' and rights.get('license'),'texture needs approved rights')
        require(isinstance(sha,str) and len(sha)==64 and all(c in '0123456789abcdef' for c in sha),'texture needs SHA-256')
        textures[tid]={**entry,'path':portable(entry.get('path'))}
    for m in records(spec.get('materials',[]),'materials',64):
        mid=identifier(m.get('id'),'material ID'); require(mid not in materials,'duplicate material')
        data=pbr_contract({k:v for k,v in m.items() if k not in ('opacity','uv_scale')})['material']
        material_bindings({'engine':'unreal','material':m})
        for role,tid in data['textures'].items():
            require(tid in textures and textures[tid]['space']==('srgb' if role in ('base_color','emissive') else 'data'),
                    'missing texture or color space mismatch')
        materials[mid]=m
    for row in records(spec.get('meshes',[]),'mesh payloads',32):
        mid=identifier(row.get('id'),'mesh ID'); require(mid not in meshes,'duplicate mesh')
        g=geometry(row); slots=ids(row.get('material_slots',[]),'material slots')
        require(slots and all(m in materials for m in slots),'mesh must reference defined materials')
        indices=row.get('triangle_slots',[0]*len(g['triangles']))
        require(isinstance(indices,list) and len(indices)==len(g['triangles']) and all(type(v) is int and 0<=v<len(slots) for v in indices),
                'per-triangle material indices must name mesh slots')
        if any(materials[m].get('textures') for m in slots): require(g['uv_channels'],'textured mesh needs UV0')
        files=[portable(f) for f in ids(row.get('files',[]),'geometry file references')]
        meshes[mid]={'id':mid,**g,'material_slots':slots,'triangle_slots':indices,'files':files}
        metrics[mid]={'triangles':len(g['triangles']),'uv_channels':len(g['uv_channels']),'material_slots':len(slots),
                      'dimensions_m':g['dimensions_m'],'open_edges':g['open_edges']}
    components={}
    for row in records(spec.get('components',[]),'components',64):
        cid=identifier(row.get('id'),'component ID'); mid=row.get('mesh')
        require(cid not in components and mid in meshes,'duplicate component or missing mesh')
        tr=transform(row.get('transform',{}))
        collision=row.get('collision','none'); require(collision in ('none','box','convex'),'unknown collision policy')
        lods=ids(row.get('lod_meshes',[]),'LOD meshes')
        require(len(set(lods))==len(lods) and all(lod in meshes and lod!=mid for lod in lods),'unknown or repeated LOD mesh')
        require([metrics[l]['triangles'] for l in [mid,*lods]]==sorted((metrics[l]['triangles'] for l in [mid,*lods]),reverse=True),
                'LOD triangle counts must decrease or remain equal')
        sockets={identifier(k,'socket'):transform(v) for k,v in object_value(row.get('sockets',{}),'sockets').items()}
        components[cid]={'id':cid,'mesh':mid,'parent':row.get('parent'),'transform':tr,'collision':collision,
                         'lod_meshes':lods,'sockets':sockets,'pivot_m':vector(row.get('pivot_m',[0,0,0]),'pivot',3).tolist()}
    require(components,'asset package needs at least one component')
    ordered=[]; pending=dict(components)
    while pending:
        ready=[cid for cid,c in pending.items() if c['parent'] is None or c['parent'] in ordered]
        require(ready,'component hierarchy has a missing parent or a cycle')
        ordered.extend(ready)
        for cid in ready: del pending[cid]
    interaction=spec.get('interaction')
    if interaction is not None:
        interaction=object_value(interaction,'interaction')
        require(interaction.get('kind')=='toggle_translation' and interaction.get('component') in components,'invalid fixture interaction')
        delta=vector(interaction.get('delta_m'),'interaction delta',3)
        require(0<np.linalg.norm(delta)<=10,'interaction delta must be nonzero and bounded')
        interaction={**interaction,'delta_m':delta.tolist()}
    package={'id':key,'coordinates':'foundry','unit_scale_m':1,'provenance':origin,
             'editable_sources':[portable(v) for v in ids(spec.get('editable_sources',[]),'editable sources')],
             'reference_ids':ids(spec.get('reference_ids',[]),'reference provenance IDs'),
             'materials':list(materials.values()),'textures':list(textures.values()),'meshes':list(meshes.values()),
             'components':[components[c] for c in ordered],'interaction':interaction,
             'skeleton':portable(spec['skeleton']) if spec.get('skeleton') else None,
             'animation_clips':[portable(v) for v in ids(spec.get('animation_clips',[]),'animation files')],
             'limitations':ids(spec.get('limitations',[]),'limitations'),'evidence':object_value(spec.get('evidence',{}),'evidence records')}
    require(not package['animation_clips'] or package['skeleton'],'animation clips require a skeleton reference')
    return {'schema':'aaa-foundry/native-package/1','id':key,'package':package,'metrics':metrics,'native_acceptance':'pending'}
