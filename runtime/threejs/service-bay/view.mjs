import * as T from 'three';
import {GLTFLoader} from '../vendor/three/addons/loaders/GLTFLoader.js';
import {cameraBasis, orbitCameraStep} from '../foundry-character.mjs';
import {resolveInput, hudBind} from '../foundry-runtime.mjs';
import {DT,CAMERA,boxes,initial,restore,save,tick,view} from '../foundry-gameplay.mjs';

const el=id=>document.getElementById(id);
const fetchScene=async()=>{
  const r=await fetch('../../../workspace/stage6-runtime/scene.json');
  if(!r.ok) throw new Error('Run python -m foundry.benchmarks.stage6_gameplay --prepare, then serve the repository root.');
  return r.json();
};

async function main(){
  const cfg=await fetchScene();
  let state=initial(cfg);
  const scene=new T.Scene(), camera=new T.PerspectiveCamera(64,1,.035,22);
  scene.background=new T.Color(0x172023);
  scene.fog=new T.Fog(0x172023,7,17);
  const renderer=new T.WebGLRenderer({canvas:el('stage'),antialias:true,powerPreference:'low-power'});
  renderer.setPixelRatio(Math.min(devicePixelRatio,1.25));
  renderer.toneMapping=T.ACESFilmicToneMapping;
  renderer.toneMappingExposure=1.35;
  scene.add(new T.HemisphereLight(0xd0e1df,0x373024,1.8));
  const mat=(color,roughness=.75,metalness=.12)=>new T.MeshStandardMaterial({color,roughness,metalness});
  const wall=mat(0x667477), beam=mat(0x304649,.45,.43), floor=mat(0x353d3d,.84), rail=mat(0xae8749,.49,.32);
  const cyan=new T.MeshBasicMaterial({color:0x87e5d3}), amber=new T.MeshBasicMaterial({color:0xe8a448});
  const coords=p=>[p[0],p[2],p[1]];
  function block(p,size,material,root=scene){
    const mesh=new T.Mesh(new T.BoxGeometry(...coords(size)),material);
    mesh.position.set(...coords(p));root.add(mesh);return mesh;
  }
  for(let y=1;y<cfg.grid.length-1;y++) for(let x=1;x<cfg.grid[y].length-1;x++) {
    if(cfg.grid[y][x]!=='.') continue;
    block([x+.5,y+.5,-.079],[.995,.995,.15],floor);
    if(y===2){
      for(const side of [y+.065,y+.935]) block([x+.5,side,.018],[.99,.045,.025],rail);
      if(x%2===1){
        block([x+.5,2.5,2.67],[.46,.34,.12],beam);
        block([x+.5,2.5,2.60],[.38,.20,.015],x===5?amber:cyan);
        const light=new T.PointLight(x===5?0xffbb76:0xd3fff2,7,4.2);
        light.position.set(x+.5,2.48,2.56);scene.add(light);
      }
    }
  }
  for(const b of cfg.static_boxes){
    const c=b.min.map((v,i)=>(v+b.max[i])/2), size=b.min.map((v,i)=>b.max[i]-v);
    block(c,size,b.id.startsWith('wall')?wall:beam);
    if(b.id.startsWith('wall')&&c[0]>1&&c[0]<cfg.grid[0].length-1){
      block([c[0],c[1],.28],[size[0]+.045,size[1]+.045,.12],beam);
      block([c[0],c[1],2.53],[size[0]+.045,size[1]+.045,.14],beam);
    }
  }
  const geometry=new Map(), indicators=new Map();
  for(const o of cfg.objects){
    const group=new T.Group(); group.position.set(...coords(o.position)); scene.add(group); geometry.set(o.id,group);
    if(o.collider){
      const position=o.collider.min.map((v,i)=>(v+o.collider.max[i])/2-o.position[i]);
      const size=o.collider.min.map((v,i)=>o.collider.max[i]-v);
      block(position,size,beam,group);
      if(o.kind==='door') {
        for(const stripe of [-.38,-.24,-.10,.04,.18,.32])
          block([-.155,stripe,0],[.016,.07,1.72],stripe>0?rail:wall,group);
        block([-.167,0,.65],[.014,.61,.08],amber,group);
      }
    } else {
      const isSensor=Boolean(o.sensor), isBadge=o.kind==='pickup';
      block([0,0,isSensor?-.46:0],isSensor?[.62,.84,.05]:isBadge?[.13,.10,.15]:[.25,.24,.23],isSensor?rail:beam,group);
      indicators.set(o.id,block([-.031,0,isSensor?-.42:.12],
        isSensor?[.11,.7,.025]:[.1,.13,.045],isBadge?cyan:amber,group));
    }
  }
  // The existing Stage 5 stock is optional visual dressing. The exact same sim works without the cache.
  let stock='missing';
  if((await fetch('../../../workspace/stage6-runtime/pump-stock.gltf',{method:'HEAD'})).ok)
    new GLTFLoader().load('../../../workspace/stage6-runtime/pump-stock.gltf',gltf=>{
      gltf.scene.scale.setScalar(1.08); gltf.scene.position.set(8.2,1.14,3.06); scene.add(gltf.scene);stock='stage5-union';
    },undefined,()=>{stock='load-error';});
  const npc=block([0,0,0],[.31,.32,1.1],mat(0xb08b65,.64));
  npc.add(new T.Mesh(new T.BoxGeometry(.22,.14,.21),cyan).translateY(.61));
  const avatar=block([0,0,0],[.29,.29,1.22],mat(0x7eb9a9));
  const pressed={}, permitted=new Set(cfg.input_map.contexts.play.map(b=>b.key));
  let trusted=0, elapsed=0, previous=0, drawFrames=0, context=null, audio=false, notice='';
  const saveKey='foundry.service-bay.checkpoint.v1';
  const feedback=text=>{notice=text;el('notice').textContent=text;};
  addEventListener('keydown',e=>{
    if(!permitted.has(e.code)) return;
    if(e.isTrusted&&!e.repeat) trusted++;
    pressed['keyboard:'+e.code]=1;e.preventDefault();
  });
  addEventListener('keyup',e=>{delete pressed['keyboard:'+e.code];if(permitted.has(e.code))e.preventDefault();});
  addEventListener('blur',()=>Object.keys(pressed).forEach(key=>delete pressed[key]));
  el('save').onclick=()=>{
    try{localStorage.setItem(saveKey,JSON.stringify(save(cfg,state)));feedback('Checkpoint saved');}
    catch{feedback('Local storage unavailable');}
  };
  el('restore').onclick=()=>{
    try {
      const data=JSON.parse(localStorage.getItem(saveKey));
      if(!data) {feedback('No saved checkpoint');return;}
      state=restore(cfg,data);feedback('Checkpoint loaded');
    } catch {feedback('Checkpoint could not be loaded');}
  };
  el('audio').onclick=async()=>{
    audio=!audio;el('audio').setAttribute('aria-pressed',String(audio));el('audio').textContent=audio?'Audio on':'Audio off';
    if(audio){context??=new AudioContext();await context.resume();}
  };
  function tone(name){
    if(!audio||context?.state!=='running')return;
    const osc=context.createOscillator(), gain=context.createGain(), at=context.currentTime;
    const pitch={badge_collect:540,gate_unlock:295,pump_start:170,exit_chime:710};
    osc.frequency.setValueAtTime(pitch[name]??320,at);
    osc.frequency.exponentialRampToValueAtTime((pitch[name]??320)*.8,at+.18);
    gain.gain.setValueAtTime(.10,at);gain.gain.exponentialRampToValueAtTime(.001,at+.21);
    osc.connect(gain).connect(context.destination);osc.start(at);osc.stop(at+.22);
  }
  let lastHud='';
  function render(ms){
    elapsed+=Math.min(.09,(ms-(previous||ms))/1000); previous=ms;
    while(elapsed>=DT){
      const events=tick(cfg,state,resolveInput(cfg.input_map,'play',pressed));
      for(const event of events){
        if(event.kind==='audio') tone(event.name);
        if(event.kind==='denied') feedback(event.object==='gate_switch'?'Service badge required':'Finish the current objective first');
        if(event.kind==='mission') feedback('Objective complete');
        if(event.kind==='reset') feedback('Session reset');
      }
      elapsed-=DT;
    }
    const {innerWidth:w,innerHeight:h}=window;
    if(camera.aspect!==w/h){camera.aspect=w/h;camera.updateProjectionMatrix();renderer.setSize(w,h,false);}
    const p=state.player.pos, stance=state.crouch?1.05:1.65;
    if(state.view==='first'){
      camera.position.set(...coords([p[0],p[1],p[2]+stance-.12]));
      const [f]=cameraBasis(state.camera.yaw);
      camera.lookAt(...coords([p[0]+f[0],p[1]+f[1],p[2]+stance-.14]));
    } else {
      const aim=orbitCameraStep(CAMERA,{...state.camera},[p[0],p[1],p[2]+stance-1.65],[0,0],
        {base:cfg.base,boxes:boxes(cfg,state)},0);
      camera.position.set(...coords(aim.position));camera.lookAt(...coords(aim.look_at));
    }
    avatar.visible=state.view==='third';avatar.position.set(...coords([p[0],p[1],p[2]+stance*.38]));
    npc.visible=Boolean(state.npc);
    if(npc.visible){
      const n=state.npc.pawn.pos;npc.position.set(...coords([n[0],n[1],n[2]+.55]));
      npc.rotation.y=-state.npc.pawn.yaw;
    }
    for(const o of cfg.objects){
      const s=state.objects[o.id],group=geometry.get(o.id);
      const shift=o.motion?.delta_m??[0,0,0];
      group.position.set(...coords(o.position.map((x,i)=>x+shift[i]*s.progress)));
      if(o.kind==='pickup') {group.visible=!s.spent;group.rotation.y=ms*.0012;}
      if(indicators.has(o.id)&&o.kind!=='pickup') indicators.get(o.id).material=s.active?cyan:amber;
    }
    const hud=view(cfg,state), key=JSON.stringify(hud);
    if(key!==lastHud){
      const widgets=hudBind(cfg.hud,hud).widgets;
      for(const id of ['objective','counter','stance','npc']) el(id).textContent=widgets[id].text;
      el('counter').textContent=`${hud.count} / ${hud.total} objectives`;
      el('inventory').textContent=`Inventory ${hud.items}`;
      el('progress').max=hud.total;el('progress').value=hud.count;
      lastHud=key;
    }
    renderer.render(scene,camera);drawFrames++;
    window.foundryServiceBay={hud,pos:[...p],gate:state.objects.service_gate.progress,frame:drawFrames,
      calls:renderer.info.render.calls,backend:renderer.getContext().constructor.name,trusted,notice,stock,
      camera:state.view,revision:cfg.revision};
    requestAnimationFrame(render);
  }
  requestAnimationFrame(render);
}
main().catch(error=>{ el('objective').textContent=error.message;console.error(error); });
