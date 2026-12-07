"""Bounded manufactured parts with explicit geometric features and metric UV scale."""
from __future__ import annotations

import math

import numpy as np

from ..modeling.radial import revolve_vf, sweep_vf
from .intelligence_common import integer, key, mapping, require, rows
from .native_packages import geometry
from .reference_intelligence import finite

PARTS=('bevel_block','panel','fastener','tube','stair')


def dimensions(value,n,label):
    result=rows(value,label,n)
    require(len(result)==n,f'{label} needs {n} axes')
    return [finite(v,label,1e-5,200) for v in result]


def rectangle(x,y,chamfer,z):
    return [(a,b,z) for a,b in [(-x+chamfer,-y),(x-chamfer,-y),(x,-y+chamfer),(x,y-chamfer),
                               (x-chamfer,y),(-x+chamfer,y),(-x,y-chamfer),(-x,-y+chamfer)]]


def connect(vertices, faces, slots, ring, slot):
    start=len(vertices)
    vertices.extend(ring)
    if start:
        size=len(ring)
        previous=start-size
        for i in range(size):
            j=(i+1)%size
            faces.extend([(previous+i,previous+j,start+j),(previous+i,start+j,start+i)])
        slots.extend([slot]*(2*size))


def profiled_panel(spec):
    width,height,depth=dimensions(spec.get('size_m'),3,'part size')
    w,h,d=width/2,height/2,depth/2
    bevel=finite(spec.get('bevel_m'),'part bevel',1e-5,min(w,h,d)*.48)
    chamfer=finite(spec.get('corner_m',bevel*3),'panel corner chamfer',bevel,min(w,h)*.8)
    require(chamfer>bevel,'corner chamfer must exceed edge bevel')
    verts=[]; tris=[]; slots=[]
    def add(x,y,c,z,slot):
        connect(verts,tris,slots,rectangle(x,y,c,z),slot)
    add(w-bevel,h-bevel,chamfer-bevel,-d,'surface')
    add(w,h,chamfer,-d+bevel,'edge')
    add(w,h,chamfer,d-bevel,'surface')
    add(w-bevel,h-bevel,chamfer-bevel,d,'edge')
    details={'chamfer','beveled-edge'}
    if 'opening_m' in spec:
        sx,sy=dimensions(spec['opening_m'],2,'opening size'); x,y=sx/2,sy/2
        corner=min(chamfer*.6,x*.3,y*.3)
        require(x+bevel<w-bevel and y+bevel<h-bevel and corner>bevel*.5,'opening leaves too little rim for its bevel')
        shoulder=bevel*.5
        add(x+shoulder,y+shoulder,corner+shoulder,d,'surface')
        add(x,y,corner,d-shoulder,'edge')
        mode=spec.get('opening','recess')
        require(mode in ('through','recess'),'opening is through or recess')
        if mode=='through':
            add(x,y,corner,-d+shoulder,'reveal')
            add(x+shoulder,y+shoulder,corner+shoulder,-d,'edge')
            # Close with the same annulus at the rear, preserving the physical aperture.
            first=verts[:8]
            connect(verts,tris,slots,first,'surface')
            end=len(verts)-8
            tris=[tuple(i-end if i>=end else i for i in tri) for tri in tris]
            del verts[end:]
            details.add('through-opening')
        else:
            recess=finite(spec.get('recess_m'),'recess depth',bevel,depth-bevel)
            add(x,y,corner,d-recess,'reveal')
            base=len(verts)-8
            tris.extend((base,base+i,base+i+1) for i in range(1,7)); slots.extend(['reveal']*6)
            details.add('recess')
    else:
        start=len(verts)-8
        tris.extend((start,start+i,start+i+1) for i in range(1,7)); slots.extend(['surface']*6)
    if 'through-opening' not in details:
        tris.extend((0,i+1,i) for i in range(1,7)); slots.extend(['surface']*6)
    return verts,tris,slots,details


