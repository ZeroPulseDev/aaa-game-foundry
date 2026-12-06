"""Lighting, atmospheric state, reflection policy and render budgets shared by engines."""
from __future__ import annotations

import math

import numpy as np

from .graphics_common import OBJECT, array, graphics_op, identifier, integer, items, mapping, number, require
from .materials import parse_color


def rgb(value):
    result = parse_color(value)
    require(all(0 <= c <= 1 for c in result), 'color must be linear [0,1] or hex sRGB')
    return result


def unit(v, field):
    xyz = array(v, field, (3,))
    length = np.linalg.norm(xyz)
    require(length > 1e-10, f'{field} needs a non-zero direction')
    return (xyz/length).tolist()


@graphics_op('graphics.lighting_spec', 'Validate lights, environment, shadow budgets and reflection-probe influence volumes.',
             {'spec':OBJECT}, '{schema,lights,environment,probes,exposure_ev,shadow_distance_m,limitations}',
             ['spot and directional orientations are metric Z-up', 'capability boundaries remain explicit'])
def lighting_spec(spec):
    seen, lights = set(), []
    for source in items(spec.get('lights',[]),'lights',64):
        key = identifier(source.get('id'),'light id')
        kind = source.get('type')
        require(key not in seen and kind in ('ambient','directional','point','spot'),'invalid light id or type')
        seen.add(key)
        entry = {'id':key,'type':kind,'color':rgb(source.get('color',[1,1,1])),
                 'intensity':number(source.get('intensity',1),'light intensity',0,100000),
                 'temperature_k':number(source.get('temperature_k',6500),'temperature K',1000,16000)}
        if kind in ('spot','point','directional'):
            entry['position']=array(source.get('position',[0,0,8]),'light position',(3,)).tolist()
        if kind in ('spot','directional'):
            entry['direction']=unit(source.get('direction',[0,0,-1]),'light direction')
        if kind in ('spot','point'):
            entry['range_m']=number(source.get('range_m',20),'light range',.01,10000)
        if kind=='spot':
            entry.update({'angle_deg':number(source.get('angle_deg',35),'spot half-angle',1,89),
                          'penumbra':number(source.get('penumbra',.4),'spot penumbra',0,1)})
        shadow = mapping(source.get('shadow',{}),'shadows')
        enabled = shadow.get('enabled',False)
        require(isinstance(enabled,bool) and (kind!='ambient' or not enabled),'invalid shadow flag')
        resolution=integer(shadow.get('resolution',512),'shadow resolution',64,4096)
        require(resolution & (resolution-1) == 0,'shadow resolution must be power of two')
        entry['shadow']={'enabled':enabled,'resolution':resolution,'bias':number(shadow.get('bias',-.0003),'bias',-.1,.1),
                         'normal_bias_m':number(shadow.get('normal_bias_m',.025),'normal bias',0,2),
                         'cascades':integer(shadow.get('cascades',1),'cascades',1,4)}
        lights.append(entry)
    env=mapping(spec.get('environment',{}),'environment')
    environment={'intensity':number(env.get('intensity',1),'environment intensity',0,8)}
    if 'texture' in env:
        environment['texture']=identifier(env['texture'],'HDR texture asset id')
    probes, seen = [], set()
    for probe in items(spec.get('probes',[]),'reflection probes',64):
        key=identifier(probe.get('id'),'probe id')
        require(key not in seen,'duplicate probe ID')
        seen.add(key)
        probes.append({'id':key,'asset':identifier(probe.get('asset'),'probe HDR asset'),
                       'position':array(probe.get('position'),'probe position',(3,)).tolist(),
                       'radius_m':number(probe.get('radius_m',10),'probe radius',.01,10000),
                       'priority':integer(probe.get('priority',0),'probe priority',-100,100)})
    limits=['environment probes use supplied maps; no dynamic probe captures or global illumination']
    if any(x['shadow']['cascades']>1 for x in lights):
        limits.append('WebGL uses one shadow map per light; cascades are interface-only')
    return {'schema':'aaa-foundry/lighting/1','lights':lights,'environment':environment,'probes':probes,
            'exposure_ev':number(spec.get('exposure_ev',0),'exposure EV',-6,8),
            'shadow_distance_m':number(spec.get('shadow_distance_m',30),'shadow distance',1,5000),'limitations':limits}


@graphics_op('graphics.reflection_select', 'Pick the highest-priority containing HDR probe or the scene environment.',
             {'lighting':OBJECT,'query':OBJECT}, '{asset,probe,distance_m}', ['cross-engine deterministic tie break'])
def reflection_select(lighting,query):
    pos=array(query.get('position'),'reflection point',(3,))
    candidates=[(-p['priority'],math.dist(p['position'],pos),p['id'],p['asset']) for p in lighting['probes']]
    limits={p['id']:p['radius_m'] for p in lighting['probes']}
    closest=min((t for t in candidates if t[1]<=limits[t[2]]),default=None)
    if closest:
        return {'asset':closest[3],'probe':closest[2],'distance_m':closest[1]}
    return {'asset':lighting['environment'].get('texture'),'probe':None,'distance_m':None}


