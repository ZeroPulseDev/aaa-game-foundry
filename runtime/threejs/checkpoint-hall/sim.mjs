export function config(layout) {
  const center = ([x,y]) => [x+.5,y+.5];
  return {grid:layout.level_grid,spawn:center(layout.spawn),beacon:center(layout.objective_cell)};
}
export function initial(c) {
  return {x:c.spawn[0],y:c.spawn[1],yaw:0,pitch:0,objective:0,active:false,interact_down:false,elapsed_s:0};
}
const clamp=(v,a,b)=>Math.max(a,Math.min(b,v));
function walkable(grid,x,y,r) {
  for(let iy=Math.floor(y-r);iy<=Math.floor(y+r);iy++) for(let ix=Math.floor(x-r);ix<=Math.floor(x+r);ix++) {
    if(grid[iy]?.[ix]==='.') continue;
    const dx=clamp(x,ix,ix+1)-x,dy=clamp(y,iy,iy+1)-y;
    if(dx*dx+dy*dy<r*r) return false;
  }
  return true;
}
function visible(grid,x,y,bx,by) {
  const n=Math.max(1,Math.ceil(Math.hypot(bx-x,by-y)*16));
  for(let i=1;i<=n;i++) if(!walkable(grid,x+(bx-x)*i/n,y+(by-y)*i/n,.005)) return false;
  return true;
}
export function step(c,state,control,dt) {
  if(control.reset) return initial(c);
  const yaw=state.yaw+(control.look_x??0),pitch=clamp(state.pitch+(control.look_y??0),-1.18,1.18);
  const forward=control.forward??0,side=control.strafe??0,speed=2*dt/Math.max(1,Math.hypot(forward,side));
  const dx=(Math.cos(yaw)*forward-Math.sin(yaw)*side)*speed,dy=(Math.sin(yaw)*forward+Math.cos(yaw)*side)*speed;
  let {x,y,active}=state;
  if(walkable(c.grid,x+dx,y,.19)) x+=dx;
  if(walkable(c.grid,x,y+dy,.19)) y+=dy;
  const pressed=control.interact??false,[bx,by]=c.beacon,distance=Math.hypot(bx-x,by-y);
  if(pressed&&!state.interact_down&&!active&&distance<=.72) {
    const facing=Math.cos(yaw)*(bx-x)+Math.sin(yaw)*(by-y);
    active=(distance<1e-8||facing/distance>=.50)&&visible(c.grid,x,y,bx,by);
  }
  return {x,y,yaw,pitch,objective:+active,active,interact_down:pressed,elapsed_s:state.elapsed_s+dt};
}
