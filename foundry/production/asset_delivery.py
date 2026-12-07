"""Write a self-contained textured glTF and a low-cost render of the actual assembly."""
from __future__ import annotations

import base64
import hashlib
import io
import json
from pathlib import Path
import shutil
import tempfile

import numpy as np
from PIL import Image

from .gltf import validate_doc
from .intelligence_common import checked_receipt, intel, receipt, require
from .native_assets import asset_transform
from .native_packages import material_bindings
from .pbr import pbr_contract, pbr_gltf

ROOT=Path(__file__).resolve().parents[2]
DELIVERY=ROOT/'workspace'/'stage4-assets'
FIDELITY_DELIVERY=ROOT/'workspace'/'stage5-assets'


def unit(vector):
    return vector/np.linalg.norm(vector)


def period_for(periods, component, material):
    authored=periods[component]
    return authored[material] if isinstance(authored,dict) else authored


def smooth_corner_normals(coords, triangles, curved):
    faces=coords[triangles]
    vectors=np.cross(faces[:,1]-faces[:,0],faces[:,2]-faces[:,0])
    vectors/=np.linalg.norm(vectors,axis=1)[:,None]
    corners=np.repeat(vectors[:,None,:],3,axis=1)
    adjacent=[[] for _ in coords]
    for index,triangle in enumerate(triangles):
        for vertex in triangle:
            adjacent[vertex].append(index)
    for face in curved:
        for corner,vertex in enumerate(triangles[face]):
            nearby=vectors[adjacent[vertex]]
            matched=nearby@vectors[face]>.65
            corners[face,corner]=unit(nearby[matched].sum(axis=0))
    return corners


def gltf_assembly(package, manifest, periods):
    doc={'asset':{'version':'2.0','generator':'AAA Game Foundry'},'scenes':[{'nodes':[]}],
         'scene':0,'nodes':[],'meshes':[],'bufferViews':[],'accessors':[]}
    verts={m['id']:m for m in package['meshes']}
    binary=bytearray()
    bindings={}
    def access(values, kind, target):
        values=np.asarray(values,dtype='<u4' if kind=='SCALAR' else '<f4')
        idx=len(doc['bufferViews'])
        offset=len(binary); raw=values.tobytes()
        binary.extend(raw); binary.extend(bytes((-len(binary))%4))
        doc['bufferViews'].append({'buffer':0,'byteOffset':offset,'byteLength':len(raw),'target':target})
        row={'bufferView':idx,'componentType':5125 if kind=='SCALAR' else 5126,'count':len(values),'type':kind}
        if kind=='VEC3':
            row.update(min=values.min(0).tolist(),max=values.max(0).tolist())
        doc['accessors'].append(row)
        return idx

    nodes={}
    for component in package['components']:
        source=verts[component['mesh']]
        actual=(np.asarray(source['vertices'])-component['pivot_m']).tolist()
        transformed=asset_transform({'target':'threejs','vertices':actual,'triangles':source['triangles'],
                                     'transforms':[component['transform']]})
        coords=np.asarray(transformed['vertices']); triangles=np.asarray(transformed['triangles'])
        curved=package.get('evidence',{}).get('smooth_faces',{}).get(source['id'],[])
        normals=smooth_corner_normals(coords,triangles,curved) if curved else None
        slots=np.asarray(source['triangle_slots'])
        primitives=[]
        for i,material in enumerate(source['material_slots']):
            faces=coords[triangles[slots==i]]
            if not len(faces): continue
            norm=np.cross(faces[:,1]-faces[:,0],faces[:,2]-faces[:,0])
            norm/=np.linalg.norm(norm,axis=1)[:,None]
            uv=[]
            for face, normal in zip(faces,norm):
                axes=tuple(axis for axis in range(3) if axis!=int(np.argmax(abs(normal))))
                # Face-corner UVs preserve hard normals and a physical material repeat without welded seams.
                uv.extend(face[:,axes]/period_for(periods,component['id'],material))
            pos=faces.reshape(-1,3)
            shading=normals[slots==i].reshape(-1,3) if normals is not None else np.repeat(norm,3,axis=0)
            primitive={'attributes':{'POSITION':access(pos,'VEC3',34962),'NORMAL':access(shading,'VEC3',34962),
                                     'TEXCOORD_0':access(uv,'VEC2',34962)},'indices':access(np.arange(len(pos)),'SCALAR',34963)}
            bindings.setdefault(material,[]).append([len(doc['meshes']),len(primitives)])
            primitives.append(primitive)
        mesh=len(doc['meshes']); doc['meshes'].append({'name':source['id'],'primitives':primitives})
        t=transformed['transforms'][0]
        node={'name':component['id'],'mesh':mesh,'translation':t['position'],'rotation':t['rotation'],'scale':t['scale'],
              'extras':{'collision':component['collision'],'lod_meshes':component['lod_meshes']}}
        node_id=len(doc['nodes']); nodes[component['id']]=node_id
        doc['nodes'].append(node)
        if component['parent']:
            doc['nodes'][nodes[component['parent']]].setdefault('children',[]).append(node_id)
        else:
            doc['scenes'][0]['nodes'].append(node_id)
        for k,socket in component['sockets'].items():
            pose=asset_transform({'target':'threejs','transforms':[socket]})['transforms'][0]
            node.setdefault('children',[]).append(len(doc['nodes']))
            doc['nodes'].append({'name':k,'translation':pose['position'],'rotation':pose['rotation'],
                                 'scale':pose['scale'],'extras':{'attachment_socket':True}})
    doc['buffers']=[{'byteLength':len(binary),'uri':'data:application/octet-stream;base64,'+base64.b64encode(binary).decode()}]
    for mat in package['materials']:
        if mat['id'] in bindings:
            doc=pbr_gltf(mat,manifest,{'gltf':doc,'primitives':bindings[mat['id']]})['gltf']
    rc=validate_doc(doc)
    require(rc['valid'],f'export failed structural glTF validation: {rc["errors"][:2]}')
    return doc,rc['stats']