def mix(a,b,t):
    return a+(b-a)*t


def smooth(a,b,x):
    p=min(1,max(0,(x-a)/(b-a)))
    return p*p*(3-2*p)


@graphics_op('graphics.weather_step', 'Advance a bounded weather state and derive approximate sky, sun, fog and material wetness.',
             {'state':OBJECT,'target':OBJECT,'dt_s':{'type':'number','min':0,'max':86400}},
             '{schema,hour,rain,cloud,wetness,wind_mps,daylight,sun_direction,sky_linear,fog_linear,visibility_m,environment_intensity}',
             ['exponential weather blending and drying', 'portable deterministic model with metric up axis'])
def weather_step(state,target,dt_s):
    dt=number(dt_s,'step seconds',0,86400)
    half=number(target.get('blend_half_life_s',3),'blend half life',.05,3600)
    t=1-2**(-dt/half)
    blend=lambda k,d: mix(number(state.get(k,d),k,0,1),number(target.get(k,d),k,0,1),t)
    rain,cloud=[blend(k,d) for k,d in (('rain',0),('cloud',.15))]
    hour=(number(state.get('hour',12),'hour',0,24)+dt*number(target.get('hours_per_s',.02),'time speed',0,24))%24
    wet=number(state.get('wetness',0),'wetness',0,1)
    wet_time=number(target.get('wet_half_life_s',4),'wet accumulation half life',.05,3600)
    dry_time=number(target.get('dry_half_life_s',20),'drying half life',.05,86400)
    wet=mix(wet,rain,1-2**(-dt/(wet_time if rain>=wet else dry_time)))
    wind=array(state.get('wind_mps',[0,0,0]),'wind',(3,))
    new=array(target.get('wind_mps',[0,0,0]),'target wind',(3,))
    angle=(hour-6)*math.tau/24
    sun=unit([math.cos(angle),.32,math.sin(angle)],'sun')
    daylight=smooth(-.16,.23,sun[2])
    horizon=1-smooth(.04,.68,max(0,sun[2]))
    sky=[mix(mix(n,d,daylight),s,horizon*daylight*.65)*mix(1,.58,cloud) for n,d,s in
         zip([.009,.018,.057],[.24,.48,.83],[.82,.35,.17])]
    fog=[mix(a,mix(.12,.42,daylight),rain*.6) for a in sky]
    return {'schema':'aaa-foundry/weather-state/1','hour':hour,'rain':rain,'cloud':cloud,'wetness':wet,
            'wind_mps':(wind+(new-wind)*t).tolist(),'daylight':daylight,'sun_direction':sun,'sky_linear':sky,
            'fog_linear':fog,'visibility_m':mix(150,65,rain)*mix(.72,1,daylight),
            'environment_intensity':mix(.18,1.15,daylight)*mix(1,.65,cloud)}


@graphics_op('graphics.wet_surface', 'Apply weather wetness to material roughness, clearcoat and dielectric darkening.',
             {'material':OBJECT,'weather':OBJECT}, '{roughness_multiplier,clearcoat,base_color_multiplier,wetness}',
             ['dry state preserves base parameters', 'use wet response per material'])
def wet_surface(material,weather):
    wet=number(weather.get('wetness'),'wetness',0,1)*number(material.get('wet_response',.6),'wet response',0,1)
    coat=number(material.get('clearcoat',0),'clearcoat',0,1)
    dark=number(material.get('wet_darkening',.24*(1-number(material.get('metallic',0),'metallic',0,1))),'wet darkening',0,1)
    return {'roughness_multiplier':1-.58*wet,'clearcoat':mix(coat,max(coat,.48),wet),
            'base_color_multiplier':1-dark*wet,'wetness':wet}


BUDGETS={
    'low': [75000,110,450,32*1024**2,512,4,1,512,2,0,2],
    'medium':[180000,240,1100,96*1024**2,1024,8,2,1024,3,2,3],
    'high':[420000,420,2500,192*1024**2,2048,12,3,2048,4,4,4],
    'ultra':[950000,800,5000,384*1024**2,4096,18,4,4096,6,5,6],
}
BUDGET_KEYS=('triangles','draw_calls','instances','texture_bytes','texture_resolution','lights','shadow_lights',
             'shadow_resolution','render_targets','post_effects','chunks')


@graphics_op('graphics.streaming_policy', 'Normalize asynchronous chunk-asset scheduler limits and retry policy.',
             {'spec':OBJECT}, '{schema,concurrency,retries,cache_entries}',
             ['retry count excludes the first attempt', 'cache bounds apply to unowned assets'])
def streaming_policy(spec):
    return {'schema':'aaa-foundry/asset-streaming/1','concurrency':integer(spec.get('concurrency',3),'concurrency',1,16),
            'retries':integer(spec.get('retries',1),'retries',0,4),
            'cache_entries':integer(spec.get('cache_entries',4),'cache entries',0,64)}


