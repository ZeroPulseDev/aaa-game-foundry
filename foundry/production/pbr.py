"""Shared PBR authoring contract, procedural swatches and glTF interchange."""
from __future__ import annotations

import base64
import copy
import hashlib
import shutil
import struct
import subprocess
import tempfile
from pathlib import Path

import numpy as np

from .gltf import validate_doc
from .graphics_common import OBJECT, array, graphics_op, identifier, integer, mapping, number, require
from .materials import parse_color
from .png_contract import PNG_URI, png_content
from .textures import pixels, png_asset, raster, surface_maps, texture_pattern

SCALARS = {'metallic': (0.,0,1), 'roughness': (.55,0,1), 'ior': (1.5,1,2.333), 'specular_intensity': (1.,0,1),
           'normal_strength': (1.,0,4), 'occlusion_strength': (1.,0,1), 'emissive_strength': (0.,0,100),
           'clearcoat': (0.,0,1), 'clearcoat_roughness': (.1,0,1), 'anisotropy': (0.,0,1),
           'anisotropy_rotation_rad': (0.,-6.284,6.284), 'transmission': (0.,0,1), 'thickness_m': (0.,0,100),
           'attenuation_distance_m': (0.,0,100000), 'sheen': (0.,0,1), 'sheen_roughness': (.5,0,1),
           'subsurface': (0.,0,1), 'subsurface_radius_m': (.02,0,10), 'wet_response': (.6,0,1), 'wet_darkening': (.24,0,1)}
COLORS = {'base_color': [.5,.5,.5], 'specular_color': [1,1,1], 'emissive': [0,0,0],
          'attenuation_color': [1,1,1], 'sheen_color': [1,1,1], 'subsurface_color': [1,1,1]}
SLOTS = {'base_color': 'srgb', 'emissive': 'srgb', 'normal': 'data', 'detail_normal': 'data',
         'clearcoat_normal': 'data', 'orm': 'data', 'anisotropy': 'data', 'thickness': 'data'}


@graphics_op('material.pbr_contract', 'Normalize a reusable linear-light PBR surface and report backend feature availability.',
             {'spec': OBJECT}, '{material,dielectric_f0,normal_convention,compatibility}',
             ['color arrays are linear and hex is sRGB', 'unavailable features are reported explicitly'])
def pbr_contract(spec):
    accepted = SCALARS.keys() | COLORS.keys() | {'schema','id','textures','normal_orientation','conductor_optics'}
    require(not (spec.keys()-accepted), f'unsupported material fields: {sorted(spec.keys()-accepted)}')
    material = {'schema': 'aaa-foundry/pbr-surface/1', 'id': identifier(spec.get('id'), 'material id')}
    for k, (d, a, b) in SCALARS.items():
        material[k] = number(spec.get(k, d), k, a, b)
    for k, default in COLORS.items():
        rgb = parse_color(spec.get(k, default))
        require(all(0 <= n <= 1 for n in rgb), f'{k} must be linear [0,1] or #RRGGBB')
        material[k] = rgb
    optics=None
    if 'conductor_optics' in spec:
        optics=mapping(spec['conductor_optics'],'conductor optics')
        require(material['metallic']==1 and 'base_color' not in spec and optics.keys()=={'n','k'},
                'conductor optics needs metallic=1 and replaces manually specified base color')
        n,k=[array(optics[c],f'conductor {c}',(3,)) for c in ('n','k')]
        require(((n>0)&(n<=20)&(k>=0)&(k<=30)).all(),'conductor optical coefficients are out of range')
        material['base_color']=(((n-1)**2+k*k)/((n+1)**2+k*k)).tolist()
        optics={'n':n.tolist(),'k':k.tolist(),'conductor_f0':material['base_color']}
    require(not (material['metallic'] > 0 and material['transmission'] > 0),
            'use separate dielectric and metal layers for mixed transmission')
    require(not material['thickness_m'] or material['transmission'] > 0, 'volume thickness needs transmission')
    orient = spec.get('normal_orientation','opengl')
    require(orient in ('opengl','directx'), 'invalid normal orientation')
    material['normal_orientation'] = orient
    material['textures'] = {k: identifier(v, f'{k} texture id') for k,v in mapping(spec.get('textures',{}),'textures').items()}
    require(material['textures'].keys() <= SLOTS.keys(), 'texture slots are not supported by this contract')
    require('thickness' not in material['textures'] or material['thickness_m'] > 0, 'thickness texture needs nonzero volume thickness')
    require('anisotropy' not in material['textures'] or material['anisotropy'] > 0, 'anisotropy texture needs nonzero anisotropy')
    require('clearcoat_normal' not in material['textures'] or material['clearcoat'] > 0, 'coat normal texture needs nonzero clearcoat')
    issues = []
    if material['subsurface']:
        issues.append('subsurface needs a dedicated shader; parameters retained for mapping')
    if 'detail_normal' in material['textures']:
        issues.append('detail normal needs offline RNM composition into normal')
    f0 = ((material['ior']-1)/(material['ior']+1))**2*material['specular_intensity']
    return {'material': material, 'dielectric_f0': [f0*c for c in material['specular_color']], 'normal_convention': orient,
            **({'conductor_optics':optics} if optics is not None else {}),
            'compatibility': {'three_webgl': {'binding':'MeshPhysicalMaterial','limitations':issues},
                              'three_webgpu': {'binding':'compatible material properties; backend execution unverified','limitations':issues},
                              'unreal': {'binding':'parameter mapping; authored material required; uncompiled','limitations':issues},
                              'native_cpp': {'binding':'shared JSON; no renderer in this batch','limitations':issues},
                              'gltf': {'binding':'core + KHR material extensions','limitations':issues+(['DirectX normals must be converted to +Y'] if orient=='directx' else [])}}}