def package_world(package):
    meshes={m['id']:m for m in package['meshes']}
    matrices={}; result=[]
    for c in package['components']:
        t=c['transform']; q=np.asarray(t['rotation'][:3]); w=t['rotation'][3]
        skew=np.cross(q,np.eye(3)).T
        local=np.eye(4); local[:3,:3]=(np.eye(3)+2*w*skew+2*skew@skew)*np.asarray(t['scale'])
        local[:3,3]=t['position']
        matrix=matrices.get(c['parent'],np.eye(4))@local; matrices[c['id']]=matrix
        mesh=meshes[c['mesh']]
        vertices=(np.asarray(mesh['vertices'])-c['pivot_m'])@matrix[:3,:3].T+matrix[:3,3]
        result.append((mesh,vertices))
    return result


def preview(package,manifest,path,periods,width=840,height=620):
    assembly=package_world(package)
    cloud=np.vstack([xyz for _,xyz in assembly])
    facing=unit(np.array([1.,-2.3,1.24]))
    right=unit(np.cross([0.,0.,1.],facing))
    up=unit(np.cross(facing,right))
    projection=np.array([right,up,facing]).T
    projected=cloud@projection
    centre=(projected.min(0)+projected.max(0))/2
    scale=min(width*.80/max(1e-8,np.ptp(projected[:,0])),
              height*.76/max(1e-8,np.ptp(projected[:,1])))
    mats={m['id']:pbr_contract(m)['material'] for m in package['materials']}
    maps={}
    for key,value in manifest['textures'].items():
        raw=base64.b64decode(value['uri'].partition(',')[2],validate=True)
        with Image.open(io.BytesIO(raw)) as img: maps[key]=np.asarray(img.convert('RGB'),float)/255
    output=np.zeros((height,width,3),np.float32)
    vertical=np.linspace(0,1,height).reshape(-1,1,1)
    output[:]=np.array([15,25,36])+(1-vertical)*np.array([15,20,26])
    depth=np.full((height,width),-np.inf)
    directions=[(unit(np.array([-1.,-1.8,2.2])),.64),(unit(np.array([1.7,1.2,1.2])),.29)]
    for mesh,v in assembly:
        plano=v@projection-centre
        screen=np.array([width/2+plano[:,0]*scale,height/2-plano[:,1]*scale,plano[:,2]]).T
        curved=package.get('evidence',{}).get('smooth_faces',{}).get(mesh['id'],[])
        corners=smooth_corner_normals(v,np.asarray(mesh['triangles']),curved) if curved else None
        for face,(tri,index) in enumerate(zip(mesh['triangles'],mesh['triangle_slots'])):
            world=v[tri]; normal=unit(np.cross(world[1]-world[0],world[2]-world[0]))
            if normal@facing<=1e-8: continue
            points=screen[tri]; a,b,c=points
            lx,ly=np.maximum(np.floor(points[:,:2].min(0)).astype(int),0)
            hx,hy=np.minimum(np.ceil(points[:,:2].max(0)).astype(int)+1,[width,height])
            if hx<=lx or hy<=ly: continue
            Y,X=np.ogrid[ly:hy,lx:hx]
            det=(b[1]-c[1])*(a[0]-c[0])+(c[0]-b[0])*(a[1]-c[1])
            if abs(det)<1e-7: continue
            w0=((b[1]-c[1])*(X+.5-c[0])+(c[0]-b[0])*(Y+.5-c[1]))/det
            w1=((c[1]-a[1])*(X+.5-c[0])+(a[0]-c[0])*(Y+.5-c[1]))/det
            w2=1-w0-w1
            z=w0*a[2]+w1*b[2]+w2*c[2]
            sub=depth[ly:hy,lx:hx]; draw=(w0>=0)&(w1>=0)&(w2>=0)&(z>sub)
            if not np.any(draw): continue
            sub[draw]=z[draw]
            material=mats[mesh['material_slots'][index]]
            color=np.asarray(material['base_color'])[None,:]
            rough=np.array([material['roughness']])
            metal=material['metallic']
            shade=normal
            if corners is not None:
                shade=np.column_stack([w0[draw],w1[draw],w2[draw]])@corners[face]
                shade/=np.linalg.norm(shade,axis=1)[:,None]
            if material['textures']:
                local=np.asarray(mesh['vertices'])[tri][:,[0,2,1]].copy()
                local[:,2]*=-1
                local_normal=np.cross(local[1]-local[0],local[2]-local[0])
                axes=tuple(i for i in range(3) if i!=int(np.argmax(abs(local_normal))))
                mat_id=mesh['material_slots'][index]
                uv=np.column_stack([w0[draw],w1[draw],w2[draw]])@local[:,axes]/period_for(periods,mesh['id'],mat_id)
                def sample(role):
                    texture=maps[material['textures'][role]]
                    h,w=texture.shape[:2]
                    u,t=(uv%1).T
                    return texture[(t*h).astype(int),(u*w).astype(int)]
                if 'base_color' in material['textures']:
                    srgb=sample('base_color')
                    color=color*np.where(srgb<=.04045,srgb/12.92,((srgb+.055)/1.055)**2.4)
                if 'orm' in material['textures']:
                    orm=sample('orm')
                    rough=rough*orm[:,1]
                    if corners is not None: metal=metal*orm[:,2]
            light=np.full(len(shade) if corners is not None else len(rough),.25)
            for direction,intensity in directions:
                spec=np.maximum(0.,shade@unit(direction+facing))**(8+24*(1-rough))
                light+=intensity*(np.maximum(0.,shade@direction)+spec*(.12+.35*metal))
            rgb=np.clip(color*light[:,None]+np.asarray(material['emissive'])*material['emissive_strength'],0,1)**(1/2.2)*255
            output[ly:hy,lx:hx][draw]=rgb
    Image.fromarray(output.clip(0,255).astype(np.uint8)).save(path,optimize=True)