def stair_profile(spec):
    width,run,rise=dimensions(spec.get('size_m'),3,'stair dimensions')
    count=integer(spec.get('steps'),'stair tread count',2,32)
    going,riser=run/count,rise/count
    require(going>=finite(spec.get('min_tread_m',.22),'minimum tread',.05,2) and
            riser<=finite(spec.get('max_riser_m',.2),'maximum riser',.06,1),
            'stair dimensions violate the authored tread/riser limits')
    # Each tread top and riser is shared with a continuous sidewall, not a stack of cubes.
    path=[(0.,0.),(0.,riser)]
    for i in range(count):
        path.append(((i+1)*going,(i+1)*riser))
        if i<count-1: path.append(((i+1)*going,(i+2)*riser))
    path.append((run,0.))
    verts=[(x,y-run/2,z) for x in (-width/2,width/2) for y,z in path]
    # The side profile is visible from its flat rear-bottom corner, making its triangle fan non-overlapping.
    end=len(path)-1; n=len(path); faces=[]; labels=[]
    for i in range(end-1):
        faces.extend([(end,i,i+1),(end+n,i+1+n,i+n)]); labels.extend(['surface']*2)
    for i in range(n):
        j=(i+1)%n
        faces.extend([(i,i+n,j+n),(i,j+n,j)]); labels.extend(['edge' if path[i][1]==path[j][1] and path[i][1]>0 else 'surface']*2)
    return verts,faces,labels,{'stairs','treads','risers'}


def arrays(v,f):
    vertices=np.asarray(v,float)
    triangles=[(int(poly[0]),int(poly[i]),int(poly[i+1])) for poly in f for i in range(1,len(poly)-1)]
    points=vertices[triangles]
    outward=np.einsum('ij,ij->',points[:,0],np.cross(points[:,1],points[:,2]))>0
    return vertices.tolist(),[list(t if outward else t[::-1]) for t in triangles]


def manufacture(spec):
    spec=mapping(spec,'part'); name=key(spec.get('id'),'part ID'); part=spec.get('kind')
    require(part in PARTS,'unsupported part family')
    details=set()
    if part in ('bevel_block','panel'):
        require(part=='panel' or 'opening_m' not in spec,'an aperture requires the panel family')
        v,f,slots,details=profiled_panel(spec)
    elif part=='stair':
        v,f,slots,details=stair_profile(spec)
    else:
        radius=finite(spec.get('radius_m'),'section radius',.001,3)
        if part=='fastener':
            head=finite(spec.get('head_m'),'head height',radius*.2,radius*2)
            length=finite(spec.get('length_m'),'shank length',head,10)
            v,f,_=revolve_vf([(0,-length),(.58*radius,-length),(.58*radius,-head),(radius,-head),
                (radius,-head*.18),(.83*radius,0),(0,0)],6)
            details={'fastener','hex-head','shank'}
        else:
            section=[(radius*math.cos(i*math.tau/12),radius*math.sin(i*math.tau/12)) for i in range(12)]
            path=rows(spec.get('path_m'),'tube coordinates',64)
            require(2<=len(path) and all(isinstance(p,list) and len(p)==3 for p in path),'tube needs at least two XYZ points')
            path=np.asarray([[finite(x,'tube coordinate',-200,200) for x in p] for p in path])
            v,f,_=sweep_vf(path,section,caps=True)
            details={'swept-route'}
        slots=['surface']*sum(len(poly)-2 for poly in f)
    vertices,triangles=arrays(v,f)
    material=mapping(spec.get('regions'),'material region assignments')
    require('surface' in material and set(material)<={'surface','edge','reveal'},'assign surface, edge and reveal materials')
    require('through-opening' not in details and 'recess' not in details or 'reveal' in material,'an aperture needs an explicit reveal material')
    indices=[]
    face_material=[key(material.get(slot,material['surface']),'slot material') for slot in slots]
    materials=list(dict.fromkeys(face_material))
    indices=[materials.index(m) for m in face_material]
    period=finite(spec.get('texture_repeat_m',.25),'physical texture period',.005,10)
    uv=[[(x+z*.19)/period,(y+z*.38)/period] for x,y,z in vertices]
    mesh={'id':name,'vertices':vertices,'triangles':triangles,'material_slots':materials,'triangle_slots':indices,'uv_channels':[uv],'files':[]}
    result=geometry(mesh)
    require(result['open_edges']==0,'manufactured geometry failed closed-mesh validation')
    return {'mesh':mesh,'features':sorted(details),'texture_repeat_m':period,'dimensions_m':result['dimensions_m'],
            'triangles':len(triangles)}
