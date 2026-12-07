import {CAMERA_DEFAULTS, CONTROLLER_DEFAULTS, cameraBasis, controllerStep, interaction,
  newControllerState, orbitCameraStep, rayBoxes} from './foundry-character.mjs';
import {hudBind, resolveInput} from './foundry-runtime.mjs';

export const DT = 1/60;
export const CAMERA = {...CAMERA_DEFAULTS,distance:2.9,pivot_height:1.3,shoulder:0};
const PLAYER = {...CONTROLLER_DEFAULTS,radius:.23,height:1.65,run_speed:2.55,strafe:true};
const BUTTONS = ['jump','sprint','crouch','interact','reset','camera'];
const distance = (a,b) => Math.hypot(...a.map((x,i)=>x-b[i]));
const offset = (box,delta) => ({min:box.min.map((x,i)=>x+delta[i]),max:box.max.map((x,i)=>x+delta[i])});
const contains = (p,b) => p.every((v,i)=>b.min[i]<=v&&v<=b.max[i]);
const overlaps = (a,b) => a.min.every((x,i)=>Math.min(a.max[i],b.max[i])-Math.max(x,b.min[i])>1e-6);
const sweep = (a,b) => ({min:a.min.map((x,i)=>Math.min(x,b.min[i])),max:a.max.map((x,i)=>Math.max(x,b.max[i]))});
const contact = (p,h) => ({min:[p[0]-PLAYER.radius,p[1]-PLAYER.radius,p[2]],max:[p[0]+PLAYER.radius,p[1]+PLAYER.radius,p[2]+h]});
const flags = control => Object.fromEntries(BUTTONS.map(k=>[k,Boolean(control[k])]));
const wrap = a => a>Math.PI ? a-2*Math.PI : a< -Math.PI ? a+2*Math.PI : a;

export function initial(scene) {
  const yaw=scene.camera_yaw, npc=scene.npc;
  return {tick:0,player:newControllerState(scene.spawn,yaw),crouch:false,camera:{yaw,pitch:.17,dist:CAMERA.distance},
    view:'first',held:flags({}),inventory:{},equipment:{},completed:[],checkpoint:null,
    objects:Object.fromEntries(scene.objects.map(o=>[o.id,{progress:0,target:0,active:false,spent:false,hp:o.durability??0}])),
    npc:npc?.route ? {pawn:newControllerState([...npc.route[0],0],0),index:1,mode:'patrol',until:0,goal:null}:null};
}

export function boxes(scene,state) {
  const all=[...scene.static_boxes];
  for(const o of scene.objects) {
    const s=state.objects[o.id];
    if(o.collider&&!(o.kind==='destructible'&&s.hp===0))
      all.push({id:o.id,...offset(o.collider,(o.motion?.delta_m??[0,0,0]).map(x=>x*s.progress))});
  }
  return all;
}

function addItem(scene,state,name) {
  const item=scene.items[name], count=state.inventory[name]??0;
  if(count>=item.stack) return false;
  state.inventory[name]=count+1;
  if(item.slot) state.equipment[item.slot]=name;
  return true;
}

function mission(scene,state,obj,events) {
  if(!obj.mission||state.completed.includes(obj.mission)) return true;
  const m=scene.missions.find(row=>row.id===obj.mission);
  if(!(m.requires??[]).every(id=>state.completed.includes(id))) return false;
  if(m.reward&&!addItem(scene,state,m.reward)) return false;
  state.completed.push(m.id);
  if(m.checkpoint) state.checkpoint=m.id;
  events.push({kind:'mission',object:obj.id,name:m.id});
  return true;
}