def byte_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@intel('export_asset','Validate a built textured glTF and optionally publish a scoped artifact with collision/source sidecars.',
       '{id,status,stats,path?,files?,native,visual_scope,sha256}', ['content-addressed workspace output','blocked builds cannot export'],
       namespace='production')
def export_asset(spec):
    build=checked_receipt(spec.get('build'),'constructed-asset')
    require(build['status']=='constructed-offline' and build['package'],'fix the construction report before delivery')
    write=spec.get('write',False)
    require(type(write) is bool,'write must be boolean')
    pkg=build['package']; manifest=build['material_manifest']
    if 'material_periods_m' in pkg.get('evidence',{}):
        quality=checked_receipt(spec.get('quality'),'asset-fidelity-inspection')
        require(quality['status']=='technical-review-ready' and quality.get('asset_sha256')==build['sha256'],
                'delivery requires the matching passing technical inspection')
    periods=pkg.get('evidence',{}).get('material_periods_m',build['texture_repeat_m'])
    doc,stats=gltf_assembly(pkg,manifest,periods)
    native={engine:{m['id']:material_bindings({'engine':engine,'material':m})['unsupported'] for m in pkg['materials']}
            for engine in ('unreal','unity')}
    result={'id':build['id'],'status':'validated-preview','stats':stats,'native':{'bindings':native,'status':'pending'},
            'visual_scope':'CPU preview with base-color and roughness maps; native rendering and artistic acceptance pending'}
    if not write: return receipt('asset-delivery',result)
    destination=FIDELITY_DELIVERY if 'material_periods_m' in pkg.get('evidence',{}) else DELIVERY
    root=destination.resolve()
    require(root==destination.absolute(),'delivery directory cannot redirect outside the workspace')
    root.mkdir(parents=True,exist_ok=True)
    target=root/f'{build["id"]}-{build["sha256"][:12]}'
    tmp=Path(tempfile.mkdtemp(prefix='asset-',dir=root))
    try:
        (tmp/'asset.gltf').write_text(json.dumps(doc,separators=(',',':')),encoding='utf-8')
        (tmp/'package.json').write_text(json.dumps(pkg,separators=(',',':')),encoding='utf-8')
        (tmp/'textures').mkdir()
        for name,entry in manifest['textures'].items():
            (tmp/'textures'/f'{name}.png').write_bytes(base64.b64decode(entry['uri'].partition(',')[2],validate=True))
        preview(pkg,manifest,tmp/'review.png',periods)
        files={p.relative_to(tmp).as_posix():byte_hash(p) for p in sorted(tmp.rglob('*')) if p.is_file()}
        if target.exists():
            require(target.resolve()==target and all((target/p).resolve()==target/p and (target/p).is_file() and
                    byte_hash(target/p)==sha for p,sha in files.items()),'destination contents have changed')
        else:
            tmp.rename(target)
        return receipt('asset-delivery',{**result,'status':'written','path':target.relative_to(ROOT).as_posix(),'files':files})
    finally:
        if tmp.is_dir(): shutil.rmtree(tmp)
