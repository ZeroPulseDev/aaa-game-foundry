"""Manufacturing profiles with actual curved mesh transitions and preserved regions."""
from __future__ import annotations

import math

import numpy as np

from ..modeling.mesh import PolyMesh
from ..modeling.subd import evaluate
from .intelligence_common import intel, integer, key, mapping, require, rows
from .manufactured_geometry import arrays, dimensions
from .native_packages import geometry
from .reference_intelligence import finite

KINDS=('rolled_panel','flange','socket_screw','hex_bolt','washer','gasket','threaded_fitting','barrel','subdivision')


def contour(w,h,radii,z,segments,offset=(0,0),insets=(0.,0.,0.,0.)):
    origins=((1,1),(-1,1),(-1,-1),(1,-1))
    points=[]
    for i,((sx,sy),r,inset) in enumerate(zip(origins,radii,insets)):
        cx=sx*(w-r); cy=sy*(h-r)
        r-=inset
        for j in range(segments+1):
            t=(i+j/segments)*math.pi/2
            points.append((cx+r*math.cos(t)+offset[0],cy+r*math.sin(t)+offset[1],z if type(z) in (int,float) else z[i]))
    return points


class Rings:
    def __init__(self):
        self.vertices=[]; self.faces=[]; self.tags=[]; self.previous=None

    def ring(self,points,tag):
        ring=list(range(len(self.vertices),len(self.vertices)+len(points)))
        self.vertices.extend(points)
        self.join(ring,tag)
        return ring

    def join(self,ring,tag):
        prior=self.previous
        if prior is not None:
            for i in range(len(ring)):
                j=(i+1)%len(ring)
                self.faces.extend(((prior[i],prior[j],ring[j]),(prior[i],ring[j],ring[i])))
                self.tags.extend([tag]*2)
        self.previous=ring

    def cap(self,ring,tag,reverse=False):
        order=ring[::-1] if reverse else ring
        center=len(self.vertices)
        self.vertices.append(np.mean([self.vertices[i] for i in ring],axis=0).tolist())
        for i in range(len(order)):
            self.faces.append((center,order[i],order[(i+1)%len(order)]))
            self.tags.append(tag)


def panel(spec):
    width,height,depth=dimensions(spec.get('size_m'),3,'panel size')
    w,h,d=width/2,height/2,depth/2
    segments=integer(spec.get('segments',6),'curved edge steps',2,16)
    roll=finite(spec.get('roll_m'),'edge roll',.0002,min(w,h,d)*.45)
    rolls=dimensions(spec.get('corner_rolls_m',[roll]*4),4,'variable edge roll radii')
    require(min(rolls)>=.0002 and max(rolls)<=min(w,h,d)*.45,'variable roll exceeds local stock envelope')
    radii=dimensions(spec.get('corner_radii_m',[roll*2]*4),4,'corner radii')
    require(all(radius>edge+.00005 for radius,edge in zip(radii,rolls)) and max(radii)<min(w,h)*.8,
            'corner radii must fit the rolled outline')
    loft=Rings()
    def outline(z, inset, tag):
        return loft.ring(contour(w,h,radii,z,segments,insets=[r*inset for r in rolls]),tag)
    rear=None
    for i in range(segments+1):
        t=i*math.pi/(2*segments)
        ring=outline([-d+r*(1-math.cos(t)) for r in rolls],1-math.sin(t),'roll')
        if rear is None: rear=ring
    outline([d-r for r in rolls],0.,'body')
    for i in range(1,segments+1):
        t=i*math.pi/(2*segments)
        front=outline([d+r*(math.sin(t)-1) for r in rolls],1-math.cos(t),'roll')
    features={'rolled-edge','variable-corner-radius'}
    if len(set(rolls))>1: features.add('variable-edge-radius')
    if 'opening_m' not in spec:
        loft.cap(rear,'body',True); loft.cap(front,'body')
        return loft,features
    a,b=[s/2 for s in dimensions(spec['opening_m'],2,'opening dimensions')]
    offset=rows(spec.get('offset_m',[0,0]),'opening offset',2)
    require(len(offset)==2,'opening offset requires two axes')
    center=[finite(v,'opening offset',-100,100) for v in offset]
    lip=finite(spec.get('lip_m',roll*.6),'inner roll',.0001,roll)
    ra=finite(spec.get('opening_radius_m',min(a,b)*.28),'opening radius',lip,min(a,b)*.8)
    require(abs(center[0])+a+lip+max(rolls)<w and abs(center[1])+b+lip+max(rolls)<h,'opening clips the outer roll')
    # Entire opening envelope must also lie inside the rounded front contour.
    for x in (center[0]-a-lip,center[0]+a+lip):
        for y in (center[1]-b-lip,center[1]+b+lip):
            idx=0 if x>=0 and y>=0 else 1 if y>=0 else 2 if x<0 else 3
            r=radii[idx]-rolls[idx]
            qx=max(0,abs(x)-(w-radii[idx])); qy=max(0,abs(y)-(h-radii[idx]))
            require(qx*qx+qy*qy<r*r,'opening is too close to an outer corner')
    def inner(z,expand,tag):
        return loft.ring(contour(a+expand,b+expand,[ra+expand]*4,z,segments,center),tag)
    inner(d,lip,'body')
    for i in range(1,segments+1):
        t=i*math.pi/(2*segments)
        inner(d-lip*(1-math.cos(t)),lip*(1-math.sin(t)),'lip')
    mode=spec.get('opening','recess')
    require(mode in ('recess','through'),'opening must be a through-hole or recess')
    if mode=='through':
        inner(-d+lip,0,'reveal')
        for i in range(1,segments+1):
            t=i*math.pi/(2*segments)
            inner(-d+lip*(1-math.sin(t)),lip*(1-math.cos(t)),'lip')
        loft.join(rear,'body')
        features.add('through-opening')
    else:
        recess=finite(spec.get('recess_m'),'machined recess depth',lip+.0001,2*d-roll)
        floor=inner(d-recess,0,'reveal')
        loft.cap(floor,'reveal'); loft.cap(rear,'body',True)
        features.add('recess')
    return loft,features


