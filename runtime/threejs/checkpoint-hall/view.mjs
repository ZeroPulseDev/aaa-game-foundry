import * as T from '../vendor/three/three.module.min.js';
import {config as makeConfig, initial, step} from './sim.mjs';

const response=await fetch('../../../examples/reference-intelligence/game.json');
if(!response.ok) throw new Error('Serve the repository root to load the Checkpoint Hall brief.');
const brief=(await response.json()).requirements.playable_slice, config=makeConfig(brief);
const canvas=document.querySelector('#scene');
const renderer=new T.WebGLRenderer({canvas,antialias:true,powerPreference:'low-power'});
renderer.setPixelRatio(Math.min(window.devicePixelRatio,1.4));
renderer.toneMapping=T.ACESFilmicToneMapping;
renderer.toneMappingExposure=1.18;
const scene=new T.Scene();
scene.background=new T.Color(0x131a1c);
scene.fog=new T.Fog(0x131a1c,5,17);
const camera=new T.PerspectiveCamera(63,1,.035,30);
const material=(color,roughness=.64,metalness=.1)=>new T.MeshStandardMaterial({color,roughness,metalness});
const concrete=material(0x3b4542),floor=material(0x353d38,.88),steel=material(0x586664,.36,.65);
const paint=material(0x283c38,.49,.4),dark=material(0x17221e,.72,.2),rail=material(0xb18b42,.4,.4);
function box(x,y,z,w,h,d,mat) {
  const mesh=new T.Mesh(new T.BoxGeometry(w,h,d),mat);
  mesh.position.set(x,y,z);scene.add(mesh);return mesh;
}
scene.add(new T.HemisphereLight(0xc2d8d1,0x24221c,1.8));
const lamp=new T.MeshBasicMaterial({color:0xffdcab}), spacing=2.4;
for(let row=0;row<config.grid.length;row++) for(let col=0;col<config.grid[row].length;col++) {
  if(config.grid[row][col]!=='.') continue;
  const x=(col+.5)*spacing,z=(row+.5)*spacing;
  box(x,-.08,z,spacing,.16,spacing,floor);box(x,2.8,z,spacing,.18,spacing,dark);
  for(const side of [-1,1]) box(x,.012,z+side*1.12,spacing,.028,.05,rail);
  for(const [dx,dz] of [[-1,0],[1,0],[0,-1],[0,1]]) {
    if(config.grid[row+dz]?.[col+dx]==='.') continue;
    const wx=x+dx*1.2,wz=z+dz*1.2;
    box(wx,1.34,wz,dx?.14:spacing,2.7,dz?.14:spacing,concrete);
    box(wx-dx*.09,.30,wz-dz*.09,dx?.12:spacing,.24,dz?.12:spacing,paint);
    box(wx-dx*.09,2.4,wz-dz*.09,dx?.18:spacing,.27,dz?.18:spacing,steel);
    for(let panel=-1;panel<=1;panel++) {
      const px=wx-dx*.105+dz*.68*panel,pz=wz-dz*.105+dx*.68*panel;
      box(px,1.34,pz,dx?.09:.59,1.52,dz?.09:.59,paint);
      box(px-dx*.06,1.23,pz-dz*.06,dx?.08:.45,.06,dz?.08:.45,steel);
    }
  }
  box(x,2.56,z,.65,.13,.13,steel);box(x,2.47,z,.55,.035,.10,lamp);
  const light=new T.PointLight(0xfac491,13.5,6);light.position.set(x,2.37,z);scene.add(light);
}
const [bx,bz]=config.beacon.map(n=>n*spacing);
box(bx,.42,bz,.34,.84,.40,paint);box(bx,.84,bz,.46,.13,.48,steel);
const glow=new T.MeshStandardMaterial({color:0xe68842,emissive:0xe68842,emissiveIntensity:1.4,roughness:.29});
box(bx,1.05,bz,.30,.28,.28,glow);
const beaconLight=new T.PointLight(0xff9f4f,4,3);beaconLight.position.set(bx,1.24,bz);scene.add(beaconLight);
const keys=new Set(),bindings=brief.input_map.contexts.explore,legal=new Set(bindings.map(b=>b.key));
let state=initial(config),pendingX=0,pendingY=0,drag=false,trusted=0,last=performance.now(),accumulator=0,frames=0;
let interaction=false,reset=false;
const output=document.querySelector('#objective'),message=document.querySelector('#message');
addEventListener('keydown',event=>{
  if(!legal.has(event.code)||!event.isTrusted) return;
  event.preventDefault();
  if(!event.repeat) {
    trusted++;
    if(event.code==='KeyE') interaction=true;
    if(event.code==='KeyR') reset=true;
  }
  keys.add(event.code);
});
addEventListener('keyup',event=>keys.delete(event.code));
addEventListener('blur',()=>keys.clear());
canvas.addEventListener('pointerdown',event=>{drag=true;canvas.setPointerCapture(event.pointerId)});
canvas.addEventListener('lostpointercapture',()=>{drag=false});
canvas.addEventListener('pointermove',event=>{if(drag){pendingX+=event.movementX*.0025;pendingY-=event.movementY*.0025}});
function resize(){renderer.setSize(innerWidth,innerHeight);camera.aspect=innerWidth/innerHeight;camera.updateProjectionMatrix()}
addEventListener('resize',resize);resize();
const axis=action=>Math.max(-1,Math.min(1,bindings.reduce((v,b)=>v+(b.action===action&&keys.has(b.key)?b.scale:0),0)));
function loop(now) {
  accumulator+=Math.min(.1,(now-last)/1000);last=now;
  while(accumulator>=1/60) {
    state=step(config,state,{forward:axis('forward'),strafe:axis('strafe'),interact:interaction,reset,look_x:pendingX,look_y:pendingY},1/60);
    interaction=false;reset=false;pendingX=0;pendingY=0;accumulator-=1/60;
  }
  camera.position.set(state.x*spacing,1.62,state.y*spacing);
  camera.lookAt(camera.position.x+Math.cos(state.yaw)*Math.cos(state.pitch),camera.position.y+Math.sin(state.pitch),
    camera.position.z+Math.sin(state.yaw)*Math.cos(state.pitch));
  glow.color.setHex(state.active?0x7ae0ac:0xe68842);glow.emissive.copy(glow.color);beaconLight.color.copy(glow.color);
  output.value=state.objective+' / 1';
  message.textContent=state.active?'Beacon online. Press R to replay.':
    Math.hypot(config.beacon[0]-state.x,config.beacon[1]-state.y)<=.72?'Press E to activate the beacon.':'Reach the beacon.';
  renderer.render(scene,camera);frames++;
  window.foundryCheckpoint=Object.freeze({state:{...state},trustedKeyDowns:trusted,frames,hud:output.value,renderer:renderer.info.render.calls});
  requestAnimationFrame(loop);
}
requestAnimationFrame(loop);
