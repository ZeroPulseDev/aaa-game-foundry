"""Execute a portable subset of Stage 3 component routes into validated asset packages."""
from __future__ import annotations

import math

import numpy as np

from .intelligence_common import checked_receipt, digest, intel, integer, key, mapping, receipt, require, rows
from .intelligence_repair import repair
from .manufactured_geometry import manufacture
from .native_assets import provenance
from .native_packages import geometry, package_validate, transform
from .native_quality import bounds_for
from .pbr import pbr_contract, surface_preset, texture_manifest
from .reference_intelligence import finite
from .textures import pixels, raster, transfer

DETAIL=('primary','secondary','tertiary','microdetail','runtime')
CONSTRUCTION={'procedural'}
MAPS={'base_color','normal','orm','emissive'}
ENGINE_LIMITS=['target engine import unverified','decals and composited layered shaders need target-specific authoring',
               'convex collision is an import instruction; offline interaction uses conservative AABB',
               'animation and automatic mesh simplification need separate authoring']


@intel('part','Build closed manufactured blocks, opening panels, fasteners, routed tubes or continuous stairs.',
       '{mesh,features,dimensions_m,texture_repeat_m,triangles}', ['closed outward mesh','real apertures and metric dimensions'],
       namespace='production')
def part(spec):
    return manufacture(spec)


def clip_axis(polygon,axis,edge,side):
    if not polygon: return []
    out=[]
    for a,b in zip(polygon,polygon[1:]+polygon[:1]):
        ia=side*(a[axis]-edge)>=0
        ib=side*(b[axis]-edge)>=0
        if ia: out.append(a)
        if ia!=ib:
            progress=(edge-a[axis])/(b[axis]-a[axis])
            out.append([a[j]+(b[j]-a[j])*progress for j in range(2)])
    return out


@intel('aperture_check','Measure straight-through clearance by clipping the supplied panel triangles against a swept rectangular envelope.',
       '{status,blocked_triangles,scope}', ['uses actual triangle geometry','rejects a solid wall or recessed cavity'],
       namespace='production')
def aperture_check(spec):
    mesh=geometry(mapping(spec.get('mesh'),'portal mesh'))
    lo=rows(spec.get('min_m'),'envelope minimum',2); hi=rows(spec.get('max_m'),'envelope maximum',2)
    require(len(lo)==len(hi)==2,'envelope needs local X and Y bounds')
    low=[finite(x,'envelope coordinate',-200,200) for x in lo]; high=[finite(x,'envelope coordinate',-200,200) for x in hi]
    require(all(a<b for a,b in zip(low,high)),'empty traversal envelope')
    blocked=[]
    for index,triangle in enumerate(mesh['triangles']):
        poly=[mesh['vertices'][i][:2] for i in triangle]
        for axis in (0,1):
            poly=clip_axis(clip_axis(poly,axis,low[axis],1),axis,high[axis],-1)
        if poly: blocked.append(index)
    return {'status':'blocked' if blocked else 'clear','blocked_triangles':blocked[:64],
            'scope':'local axial straight-through clearance of a swept rectangular cross-section'}


def materials_for(values):
    materials={}; rasters={}
    for raw in rows(values,'asset materials',16):
        row=mapping(raw,'material')
        name=key(row.get('id'),'material ID')
        require(name not in materials,'duplicate material')
        definition=mapping(row.get('pbr',{}),'authored PBR parameters').copy()
        if 'preset' in row:
            source=surface_preset({'preset':row['preset'],'size':integer(row.get('size',16),'texture size',4,64),
                                   'seed':integer(row.get('seed',0),'texture seed',0,2**32-1)})
            roles=rows(row.get('channels',['base_color','normal','orm']),'generated channels',4)
            require(len(set(roles))==len(roles) and set(roles)<=MAPS and all(role in source['maps'] for role in roles),'surface preset lacks a requested channel')
            channels={role:f'{name}_{role}' for role in roles}
            require('textures' not in definition,'reuse authored PNGs through a separate validated manifest')
            source_maps=source['maps'].copy()
            mode=row.get('base_color_mode','multiply')
            require(mode in ('multiply','neutral-tint'),'unknown base-color integration mode')
            if mode=='neutral-tint':
                require('base_color' in definition and 'base_color' in channels,'neutral tint needs an authored color and a base-color map')
                albedo,encoding=raster(source_maps['base_color'])
                require(encoding=='srgb','neutral tint expects an sRGB base-color texture')
                luminance=transfer(albedo,True)[...,:3]@np.array([.2126,.7152,.0722])
                detail=np.clip(.72*luminance/max(float(luminance.mean()),1e-7),0,1)
                source_maps['base_color']=pixels(transfer(np.repeat(detail[:,:,None],3,axis=2),False),'srgb')
            rasters.update({tid:{'raster':source_maps[role],'provenance':{**source['provenance'],
                **({'color_integration':mode} if role=='base_color' else {})}} for role,tid in channels.items()})
            inherited=source['material']
            definition={'base_color':inherited['base_color'],'roughness':inherited['roughness'],
                        'metallic':inherited['metallic'],'normal_strength':inherited['normal_strength'],
                        'clearcoat':inherited['clearcoat'],'clearcoat_roughness':inherited['clearcoat_roughness'],**definition,'textures':channels}
        definition['id']=name
        report=pbr_contract(definition)
        require(not definition.get('textures') or set(definition['textures'].values())<=rasters.keys(),'material textures require a generated or integrated manifest')
        materials[name]={'definition':definition,'limitations':report['compatibility']['gltf']['limitations']}
    return materials,texture_manifest({'textures':rasters})


