"""Asset-detail profiles, routed execution and reference-aware technical receipts."""
from __future__ import annotations

import math

import numpy as np

from .asset_execution import build_with
from .fidelity_geometry import KINDS, construct
from .fidelity_material import CHANNELS
from .fidelity_projection import project
from .intelligence_common import (checked_receipt, digest, intel, integer, key, mapping, receipt, require, rows, word)
from .pbr import pbr_contract
from .reference_intelligence import finite
from .textures import raster

TIERS=('primary','secondary','tertiary','microdetail','runtime')
PROFILES={
    'engineering':(3.,6.,24,1,12000,128,['primary','runtime'],'engine-review'),
    'background':(8.,28.,18,2,14000,512,['primary','secondary','runtime'],'distance-and-silhouette-review'),
    'standard':(2.2,14.,12,2,40000,1024,list(TIERS),'gameplay-view-and-closeup-review'),
    'hero':(.75,10.,8,3,115000,2048,list(TIERS),'reference-led-turntable-and-runtime-review'),
    'frontier':(.35,8.,5,3,220000,4096,list(TIERS),'independent-reference-and-target-runtime-review'),
}
REASONS={
    'procedural':'invertible metric features, stock dimensions and controlled analytic sections',
    'subdivision':'an authored control cage with traceable landmarks and feature creases',
    'precision_surface':'curvature continuity on designed panel sections',
    'blender_mesh':'a specialist construction pass with editable geometry and controlled UVs',
    'unreal_geometry':'native, version-checked construction or finalization',
    'unity_mesh':'native, version-checked construction or finalization',
    'texture_detail':'screen-space detail with no silhouette, collision or interaction role',
    'licensed_asset':'reuse only with the required license, provenance and selected target',
    'local_reconstruction':'opt-in reconstruction from independently attributable views',
}
RUNTIME_FEATURES={'collision','interaction','pivot','socket','animation','lod'}


@intel('profile','Resolve a reusable production-detail target with measurable budgets and explicit review gates.',
       '{profile,viewing,geometry,materials,runtime,review,sha256}', ['profiles are targets, not acceptance decisions'],
       namespace='fidelity')
def profile(spec):
    name=spec.get('profile')
    require(name in PROFILES,'select engineering, background, standard, hero or frontier')
    near,far,px,lods,tri,res,layers,review=PROFILES[name]
    near=finite(spec.get('near_m',near),'near viewing distance',.05,1000)
    far=finite(spec.get('far_m',far),'far viewing distance',near,10000)
    budget=integer(spec.get('max_triangles',tri),'triangle ceiling',1,tri)
    tex=integer(spec.get('max_texture_px',res),'texture ceiling',8,res)
    return receipt('asset-fidelity-profile',{'profile':name,'viewing':{'near_m':near,'far_m':far,'detail_min_px':px},
       'layers':layers,'geometry':{'silhouette':'reference calibration or explicit uncertainty',
           'secondary':'authored structure and boundaries','tertiary':'placement follows reference, mechanism or fastener interface',
           'budget_triangles':budget,'offline_execution_ceiling':20000},
       'materials':{'max_texture_px':tex,'required_channels':list(CHANNELS) if name in ('standard','hero','frontier') else ['base_color'],
                    'physical_texel_scale':True,'source_materials':'reference regions with explicit uncertainty'},
       'runtime':{'lod_levels_target':lods,'collision':'declare a proxy or an owner-approved exception',
                  'animation':'required for declared animated or interacting components','target_engine_evidence':'required for native acceptance'},
       'review':{'required':review,'technical_and_artistic_separate':True,
                 'maturity':'prototype-only' if name=='engineering' else 'target-only'}})


def traced(req, ref, known):
    item=mapping(req,'detail trace')
    basis=item.get('kind')
    require(basis in ('reference','owner','functional'),'detail needs a reference, owner or functional basis')
    if basis=='reference':
        rid=key(item.get('reference'),'detail reference ID'); feature=key(item.get('feature'),'attributed claim')
        comp=key(item.get('component'),'source component')
        exists=any(row['reference']==rid and row['feature']==feature and row['component']==comp and row['kind']!='unknown'
                   for row in ref['claims'])
        require(exists,'detail needs an attributable non-unknown claim')
        require(rid in known,'part does not include the reference used by its detail')
        require(not any(x['status']=='open' and x['feature']==comp+'/'+feature for x in ref['conflicts']),
                'detail cannot execute an unresolved reference conflict')
        return {'kind':basis,'reference':rid,'component':comp,'feature':feature}
    description=word(item.get('basis'),'engineering or approval basis',300)
    if basis=='owner':
        require(item.get('authority')=='owner','owner trace requires explicit authority')
        return {'kind':basis,'basis':description,'decision':key(item.get('decision'),'design decision ID')}
    return {'kind':basis,'basis':description,'interface':key(item.get('interface'),'functional interface ID')}


