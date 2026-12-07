"""Stitched sectional cages with reusable branches and bounded subdivision."""
from __future__ import annotations

import math
import numpy as np

from ..modeling.cage import _orient_consistent
from ..modeling.mesh import PolyMesh
from ..modeling.subd import subdivide
from .characters import build
from .intelligence_common import intel, integer, key, mapping, require, rows
from .reference_intelligence import finite

LABEL = "PROTOTYPE — sectional character engineering fixture"


def vector(data, size, label, low=-20, high=20):
    require(isinstance(data,list) and len(data)==size,f'{label} requires {size} values')
    return [finite(x,label,low,high) for x in data]


def cage_mesh(data):
    points=np.asarray([vector(v,3,'cage position') for v in rows(data['positions'],'cage vertices',4096)])
    faces=rows(data['faces'],'cage faces',4096)
    require(len(points)>=3 and faces and all(
        3<=len(f)<=8 and len(set(f))==len(f) and all(type(i) is int and 0<=i<len(points) for i in f) for f in faces),
        'invalid cage topology')
    tags=rows(data.get('face_regions',['body']*len(faces)),'face regions',4096)
    require(len(tags)==len(faces),'cage needs one region per face')
    mesh=PolyMesh(points,faces,face_tags=[key(s,'face region') for s in tags])
    edges=mesh.edge_faces()
    for name,path in mapping(data.get('landmark_paths',{}),'landmark paths').items():
        key(name,'landmark path')
        require(all(type(i) is int and 0<=i<len(points) for i in rows(path,'landmark path',128)) and len(path)>=2,
                'invalid landmark path')
        require(all(tuple(sorted((a,b))) in edges for a,b in zip(path,path[1:])),
                'landmark path is not along connected cage edges')
    return mesh


def volume(points, triangles):
    a,b,c=points[triangles].transpose(1,0,2)
    return np.einsum('ij,ij->',a,np.cross(b,c))/6


def orient(mesh):
    require(all(len(f)==2 for f in mesh.edge_faces().values()),'cage has an open seam or a nonmanifold edge')
    require(not any(n==0 for n in mesh.valence()),'cage contains unreferenced vertices')
    mesh=_orient_consistent(mesh)
    if volume(mesh.verts,mesh.triangles())<0:
        mesh.faces=[f[::-1] for f in mesh.faces]
    # Opposite half-edges are a separate check from two faces per edge.
    edge_dirs={}
    for f in mesh.faces:
        for a,b in zip(f,f[1:]+f[:1]):
            edge=tuple(sorted((a,b)))
            edge_dirs[edge]=edge_dirs.get(edge,0)+(1 if a<b else -1)
    require(not any(edge_dirs.values()),'cage cannot be wound consistently')
    visited={0}; stack=[0]; neighbors=[[] for _ in mesh.verts]
    for a,b in mesh.edges():
        neighbors[a].append(b); neighbors[b].append(a)
    while stack:
        for other in neighbors[stack.pop()]:
            if other not in visited:
                visited.add(other); stack.append(other)
    require(len(visited)==len(mesh.verts) and volume(mesh.verts,mesh.triangles())>1e-9,'cage must be one closed positive volume')
    return mesh


def canonical_export(mesh,label=LABEL):
    tris=mesh.triangles()
    p=mesh.verts
    z=p[:,2]
    return {'positions':p.tolist(),'indices':tris.ravel().tolist(),'normals':mesh.vertex_normals().tolist(),
            'uvs':np.column_stack(((np.arctan2(p[:,1],p[:,0])/math.tau+.5),
                                   (z-z.min())/max(1e-10,np.ptp(z)))).tolist(),
            'faces':[list(f) for f in mesh.faces],'face_regions':list(mesh.face_tags),'label':label}


@intel('surface','Subdivide a closed authored organic cage with local section, edge-path and volume checks.',
       '{mesh,geometry,scope}', ['reuse Catmull–Clark','preserve one closed mesh','bounded local volume correction'],
       namespace='stage7',lane='R')