def radius_for_polygon(r,theta,sides):
    sector=2*math.pi/sides
    return r*math.cos(sector/2)/math.cos((theta+sector/2)%sector-sector/2)


def lathe(spec, kind):
    dim=dimensions(spec.get('size_m'),2,'radial diameter and depth')
    radius,length=dim[0]/2,dim[1]
    half=length/2
    steps=integer(spec.get('segments',48),'azimuth steps',12,96)
    if kind in ('hex_bolt','socket_screw','threaded_fitting'):
        require(steps%6==0,'hex-aligned parts need a multiple of six azimuth steps')
    roundover=finite(spec.get('roll_m',min(radius,half)*.22),'radial roundover',.0001,min(radius,half)*.46)
    angular=np.linspace(0.,math.tau,steps,endpoint=False)
    shape=Rings()
    def ring(r,z,tag,sides=0,thread=None):
        out=[]
        for t in angular:
            rad=radius_for_polygon(r,t,sides) if sides else r
            if thread:
                pitch,height,fade=thread
                # A continuous helically phased ridge, tapered at both ends. No fit-class claim.
                ridge=max(0.,1.-3*abs((z/pitch-t/math.tau+.5)%1-.5))
                rad+=height*fade*ridge
            out.append((rad*math.cos(t),rad*math.sin(t),z))
        return shape.ring(out,tag)
    features={'radial-profile','rolled-edge'}
    if kind in ('hex_bolt','socket_screw'):
        shank=finite(spec.get('shank_ratio',.52),'shank radius ratio',.23,.75)*radius
        head=finite(spec.get('head_m',length*.38),'head depth',roundover*2,length*.8)
        base=ring(shank*.85,-half,'substrate'); ring(shank,-half+roundover*.4,'roll')
        ring(shank,half-head,'substrate')
        sides=6 if kind=='hex_bolt' else 0
        ring(radius-roundover,half-head,'seat',sides)
        ring(radius,half-head+roundover,'roll',sides); ring(radius,half-roundover,'body',sides)
        top=ring(radius-roundover,half,'roll',sides)
        if kind=='socket_screw':
            inset=radius*.48
            ring(inset+roundover*.5,half,'body',6)
            ring(inset,half-roundover*.5,'roll',6)
            top=ring(inset,half-head*.61,'seat',6)
            features.update(('recessed-drive','fastener-seat'))
            shape.cap(top,'seat')
        else:
            features.add('hex-head'); shape.cap(top,'body')
        shape.cap(base,'substrate',True)
        features.add('fastener')
        return shape,features
    bore=finite(spec.get('bore_m'),'bore diameter',radius*.1,(radius-roundover*2)*2)/2
    require(bore+roundover*2<radius,'bore leaves no lip stock')
    base=ring(radius-roundover,-half,'roll')
    if kind=='gasket':
        ring(radius,-half+roundover,'roll'); ring(radius,half-roundover,'body')
        features.add('compressible-gasket-profile')
    elif kind=='threaded_fitting':
        pitch=finite(spec.get('pitch_m'),'thread pitch',.001,length*.38)
        height=finite(spec.get('thread_height_m'),'thread height',.00015,radius*.15)
        rings=math.ceil((length-2*roundover)/pitch*9)
        require(4<=rings<=104,'thread sampling exceeds the geometry budget')
        for i in range(rings+1):
            frac=i/rings
            z=-half+roundover+frac*(length-2*roundover)
            ring(radius-height,z,'body',thread=(pitch,height,min(1.,frac*8,(1-frac)*8)))
        features.add('helical-thread')
    else:
        ring(radius,-half+roundover,'roll')
        if kind=='flange':
            neck=finite(spec.get('neck_ratio',.72),'flange neck ratio',(bore+roundover)/radius,.95)*radius
            require(neck+roundover<radius,'flange shoulder must have room for its transition')
            z=min(-half+.34*length,half-roundover*2)
            ring(radius,z,'body'); ring(neck+roundover,z+roundover*.25,'seat')
            ring(neck,z+roundover,'roll'); ring(neck,half-roundover,'body')
            ring(neck-roundover*.55,half,'roll')
            features.add('flange-shoulder')
        else:
            ring(radius,half-roundover,'body')
        features.add({'washer':'washer-land','barrel':'hinge-barrel','flange':'attachment-shoulder'}[kind])
    if kind!='flange': ring(radius-roundover,half,'roll')
    ring(bore+roundover*.4,half,'seat'); ring(bore,half-roundover*.4,'roll')
    ring(bore,-half+roundover*.4,'bore'); ring(bore+roundover*.4,-half,'roll')
    shape.join(base,'seat')
    features.add('through-bore')
    return shape,features