@intel('plan','Attach multiscale requirements to Stage 3 component routes and identify executable, material-only or blocked work.',
       '{id,profile,requirements,components,blockers,brief_sha256,reference_sha256,sha256}',
       ['trace each layer and preserve selected method constraints','hero and frontier do not authorize stand-ins'],
       namespace='fidelity')
def plan(spec):
    brief=checked_receipt(spec.get('brief'),'compiled-brief')
    ref=checked_receipt(spec.get('reference'),'reference-reconciliation')
    mode=checked_receipt(spec.get('profile'),'asset-fidelity-profile')
    require(brief['id']==ref['id'] and brief['reference_sha256']==ref['sha256'],'plan input reference mismatch')
    require(mode['profile'] not in ('hero','frontier') or brief['profile']!='prototype','hero and frontier cannot inherit prototype substitutions')
    routes={r['id']:r for r in brief['components']}
    supplied={}; output=[]; authored=[]
    for row in rows(spec.get('parts',[]),'authored components',32):
        name=key(row.get('id'),'component')
        require(name in routes and name not in supplied,'part is missing from the brief or duplicated')
        data=mapping(row.get('geometry'),'construction geometry')
        kind=data.get('kind')
        method=routes[name]['method']
        usable=routes[name]['status']=='routed' and ((method=='procedural' and kind in KINDS[:-1]) or
                                                   (method=='subdivision' and kind=='subdivision'))
        blockers=[] if usable else ['selected method needs its own executable construction adapter']
        if row.get('parent')!=routes[name]['parent']: blockers.append('authored parent differs from the brief')
        assigned=set(mapping(data.get('regions',{}),'material assignments').values())
        if not assigned: blockers.append('no attributed surface region assignment')
        supplied[name]=row
        output.append({'id':name,'method':method,'kind':kind,'status':'routed' if usable and not blockers else 'blocked',
                       'reasons':[REASONS.get(method,'upstream route was unavailable')],
                       'material_regions':sorted(assigned),'blockers':blockers})
    existing=set(); layers=set()
    for row in rows(spec.get('requirements',[]),'fidelity requirements',96):
        rid=key(row.get('id'),'requirement ID'); name=key(row.get('component'),'component'); tier=row.get('tier')
        require(rid not in existing and name in supplied and tier in TIERS,'duplicate, inapplicable or unknown detailed requirement')
        existing.add(rid); layers.add(tier)
        feature=key(row.get('feature'),'required feature')
        size=finite(row.get('size_m'),'feature size',.0001,100)
        distance=finite(row.get('view_distance_m',mode['viewing']['near_m']),'working view distance',.03,1000)
        # Comparing against one common 720 px, 48 degree view keeps routing bounded and auditable.
        projected=720*size/(2*distance*math.tan(math.radians(24)))
        required=row.get('required',True)
        require(type(required) is bool,'required must be boolean')
        role=row.get('role','structural')
        require(role in ('silhouette','structural','interaction','surface'),'unknown detail role')
        method='texture_detail' if tier=='microdetail' or (
            role=='surface' and tier=='tertiary' and projected<mode['viewing']['detail_min_px'] and not required
        ) else routes[name]['method']
        if tier=='runtime': require(feature in RUNTIME_FEATURES,'unknown runtime requirement')
        authored.append({'id':rid,'component':name,'tier':tier,'feature':feature,'size_m':size,'view_distance_m':distance,
            'required':required,'role':role,'method':method,
            'reason':REASONS.get(method,'runtime or production gate is unavailable'),
            'projected_px':round(projected,3),'trace':traced(row.get('trace'),ref,routes[name]['reference_ids'])})
    missing_layers=sorted(set(mode['layers'])-layers)
    blockers=[f'missing attributed {tier} requirements' for tier in missing_layers]
    blockers.extend(f'{row["id"]}: {reason}' for row in output for reason in row['blockers'])
    blockers.extend(f'{key_}: no authored parameters' for key_ in sorted(routes.keys()-supplied.keys()))
    return receipt('asset-fidelity-plan',{'id':brief['id'],'profile':mode,'requirements':authored,'components':output,
        'blockers':blockers,'brief_sha256':brief['sha256'],'reference_sha256':ref['sha256'],
        'parts_sha256':digest(spec['parts']),'scope':'offline capacity and reference trace qualification'})