function activate(scene,state,o,events) {
  const s=state.objects[o.id];
  if(s.spent) return;
  const denied=()=>events.push({kind:'denied',object:o.id});
  if((o.requires_item&&!state.inventory[o.requires_item])||(o.requires_mission&&!state.completed.includes(o.requires_mission))) return denied();
  const items={...state.inventory}, equipment={...state.equipment};
  if(['pickup','container'].includes(o.kind)&&!addItem(scene,state,o.item)) {
    events.push({kind:'inventory_full',object:o.id});
    return;
  }
  if(!mission(scene,state,o,events)) {
    state.inventory=items; state.equipment=equipment;
    return denied();
  }
  if(o.consume&&o.requires_item) {
    state.inventory[o.requires_item]--;
    if(!state.inventory[o.requires_item])
      state.equipment=Object.fromEntries(Object.entries(state.equipment).filter(([,item])=>item!==o.requires_item));
  }
  if(o.kind==='destructible') {
    s.hp=Math.max(0,s.hp-(o.interaction_damage??10)); s.spent=!s.hp;
  } else if(['pickup','container','trigger','machine'].includes(o.kind)||o.once) {
    s.spent=true; s.active=true;
  } else {
    s.active=!s.active;
  }
  if(o.motion) s.target=1-s.target;
  if(o.drives) state.objects[o.drives].target=1-state.objects[o.drives].target;
  events.push({kind:'activated',object:o.id,name:o.event??o.kind});
  for(const channel of ['audio','animation'])
    if(o[channel]) events.push({kind:channel,object:o.id,name:o[channel]});
}

function actuate(scene,state,height,events) {
  const p=state.player.pos;
  for(const o of scene.objects) {
    const s=state.objects[o.id], m=o.motion;
    if(!m||s.target===s.progress) continue;
    const delta=m.delta_m, rate=m.speed_mps*DT/Math.hypot(...delta);
    const progress=Math.max(0,Math.min(1,s.progress+Math.sign(s.target-s.progress)*Math.min(rate,Math.abs(s.target-s.progress))));
    const shift=delta.map(v=>v*(progress-s.progress));
    const start=offset(o.collider,delta.map(v=>v*s.progress)), end=offset(start,shift);
    const rider=['platform','lift'].includes(o.kind)&&state.player.grounded&&Math.abs(p[2]-start.max[2])<.025&&
      p.slice(0,2).every((v,i)=>start.min[i]<=v&&v<=start.max[i]);
    const carried=p.map((v,i)=>v+shift[i]), others=boxes(scene,state).filter(b=>b.id!==o.id);
    if(others.some(b=>overlaps(sweep(start,end),b))||(rider&&others.some(b=>overlaps(contact(carried,height),b)))||
      (!rider&&overlaps(sweep(start,end),contact(p,height)))) {
      events.push({kind:'obstructed',object:o.id}); continue;
    }
    s.progress=progress;
    if(rider) p.splice(0,3,...carried);
    if(progress===s.target) events.push({kind:'travel_end',object:o.id,name:progress?'open':'closed'});
  }
}

function npcStep(scene,state,terrain,events) {
  const n=scene.npc, a=state.npc;
  if(!a) return;
  const from=a.pawn.pos, to=state.player.pos, dx=to[0]-from[0], dy=to[1]-from[1], dist=Math.hypot(dx,dy);
  const [f]=cameraBasis(a.pawn.yaw), eye=[from[0],from[1],from[2]+1.25], dz=to[2]-from[2];
  const raylength=Math.hypot(dx,dy,dz);
  const seen=dist<=n.sight&&f[0]*dx+f[1]*dy>=.42*dist&&(raylength<1e-9||
    rayBoxes(terrain,eye,[dx/raylength,dy/raylength,dz/raylength],raylength)[0]===null);
  const heard=dist<=n.hearing&&events.some(e=>e.kind==='audio');
  if(seen||heard) {a.goal=to.slice(0,2);a.until=state.tick+120;}
  const rest=state.tick%n.period_ticks>=n.period_ticks-n.rest_ticks;
  const mode=seen?'alert':state.tick<a.until?'investigate':rest?'idle':'patrol';
  if(mode!==a.mode) events.push({kind:'npc',object:'npc',name:mode});
  a.mode=mode;
  let goal=['patrol','idle'].includes(mode)?n.route[a.index]:a.goal;
  if(mode==='patrol'&&distance(from.slice(0,2),goal)<.13) {
    a.index=(a.index+1)%n.route.length;
    goal=n.route[a.index];
  }
  const yaw=Math.atan2(goal[0]-from[0],from[1]-goal[1]);
  controllerStep({...PLAYER,run_speed:n.speed},a.pawn,
    {move:[0,Number(['patrol','investigate'].includes(mode)&&distance(from.slice(0,2),goal)>.13)]},terrain,DT,yaw);
}

