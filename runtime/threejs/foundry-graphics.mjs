/* Shared graphics bindings for the vendored Three.js r183 WebGL renderer. */
import * as T from './vendor/three/three.module.min.js';

const mix = (a,b,t) => a+(b-a)*t;
const clamp = (x,a,b) => Math.max(a,Math.min(b,x));
const rgb = c => new T.Color().setRGB(...c);
const toLinear = x => x<=.04045 ? x/12.92 : ((x+.055)/1.055)**2.4;

export function temperature(kelvin) {
  // Approximate display-referred black-body tint, normalized against D65 controls.
  const channel = t => [t<=66?255:329.698727446*(t-60)**-.1332047592,
    t<=66?99.4708025861*Math.log(t)-161.1195681661:288.1221695283*(t-60)**-.0755148492,
    t>=66?255:t<=19?0:138.5177312231*Math.log(t-10)-305.0447927307];
  const d65 = channel(65).map(c=>toLinear(clamp(c/255,0,1)));
  return channel(kelvin/100).map((c,i)=>toLinear(clamp(c/255,0,1))/d65[i]);
}

export function weatherStep(state,target,dt) {
  const t=1-2**(-dt/(target.blend_half_life_s??3));
  const rain=mix(state.rain??0,target.rain??0,t), cloud=mix(state.cloud??.15,target.cloud??.15,t);
  const hour=((state.hour??12)+dt*(target.hours_per_s??.02))%24;
  const wet=state.wetness??0;
  const wetness=mix(wet,rain,1-2**(-dt/(rain>=wet ? target.wet_half_life_s??4 : target.dry_half_life_s??20)));
  const wind=(state.wind_mps??[0,0,0]).map((x,i)=>mix(x,(target.wind_mps??[0,0,0])[i],t));
  const angle=(hour-6)*2*Math.PI/24;
  const sun=[Math.cos(angle),.32,Math.sin(angle)], length=Math.hypot(...sun);
  for (let i=0;i<3;i++) sun[i]/=length;
  const smooth=(a,b,v)=>{const p=clamp((v-a)/(b-a),0,1); return p*p*(3-2*p);};
  const daylight=smooth(-.16,.23,sun[2]), horizon=1-smooth(.04,.68,Math.max(0,sun[2]));
  const sky=[.009,.018,.057].map((x,i)=>mix(mix(x,[.24,.48,.83][i],daylight),[.82,.35,.17][i],horizon*daylight*.65)*mix(1,.58,cloud));
  return {schema:'aaa-foundry/weather-state/1',hour,rain,cloud,wetness,wind_mps:wind,daylight,sun_direction:sun,sky_linear:sky,
    fog_linear:sky.map(a=>mix(a,mix(.12,.42,daylight),rain*.6)),visibility_m:mix(150,65,rain)*mix(.72,1,daylight),
    environment_intensity:mix(.18,1.15,daylight)*mix(1,.65,cloud)};
}

export function wetSurface(material,weather) {
  const wet=weather.wetness*(material.wet_response??.6), coat=material.clearcoat??0;
  return {roughness_multiplier:1-.58*wet,clearcoat:mix(coat,Math.max(coat,.48),wet),
    base_color_multiplier:1-(material.wet_darkening??(.24*(1-(material.metallic??0))))*wet,wetness:wet};
}

export function reflectionSelect(lighting,position) {
  const distance=p=>Math.hypot(...p.position.map((x,i)=>x-position[i]));
  const best=lighting.probes.map(p=>({...p,distance:distance(p)})).filter(p=>p.distance<=p.radius_m)
    .sort((a,b)=>b.priority-a.priority||a.distance-b.distance||(a.id<b.id?-1:1))[0];
  return {asset:best?.asset??lighting.environment.texture??null,probe:best?.id??null,distance_m:best?.distance??null};
}

