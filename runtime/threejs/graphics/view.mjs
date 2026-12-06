import {T,applyWeather,applyWetness,assignEnvironment,buildLights,buildMaterial,capabilities,configureRenderer,
  FrameQuality,loadTexture,reflectionSelect,releaseTexture,skyEnvironment,weatherStep} from '../foundry-graphics.mjs';
import {createPost} from '../foundry-post.mjs';
import {AssetScheduler,ChunkAssets,Resources} from '../foundry-streaming.mjs';
import {streamTick} from '../foundry-world.mjs';

const el=id=>document.getElementById(id);
const selftest=new URLSearchParams(location.search).has('selftest');
const read=async (url)=>{ const r=await fetch(url); if(!r.ok) throw new Error(`${url} returned ${r.status}`); return r.json(); };

function geometry(data, scale=1) {
  const g=new T.BufferGeometry();
  const xyz=data.vertices.flat();
  g.setAttribute('position',new T.Float32BufferAttribute(xyz,3));
  g.setIndex(data.triangles.flat());
  if (data.normals) g.setAttribute('normal',new T.Float32BufferAttribute(data.normals.flat(),3));
  else g.computeVertexNormals();
  const uv=data.uv?.flat().map(v=>v*scale)??data.vertices.flatMap(p=>[p[0]*.3,p[1]*.3]);
  g.setAttribute('uv',new T.Float32BufferAttribute(uv,2));
  return g;
}

const report=(value)=>{
  const target=document.createElement('pre'); target.id='selftest'; target.textContent=JSON.stringify(value); document.body.append(target);
  if(selftest) void fetch('./_evidence',{method:'POST',headers:{'Content-Type':'application/json'},body:target.textContent}).catch(()=>{});
};