@graphics_op('material.normal_detail', 'Compose two OpenGL tangent-space maps with reoriented normal mapping.',
             {'base': OBJECT, 'detail': OBJECT}, '{raster,orientation}', ['flat detail preserves base direction', 'result is normalized'])
def normal_detail(base, detail):
    a, e = raster(base)
    b, eb = raster(detail)
    require(a.shape == b.shape and a.shape[2] == 3 and e == eb == 'data', 'normal rasters must have the same RGB data dimensions')
    t = a*2-1+[0,0,1]
    u = (b*2-1)*[-1,-1,1]
    require((t[...,2] > 0).all(), 'RNM requires an upward-facing base normal')
    r = t*np.sum(t*u,axis=-1,keepdims=True)/t[...,2:3]-u
    length = np.linalg.norm(r,axis=-1,keepdims=True)
    require((length > 1e-8).all(), 'invalid zero-length normal')
    return {'raster': pixels(r/length*.5+.5), 'orientation':'opengl'}


PRESETS = {
    'asphalt': ('cellular','#424447',.9,0,{'normal_strength':.6,'wet_darkening':.48}),
    'concrete': ('fbm','#a99d87',.81,0,{'normal_strength':.38,'wet_darkening':.33}),
    'brushed-metal': ('grain','#a5acaf',.32,1,{'anisotropy':.7,'normal_strength':.3,'wet_darkening':.05}),
    'painted-metal': ('fbm','#935437',.42,0,{'clearcoat':.68,'clearcoat_roughness':.19,'normal_strength':.16,'wet_darkening':.08}),
    'carbon-fiber': ('weave','#333840',.37,.35,{'clearcoat':.78,'clearcoat_roughness':.21,'normal_strength':.35}),
    'leather': ('voronoi','#775138',.61,0,{'sheen':.18}), 'fabric': ('weave','#314f6d',.78,0,{'sheen':.68,'sheen_color':'#8ea8b1'}),
    'glass': ('noise','#effaff',.05,0,{'transmission':.97,'ior':1.52,'thickness_m':.05,'attenuation_distance_m':4,'wet_darkening':.02}),
    'wood': ('grain','#805538',.59,0,{'clearcoat':.12}), 'stone-and-soil': ('voronoi','#777063',.92,0,{'normal_strength':.44})}


@graphics_op('material.surface_preset', 'Generate a bounded material swatch and its authored texture maps from a reusable preset.',
             {'spec':OBJECT}, '{material,maps,provenance,quality}', ['all results are labeled reference swatches'])
def surface_preset(spec):
    name = spec.get('preset')
    require(name in PRESETS, f'choose a preset from {sorted(PRESETS)}')
    size = integer(spec.get('size', 32), 'swatch size', 4, 128)
    seed = integer(spec.get('seed', 0), 'seed', 0, 2**32-1)
    pattern,color,roughness,metal,extra = PRESETS[name]
    height = texture_pattern({'width':size,'height':size,'seed':seed,'pattern':pattern,
                              'cells': 10 if name != 'glass' else 3})['raster']
    scalar = {'id':name,'base_color':color,'roughness':roughness,'metallic':metal,**extra}
    maps = surface_maps(height, {'base_color_linear':parse_color(color),'roughness':roughness,
                        'metallic':metal,'seed':seed,'exposed_metal':.7 if name=='painted-metal' else 0})['maps']
    if name != 'glass':
        scalar.update({'base_color':[1,1,1],'roughness':1.,'metallic':1.,'textures':
                       {k: f'{name}:{k}' for k in ('base_color','normal','orm')}})
    return {'material':pbr_contract(scalar)['material'],'maps':maps,'quality':'engineering-reference',
            'provenance':{'type':'procedural','source':f'foundry:surface-preset:{name}','license':'repository license','seed':seed}}