export function buildMaterial(m, textures=new Map()) {
  const orient=m.normal_orientation==='directx'?-1:1;
  const params={color:rgb(m.base_color),metalness:m.metallic,roughness:m.roughness,ior:m.ior,
    specularIntensity:m.specular_intensity,specularColor:rgb(m.specular_color),
    normalScale:new T.Vector2(m.normal_strength,m.normal_strength*orient),
    aoMapIntensity:m.occlusion_strength,emissive:rgb(m.emissive),emissiveIntensity:m.emissive_strength,
    clearcoat:m.clearcoat,clearcoatRoughness:m.clearcoat_roughness,clearcoatNormalScale:new T.Vector2(1,orient),
    anisotropy:m.anisotropy,anisotropyRotation:m.anisotropy_rotation_rad,transmission:m.transmission,
    thickness:m.thickness_m,attenuationDistance:m.attenuation_distance_m||Infinity,attenuationColor:rgb(m.attenuation_color),
    sheen:m.sheen,sheenRoughness:m.sheen_roughness,sheenColor:rgb(m.sheen_color)};
  const slots={base_color:['map'],emissive:['emissiveMap'],normal:['normalMap'],clearcoat_normal:['clearcoatNormalMap'],
    orm:['aoMap','roughnessMap','metalnessMap'],anisotropy:['anisotropyMap'],thickness:['thicknessMap']};
  const limitations=[];
  for (const [slot,id] of Object.entries(m.textures)) {
    if (!Object.hasOwn(slots,slot)) { limitations.push(`${slot} requires offline composition or a shader`); continue; }
    const tex=textures.get(id);
    if (!tex?.isTexture) throw new Error(`Missing texture ${id} for ${m.id}.${slot}`);
    const expected=slot==='base_color'||slot==='emissive'?T.SRGBColorSpace:T.NoColorSpace;
    if (tex.colorSpace!==expected) throw new Error(`Incorrect color space for ${m.id}.${slot}`);
    for (const name of slots[slot]) params[name]=tex;
  }
  if (m.subsurface) limitations.push('Subsurface requires a dedicated shader');
  const material=new T.MeshPhysicalMaterial(params);
  material.name=m.id;
  return {material,limitations};
}

export function applyWetness(material,m,weather) {
  const w=wetSurface(m,weather);
  material.color.setRGB(...m.base_color).multiplyScalar(w.base_color_multiplier);
  material.roughness=m.roughness*w.roughness_multiplier;
  material.clearcoat=w.clearcoat;
  return w;
}

export async function loadTexture(entry, signal) {
  const response=await fetch(entry.uri,{signal});
  if (!response.ok) throw new Error(`Texture load returned ${response.status}`);
  const bitmap=await createImageBitmap(await response.blob(),{imageOrientation:'flipY',colorSpaceConversion:'none',premultiplyAlpha:'none'});
  if (signal?.aborted || bitmap.width!==entry.width || bitmap.height!==entry.height) {
    bitmap.close();
    if (signal?.aborted) throw new DOMException('Texture request cancelled','AbortError');
    throw new Error('Texture dimensions do not match the manifest');
  }
  const texture=new T.Texture(bitmap);
  texture.colorSpace=entry.encoding==='srgb'?T.SRGBColorSpace:entry.encoding==='linear'?T.LinearSRGBColorSpace:T.NoColorSpace;
  texture.flipY=false;
  const isPow2=n=>(n&(n-1))===0;
  texture.wrapS=texture.wrapT=T.RepeatWrapping;
  texture.generateMipmaps=isPow2(bitmap.width) && isPow2(bitmap.height) && entry.levels>1;
  texture.minFilter=texture.generateMipmaps?T.LinearMipmapLinearFilter:T.LinearFilter;
  texture.needsUpdate=true;
  return texture;
}

export function releaseTexture(texture) { texture.dispose(); texture.image?.close?.(); }

export function capabilities(renderer) {
  return {backend:renderer.isWebGLRenderer?'webgl2':'unknown',revision:T.REVISION,webgpu_exposed:!!globalThis.navigator?.gpu,
    webgpu_renderer_vendored:false,max_texture_size:renderer.capabilities?.maxTextureSize??0,
    max_samples:renderer.capabilities?.maxSamples??0,material_ao:true,cascades:false,
    float_color_buffer:!!renderer.extensions?.has('EXT_color_buffer_float')};
}

export function buildLights(scene, spec, budget, resources, owner) {
  const n=budget.lights??64, castLimit=budget.shadow_lights??4;
  let casters=0;
  const bound=new Map(), limitations=[...spec.limitations];
  const group=new T.Group(); scene.add(group);
  resources.keep(owner,group,'light-group',g=>g.removeFromParent());
  for (const l of spec.lights.slice(0,n)) {
    const color=rgb(l.color.map((c,i)=>c*temperature(l.temperature_k)[i]));
    const lights={ambient:()=>new T.AmbientLight(color,l.intensity), directional:()=>new T.DirectionalLight(color,l.intensity),
      point:()=>new T.PointLight(color,l.intensity,l.range_m,2),
      spot:()=>new T.SpotLight(color,l.intensity,l.range_m,l.angle_deg*Math.PI/180,l.penumbra,2)};
    const light=lights[l.type](); light.name=l.id;
    if(l.position) light.position.set(...l.position);
    if(light.target) { light.target.position.copy(light.position).add(new T.Vector3(...l.direction)); group.add(light.target); }
    if (light.shadow && l.shadow.enabled && casters<castLimit && budget.shadow_resolution>=64) {
      casters++; light.castShadow=true;
      const shadow=light.shadow; shadow.mapSize.setScalar(Math.min(l.shadow.resolution,budget.shadow_resolution));
      shadow.bias=l.shadow.bias; shadow.normalBias=l.shadow.normal_bias_m;
      const far=Math.min(l.range_m??spec.shadow_distance_m,spec.shadow_distance_m);
      shadow.camera.near=Math.min(.2,far*.2); shadow.camera.far=far;
      if (l.type==='directional') {
        const r=spec.shadow_distance_m*.45; Object.assign(shadow.camera,{left:-r,right:r,top:r,bottom:-r});
      }
      shadow.camera.updateProjectionMatrix();
      resources.keep(owner,shadow,'shadow-pass');
    } else if (l.shadow.enabled) limitations.push(`Shadow budget omitted ${l.id}`);
    bound.set(l.id,{light,base:l.intensity}); group.add(light);
  }
  if (n<spec.lights.length) limitations.push('Light count truncated by quality budget');
  return {bound,limitations};
}

