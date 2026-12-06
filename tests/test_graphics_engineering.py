"""Tier 1 contracts for texture, material, PNG integrity and graphics engineering."""
import base64
import copy
import io
import math

import numpy as np
import pytest
from PIL import Image, PngImagePlugin

from foundry.modeling.examples import GRAPHICS_EXAMPLES, run_example
from foundry.modeling.registry import OpError
from foundry.production.graphics import backend_mapping, lighting_spec, quality_budget, reflection_select, weather_step, wet_surface
from foundry.production.pbr import PRESETS, normal_detail, pbr_contract, pbr_gltf, surface_preset, texture_manifest
from foundry.production.png_contract import PNG_URI, equal_embedded_png, same_gltf_fixture
from foundry.production.schemas import validate
from foundry.production.textures import pixels, raster, surface_maps, texel_density, texture_atlas, texture_combine, texture_pattern, texture_process


@pytest.mark.parametrize('name',sorted(GRAPHICS_EXAMPLES))
def test_operation_example(name):
    result=run_example(name)
    assert result['ok'], result.get('error')


def test_png_semantics_distinguish_corruption_from_reencoding():
    def fixture(compression,pixel=54,tag='albedo'):
        img=Image.new('RGBA',(9,8),(18,40,61,255))
        img.putpixel((4,3),(pixel,40,61,255))
        meta=PngImagePlugin.PngInfo(); meta.add_text('map',tag)
        out=io.BytesIO(); img.save(out,format='PNG',compress_level=compression,pnginfo=meta)
        return out.getvalue()
    uri=lambda b: PNG_URI+base64.b64encode(b).decode()
    a,b=fixture(0),fixture(9)
    assert a!=b and equal_embedded_png(uri(a),uri(b))
    assert not equal_embedded_png(uri(a),uri(fixture(9,pixel=55)))
    assert not equal_embedded_png(uri(a),uri(fixture(9,tag='normal')))
    broken=bytearray(b); broken[broken.index(b'IDAT')+9]^=1
    assert not equal_embedded_png(uri(a),uri(broken)) and not equal_embedded_png(uri(broken),uri(broken))
    assert not equal_embedded_png(uri(a),uri(b+b'anything'))
    left={'images':[{'uri':uri(a),'name':'sample'}],'buffers':[{'uri':'unmodified'}]}
    right={'images':[{'uri':uri(b),'name':'sample'}],'buffers':[{'uri':'unmodified'}]}
    assert same_gltf_fixture(left,right)
    right['buffers'][0]['uri']='changed'
    assert not same_gltf_fixture(left,right)


@pytest.mark.parametrize('pattern',['noise','fbm','cellular','voronoi','grain','weave','scratches'])
def test_patterns_are_deterministic_periodic_and_bounded(pattern):
    config={'width':16,'height':12,'seed':52,'pattern':pattern,'cells':4}
    out=texture_pattern(config)['raster']
    assert out==texture_pattern(config)['raster']==texture_pattern({**config,'phase':[1,-1]})['raster']
    assert validate('texture-raster',out)['valid']
    sample=np.asarray(out['data']).reshape(12,16)
    shifted=np.asarray(texture_pattern({**config,'phase':[.25,.25]})['raster']['data']).reshape(12,16)
    assert np.allclose(np.roll(sample,(-3,-4),(0,1)),shifted)
    assert sample.min()>=0 and sample.max()<=1 and sample.max()>sample.min()


def test_color_filtering_orm_normal_and_uv_atlas():
    encoded=pixels(np.array([[[0,0,0,.4],[1,1,1,.7]],[[1,1,1,.7],[0,0,0,.4]]]),'srgb')
    mip=texture_process(encoded,{'action':'mips'})['mips'][0]
    assert mip['data']==pytest.approx([.73535698,.73535698,.73535698,.55])
    linear=texture_process(encoded,{'action':'convert','encoding':'linear'})['raster']
    assert texture_process(linear,{'action':'convert','encoding':'srgb'})['raster']==encoded
    scalar=lambda a:pixels(np.full((4,4),a))
    packed=texture_combine([scalar(.25),scalar(.5),scalar(.75)],{'action':'pack'})['raster']
    assert packed['data'][:3]==[.25,.5,.75]
    source=pixels(np.array([[0.,.2,.4,.6],[.1,.3,.5,.7],[.2,.4,.6,.8],[.3,.5,.7,.9]]))
    gl=texture_process(source,{'action':'normal','orientation':'opengl'})['raster']
    dx=texture_process(source,{'action':'normal','orientation':'directx'})['raster']
    a,b=raster(gl)[0],raster(dx)[0]
    assert a[1,1,0]<.5 and a[1,1,1]>.5 and b[1,1,1]<.5
    assert np.allclose(a[...,1],1-b[...,1]) and np.allclose(np.linalg.norm(a*2-1,axis=-1),1)
    flat=pixels(np.tile([.5,.5,1],(4,4,1)))
    assert np.allclose(normal_detail(gl,flat)['raster']['data'],gl['data'])
    atlas=texture_atlas([{'id':'dark','texture':scalar(.1)},{'id':'light','texture':scalar(.8)}],{'tile_px':4,'padding_px':1})
    r,_=raster(atlas['raster'])
    assert (r[:,:6]==.1).all() and (r[:,6:]==.8).all()
    assert atlas['regions']['dark']['uv_min']==pytest.approx([1/12,1/6])
    density=texel_density({'positions':[[0,0,0],[2,0,0],[0,2,0]],'uv':[[0,0],[1,0],[0,1]],
                           'triangles':[[0,1,2]],'texture_size':[64,64]})
    assert density['texels_per_m']==32
    maps=surface_maps(source,{'roughness':.7,'metallic':.25},{'edge':scalar(.8),'cavity':scalar(.3)})
    assert set(maps['geometry_assisted'])=={'edge','cavity'} and maps['maps']['dirt']['data'][0]>.25