@graphics_op('graphics.quality_budget', 'Apply low, medium, high, ultra or custom budgets and report observations separately from estimates.',
             {'spec':OBJECT}, '{schema,profile,budgets,violations,observations,adaptive}',
             ['measure frame time only from supplied samples', 'texture bytes remain estimates'])
def quality_budget(spec):
    name=spec.get('profile','medium')
    require(name in (*BUDGETS,'custom'),'unknown quality profile')
    custom=mapping(spec.get('budgets',{}),'custom budgets')
    require(custom.keys()<=set(BUDGET_KEYS),'unknown budget fields')
    budgets=dict(zip(BUDGET_KEYS,BUDGETS['medium' if name=='custom' else name]))
    budgets.update({k:integer(v,k,0,10**12) for k,v in custom.items()})
    counters=mapping(spec.get('counters',{}),'budget counters')
    require(counters.keys()<=budgets.keys(),'unknown budget counters')
    estimates={k:integer(v,k,0,10**13) for k,v in counters.items()}
    violations=[{'field':k,'observed':v,'limit':budgets[k]} for k,v in sorted(estimates.items()) if v>budgets[k]]
    times=items(spec.get('frame_ms',[]),'frame time samples',240)
    samples=sorted(number(v,'frame time ms',.001,30000) for v in times)
    p90=samples[math.ceil(.9*len(samples))-1] if samples else None
    target=number(spec.get('target_frame_ms',16.67),'target frame ms',1,1000)
    advice='reduce' if len(samples)>=30 and p90>target*1.15 else 'hold'
    return {'schema':'aaa-foundry/graphics-quality/1','profile':name,'budgets':budgets,'violations':violations,
            'observations':{'supplied_counts':estimates,'texture_bytes_are_estimated':True,'frame_sample_count':len(samples),
                            'frame_p90_ms':p90},'adaptive':advice}


@graphics_op('graphics.backend_mapping', 'Produce engine bindings and explicit fallback diagnostics from shared graphics inputs.',
             {'spec':OBJECT}, '{backend,mappings,features,post}', ['preserve parameters and identify unsupported rendering methods'])
def backend_mapping(spec):
    backend=spec.get('backend','three_webgl')
    require(backend in ('three_webgl','three_webgpu','unreal','native_cpp'),'unknown graphics backend')
    post=mapping(spec.get('post',{}),'post config')
    require(post.keys()<={'tone_mapping','aa','bloom','grading','depth_fog','ambient_occlusion'},'unknown post setting')
    tone,aa=post.get('tone_mapping','aces'),post.get('aa','fxaa')
    require(tone in ('aces','neutral','linear') and aa in ('none','msaa','fxaa'),'unknown tone map or AA mode')
    ao=post.get('ambient_occlusion','material')
    require(ao in ('none','material','screen'),'unknown ambient occlusion mode')
    webgl=backend=='three_webgl'
    states={k:('bound' if webgl else 'mapped_only') for k in ('pbr','lighting','environment','tone_mapping','color_grading',
              'bloom','depth_fog','fxaa','msaa','material_ao','quality')}
    for key in ('screen_ao','ssr','temporal','volumetrics','motion_blur','ray_tracing','gi','dynamic_probe_capture','cascades'):
        states[key]='unsupported' if webgl else 'interface_only'
    mapped={k:spec[k] for k in ('material','textures','lighting','weather','quality') if k in spec}
    if backend=='unreal':
        fields={'base_color':'BaseColor','metallic':'Metallic','roughness':'Roughness','ior':'IOR','specular_intensity':'SpecularIntensity',
                'clearcoat':'ClearCoat','clearcoat_roughness':'ClearCoatRoughness','anisotropy':'Anisotropy','normal_strength':'NormalStrength',
                'transmission':'Transmission','subsurface':'SubsurfaceAmount','sheen':'Sheen','emissive_strength':'EmissiveStrength'}
        mapped['material_instance_parameters']={fields[k]:v for k,v in mapped.get('material',{}).items() if k in fields}
        mapped['texture_slots']={'base_color':'BaseColorTex','normal':'TangentNormalTex','orm':'OcclusionRoughnessMetallicTex',
            'emissive':'EmissiveTex','clearcoat_normal':'CoatNormalTex','anisotropy':'AnisotropyTex','thickness':'ThicknessTex'}
        mapped['light_actor_classes']={'ambient':'SkyLight','directional':'DirectionalLight','point':'PointLight','spot':'SpotLight'}
        mapped['unit_rules']={'position_m_to_cm':100,'light_range_m_to_cm':100,'volume_thickness_m_to_cm':100,
            'color':'linear FLinearColor','spot_angle':'degrees, half-angle','light_intensity':'author in the Unreal actor units'}
    return {'backend':backend,'mappings':mapped,'features':states,'post':{'tone_mapping':tone,'aa':aa,
            'bloom':number(post.get('bloom',.23),'bloom amount',0,2),'grading':number(post.get('grading',1),'saturation',0,2),
            'depth_fog':number(post.get('depth_fog',0),'depth fog',0,1),'ambient_occlusion':ao if ao!='screen' else 'material'},
            'fallbacks':['screen AO requested; use material AO'] if ao=='screen' else []}