async function launch() {
  const info=await read('./scene.json'), fixture=await read(info.crossroads), {world}=fixture;
  el('stats').textContent='Preparing WebGL renderer…';
  const resources=new Resources(), scene=new T.Scene();
  const renderer=new T.WebGLRenderer({antialias:false,powerPreference:'low-power'});
  renderer.info.autoReset=false;
  renderer.shadowMap.enabled=true; renderer.shadowMap.type=T.PCFShadowMap;
  renderer.setPixelRatio(1);
  document.body.prepend(renderer.domElement);
  const camera=new T.PerspectiveCamera(53,1,.2,155); camera.up.set(0,0,1);
  const caps=capabilities(renderer), focus=new T.Vector3(23,16,1.7), ownerPost={}, ownerLighting={}, ownerEnv={};
  const errors=[], physical=new Map(), entities=new Map(), runtimeState={active:[],tick:0,revision:world.revision};
  renderer.debug.onShaderError=(gl,program,vertex,fragment)=>errors.push(gl.getProgramInfoLog(program)||gl.getShaderInfoLog(vertex)||gl.getShaderInfoLog(fragment)||'Shader compilation failed');
  let weather=info.weather, lighting, post, budget, tier, profile, fpsCull=0, envKey='', mounted=0;
  let zoom=19, yaw=-1.33, pitch=.41, measured=0, closed=false;
  const frameQuality=new FrameQuality();
  const textureRef=info.manifest.textures;
  const keys=new Set();
  const scheduler=new AssetScheduler(async (id,{signal})=>{
    const entry=textureRef[id];
    if (!entry) throw Object.assign(new Error('Unresolved texture '+id),{retryable:false});
    const max=Math.min(budget.texture_resolution,caps.max_texture_size);
    if (Math.max(entry.width,entry.height)>max) throw Object.assign(new Error('Texture exceeds quality profile: '+id),{retryable:false});
    const texture=await loadTexture(entry,signal);
    return resources.keep(texture,texture,'texture',releaseTexture);
  },texture=>resources.release(texture),info.scheduler);

  function material(name, owner, textures) {
    const spec=info.materials[name];
    let entry=physical.get(name);
    if (!entry) {
      const result=buildMaterial(spec,textures);
      if(result.limitations.length) errors.push(...result.limitations);
      entry={...result,spec}; physical.set(name,entry);
    }
    return resources.keep(owner,entry.material,'material',m=>{m.dispose();physical.delete(name);});
  }

  function addMesh(group,owner,textures,g,name,placement) {
    const mesh=new T.Mesh(resources.keep(owner,g,'geometry'),material(name,owner,textures));
    mesh.castShadow=true; mesh.receiveShadow=true;
    if (placement) mesh.position.set(...placement);
    group.add(mesh);
    return mesh;
  }

  function sharedEntity(id, textures) {
    if (entities.has(id)) return entities.get(id);
    const entity=world.entities[id], group=new T.Group();
    const item={group,refs:0};
    try {
      for (const [name,data] of Object.entries(entity.sections??{})) {
        const type=name==='road'||name==='junction'?'asphalt':'concrete';
        const mesh=addMesh(group,item,textures,geometry(data,.3),type);
        mesh.position.z=.033; mesh.castShadow=false;
      }
      for (const p of entity.parts??[]) {
        const dims=p.max.map((v,i)=>v-p.min[i]), center=p.max.map((v,i)=>(v+p.min[i])/2);
        addMesh(group,item,textures,new T.BoxGeometry(...dims),p.kind==='roof'?'painted-metal':'concrete',center);
      }
      if(entity.roof_mesh) addMesh(group,item,textures,geometry(entity.roof_mesh),'painted-metal');
    } catch(error) { resources.release(item); throw error; }
    entities.set(id,item);
    scene.add(group);
    return item;
  }

  const showcase=['brushed-metal','glass','fabric','painted-metal','carbon-fiber','leather','wood'];
  function attach(id,textures) {
    const group=new T.Group(), owner={group,ids:[]};
    try {
      const tile=world.terrain.chunks[id];
      addMesh(group,owner,textures,geometry(tile.lods[tier==='low'?1:0],16),'stone-and-soil').castShadow=false;
      const entries=[...world.chunks[id].owned,...world.chunks[id].overlap];
      const trees=entries.map(k=>world.entities[k]).filter(e=>e.owner===id && e.kind==='vegetation');
      if (trees.length) {
        const treeGeometry=resources.keep(owner,new T.ConeGeometry(.55,2.2,7).rotateX(Math.PI/2).translate(0,0,1.1),'geometry');
        const treesMesh=resources.keep(owner,new T.InstancedMesh(treeGeometry,material('stone-and-soil',owner,textures),trees.length),'instances');
        const dummy=new T.Object3D();
        trees.forEach((tree,i)=>{dummy.position.set(...tree.position);dummy.scale.setScalar(tree.scale);dummy.updateMatrix();
          treesMesh.setMatrixAt(i,dummy.matrix); treesMesh.setColorAt(i,new T.Color('#7b9e69'));});
        treesMesh.castShadow=true; treesMesh.receiveShadow=true; treesMesh.computeBoundingSphere(); group.add(treesMesh);
      }
      for (const eid of entries) {
        const e=world.entities[eid];
        if (e.parts||e.sections) { sharedEntity(eid,textures).refs++; owner.ids.push(eid); }
      }
      if (id==='0_0') {
        addMesh(group,owner,textures,new T.BoxGeometry(12,4.1,.45),'concrete',[23,13.8,.2]);
        showcase.forEach((name,i)=>{
          const x=18.7+i*1.45;
          const meshGeometry=name==='glass'?new T.BoxGeometry(1.2,.22,1.48):new T.SphereGeometry(.57,20,12);
          addMesh(group,owner,textures,meshGeometry,name,[x,13.3,name==='glass'?1.2:1.05]);
        });
      }
      scene.add(group); mounted++; return owner;
    } catch(error) { detach(id,owner,false); throw error; }
  }

  function detach(_id,owner,complete=true) {
    owner.group.removeFromParent();
    for (const id of owner.ids) {
      const item=entities.get(id);
      if (--item.refs===0) { item.group.removeFromParent(); resources.release(item); entities.delete(id); }
    }
    resources.release(owner);
    if(complete) mounted--;
  }

  const chunks=new ChunkAssets(scheduler,attach,detach,(id,error)=>errors.push(`${id}: ${error.message}`));
  function reconcile() {
    const policy={active_limit:Math.max(1,Math.min(budget.chunks,Object.keys(world.chunks).length)),
      load_radius_m:9,hysteresis_m:3,load_per_tick:2,unload_per_tick:4,prefetch_s:1};
    runtimeState.active=runtimeState.active.slice(0,policy.active_limit);
    const result=streamTick(world,{position:[focus.x,focus.y]},policy,runtimeState);
    Object.assign(runtimeState,result.state);
    const sorted=[...result.state.active].sort((a,b)=>{
      const distance=id=>{const box=world.chunks[id].bounds;
        return Math.hypot(focus.x-(box[0][0]+box[1][0])/2,focus.y-(box[0][1]+box[1][1])/2);};
      return distance(a)-distance(b)||a.localeCompare(b);
    });
    return chunks.reconcile(sorted.map(id=>{
      const used=['stone-and-soil','asphalt','concrete','painted-metal',...(id==='0_0'?showcase:[])];
      return {id,assets:[...new Set(used.flatMap(k=>Object.values(info.materials[k].textures)))]};
    }));
  }

  function resize() {
    const w=selftest?576:innerWidth,h=selftest?356:innerHeight;
    const factor=tier==='low'?.75:1;
    renderer.setSize(w*factor,h*factor,false);
    renderer.domElement.style.width=w+'px'; renderer.domElement.style.height=h+'px';
    camera.aspect=w/h; camera.updateProjectionMatrix(); post.resize(Math.floor(w*factor),Math.floor(h*factor));
  }

  function setup() {
    profile=el('quality').value; tier=profile==='custom'?'medium':profile;
    budget={...info.quality_profiles[tier]};
    if(profile==='custom') Object.assign(budget,{lights:3,shadow_lights:1,render_targets:2,post_effects:4,chunks:3});
    resources.release(ownerPost); resources.release(ownerLighting);
    const p={...info.post,bloom:el('bloom').checked?info.post.bloom:0, grading:el('grading').checked?info.post.grading:1,
      depth_fog:el('depth').checked?info.post.depth_fog:0,aa:tier==='low'?'none':el('aa').value};
    configureRenderer(renderer,{exposure_ev:Number(el('exposure').value)},p);
    const shadow=el('shadows').checked;
    lighting=buildLights(scene,info.lighting,shadow?budget:{...budget,shadow_lights:0},resources,ownerLighting);
    post=createPost(renderer,resources,ownerPost,p,budget);
    resize();
  }

  function draw(dt, seconds) {
    const rain=Number(el('rain').value), hour=Number(el('hour').value);
    weather=weatherStep({...weather,hour},{rain,cloud:.12+rain*.67,hours_per_s:0},dt);
    applyWeather(scene,lighting,weather,[focus.x,focus.y,0]);
    scene.environmentIntensity*=info.lighting.environment.intensity;
    for(const {material:m,spec} of physical.values()) {
      applyWetness(m,spec,weather);
      m.aoMapIntensity=el('ao').checked?spec.occlusion_strength:0;
    }
    const probe=reflectionSelect(info.lighting,focus.toArray());
    const nextKey=`${el('environment').checked}:${Math.floor(hour*2)}:${Math.round(rain*4)}:${probe.asset}`;
    if(nextKey!==envKey) {
      resources.release(ownerEnv);
      if(el('environment').checked&&caps.float_color_buffer&&budget.render_targets>post.targets) {
        const local=probe.probe?{...weather,sky_linear:weather.sky_linear.map((x,i)=>x*[1.5,1.07,.8][i])}:weather;
        const source=skyEnvironment(local);
        try { assignEnvironment(renderer,scene,source,resources,ownerEnv); } finally { source.dispose(); }
      }
      envKey=nextKey;
    }
    camera.position.copy(focus).add(new T.Vector3(Math.cos(yaw)*Math.cos(pitch),Math.sin(yaw)*Math.cos(pitch),Math.sin(pitch)).multiplyScalar(zoom));
    camera.lookAt(focus);
    renderer.info.reset();
    post.render(scene,camera);
    const stats=renderer.info, stream=scheduler.counters();
    const triangles=stats.render.triangles,calls=stats.render.calls;
    el('clock').value=String(Math.floor(hour)%24).padStart(2,'0')+':'+String(Math.floor(hour%1*60)).padStart(2,'0');
    el('wet').value=Math.round(weather.wetness*100)+'% wet';
    const textureBytes=[...scheduler.entries.values()].filter(e=>e.phase==='ready')
      .reduce((n,e)=>n+textureRef[e.id].estimated_decoded_bytes,0);
    el('stats').textContent=`${mounted} / ${budget.chunks} chunks · ${calls} draws · ${triangles} triangles · ${stats.memory.geometries} geometries · ${stats.memory.textures} textures · ${Math.round(textureBytes/1024)} KiB asset estimate`;
    el('notice').textContent=errors.at(-1)??(triangles>budget.triangles||calls>budget.draw_calls?'This view exceeds its profile budget.':
      (post.notes[0]??(seconds>0 && stream.active?'Loading material textures…':'')));
    return {calls,triangles,geometry:stats.memory.geometries,textures:stats.memory.textures,wetness:weather.wetness,
      materialRoughness:physical.get('asphalt')?.material.roughness??null,mounted};
  }

  function cleanup() {
    if(closed)return; closed=true;
    renderer.setAnimationLoop(null);
    void chunks.reconcile([]); scheduler.clear();
    for(const owner of [ownerPost,ownerLighting,ownerEnv]) resources.release(owner);
    renderer.dispose();
  }

  setup();
  if(selftest) {
    const cycles=[], images=[];
    for(let i=0;i<3;i++) {
      el('stats').textContent=`Loading cycle ${i+1}…`;
      focus.set(23,16,1.7); await reconcile();
      const dry=draw(.1,0);
      if(i===0) images.push(renderer.domElement.toDataURL('image/png'));
      el('rain').value='1'; const wet=draw(25,0);
      if(i===0) images.push(renderer.domElement.toDataURL('image/png'));
      await chunks.reconcile([]); Object.assign(runtimeState,{active:[]});
      const released=draw(.1,0);
      cycles.push({dry,wet,released});
      el('rain').value='0'; weather=info.weather;
    }
    const shaderMessages=renderer.info.programs?.map(p=>p.diagnostics?.runnable).filter(v=>v===false)??[];
    const gl=renderer.getContext(), glStatus=gl.getError();
    const pass=glStatus===gl.NO_ERROR && !errors.length && !shaderMessages.length && cycles.every(c=>c.dry.calls>0 && c.dry.mounted===1 &&
      c.wet.materialRoughness<c.dry.materialRoughness && c.released.mounted===0 && c.released.geometry<c.dry.geometry) &&
      cycles.every(c=>c.released.geometry===cycles[0].released.geometry && c.released.textures===cycles[0].released.textures);
    const owned=resources.counters(); cleanup();
    report({pass,capabilities:caps,cycles,errors,glStatus,scheduler:scheduler.counters(),owned,after:resources.counters(),images});
    return;
  }

  for(const id of ['quality','exposure','shadows','bloom','grading','depth','aa']) el(id).addEventListener('change',()=>{envKey='';setup();});
  window.addEventListener('resize',resize);
  window.addEventListener('pagehide',cleanup,{once:true});
  window.addEventListener('keydown',e=>{if(e.code.startsWith('Arrow')&&e.target===document.body){e.preventDefault();keys.add(e.code);}});
  window.addEventListener('keyup',e=>keys.delete(e.code));
  renderer.domElement.addEventListener('pointerdown',e=>renderer.domElement.setPointerCapture(e.pointerId));
  renderer.domElement.addEventListener('pointermove',e=>{if(e.buttons){yaw-=e.movementX*.007;pitch=T.MathUtils.clamp(pitch+e.movementY*.007,.15,1.45);}});
  renderer.domElement.addEventListener('wheel',e=>{e.preventDefault();zoom=T.MathUtils.clamp(zoom+e.deltaY*.03,9,69);},{passive:false});
  let then=performance.now(), updateAt=-1;
  renderer.setAnimationLoop(ms=>{
    measured=ms-then; const dt=Math.min(.15,Math.max(0,measured/1000)); then=ms;
    focus.x=T.MathUtils.clamp(focus.x+(Number(keys.has('ArrowRight'))-Number(keys.has('ArrowLeft')))*dt*13,2,94);
    focus.y=T.MathUtils.clamp(focus.y+(Number(keys.has('ArrowUp'))-Number(keys.has('ArrowDown')))*dt*13,2,94);
    if(ms>updateAt){updateAt=ms+200;void reconcile();}
    if(el('adaptive').checked&&frameQuality.add(measured)&&fpsCull++<3) {
      el('quality').value={custom:'medium',ultra:'high',high:'medium',medium:'low',low:'low'}[profile];
      envKey='';setup();
    }
    draw(dt,ms/1000);
  });
}

launch().catch(error=>{el('notice').textContent=error.message;if(selftest)report({pass:false,error:error.stack});});
