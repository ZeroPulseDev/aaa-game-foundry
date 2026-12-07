"""Reference-region PBR inputs and deterministic offline surface compositing."""
from __future__ import annotations

import numpy as np

from .intelligence_common import (checked_receipt, digest, intel, integer, key, mapping, receipt, require, rows, word)
from .pbr import pbr_contract, texture_manifest
from .reference_intelligence import finite
from .textures import pixels, raster, transfer

CHANNELS=('base_color','normal','orm')
MATERIAL_KINDS=('painted-metal','bare-metal','oxidized-metal','rubber','polymer','masonry','glass','organic')
LAYER_KINDS=('paint-loss','oxidation','dirt','cavity','scratch','decal','wetness','manufacturing')


@intel('material_region','Qualify a material region independently of a component from an approved or attributed reference decision.',
       '{id,category,pbr,physical_repeat_m,required_channels,patterns,uncertainties,trace,sha256}',
       ['physical scale and interpretation remain explicit','no unobserved reflectance is promoted to a measured fact'],
       namespace='fidelity')
def material_region(spec):
    rid=key(spec.get('id'),'material region ID')
    source=checked_receipt(spec.get('reference'),'reference-reconciliation')
    trace=mapping(spec.get('trace'),'region requirement trace')
    ref=key(trace.get('reference'),'source reference ID')
    require(ref in {row['id'] for row in source['references']},'material region reference is absent')
    component=key(trace.get('component'),'source component'); feature=key(trace.get('feature'),'source feature')
    observed=[r for r in source['claims'] if r['reference']==ref and r['component']==component and r['feature']==feature and r['kind']!='unknown']
    require(observed,'material region needs an attributed non-unknown requirement')
    require(not any(row['status']=='open' and row['feature']==component+'/'+feature for row in source['conflicts']),
            'resolve the material reference conflict before authoring')
    category=spec.get('category')
    require(category in MATERIAL_KINDS,'unknown material category')
    requirements=rows(spec.get('required_channels',list(CHANNELS)),'texture requirements',3)
    require(len(requirements)==len(set(requirements)) and set(requirements)<=set(CHANNELS),'unknown or duplicate required channel')
    doc=mapping(spec.get('pbr'),'author-proposed PBR parameters')
    require('base_color' in doc and 'roughness' in doc and 'metallic' in doc and 'textures' not in doc,
            'provide scoped base color, roughness and metallic factors before layering')
    normalized=pbr_contract({**doc,'id':rid})['material']
    return receipt('fidelity-material-region',{'id':rid,'category':category,'pbr':normalized,
        'finish':word(spec.get('finish'),'visible surface finish',120),
        'physical_repeat_m':finite(spec.get('physical_repeat_m'),'physical texture period',.005,20),
        'wear':word(spec.get('wear','Unspecified'),'wear description',240),
        'patterns':[word(v,'visible pattern',120) for v in rows(spec.get('patterns',[]),'visible patterns',12)],
        'required_channels':requirements,
        'confidence':finite(spec.get('confidence',min(r['confidence'] for r in observed)),'material inference confidence'),
        'uncertainties':[word(v,'material uncertainty',240) for v in rows(spec.get('uncertainties',[]),'material uncertainty',12)],
        'trace':{'reference_sha256':source['sha256'],'reference':ref,'component':component,'feature':feature,
                 'basis':'author parameters informed by attributed observations'}})