def surface(spec):
    raw=mapping(spec.get('cage'),'control cage')
    control=orient(cage_mesh(raw))
    levels=integer(spec.get('levels',1),'subdivision levels',0,2)
    require(len(control.faces)*4**levels<=12000,'surface subdivision budget exceeded')
    for i in rows(spec.get('fixed_vertices',[]),'surface anchors',128):
        control.corners.add(integer(i,'anchor vertex',0,len(control.verts)-1))
    for edit in rows(spec.get('edits',[]),'local refinement edits',64):
        origin=vector(edit.get('center'),3,'refinement center')
        delta=np.asarray(vector(edit.get('delta'),3,'refinement displacement',-.08,.08))
        radius=finite(edit['radius_m'],'refinement influence radius',.001,.5)
        distance=np.linalg.norm(control.verts-origin,axis=1)/radius
        falloff=np.maximum(0.,1.-distance**2)**2
        for i in control.corners: falloff[i]=0
        control.verts+=falloff[:,None]*delta
    before=volume(control.verts,control.triangles())
    mesh=subdivide(control,levels)
    after=volume(mesh.verts,mesh.triangles())
    require(before>1e-9 and after>1e-9,'surface deformation collapsed the cage')
    strength=finite(spec.get('volume_preservation',0),'volume preservation received')
    # Restrict the estimation to one whole-volume correction, keeping designated anchors fixed.
    if strength and not control.corners:
        center=mesh.verts.mean(axis=0)
        factor=max(.87,min(1.15,(before/after)**(strength/3)))
        mesh.verts=center+(mesh.verts-center)*factor
    triangles=mesh.triangles()
    areas=np.linalg.norm(np.cross(mesh.verts[triangles[:,1]]-mesh.verts[triangles[:,0]],
                                 mesh.verts[triangles[:,2]]-mesh.verts[triangles[:,0]]),axis=1)
    require(np.all(areas>1e-10),'organic surface produces degenerate triangles')
    return {'mesh':canonical_export(mesh),'geometry':{'vertices':len(mesh.verts),'triangles':len(triangles),
        'watertight':not mesh.boundary_edges(),'components':1,'cage_volume_m3':float(before),
        'surface_volume_m3':float(volume(mesh.verts,triangles)),
        'smoothing_volume_ratio':float(after/before),'regions':sorted(set(mesh.face_tags)),
        'landmark_paths':raw.get('landmark_paths',{})},
        'scope':'engineering subdivision with contiguous topology; anatomy, UV charts and intersections need separate review'}


class Sections:
    """Author topology through closed sections, shared openings, and branch lofts."""
    def __init__(self):
        self.points=[]
        self.faces=[]
        self.tags=[]

    def vertices(self, points):
        start=len(self.points)
        self.points.extend(np.asarray(points,float).tolist())
        return list(range(start,len(self.points)))

    def face(self, face, tag):
        self.faces.append(face); self.tags.append(tag)

    def connect(self, a, b, tag, skip=()):
        require(len(a)==len(b),'section rings have mismatched counts')
        for j in range(len(a)):
            if j not in skip:
                k=(j+1)%len(a)
                self.face([a[j],a[k],b[k],b[j]],tag)

    def ellipse(self, center, u, v, widths, n, zero=0):
        angles=np.arange(n)*(math.tau/n)+zero
        return np.asarray(center)+np.cos(angles)[:,None]*np.asarray(u)*widths[0]+np.sin(angles)[:,None]*np.asarray(v)*widths[1]

    def cap(self, ring, tag):
        middle=self.vertices([np.asarray(self.points)[ring].mean(axis=0)])[0]
        for i in range(len(ring)):
            self.face([ring[i],ring[(i+1)%len(ring)],middle],tag)

    def branch(self, opening, stations, u, v, regions):
        prev=opening
        require(len(stations)==len(regions)>0,'each station needs a region')
        phase=0; reverse=False
        for i,((center,width),tag) in enumerate(zip(stations,regions)):
            coords=self.ellipse(center,u,v,width,len(opening))
            if i==0:
                initial=np.asarray(self.points)[opening]
                options=[(float(((initial-np.roll(coords[::-1] if flip else coords,j,axis=0))**2).sum()),flip,j)
                         for flip in (False,True) for j in range(len(coords))]
                _,reverse,phase=min(options)
            current=self.vertices(np.roll(coords[::-1] if reverse else coords,phase,axis=0))
            self.connect(prev,current,tag)
            prev=current
        self.cap(prev,regions[-1])

    def job(self):
        return {'positions':self.points,'faces':self.faces,'face_regions':self.tags}


def opening(rings, row, columns):
    lo,mid,hi=rings[row:row+3]
    c=[i%len(lo) for i in columns]
    return [lo[i] for i in c]+[mid[c[-1]]]+[hi[i] for i in reversed(c)]+[mid[c[0]]]


@intel('body','Generate a joined humanoid sectional control cage from rig proportions.',
       '{character,cage,route,scope}', ['branch loops share vertices with trunk and pelvis','no disconnected body primitives'],
       namespace='stage7',lane='R')