def ordered(parts, routes):
    declared={}; left={}
    for item in rows(parts,'asset parts',32):
        row=mapping(item,'part'); name=key(row.get('id'),'component ID')
        require(name not in declared and name in routes,'component must be unique and present in the compiled brief')
        require(row.get('parent')==routes[name]['parent'],'component hierarchy differs from the compiled brief')
        dependencies=set(rows(row.get('depends_on',[]),'part dependencies',32))
        if row.get('parent'): dependencies.add(row['parent'])
        require(dependencies<=routes.keys(),'component dependency is absent from the brief')
        declared[name]=row; left[name]=dependencies
    order=[]
    while left:
        ready=sorted(n for n,deps in left.items() if deps<=set(order) or not deps&left.keys())
        require(ready,'construction graph has a cycle')
        order.extend(ready)
        for n in ready: del left[n]
    return [declared[n] for n in order]


def resolved_params(row, claims):
    out=mapping(row.get('geometry'),'component geometry').copy()
    out['id']=row['id']
    bounds=mapping(row.get('size_from',{}),'dimension references')
    if bounds:
        size=list(rows(out.get('size_m'),'resolved dimensions',3))
        require(len(size)==3 and set(bounds)<={'x','y','z'},'dimension binding needs a three-axis size and known axes')
        for axis,feature in bounds.items():
            claim=claims.get(f"{row['id']}/{feature}",{})
            require(claim.get('kind')=='fact' and claim.get('unit')=='metres' and claim.get('axis',axis)==axis,
                    'dimension binding needs a supported metric reference on the same axis')
            size['xyz'.index(axis)]=claim['value']
        out['size_m']=size
    return out


def part_digest(part_spec,route):
    return digest({'version':1,'geometry':part_spec,'method':route['method']})


def details(spec,built,materials,runtime):
    viewport=integer(spec.get('viewport_px',720),'vertical render size',128,2160)
    fov=math.radians(finite(spec.get('vertical_fov_deg',48),'vertical view field of view',10,110))
    outputs=[]; visited=set()
    for raw in rows(spec.get('features',[]),'detail features',96):
        row=mapping(raw,'feature'); name=key(row.get('id'),'feature ID')
        tier=row.get('tier'); comp=key(row.get('component'),'feature component'); feature=key(row.get('feature'),'required feature')
        require(name not in visited and tier in DETAIL,'duplicate feature ID or unknown detail tier')
        visited.add(name)
        metres=finite(row.get('size_m'),'feature physical size',.0001,100)
        distance=finite(row.get('view_distance_m'),'intended nearest viewing distance',.02,1000)
        px=viewport*metres/(2*distance*math.tan(fov/2))
        minimum=finite(row.get('min_projected_px',2),'detail pixel threshold',.1,256)
        required=row.get('required',True)
        require(type(required) is bool,'feature required flag must be boolean')
        record={'id':name,'tier':tier,'component':comp,'feature':feature,'projected_px':round(px,2)}
        if not required and tier in ('tertiary','microdetail') and px<minimum:
            outputs.append({**record,'status':'omitted-by-view-budget'}); continue
        row_part=built.get(comp,{})
        mesh=row_part.get('mesh',{})
        if tier=='microdetail':
            has=any(feature in materials[mid]['definition'].get('textures',{}) for mid in mesh.get('material_slots',[]))
        elif tier=='runtime':
            has=feature in runtime.get(comp,set())
        else:
            has=bool(mesh) if feature=='volume' else feature in row_part.get('features',[])
        outputs.append({**record,'status':'verified-offline' if has else 'missing'})
    return outputs


def overlap(a,b,tolerance=1e-5):
    return bool(np.all(np.minimum(a[1],b[1])-np.maximum(a[0],b[0])>tolerance))