def shape_mask(spec, u, v, size):
    m=mapping(spec,'layer mask')
    kind=m.get('kind')
    if kind=='raster':
        data,encoding=raster(m['raster'])
        require(data.shape==(size,size,1) and encoding=='data','mask raster must be aligned, scalar and in data space')
        return data[:,:,0]
    if kind=='edge':
        # An authored seam or UV chart perimeter is a reference assumption, never detected automatically.
        require(m.get('chart_boundary')=='authored-rectangle','edge wear needs declared chart geometry or a supplied raster')
        radius=finite(m.get('width'),'edge percentage',.001,.4)
        return np.clip(1-np.minimum(np.minimum(u,1-u),np.minimum(v,1-v))/radius,0,1)
    if kind=='pool':
        threshold=finite(m.get('lower_fraction'),'pool height',.01,1)
        return np.clip((threshold-v)/threshold,0,1)
    if kind=='constant':
        return np.ones_like(u)*finite(m.get('value'),'constant mask')
    if kind=='pattern':
        period=integer(m.get('count'),'pattern count',1,48)
        depth=finite(m.get('contrast'),'pattern contrast')
        axis=m.get('axis')
        require(axis in ('u','v'),'manufacturing pattern requires a stated direction')
        return (.5+.5*np.cos(2*np.pi*period*(u if axis=='u' else v)))*depth
    if kind in ('strip','decal'):
        start=rows(m.get('start'),'mask origin',2); stop=rows(m.get('end'),'mask endpoint',2)
        require(len(start)==len(stop)==2,'mask positions need UV pairs')
        a,b=(np.array([finite(s,'mask coordinate') for s in raw]) for raw in (start,stop))
        axis=b-a
        require(np.linalg.norm(axis)>.001,'mask segment must have extent')
        p=np.dstack([u,v])-a
        if kind=='strip':
            t=np.clip(p@axis/(axis@axis),0,1)
            dist=np.linalg.norm(p-t[:,:,None]*axis,axis=-1)
            return np.clip(1-dist/finite(m.get('width'),'strip width',.001,.4),0,1)
        require(np.all(axis>0),'decal rectangle must be ascending')
        return ((p[:,:,0]>=0)&(p[:,:,0]<=axis[0])&(p[:,:,1]>=0)&(p[:,:,1]<=axis[1])).astype(float)
    require(False,'unsupported layer mask')


def coated_maps(spec):
    region=checked_receipt(spec.get('region'),'fidelity-material-region')
    dim=integer(spec.get('size',48),'texture edge',8,128)
    v,u=np.indices((dim,dim),float); u=(u+.5)/dim; v=(v+.5)/dim
    finish=region['pbr']
    base=np.broadcast_to(finish['base_color'],(dim,dim,3)).copy()
    rough=np.full((dim,dim),finish['roughness']); metal=np.full_like(rough,finish['metallic'])
    occ=np.ones_like(rough); height=np.zeros_like(rough)
    strata=[]; ids=set()
    for raw in rows(spec.get('layers',[]),'ordered surface layers',12):
        layer=mapping(raw,'surface layer'); label=key(layer.get('id'),'layer ID')
        purpose=layer.get('kind')
        require(label not in ids and purpose in LAYER_KINDS,'duplicate layer ID or unsupported layer')
        ids.add(label)
        basis=word(layer.get('basis'),'layer reference or functional justification',260)
        mask=shape_mask(layer.get('mask'),u,v,dim)*finite(layer.get('strength',1),'layer influence')
        if 'color' in layer:
            color=pbr_contract({'id':'overlay','base_color':layer['color']})['material']['base_color']
            base=base*(1-mask[:,:,None])+np.asarray(color)[None,None,:]*mask[:,:,None]
        if purpose=='wetness':
            base*=1.-mask[:,:,None]*finite(layer.get('darken',.18),'wetness darkening')
        if 'roughness' in layer:
            rough=rough*(1-mask)+finite(layer['roughness'],'layer roughness')*mask
        if 'metallic' in layer:
            metal=metal*(1-mask)+finite(layer['metallic'],'layer metallic')*mask
        if purpose=='cavity':
            occ*=1.-mask*finite(layer.get('occlusion',.45),'cavity attenuation')
        relief=finite(layer.get('height_m',0),'signed micro relief',-.005,.005)
        height+=relief*mask
        strata.append({'id':label,'kind':purpose,'basis':basis,'coverage':round(float(mask.mean()),5)})
    # Surface derivatives are per metre, using the actual repeat. Periodic derivatives suit repeating texture data.
    pitch=region['physical_repeat_m']/dim
    dx=(np.roll(height,-1,1)-np.roll(height,1,1))/(pitch*2)
    dy=(np.roll(height,-1,0)-np.roll(height,1,0))/(pitch*2)
    orientation=1 if finish['normal_orientation']=='opengl' else -1
    normals=np.dstack((-dx,dy*orientation,np.ones_like(dx)))
    normals/=np.linalg.norm(normals,axis=2,keepdims=True)
    textures={'base_color':pixels(transfer(base,False),'srgb'),'normal':pixels(normals*.5+.5,'data'),
              'orm':pixels(np.stack([occ,rough,metal],axis=2),'data')}
    stats={'roughness_range':[round(float(rough.min()),6),round(float(rough.max()),6)],
           'normal_xy_peak':round(float(np.abs(normals[:,:,:2]).max()),6),
           'relief_range_m':[float(height.min()),float(height.max())]}
    return region,textures,strata,stats