@graphics_op('material.texture_manifest', 'Encode validated rasters as embedded PNG assets and roll up estimated texture memory.',
             {'spec':OBJECT}, '{schema,textures,estimated_decoded_bytes,compression_tools}',
             ['record raw PNG SHA-256 and provenance', 'color-space labels follow usage', 'optional compressors are detected locally'])
def texture_manifest(spec):
    payloads = mapping(spec.get('textures'),'textures')
    require(len(payloads) <= 32, 'too many texture entries', code='E_BUDGET')
    textures, total = {}, 0
    for tid, value in sorted(payloads.items()):
        identifier(tid,'texture id')
        uri,w,h,encoding = png_asset(value['raster'])
        source = mapping(value.get('provenance'),'texture provenance')
        require(all(isinstance(source.get(k),str) and source[k].strip() for k in ('source','license')), 'provenance needs source and license')
        levels = integer(value.get('levels',1),'mip levels',1,max(w,h).bit_length())
        estimate = sum(max(1,w>>i)*max(1,h>>i)*4 for i in range(levels))
        digest = hashlib.sha256(base64.b64decode(uri.partition(',')[2],validate=True)).hexdigest()
        textures[tid] = {'uri':uri,'width':w,'height':h,'encoding':encoding,'levels':levels,
                         'estimated_decoded_bytes':estimate,'sha256':digest,'provenance': source}
        total += estimate
    return {'schema':'aaa-foundry/texture-manifest/1','textures':textures,'estimated_decoded_bytes':total,
            'compression_tools':{tool:bool(shutil.which(tool)) for tool in ('toktx','basisu','ktx')}}


@graphics_op('material.pbr_gltf', 'Export the common PBR material and texture assignments as a validated glTF material library.',
             {'spec':OBJECT,'manifest':OBJECT,'asset':{**OBJECT,'default':None}}, '{gltf,validation,limitations}',
             ['valid embedded image references', 'retain explicit limitations and source provenance'])
