"""Bounded topology-aware skinning, weight transfer, and deformation diagnostics."""
from __future__ import annotations

import numpy as np

from ..modeling.geom import TriGrid
from ..modeling.mesh import PolyMesh
from ..modeling.validate import self_intersections
from .intelligence_common import intel, integer, key, mapping, require, rows
from .organic_character import vector, volume
from .reference_intelligence import finite
from .rig import Rig, apply_constraints_pose, lbs, qconj, qmul, qrot, skin_transforms, weights_report


def mesh_arrays(mesh):
    xyz=np.asarray([vector(p,3,'rest vertex') for p in rows(mesh.get('positions'),'vertices',16000)])
    indices=np.asarray(rows(mesh.get('indices'),'triangle indices',72000))
    require(len(xyz)>=3 and len(indices)>=3 and len(indices)%3==0 and indices.dtype.kind in 'iu'
            and indices.min()>=0 and indices.max()<len(xyz),'invalid indexed triangle mesh')
    tri=indices.reshape(-1,3)
    a,b,c=xyz[tri].transpose(1,0,2)
    require((np.linalg.norm(np.cross(b-a,c-a),axis=1)>1e-10).all(),'mesh has degenerate triangles')
    return xyz,tri


def pack(data, weights, limit):
    best=np.argsort(-weights,axis=1,kind='stable')[:,:limit]
    selected=np.take_along_axis(weights,best,axis=1)
    selected[selected<1e-4]=0
    require(np.all(selected.sum(axis=1)>0),'weight policy left one or more vertices without influences')
    selected/=selected.sum(axis=1,keepdims=True)
    best=np.pad(best,((0,0),(0,4-limit)))
    selected=np.pad(selected,((0,0),(0,4-limit)))
    return {**data,'joints':best.tolist(),'weights':selected.tolist()}


def dense(rig, mesh):
    verdict=weights_report(rig,mesh)
    require(verdict['valid'],'source skin weights are invalid')
    out=np.zeros((len(mesh['positions']),len(rig.names)))
    for i,(ids,values) in enumerate(zip(mesh['joints'],mesh['weights'])):
        for j,v in zip(ids,values):
            if v: out[i,j]=v
    return out


@intel('weights','Bind an indexed rest mesh with envelopes, graph diffusion and explicit barriers.',
       '{mesh,validation,diagnostics,scope}', ['bounded automatic influences','pinned weights and semantic side masks survive diffusion'],
       namespace='stage7',lane='R')