export function applyWeather(scene, lighting, state, focus) {
  scene.background=rgb(state.sky_linear);
  scene.fog=new T.Fog(rgb(state.fog_linear), state.visibility_m*.32,state.visibility_m);
  scene.environmentIntensity=state.environment_intensity;
  for (const [id,{light,base}] of lighting.bound) {
    if (id==='sun') {
      light.position.set(...focus).addScaledVector(new T.Vector3(...state.sun_direction),21);
      light.target.position.set(...focus);
      light.intensity=base*state.daylight*(1-.65*state.cloud);
      light.color=rgb(temperature(mix(2900,6500,Math.max(0,state.sun_direction[2]))));
    } else if (id==='street-lamp') light.intensity=base*(1-state.daylight*.84);
    else if (light.isAmbientLight) light.intensity=base*mix(.25,1,state.daylight);
  }
}

export function hdrTexture(width,height,pixels) {
  if (width<4 || height<2 || width>1024 || height>512 || pixels.length!==width*height*4 ||
      pixels.some(x=>!Number.isFinite(x)||x<0||x>65504)) throw new Error('Invalid linear RGBA HDR data');
  const texture=new T.DataTexture(Float32Array.from(pixels),width,height,T.RGBAFormat,T.FloatType);
  texture.colorSpace=T.LinearSRGBColorSpace;
  texture.mapping=T.EquirectangularReflectionMapping;
  texture.needsUpdate=true;
  return texture;
}

export function skyEnvironment(weather,width=32,height=16) {
  const values=[];
  for(let y=0;y<height;y++) for(let x=0;x<width;x++) {
    const u=(x+.5)/width*Math.PI*2, v=(y+.5)/height*Math.PI;
    const dir=[Math.cos(u)*Math.sin(v),Math.cos(v),Math.sin(u)*Math.sin(v)];
    const dot=dir[0]*weather.sun_direction[0]+dir[1]*weather.sun_direction[2]+dir[2]*weather.sun_direction[1];
    const sun=Math.max(0,dot)**48*8*weather.daylight*(1-.7*weather.cloud);
    const scale=dir[1]>.0?mix(.65,1.8,dir[1]):.28;
    values.push(...weather.sky_linear.map((c,j)=>c*scale+sun*[1,.73,.44][j]),1);
  }
  return hdrTexture(width,height,values);
}

export function assignEnvironment(renderer,scene,source,resources,owner) {
  const generator=new T.PMREMGenerator(renderer);
  try {
    const target=resources.keep(owner,generator.fromEquirectangular(source),'environment-target');
    scene.environment=target.texture;
    resources.keep(owner,{target},'environment-reference',value=>{if (scene.environment===value.target.texture) scene.environment=null;});
    return target.texture;
  } finally { generator.dispose(); }
}

export function configureRenderer(renderer, spec, post) {
  renderer.toneMapping={aces:T.ACESFilmicToneMapping,neutral:T.NeutralToneMapping,linear:T.LinearToneMapping}[post.tone_mapping];
  renderer.toneMappingExposure=2**spec.exposure_ev;
  renderer.outputColorSpace=T.SRGBColorSpace;
}

export class FrameQuality {
  constructor(targetMs=16.67) { this.targetMs=targetMs; this.samples=[]; }
  add(us) {
    if (!Number.isFinite(us) || us<=0) return false;
    this.samples.push(us); if(this.samples.length<45) return false;
    const p90=this.samples.sort((a,b)=>a-b)[40]; this.samples=[]; return p90>this.targetMs*1.2;
  }
}

export {T};