def material_bundle(surfaces, source, profile_):
    mats={}; textures={}; stats={}; limits=profile_['materials']
    for data in rows(surfaces,'bound layered material regions',16):
        value=checked_receipt(data,'fidelity-layered-surface')
        region=value['region']; name=region['id']; decl=value['definition']
        require(name not in mats and region['trace']['reference_sha256']==source,'duplicate or untraceable material region')
        require(set(limits['required_channels'])<=decl['textures'].keys(),f'{name} is missing profile texture channels')
        require(all(max(entry['width'],entry['height'])<=limits['max_texture_px'] for entry in value['textures'].values()),
                'texture exceeds profile budget')
        report=pbr_contract(decl)
        mats[name]={'definition':decl,'limitations':report['compatibility']['gltf']['limitations']}
        require(not textures.keys()&value['textures'].keys(),'duplicate named texture')
        textures.update(value['textures'])
        stats[name]={'physical_repeat_m':region['physical_repeat_m'],'layers':value['layers'],'stats':value['stats'],
                     'texture_sha256':{k:v['sha256'] for k,v in value['textures'].items()},'region_sha256':region['sha256']}
    return (mats,{'schema':'aaa-foundry/texture-manifest/1','textures':textures,'estimated_decoded_bytes':
        sum(row['estimated_decoded_bytes'] for row in textures.values()),'compression_tools':{}}),stats


@intel('build','Execute a routed fidelity asset with per-region PBR textures and reusable geometry cache.',
       '{status,asset,profile,regions,plan_sha256,sha256}', ['detect stale plan inputs and unsupported detail',
        'reuse canonical package and export contracts'],namespace='fidelity')
def build(spec):
    plan_=checked_receipt(spec.get('plan'),'asset-fidelity-plan')
    data=mapping(spec.get('asset'),'asset construction parameters')
    require(plan_['brief_sha256']==data['brief']['sha256'] and plan_['reference_sha256']==data['reference']['sha256'] and
            plan_['parts_sha256']==digest(data['parts']),'asset input changed after planning')
    if plan_['blockers']:
        return receipt('asset-fidelity-build',{'id':plan_['id'],'status':'blocked','asset':None,'regions':{},
           'profile':plan_['profile'],'plan_sha256':plan_['sha256'],'blockers':plan_['blockers']})
    bundle, stats=material_bundle(spec.get('surfaces',[]),plan_['reference_sha256'],plan_['profile'])
    require(all(set(row['material_regions'])<=stats.keys() for row in plan_['components']),'required attributed material region is missing')
    require(not any(row['feature'] in ('lod','animation') and row['required'] for row in plan_['requirements']),
            'author external LOD and animation integration before claiming these runtime requirements')
    features=[{k:row[k] for k in ('id','tier','component','feature','size_m','view_distance_m','required')}
              for row in plan_['requirements'] if row['tier']!='tertiary' or row['method']!='texture_detail']
    ceiling=min(plan_['profile']['geometry']['budget_triangles'],plan_['profile']['geometry']['offline_execution_ceiling'])
    result=build_with({**data,'features':features,'max_triangles':ceiling},construct,material_bundle=bundle,
                      methods={'procedural','subdivision'},cache_revision='manufactured-fidelity/1')
    if result['package']:
        payload={k:v for k,v in result.items() if k not in ('sha256','schema')}
        periods={m['id']:{key_:stats[key_]['physical_repeat_m'] for key_ in m['material_slots']}
                 for m in result['package']['meshes']}
        package=payload['package']
        smooth={name:row['part']['smooth_faces'] for name,row in payload['cache'].items()}
        payload['package']={**package,'evidence':{**package.get('evidence',{}),'material_periods_m':periods,'smooth_faces':smooth}}
        result=receipt('constructed-asset',payload)
    return receipt('asset-fidelity-build',{'id':plan_['id'],'status':result['status'],'asset':result,'regions':stats,
        'profile':plan_['profile'],'plan_sha256':plan_['sha256'],'blockers':[]})


@intel('inspect','Compare declared fidelity requirements with construction and surface evidence and keep artistic acceptance independent.',
       '{status,geometry,materials,pillars,artistic,issues,sha256}', ['measured feature receipts and map evidence are distinct from visual review'],
       namespace='fidelity')