export function view(scene,state) {
  const mission=scene.missions.find(m=>!state.completed.includes(m.id)&&(m.requires??[]).every(id=>state.completed.includes(id)));
  const gait=state.player.gait;
  return {objective:mission?.label??'Service complete',count:state.completed.length,total:scene.missions.length,
    stance:state.crouch?'Crouched':gait[0].toUpperCase()+gait.slice(1),npc:state.npc?.mode??'offline',
    items:Object.values(state.inventory).reduce((a,b)=>a+b,0),complete:state.completed.length===scene.missions.length,
    checkpoint:state.checkpoint};
}

export function tick(scene,state,c) {
  if(c.reset&&!state.held.reset) {
    Object.assign(state,initial(scene));state.held.reset=true;
    return [{kind:'reset',object:'scene'}];
  }
  state.tick++;
  if(c.camera&&!state.held.camera) state.view=state.view==='first'?'third':'first';
  const yaw=wrap(state.camera.yaw+(c.turn??0)*DT*2.2);
  state.camera.yaw=yaw;
  let p=state.player.pos, h=c.crouch?1.05:PLAYER.height;
  const terrain={base:scene.base,boxes:boxes(scene,state)};
  if(state.crouch&&h>1.05&&terrain.boxes.some(b=>overlaps(contact(p,h),b)&&!overlaps(contact(p,1.05),b))) h=1.05;
  state.crouch=h===1.05;
  const gait=state.player.gait, events=[];
  const reports=controllerStep({...PLAYER,height:h,walk_speed:1.15},state.player,
    {move:[c.strafe??0,c.forward??0],jump:Boolean(c.jump&&!state.crouch),walk:state.crouch,
      sprint:Boolean(c.sprint&&!state.crouch)},terrain,DT,yaw);
  for(const name of reports) events.push({kind:'movement',object:'player',name});
  p=state.player.pos;
  if(gait!==state.player.gait) events.push({kind:'animation',object:'player',name:state.player.gait});
  if(c.interact&&!state.held.interact) {
    const matches=scene.objects.filter(o=>!o.sensor&&!o.remote_only&&!state.objects[o.id].spent)
      .map(o=>({id:o.id,position:o.focus,radius:o.range,max_height_diff:2}));
    const target=interaction(p,yaw,matches,terrain,h-.12).available;
    if(target) activate(scene,state,scene.objects.find(o=>o.id===target.id),events);
  }
  for(const o of scene.objects)
    if(o.sensor&&contains(p,o.sensor)) activate(scene,state,o,events);
  actuate(scene,state,h,events);
  terrain.boxes=boxes(scene,state);
  npcStep(scene,state,terrain,events);
  if(state.view==='third')
    orbitCameraStep(CAMERA,state.camera,[p[0],p[1],p[2]+h-PLAYER.height],[0,0],terrain,DT);
  state.held=flags(c);
  return events;
}

export function save(scene,state) {
  return {schema:'aaa-foundry/gameplay-checkpoint/1',scene:scene.id,revision:scene.revision??1,state:structuredClone(state)};
}