def test_pbr_provenance_compatibility_and_embedded_gltf():
    for name in PRESETS:
        s=surface_preset({'preset':name,'size':8,'seed':5})
        assert s==surface_preset({'preset':name,'size':8,'seed':5})
        assert validate('pbr-surface',s['material'])['valid'] and s['quality']=='engineering-reference'
    s=surface_preset({'preset':'painted-metal','size':8})
    manifest=texture_manifest({'textures':{tid:{'raster':s['maps'][slot],'provenance':s['provenance'],'levels':4}
                                           for slot,tid in s['material']['textures'].items()}})
    assert manifest['estimated_decoded_bytes']==3*(64+16+4+1)*4
    assert validate('texture-manifest',manifest)['valid']
    result=pbr_gltf(s['material'],manifest)
    assert result['validation']['valid'] and len(result['gltf']['images'])==3
    gltf=result['gltf']; m=gltf['materials'][0]
    assert m['occlusionTexture']['index']==m['pbrMetallicRoughness']['metallicRoughnessTexture']['index']
    assert 'KHR_materials_clearcoat' in gltf['extensionsUsed']
    corrupt=copy.deepcopy(manifest); corrupt['textures']['painted-metal:orm']['sha256']='0'*64
    with pytest.raises(OpError,match='integrity'):
        pbr_gltf(s['material'],corrupt)
    m=pbr_contract({'id':'glass','ior':1.5,'transmission':.9,'thickness_m':.02,'subsurface':.1})
    assert m['dielectric_f0']==pytest.approx([.04]*3) and m['compatibility']['three_webgl']['limitations']
    result=pbr_gltf(m['material'],{'textures':{}})
    assert {'KHR_materials_volume','KHR_materials_transmission','KHR_materials_ior'}<=set(result['gltf']['extensionsUsed'])
    with pytest.raises(OpError,match='separate dielectric'):
        pbr_contract({'id':'invalid','metallic':1,'transmission':1})
    conductor=pbr_contract({'id':'conductor','metallic':1,'conductor_optics':{'n':[1,2,3],'k':[2,2,2]}})
    assert conductor['material']['base_color']==pytest.approx([.5,5/13,.4])


def test_graphics_light_weather_and_budget_contracts():
    spec=lighting_spec({'lights':[{'id':'key','type':'spot','direction':[0,2,-2]},
                                  {'id':'sun','type':'directional','shadow':{'enabled':True,'cascades':3}}],
                        'environment':{'texture':'sky'},'probes':[{'id':'room','asset':'studio','position':[2,1,1]}]})
    assert validate('lighting',spec)['valid'] and any('cascades' in x for x in spec['limitations'])
    assert reflection_select(spec,{'position':[0,0,0]})['asset']=='studio'
    assert reflection_select(spec,{'position':[40,2,1]})['asset']=='sky'
    day=weather_step({'hour':12},{'rain':.9,'hours_per_s':0},30)
    night=weather_step({'hour':22},{'rain':0,'hours_per_s':0},0)
    dry=weather_step(day,{'rain':0},600)
    assert validate('weather-state',day)['valid'] and .8<day['wetness']<=.9
    assert day['daylight']>night['daylight'] and dry['wetness']<.001
    assert math.isclose(math.hypot(*day['sun_direction']),1) and wet_surface({},day)['roughness_multiplier']<.8
    budget=quality_budget({'profile':'custom','budgets':{'shadow_lights':1},'counters':{'shadow_lights':2},'frame_ms':[25.]*30})
    assert validate('graphics-quality',budget)['valid'] and budget['adaptive']=='reduce' and len(budget['violations'])==1
    assert quality_budget({})['observations']['frame_p90_ms'] is None
    assert backend_mapping({'post':{'ambient_occlusion':'screen'}})['fallbacks']
    assert backend_mapping({'backend':'three_webgpu'})['features']['pbr']=='mapped_only'