def inspect(spec):
    built=checked_receipt(spec.get('build'),'asset-fidelity-build')
    plan_=checked_receipt(spec.get('plan'),'asset-fidelity-plan')
    require(built['plan_sha256']==plan_['sha256'],'inspection plan differs from executed plan')
    asset=built['asset']
    issues=list(built['blockers'])
    geometry=[]; materials=[]; runtime=[]; checks=[]
    available={f['id']:f for f in (asset or {}).get('features',[])}
    for item in plan_['requirements']:
        result=available.get(item['id'])
        if not result and item['method']=='texture_detail' and item['required'] is False:
            status='scope-limited-optional'
        else:
            status=result['status'] if result else 'unverified'
        record={'id':item['id'],'component':item['component'],'layer':item['tier'],
                'feature':item['feature'],'status':status,'trace':item['trace']}
        (materials if item['tier']=='microdetail' else runtime if item['tier']=='runtime' else geometry).append(record)
        if item['required'] and status!='verified-offline': issues.append(f'{item["id"]}: {status}')
    meshes={m['id']:m for m in ((asset or {}).get('package') or {}).get('meshes',[])}
    for check in rows(spec.get('measurements',[]),'authored inspection measurements',16):
        name=key(check.get('component'),'measurement component')
        kind=check.get('kind')
        require(kind in ('dimensions','silhouette'),'unknown inspection measurement')
        if name not in meshes:
            issues.append(f'{name}: required {kind} evidence has no constructed component')
            continue
        if kind=='dimensions':
            expected=rows(check.get('dimensions_m'),'calibrated dimensions',3)
            require(len(expected)==3,'calibrated dimensions require XYZ')
            tolerance=finite(check.get('tolerance_m'),'dimension tolerance',.0001,1)
            actual=np.ptp(np.asarray(meshes[name]['vertices']),axis=0)
            residual=max(abs(x-finite(y,'expected dimension',.001,200)) for x,y in zip(actual,expected))
            result={'actual_m':actual.tolist(),'max_error_m':float(residual),'tolerance_m':tolerance,'pass':bool(residual<=tolerance)}
        else:
            target,space=raster(check['mask'])
            size=target.shape[0]
            require(target.shape==(size,size,1) and space=='data' and np.isin(target,[0,1]).all() and target.any(),
                    'silhouette requires a nonempty, square binary data raster')
            baked=project({'mesh':meshes[name],'size':size,'bounds_m':check['bounds_m']})
            actual=raster(baked['maps']['coverage'])[0][:,:,0]!=0
            expected=target[:,:,0]!=0
            iou=float((actual&expected).sum()/(actual|expected).sum())
            floor=finite(check.get('min_iou'), 'aligned silhouette IoU', .5, 1)
            result={'measured_iou':iou,'min_iou':floor,'pass':iou>=floor}
        basis=word(check.get('basis'),'measurement calibration or reference provenance')
        checks.append({'component':name,'kind':kind,'basis':basis,**result})
        if not result['pass']: issues.append(f'{name}: {kind} requirement failed')
    for check in rows(spec.get('surface_checks',[]),'authored surface measurements',16):
        name=key(check.get('region'),'required material region')
        if name not in built['regions']:
            issues.append(f'{name}: required material measurement region is missing')
            continue
        stats=built['regions'][name]['stats']
        rough_span=stats['roughness_range'][1]-stats['roughness_range'][0]
        ok=rough_span>=finite(check.get('min_roughness_span',0),'required roughness variation') and (
            stats['normal_xy_peak']>=finite(check.get('min_normal_xy',0),'required normal variation'))
        checks.append({'region':name,'kind':'surface-variation','roughness_span':rough_span,'normal_xy_peak':stats['normal_xy_peak'],'pass':ok})
        if not ok: issues.append(f'{name}: surface variation requirement failed')
    if asset and asset['status']!='constructed-offline': issues.append('assembly did not pass offline construction')
    return receipt('asset-fidelity-inspection',{'id':built['id'],'status':'technical-review-ready' if not issues else 'blocked',
        'asset_sha256':asset['sha256'] if asset else None,
        'geometry':geometry,'materials':{'requirements':materials,'regions':built['regions']},
        'pillars':{'geometry':'offline','materials':'offline','motion':'unverified','environment':'unverified',
                   'gameplay':'offline-contract' if runtime else 'unverified','interface':'unverified'},
        'runtime':runtime,'measurements':checks,'artistic':{'status':'pending','required_review':plan_['profile']['review']['required']},
        'issues':issues})