def weights(spec):
    mesh=mapping(spec.get('mesh'),'rest mesh')
    xyz,tri=mesh_arrays(mesh)
    rig=Rig(spec['skeleton'])
    require(1<=len(rig.names)<=150,'rig exceeds weighting budget')
    allowed=rows(spec.get('allowed_joints',rig.names),'eligible joints',150)
    require(allowed and len(set(allowed))==len(allowed) and set(allowed)<=rig.index.keys(),'invalid bone whitelist')
    limit=integer(spec.get('max_influences',min(4,len(rig.names))),'maximum influences',1,min(4,len(rig.names)))
    head,tail=np.asarray(rig.head),np.asarray(rig.tail)
    bone=tail-head
    axis=(xyz[:,None]-head[None,:])
    t=(axis*bone[None,:]).sum(axis=2)/np.maximum(1e-12,(bone**2).sum(axis=1))
    d=np.linalg.norm(axis-np.clip(t,0,1)[:,:,None]*bone[None,:],axis=2)
    eps=finite(spec.get('falloff_m',.032),'weight falloff in metres',.001,.5)
    envelopes=mapping(spec.get('envelopes',{}),'bone envelopes')
    require(set(envelopes)<=set(allowed),'envelope targets an excluded joint')
    offsets=np.array([finite(envelopes.get(j,0),'bone envelope radius',0,.6) for j in rig.names])
    valid=np.broadcast_to([n in allowed for n in rig.names],d.shape).copy()
    mirror=spec.get('mirror',False)
    if mirror:
        center=abs(xyz[:,0])<finite(spec.get('midline_m',.028),'midline band',.001,.2)
        for i,n in enumerate(rig.names):
            if n.endswith(('_L','_R')):
                valid[:,i]&=center|(xyz[:,0]>0 if n.endswith('_L') else xyz[:,0]<0)
    score=(np.maximum(d-offsets,0)**2+eps**2)**-2
    score[~valid]=0
    require(np.all(score.sum(axis=1)>0),'bone masks exclude all joints for a vertex')
    score/=score.sum(axis=1,keepdims=True)
    pinned={}
    for pin in rows(spec.get('pins',[]),'weight pins',128):
        i=integer(pin.get('vertex'),'pinned vertex',0,len(xyz)-1)
        joint=pin.get('joint')
        require(i not in pinned and joint in allowed and valid[i,rig.index[joint]],'invalid or duplicate weight pin')
        pinned[i]=rig.index[joint]
    for i,j in pinned.items(): score[i]=0; score[i,j]=1
    seed=score.copy()
    edges=PolyMesh(xyz,tri).edges()
    removed=set()
    mesh_edges={tuple(e) for e in edges}
    for pair in rows(spec.get('barriers',[]),'smoothing barriers',4096):
        require(len(pair)==2 and all(type(x) is int for x in pair),'barrier needs two vertex indices')
        edge=tuple(sorted(pair))
        require(edge in mesh_edges,'barrier edge is absent from the mesh')
        removed.add(edge)
    edges=np.asarray([e for e in edges if tuple(e) not in removed],int).reshape(-1,2)
    a,b=np.concatenate((edges,edges[:,::-1]),axis=0).T
    diffusion=1/np.maximum(.004,np.linalg.norm(xyz[a]-xyz[b],axis=1))
    denominator=np.bincount(a,weights=diffusion,minlength=len(xyz))
    for _ in range(integer(spec.get('iterations',5),'diffusion iterations',0,18)):
        smoothed=np.zeros_like(score)
        np.add.at(smoothed,a,score[b]*diffusion[:,None])
        score=.36*seed+.64*smoothed/np.maximum(1e-12,denominator[:,None])
        score[~valid]=0
        score/=score.sum(axis=1,keepdims=True)
        for i,j in pinned.items(): score[i]=0; score[i,j]=1
    result=pack(mesh,score,limit)
    used={j for ids,ws in zip(result['joints'],result['weights']) for j,w in zip(ids,ws) if w}
    return {'mesh':result,'validation':weights_report(rig,result,limit),'diagnostics':{'vertices':len(xyz),
         'bound_joints':[rig.names[i] for i in sorted(used)],'pinned_vertices':len(pinned),'barriers':len(removed)},
         'scope':'distance envelope and mesh-edge diffusion; not volumetric heat or artistic acceptance'}


def nearest(source_xyz,source_tri,query):
    grid=TriGrid(source_xyz,source_tri,cell=max(.012,float(np.ptp(source_xyz,axis=0).max())/28))
    closest, ids, dist=grid.nearest(query)
    return closest, ids, dist,grid.fn[ids]


def transfer(rig, source, target, distance):
    p,t=mesh_arrays(source)
    q,_=mesh_arrays(target)
    closest,face,dist,_=nearest(p,t,q)
    require(np.all(dist<=distance),'target is outside the bounded weight transfer distance')
    a,b,c=p[t[face]].transpose(1,0,2)
    u,v=b-a,c-a
    rel=closest-a
    dot=lambda x,y: (x*y).sum(axis=1)
    uu,uv,vv=dot(u,u),dot(u,v),dot(v,v)
    den=uu*vv-uv*uv
    x=(vv*dot(rel,u)-uv*dot(rel,v))/den
    y=(uu*dot(rel,v)-uv*dot(rel,u))/den
    bary=np.clip(np.column_stack((1-x-y,x,y)),0,1)
    bary/=bary.sum(axis=1,keepdims=True)
    result=pack(target,(dense(rig,source)[t[face]]*bary[:,:,None]).sum(axis=1),min(4,len(rig.names)))
    return result,float(dist.max())


@intel('transfer','Transfer validated weights to a compatible mesh using closest triangles and barycentric interpolation.',
       '{mesh,diagnostics,validation,scope}', ['strict distance cutoff','same rest coordinates and skeleton required'],
       namespace='stage7',lane='R')
def transfer_weights(spec):
    rig=Rig(spec['skeleton'])
    target,maximum=transfer(rig,spec['source'],spec['target'],finite(spec.get('max_distance_m',.09),'transfer bound',.001,.5))
    return {'mesh':target,'diagnostics':{'max_distance_m':maximum},'validation':weights_report(rig,target),
            'scope':'nearest surface, same skeleton; review ambiguity at contacting limbs and garment boundaries'}