def interaction_check(package, clearance):
    action=package.get('interaction')
    if not action: return {'status':'unrequested'}
    transforms={c['id']:c for c in package['components']}
    target=action['component']; bounds=bounds_for(package)
    moving=bounds[target]
    # AABB of the full translation sweep, using parent rotation/scale via a second hierarchy evaluation.
    shifted={**package,'components':[({**c,'transform':{**c['transform'],
        'position':(np.array(c['transform']['position'])+action['delta_m']).tolist()}} if c['id']==target else c)
        for c in package['components']]}
    destination=bounds_for(shifted)[target]
    sweep=(np.minimum(moving[0],destination[0]),np.maximum(moving[1],destination[1]))
    require(set(clearance)<=transforms.keys() and target not in clearance,'invalid interaction clearance set')
    hits=[name for name in clearance if overlap(sweep,bounds[name])]
    distance=float(np.linalg.norm(destination[0]-moving[0]))
    return {'status':'collision' if hits else 'offline-pass','component':target,'travel_m':round(distance,6),
            'rest_bounds_m':[v.tolist() for v in moving],'end_bounds_m':[v.tolist() for v in destination],
            'tested_colliders':clearance,'collisions':hits,'scope':'swept AABB; local translation and return contract'}


@intel('build_asset','Execute qualified reference-derived components and validate a bounded assembly, textures and detail requirements.',
       '{id,status,package,material_manifest,execution,features,interaction,cache,sha256}',
       ['unsupported routes are returned as blockers','mesh, source and cache receipts are checked'],
       namespace='production')
def build_asset(spec):
    return build_with(spec)


def build_with(spec, constructor=manufacture, material_bundle=None, methods=CONSTRUCTION, cache_revision=None):
    """Internal extension point. The Stage 4 operation keeps its original defaults."""
    brief=checked_receipt(spec.get('brief'),'compiled-brief')
    ref=checked_receipt(spec.get('reference'),'reference-reconciliation')
    require(brief['id']==ref['id'] and brief['reference_sha256']==ref['sha256'],'build needs the reconciliation that produced its brief')
    require(ref['references'],'construction needs at least one attributed reference')
    origin=provenance(spec.get('provenance'))
    require(origin['rights']=='approved' and origin.get('license'),'package needs approved use rights and a license')
    routes={c['id']:c for c in brief['components']}
    params=ordered(spec.get('parts',[]),routes)
    materials, manifest=material_bundle if material_bundle is not None else materials_for(spec.get('materials',[]))
    claims={x['feature']:x['claim'] for x in ref['resolutions']}
    built={}; components=[]; execution=[]; cache={}
    previous=mapping(spec.get('cache',{}),'component cache')
    runtime={}
    for row in params:
        name=row['id']; route=routes[name]
        dependencies=set(row.get('depends_on',[]))
        if row.get('parent'): dependencies.add(row['parent'])
        if route['method'] not in methods or not dependencies<=built.keys() or not route['reference_ids']:
            execution.append({'component':name,'status':'blocked','method':route['method'],
                              'reason':'no attributed executable method or dependency did not build'}); continue
        if any(c['status']=='open' and c['feature'].startswith(name+'/') for c in ref['conflicts']):
            execution.append({'component':name,'status':'blocked','reason':'unresolved attributed reference conflict'}); continue
        part_spec=resolved_params(row,claims); fingerprint=part_digest(part_spec,route)
        if cache_revision is not None:
            fingerprint=digest({'original':fingerprint,'construction_revision':cache_revision})
        cached=previous.get(name)
        if cached and cached.get('fingerprint')==fingerprint:
            data=checked_receipt(cached,'manufactured-cache')['part']
            status='reused'
        else:
            data=constructor(part_spec); status='built'
        require(set(data['mesh']['material_slots'])<=materials.keys(),'component uses an undefined material')
        cache[name]=receipt('manufactured-cache',{'fingerprint':fingerprint,'part':data})
        built[name]=data
        tr=transform(row.get('transform',{}))
        require(tr['scale']==[1.,1.,1.],'author metric part dimensions directly to preserve texel and clearance scale')
        collision=row.get('collision','none')
        if 'through-opening' in data['features']:
            require(collision=='none','a solid box/convex collider would seal the aperture; provide separate collision jambs')
        sockets=mapping(row.get('sockets',{}),'attachment sockets')
        require(not row.get('lod_meshes'),'authored external LODs are pending for this execution bridge')
        declarations={'pivot'}|({'collision'} if collision!='none' else set())|({'socket'} if sockets else set())
        runtime[name]=declarations
        components.append({'id':name,'mesh':name,'parent':row.get('parent'),'transform':tr,'collision':collision,
                           'sockets':sockets,'pivot_m':row.get('pivot_m',[0,0,0])})
        execution.append({'component':name,'status':status,'method':route['method'],'triangles':data['triangles'],'fingerprint':fingerprint})
    for name in sorted(routes.keys()-{r['id'] for r in params}):
        execution.append({'component':name,'status':'missing','method':routes[name]['method'],'reason':'no authored construction parameters'})
    textures=[{'id':name,'path':f'textures/{name}.png','sha256':entry['sha256'],'space':entry['encoding'],
               'provenance':{**entry['provenance'],'rights':'approved'}} for name,entry in manifest['textures'].items()]
    action=spec.get('interaction')
    if action and action.get('component') not in built:
        execution.append({'component':action.get('component'),'status':'blocked','reason':'interaction component missing'})
        action=None
    package=None; functional={'status':'pending'}
    if components:
        pkg={'id':brief['id'],'provenance':origin,'reference_ids':[r['id'] for r in ref['references']],
             'meshes':[data['mesh'] for data in built.values()],'components':components,'interaction':action,'textures':textures,
             'materials':[m['definition'] for m in materials.values()],'limitations':ENGINE_LIMITS,
             'evidence':{'brief_sha256':brief['sha256'],'reference_sha256':ref['sha256']}}
        package=package_validate(pkg)['package']
        clearance=list(rows(spec.get('interaction_clearance',[]),'interaction clearance',32))
        functional=interaction_check(package,clearance)
        if functional['status']=='offline-pass': runtime[action['component']].add('interaction')
    report=details(spec,built,materials,runtime)
    triangles=sum(d['triangles'] for d in built.values())
    budget=integer(spec.get('max_triangles',12000),'triangle budget',1,20000)
    require(triangles<=budget,'asset exceeds its agreed triangle budget')
    pending=any(v['status'] in ('blocked','missing') for v in execution) or any(v['status']=='missing' for v in report)
    status='needs-repair' if pending or functional['status']=='collision' else 'constructed-offline'
    return receipt('constructed-asset',{'id':brief['id'],'status':status,'package':package,'material_manifest':manifest,'execution':execution,
        'features':report,'texture_repeat_m':{k:v['texture_repeat_m'] for k,v in built.items()},'interaction':functional,
        'native_status':'pending','material_limitations':{k:d['limitations'] for k,d in materials.items()},'cache':cache,
        'stats':{'triangles':triangles,'budget_triangles':budget,'texture_decoded_bytes_estimate':manifest['estimated_decoded_bytes']}})