def cage_part(spec):
    points=rows(spec.get('positions'),'cage points',512)
    faces=rows(spec.get('quads'),'cage quads',512)
    require(len(points)>=8 and faces and all(len(f)==4 and len(set(f))==4 and
            all(type(i) is int and 0<=i<len(points) for i in f) for f in faces),'subdivision requires indexed quads')
    verts=np.asarray(points,float)
    require(verts.shape==(len(points),3) and np.isfinite(verts).all() and abs(verts).max()<=200,'bad cage coordinates')
    region=rows(spec.get('face_regions',['body']*len(faces)),'cage face regions',512)
    require(len(region)==len(faces),'every cage face needs one region')
    named=mapping(spec.get('landmarks',{}),'cage landmarks')
    cage=PolyMesh(verts,faces,landmarks={key(k):integer(v,'landmark vertex',0,len(points)-1) for k,v in named.items()},face_tags=region)
    require(all(len(items)==2 for items in cage.edge_faces().values()),'subdivision cage must be closed and edge-manifold')
    for a,b,s in rows(spec.get('creases',[]),'cage creases',256):
        require(tuple(sorted((a,b))) in cage.edge_faces(),'crease must name a cage edge')
        cage.creases[tuple(sorted((a,b)))]=finite(s,'crease sharpness',1,10)
    cage.corners={integer(i,'fixed landmark Vertex',0,len(points)-1) for i in rows(spec.get('fixed_vertices',[]),'fixed vertices',64)}
    steps=integer(spec.get('levels',2),'subdivision levels',1,3)
    require(len(faces)*4**steps<=6000,'subdivision exceeds budget')
    evaluated=evaluate(cage,steps,limit=True)
    out=Rings(); out.vertices=evaluated.verts.tolist(); out.faces=evaluated.faces
    out.tags=[tag for tag in evaluated.face_tags for _ in range(2)]
    landmarks={k:[float(x) for x in evaluated.verts[i]] for k,i in evaluated.landmarks.items()}
    return out,{'feature-cage','subdivision-surface'},landmarks


def construct(spec):
    name=key(spec.get('id'),'part ID'); kind=spec.get('kind')
    require(kind in KINDS,'unsupported fidelity geometry')
    landmarks={}
    if kind=='subdivision':
        shaped,features,landmarks=cage_part(spec)
    else:
        shaped,features=panel(spec) if kind=='rolled_panel' else lathe(spec,kind)
    pos,faces=arrays(shaped.vertices,shaped.faces)
    slots=mapping(spec.get('regions'),'face region bindings')
    require(set(shaped.tags)<=slots.keys(),'every machined or subdivided region needs a material binding')
    material=[key(slots[tag],'region material ID') for tag in shaped.tags]
    materials=list(dict.fromkeys(material))
    repeat=finite(spec.get('texture_repeat_m',.25),'physical repeat',.005,10)
    mesh={'id':name,'vertices':pos,'triangles':faces,'material_slots':materials,
          'triangle_slots':[materials.index(v) for v in material],
          'uv_channels':[[[(x+z*.19)/repeat,(y+z*.38)/repeat] for x,y,z in pos]],'files':[]}
    evidence=geometry(mesh)
    require(evidence['open_edges']==0,'fidelity part did not validate as a closed solid')
    return {'mesh':mesh,'features':sorted(features),'dimensions_m':evidence['dimensions_m'],'texture_repeat_m':repeat,
            'triangles':len(faces),'kind':kind,'landmarks':landmarks,'geometry_scope':'offline closed mesh',
            'smooth_faces':[i for i,tag in enumerate(shaped.tags) if tag in ('roll','lip') or kind=='subdivision']}


@intel('part','Construct rounded panels, threaded fittings and hardware or execute an attributed subdivision cage.',
       '{mesh,kind,features,landmarks,dimensions_m,triangles}', ['real openings and refinable curved transition geometry',
        'closed manifold and declared region bindings'],namespace='fidelity')
def part(spec):
    return construct(spec)