def dual_quaternion(rig,mesh,pose):
    transforms=skin_transforms(rig,rig.fk(pose))
    divided=np.asarray([q for q,_ in transforms])
    dual=np.asarray([[x*.5 for x in qmul([*t,0.],q)] for q,t in transforms])
    output=[]
    for v,j,w in zip(mesh['positions'],mesh['joints'],mesh['weights']):
        real=divided[j]; shadow=dual[j]
        signed=np.where(real@real[np.argmax(w)]<0,-1.,1.)*w
        r=signed@real
        scale=np.linalg.norm(r)
        r=r/scale
        d=signed@shadow/scale
        t=qmul(d.tolist(),qconj(r.tolist()))[:3]
        output.append(np.asarray(qrot(r.tolist(),v))+2*np.asarray(t))
    return np.asarray(output)


def deform_mesh(rig,data,pose,blend):
    result=np.asarray(lbs(rig,data,pose)[0])
    return (1-blend)*result+blend*dual_quaternion(rig,data,pose) if blend else result


@intel('deform','Measure posed skin deformation and compare LBS with bounded dual quaternion correction.',
       '{poses,scope}', ['evaluate authored bend poses','positive-volume and edge metrics are separate from visual approval'],
       namespace='stage7',lane='R')
def deformation(spec):
    mesh=spec['mesh']; p,t=mesh_arrays(mesh)
    rig=Rig(spec['skeleton'])
    require(weights_report(rig,mesh)['valid'],'invalid skin weights')
    edges=PolyMesh(p,t).edges()
    length=np.linalg.norm(p[edges[:,1]]-p[edges[:,0]],axis=1)
    require((length>1e-10).all(),'invalid zero-length mesh edges')
    rest=volume(p,t)
    closed=not PolyMesh(p,t).boundary_edges()
    check_cross=spec.get('check_intersections',False)
    require(not check_cross or len(t)<=8000,'intersection budget exceeded')
    blend=finite(spec.get('correction',1.),'corrective blend')
    probes={}
    center=(p[edges[:,1]]+p[edges[:,0]])*.5
    for j in rows(spec.get('probe_joints',[]),'joint region probes',24):
        require(j in rig.index and j not in probes,'unknown or duplicate deformation probe')
        i=rig.index[j]
        mask=np.linalg.norm(center-np.asarray(rig.head[i]),axis=1)<=max(.04,min(.17,rig.length[i]*.4))
        if mask.any(): probes[j]=mask
    poses=[]
    for item in rows(spec.get('poses',[]),'bent poses',12):
        name=key(item.get('id'),'pose ID'); pose=mapping(item.get('pose'),'local joint pose')
        require(all(n in rig.index for n in pose),'pose refers to an unknown joint')
        for v in pose.values():
            if "r" in v: require(abs(np.linalg.norm(vector(v['r'],4,'joint rotation',-1,1))-1)<1e-5,'invalid unit quaternion')
            if "t" in v: vector(v['t'],3,'joint translation')
        _,violations=apply_constraints_pose(rig,pose)
        base=deform_mesh(rig,mesh,pose,0)
        fixed=(1-blend)*base+blend*dual_quaternion(rig,mesh,pose) if blend else base
        def metrics(x):
            side=np.linalg.norm(x[edges[:,1]]-x[edges[:,0]],axis=1)/length
            a,b,c=x[t].transpose(1,0,2)
            area_vec=np.cross(b-a,c-a)
            area=np.linalg.norm(area_vec,axis=1)
            evaluated=PolyMesh(x,t)
            smooth=evaluated.vertex_normals()[t].mean(axis=1)
            return {'edge_ratio_p05':float(np.quantile(side,.05)),'edge_ratio_p95':float(np.quantile(side,.95)),
                    'volume_ratio':float(volume(x,t)/rest) if closed and abs(rest)>1e-9 else None,
                    'collapsed_triangles':int((area<1e-9).sum()),
                    'opposing_face_normals':int(((area_vec*smooth).sum(axis=1)<0).sum()),
                    'probe_edge_ratios':{k:{'edges':int(m.sum()),'p05':float(np.quantile(side[m],.05)),
                                           'p95':float(np.quantile(side[m],.95))} for k,m in probes.items()},
                    'self_intersections':self_intersections(evaluated)['hits'] if check_cross else None}
        poses.append({'id':name,'linear':metrics(base),'corrected':metrics(fixed),'joint_violations_deg':violations,
                      'corrected_positions':fixed.tolist() if spec.get('include_positions') else None})
    return {'poses':poses,'scope':'dual quaternion reference correction; may bulge; glTF skin uses LBS, optional crossings exclude coplanar overlaps'}