def pbr_gltf(spec, manifest, asset=None):
    report = pbr_contract(spec)
    m = report['material']
    entries = manifest['textures']
    limitation = report['compatibility']['gltf']['limitations']
    doc = copy.deepcopy(asset['gltf']) if asset is not None else {'asset':{'version':'2.0'}}
    textures, images, indices = list(doc.get('textures',[])), list(doc.get('images',[])), {}

    def texture(slot):
        tid = m['textures'][slot]
        value = entries[tid]
        require(value['encoding']==SLOTS[slot], f'encoding mismatch for {tid} in {slot}')
        if slot.endswith('normal') and m['normal_orientation']=='directx':
            require(False,'convert DirectX normal green channel to OpenGL before glTF export')
        if tid not in indices:
            uri=value.get('uri','')
            require(uri.startswith(PNG_URI) and len(uri)<6*1024**2,'texture must embed a bounded PNG')
            raw=base64.b64decode(uri[len(PNG_URI):],validate=True)
            png_content(raw)
            require(hashlib.sha256(raw).hexdigest()==value['sha256'],f'Texture {tid} failed manifest integrity')
            require(struct.unpack_from('>II',raw,16)==(value['width'],value['height']),f'Texture {tid} dimensions do not match manifest')
            indices[tid]=len(textures)
            images.append({'uri':value['uri'],'extras':{'provenance':value['provenance'],'sha256':value['sha256']}})
            textures.append({'source':len(images)-1})
        return {'index':indices[tid]}

    core = {'baseColorFactor':m['base_color']+[1.],'roughnessFactor':m['roughness'],'metallicFactor':m['metallic']}
    mat = {'name':m['id'],'pbrMetallicRoughness':core,'emissiveFactor':m['emissive'],'extras':{'limitations':limitation}}
    extensions = {'KHR_materials_ior':{'ior':m['ior']},
                  'KHR_materials_specular':{'specularFactor':m['specular_intensity'],'specularColorFactor':m['specular_color']}}
    for slot,target in (('base_color','baseColorTexture'),('orm','metallicRoughnessTexture')):
        if slot in m['textures']:
            core[target]=texture(slot)
    for slot,target,extra in (('orm','occlusionTexture',{'strength':m['occlusion_strength']}),
                              ('normal','normalTexture',{'scale':m['normal_strength']}),('emissive','emissiveTexture',{})):
        if slot in m['textures']:
            mat[target]={**texture(slot),**extra}
    if m['emissive_strength'] != 1:
        extensions['KHR_materials_emissive_strength']={'emissiveStrength':m['emissive_strength']}
    if m['clearcoat']:
        coat={'clearcoatFactor':m['clearcoat'],'clearcoatRoughnessFactor':m['clearcoat_roughness']}
        if 'clearcoat_normal' in m['textures']:
            coat['clearcoatNormalTexture']=texture('clearcoat_normal')
        extensions['KHR_materials_clearcoat']=coat
    if m['anisotropy']:
        anis={'anisotropyStrength':m['anisotropy'],'anisotropyRotation':m['anisotropy_rotation_rad']}
        if 'anisotropy' in m['textures']:
            anis['anisotropyTexture']=texture('anisotropy')
        extensions['KHR_materials_anisotropy']=anis
    if m['transmission']:
        extensions['KHR_materials_transmission']={'transmissionFactor':m['transmission']}
    if m['thickness_m']:
        volume={'thicknessFactor':m['thickness_m'],'attenuationColor':m['attenuation_color']}
        if m['attenuation_distance_m']:
            volume['attenuationDistance']=m['attenuation_distance_m']
        if 'thickness' in m['textures']:
            volume['thicknessTexture']=texture('thickness')
        extensions['KHR_materials_volume']=volume
    if m['sheen']:
        extensions['KHR_materials_sheen']={'sheenColorFactor':[m['sheen']*c for c in m['sheen_color']], 'sheenRoughnessFactor':m['sheen_roughness']}
    mat['extensions']=extensions
    mats=doc.setdefault('materials',[])
    if asset is not None:
        bindings=asset.get('primitives',[])
        require(0<len(bindings)<=4096,'provide explicit [mesh,primitive] assignments')
        for mesh_id,primitive in bindings:
            i=integer(mesh_id,'mesh index',0,len(doc.get('meshes',[]))-1)
            candidates=doc['meshes'][i]['primitives']
            j=integer(primitive,'primitive index',0,len(candidates)-1)
            require(not m['textures'] or 'TEXCOORD_0' in candidates[j]['attributes'],'textured mesh primitive requires TEXCOORD_0')
            candidates[j]['material']=len(mats)
    mats.append(mat)
    doc['extensionsUsed']=sorted(set(doc.get('extensionsUsed',[]))|extensions.keys())
    if images:
        doc.update({'images':images,'textures':textures})
    checked = validate_doc(doc)
    require(checked['valid'], f"glTF validation failed: {checked['errors'][:2]}")
    return {'gltf':doc,'validation':checked,'limitations':limitation}


@graphics_op('material.texture_compress', 'Compress an authored texture with an optional local Khronos toktx executable.',
             {'spec':OBJECT}, '{status,encoding,uri?,bytes?}',
             ['returns explicit unavailable status if toktx is absent', 'never installs a compressor'])
def texture_compress(spec):
    raw=spec.get('texture')
    data,encoding=raster(raw)
    executable=shutil.which('toktx')
    inspect=spec.get('inspect',False)
    require(isinstance(inspect,bool),'inspect must be boolean')
    if executable is None:
        return {'status':'unavailable','encoding':encoding,'reason':'local toktx was not found'}
    if inspect:
        return {'status':'available','encoding':encoding,'tool':'toktx','codec':'uastc'}
    from ..resources import guard
    decision=guard('Optional texture compression',need_gb=.20)
    if not decision['ok']:
        return {'status':'deferred','encoding':encoding,'reason':decision['reason']}
    uri,*_=png_asset(raw)
    with tempfile.TemporaryDirectory(prefix='foundry-texture-') as directory:
        source=Path(directory)/'source.png'
        output=Path(directory)/'texture.ktx2'
        source.write_bytes(base64.b64decode(uri[len(PNG_URI):],validate=True))
        args=[executable,'--t2','--encode','uastc','--assign_oetf','srgb' if encoding=='srgb' else 'linear',str(output),str(source)]
        try:
            job=subprocess.run(args,capture_output=True,timeout=30,check=False)
        except (OSError,subprocess.TimeoutExpired):
            require(False,'local toktx could not complete the texture encode')
        require(job.returncode==0 and output.is_file(),'local toktx did not create a KTX2 texture')
        blob=output.read_bytes()
    require(blob.startswith(b'\xabKTX 20\xbb\r\n\x1a\n') and struct.unpack_from('<II',blob,20)==data.shape[1::-1],
            'compressor returned invalid KTX2 dimensions or signature')
    return {'status':'encoded','encoding':encoding,'bytes':len(blob),'uri':'data:image/ktx2;base64,'+base64.b64encode(blob).decode()}