const keysMatch=(a,b)=>a&&b&&Object.keys(a).length===Object.keys(b).length&&Object.keys(b).every(k=>Object.hasOwn(a,k));
function shape(a,b) {
  if(Array.isArray(b)) return Array.isArray(a)&&a.length===b.length&&b.every((p,i)=>shape(a[i],p));
  if(b&&typeof b==='object') return typeof a==='object'&&keysMatch(a,b)&&Object.keys(b).every(k=>shape(a[k],b[k]));
  return typeof a===typeof b&&(typeof b!=='number'||Number.isFinite(a));
}
export function restore(scene,data) {
  const state=data.state, seed=initial(scene);
  const valid=data.schema==='aaa-foundry/gameplay-checkpoint/1'&&data.scene===scene.id&&data.revision===(scene.revision??1)&&
    keysMatch(state,seed)&&['tick','player','crouch','camera','view','held','objects'].every(k=>shape(state[k],seed[k]))&&
    Number.isInteger(state.tick)&&state.tick>=0&&state.tick<=20_000_000&&['first','third'].includes(state.view);
  if(!valid) throw new Error('Invalid scene checkpoint or version');
  const pawnValid=p=>scene.grid[Math.floor(p.pos[1])]?.[Math.floor(p.pos[0])]==='.'&&Math.abs(p.pos[2])<=128&&
    Math.abs(p.yaw)<=Math.PI&&Math.max(...p.vel.map(Math.abs))<=128&&p.t>=0;
  if(!pawnValid(state.player))
    throw new Error('Invalid saved player position');
  if(Math.abs(state.camera.yaw)>Math.PI||Math.abs(state.camera.pitch)>1.31||
    state.camera.dist<CAMERA.min_distance||state.camera.dist>CAMERA.distance)
    throw new Error('Invalid saved camera');
  for(const [id,o] of Object.entries(state.objects))
    if(o.progress<0||o.progress>1||![0,1].includes(o.target)||!Number.isInteger(o.hp)||o.hp<0||o.hp>seed.objects[id].hp)
      throw new Error('Invalid saved mechanism');
  if(!state.inventory||!state.equipment||!Array.isArray(state.completed)) throw new Error('Invalid saved possessions');
  for(const [key,count] of Object.entries(state.inventory))
    if(!Object.hasOwn(scene.items,key)||!Number.isInteger(count)||count<0||count>scene.items[key].stack)
      throw new Error('Invalid saved inventory');
  for(const [slot,item] of Object.entries(state.equipment))
    if(!scene.slots.includes(slot)||!(state.inventory[item]>0)||scene.items[item].slot!==slot)
      throw new Error('Invalid saved equipment');
  const prior=new Set();
  for(const name of state.completed) {
    const m=scene.missions.find(row=>row.id===name);
    if(!m||prior.has(name)||!(m.requires??[]).every(r=>prior.has(r))) throw new Error('Invalid saved mission order');
    prior.add(name);
  }
  if(state.checkpoint!==null&&(!prior.has(state.checkpoint)||!scene.missions.find(m=>m.id===state.checkpoint)?.checkpoint))
    throw new Error('Invalid saved checkpoint objective');
  if(seed.npc) {
    const n=state.npc;
    if(!keysMatch(n,seed.npc)||!shape(n.pawn,seed.npc.pawn)||!pawnValid(n.pawn)||!['patrol','alert','investigate','idle'].includes(n.mode)||
      !Number.isInteger(n.index)||n.index<0||n.index>=scene.npc.route.length||!Number.isInteger(n.until)||n.until<0||n.until>20_000_120||
      (n.goal!==null&&(!shape(n.goal,[0,0])||n.goal.some(v=>Math.abs(v)>128)))) throw new Error('Invalid saved NPC');
  } else if(state.npc!==null) throw new Error('Unexpected saved NPC');
  return structuredClone(state);
}

export function run(scene,timeline,saved) {
  const state=saved?restore(scene,saved):initial(scene), history=[];
  let remaining=12000;
  for(const segment of timeline) {
    const control=segment.keys?resolveInput(scene.input_map,'play',segment.keys):segment.control??{};
    const events=[];
    const count=segment.ticks??1;
    if(!Number.isInteger(count)||count<1||count>360||(remaining-=count)<0) throw new Error('Simulation tick budget exceeded');
    for(let i=0;i<count;i++) {
      const emitted=tick(scene,state,control);
      events.push(...emitted.map(e=>({tick:state.tick,...e})));
    }
    history.push({state:structuredClone(state),events,hud:view(scene,state)});
  }
  const hud=view(scene,state);
  return {state,history,hud,widgets:hudBind(scene.hud??[],hud),save:save(scene,state)};
}