@intel('repair_asset','Apply the shared bounded repair ledger to a localized assembly delta and verify unaffected mesh receipts.',
       '{status,component,kept_part_count,before_sha256,after_sha256,ledger}', ['repaired build preserves identical unaffected components'],
       namespace='production')
def repair_asset(spec):
    prior=checked_receipt(spec.get('before'),'constructed-asset')
    focus=key(spec.get('component'),'repair component')
    require(prior['status']=='needs-repair' and prior['package'],'require a failed build with inspected geometry')
    graph=rows(spec.get('components',[]),'repair dependency graph',96)
    original={row['id']:{'package':prior['package']} for row in graph}
    request={'contract':spec['contract'],'components':graph,'artifacts':original,'max_attempts':1}
    if 'after' not in spec:
        proposal=repair(request)
        require(proposal['status']=='planned' and proposal['target']==focus,'shared inspection did not isolate the requested failure')
        return {'status':'planned','component':focus,'before_sha256':prior['sha256'],
                'operation':proposal['action'],'ledger':proposal['ledger']}
    after=checked_receipt(spec['after'],'constructed-asset')
    require(prior['id']==after['id'] and after['status']=='constructed-offline','require the repaired version of the same build')
    before_parts=prior['cache']; after_parts=after['cache']
    require(focus in after_parts and all(k in after_parts and v==after_parts[k] for k,v in before_parts.items() if k!=focus),
            'unaffected mesh receipts changed during the proposed repair')
    require(after_parts.keys()-before_parts.keys()<={focus},'repair introduced unrelated components')
    before_nodes={r['id']:r for r in prior['package']['components'] if r['id']!=focus}
    after_nodes={r['id']:r for r in after['package']['components'] if r['id']!=focus}
    require(before_nodes==after_nodes and prior['material_manifest']==after['material_manifest'] and
            prior['package']['materials']==after['package']['materials'],'repair changed unaffected placements or materials')
    result=repair({**request,
                   'replacement':{focus:{'package':after['package']}}})
    require(result['status']=='repaired','bounded repair did not recover the required feature')
    return {'status':result['status'],'component':focus,'kept_part_count':len(before_parts.keys()-{focus}),
            'before_sha256':prior['sha256'],'after_sha256':after['sha256'],'ledger':result['ledger']}