@intel('layer_surface','Bake ordered reference-informed coating, wear, grime and microdetail to PBR maps.',
       '{region,definition,textures,layers,stats,scope,sha256}', ['linear color compositing, physical repeat and normalized tangent normals',
        'records explicit mask sources and treatment scope'],namespace='fidelity')
def layer_surface(spec):
    fingerprint=digest({k:v for k,v in spec.items() if k!='previous'})
    previous=spec.get('previous')
    if previous is not None:
        previous=checked_receipt(previous,'fidelity-layered-surface')
        if previous.get('input_sha256')==fingerprint:
            return previous
    region,maps,layers,stats=coated_maps(spec)
    key_=region['id']; definitions={}
    payloads={}
    for role in region['required_channels']:
        tid=f'{key_}_{role}'
        definitions[role]=tid
        payloads[tid]={'raster':maps[role],'provenance':{'source':f'Foundry region {key_}',
            'license':'repository license','reference_sha256':region['trace']['reference_sha256']}}
    manifest=texture_manifest({'textures':payloads})
    authored=region['pbr']
    pbr={**authored,'textures':definitions}
    if 'base_color' in definitions: pbr['base_color']=[1.,1.,1.]
    if 'orm' in definitions:
        if authored['transmission']:
            require(not np.any(raster(maps['orm'])[0][:,:,2]),'transmissive materials cannot contain exposed metal')
        pbr.update(roughness=1.,metallic=0. if authored['transmission'] else 1.)
    pbr_contract(pbr)
    return receipt('fidelity-layered-surface',{'region':region,'definition':pbr,'textures':manifest['textures'],'layers':layers,'stats':stats,
                   'input_sha256':fingerprint,
                   'scope':'offline composited PBR maps; no live layered shader, scattering or fluid simulation'})


@intel('surfaces','Qualify and bake an ordered collection of reference region jobs with optional per-region cache receipts.',
       '{regions,surfaces,reused}', ['unaffected textures reuse verified receipts'],namespace='fidelity')
def surfaces(spec):
    source=checked_receipt(spec.get('reference'),'reference-reconciliation')
    previous=mapping(spec.get('previous',{}),'previous surface receipts')
    labels=[]; output=[]; reused=[]
    for job in rows(spec.get('jobs'),'surface jobs',16):
        region=material_region({**mapping(job.get('region'),'authored region'),'reference':source})
        name=region['id']
        require(name not in labels,'duplicate surface job')
        baked=layer_surface({'region':region,'layers':job.get('layers',[]),'size':job.get('size',48),
                             **({'previous':previous[name]} if name in previous else {})})
        labels.append(name); output.append(baked)
        if name in previous and baked['sha256']==previous[name].get('sha256'):
            reused.append(name)
    return {'regions':labels,'surfaces':output,'reused':reused}