def body(spec):
    character=build({**mapping(spec.get('character',{}),'character spec'),'prefix':'','side_style':'_L'})
    h=character['spec']['height_m']
    b=character['spec']['build']
    lm=character['landmarks']
    sw=character['dimensions']['shoulder_width_m']
    pelvic=lm['pelvis'][2]
    shoulder=lm['shoulder_L'][2]
    chin=lm['chin'][2]
    leg_width=(abs(lm['hip_L'][0])*.54+.024*h*b)
    hip_width=abs(lm['hip_L'][0])+leg_width*.90
    asym=finite(spec.get('left_arm_girth',1),'left arm girth factor',.85,1.15)
    x,y=(1,0,0),(0,1,0)
    s=Sections()
    # Width, depth and centre follow the authored pelvis, shoulder and head dimensions.
    torso=[
        (pelvic-.049*h,hip_width,.089*h*b,.004*h),
        (pelvic+.003*h,hip_width*1.05,.100*h*b,.007*h),
        (pelvic+(shoulder-pelvic)*.25,hip_width*.89,.085*h*b,.002*h),
        (pelvic+(shoulder-pelvic)*.43,sw*.38,.091*h*b,.001*h),
        (pelvic+(shoulder-pelvic)*.67,sw*.49,.112*h*b,-.009*h),
        (shoulder-.049*h,sw*.52,.110*h*b,-.010*h),
        (shoulder-.014*h,sw*.54,.099*h*b,-.005*h),
        (shoulder+.43*(chin-shoulder),sw*.48,.076*h*b,.001*h),
        (shoulder+.72*(chin-shoulder),sw*.22,.050*h*b,.004*h),
        (chin-.12*(chin-shoulder),.038*h,.044*h,.003*h),
        (chin+.048*(h-chin),.047*h,.049*h,-.004*h),
        (chin+.28*(h-chin),.059*h,.057*h,-.007*h),
        (chin+.56*(h-chin),.059*h,.060*h,0),
        (chin+.81*(h-chin),.049*h,.050*h,.007*h),
        (chin+.97*(h-chin),.019*h,.025*h,.009*h),
    ]
    require(all(a[0]<d[0] for a,d in zip(torso,torso[1:])),
            'neck/head sections overlap; choose compatible proportions')
    rings=[s.vertices(s.ellipse([0,d,z],x,y,[width,depth],16)) for z,width,depth,d in torso]
    side_columns=tuple(range(-2,3)),tuple(range(6,11))
    for i,(a,d) in enumerate(zip(rings,rings[1:])):
        skip=[j%16 for cols in side_columns for j in cols[:-1]] if i in (5,6) else []
        s.connect(a,d,'head' if i>=10 else 'neck' if i>=8 else 'shoulder' if i>=5 else 'torso',skip)
    s.cap(rings[-1],'head')
    crotch=s.vertices([[0,0,pelvic-.099*h]])[0]
    for side_index,side in enumerate(('L','R')):
        side_sign=1 if side=='L' else -1
        def loc(n): return np.array(lm[f'{n}_{side}'])
        sh,el,wr,tip=map(loc,('shoulder','elbow','wrist','fingertip'))
        d=(el-sh)/np.linalg.norm(el-sh); up=np.cross(d,y)
        arm=asym if side=='L' else 1
        stations=[(sh+(el-sh)*f,(h*b*a*arm,h*b*w*arm)) for f,a,w in
                  ((.16,.052,.048),(.32,.048,.043),(.64,.041,.038),(.91,.032,.029),(1.,.031,.027))]
        stations+=[(el+(wr-el)*f,(h*b*a*arm,h*b*w*arm)) for f,a,w in
                   ((.13,.034,.031),(.35,.037,.032),(.69,.028,.024),(.96,.021,.019),(1.06,.022,.019))]
        stations+=[(wr+(tip-wr)*f,(h*a,h*w)) for f,a,w in ((.32,.032,.019),(.66,.028,.015),(.91,.015,.011))]
        s.branch(opening(rings,5,side_columns[side_index]),stations,y,up,
                 [f'upperarm_{side}']*5+[f'forearm_{side}']*5+[f'hand_{side}']*3)

        lower=rings[0]
        leg_open=[lower[j%16] for j in (range(12,21) if side=='L' else range(4,13))]+[crotch]
        hip,knee,ankle=map(loc,('hip','knee','ankle'))
        thigh=[(hip+(knee-hip)*f+[0,offset*h,0],(leg_width*a,h*b*w)) for f,a,w,offset in
               ((.26,.98,.068,.006),(.48,.90,.064,-.003),(.72,.80,.053,-.006),(.92,.68,.039,-.007),(1.02,.65,.035,-.009))]
        shank=[(knee+(ankle-knee)*f+[0,offset*h,0],(leg_width*a,h*b*w)) for f,a,w,offset in
               ((.17,.65,.038,.001),(.34,.70,.049,.008),(.57,.55,.037,.004),(.86,.42,.024,0),(1.0,.39,.025,-.006))]
        foot=[(ankle+[0,-h*f,h*z],(h*a,h*w)) for f,z,a,w in
               ((.035,-.010,.033,.059),(.049,-.023,.036,.073),(.050,-.037,.034,.074))]
        s.branch(leg_open,thigh+shank+foot,x,y,[f'thigh_{side}']*5+[f'shin_{side}']*5+[f'foot_{side}']*3)
    compact=PolyMesh(s.points,s.faces,face_tags=s.tags).compact()
    return {'character':character,'cage':{'positions':compact.verts.tolist(),
            'faces':[list(f) for f in compact.faces],'face_regions':compact.face_tags},'route':'sectional topology and existing rig',
            'scope':'labelled prototype with joined garment-ready body regions, no authored resemblance claim'}
