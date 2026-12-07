import fs from 'node:fs/promises';
import path from 'node:path';

const [profile, url, output]=process.argv.slice(2);
const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms));
async function wait(check) {
  const ends=Date.now()+9500;
  let last;
  while(Date.now()<ends) {
    try {const result=await check();if(result) return result;}
    catch(error) {last=error;}
    await pause(55);
  }
  const cause=last?.cause?.code;
  throw new Error('Timed out waiting for observable browser state'+(last?': '+last.message:'')+(cause?' ('+cause+')':''));
}
const page=await wait(async()=>{
  const port=(await fs.readFile(path.join(profile,'DevToolsActivePort'),'utf8')).split('\n')[0].trim();
  const data=await (await fetch('http://127.0.0.1:'+port+'/json/list')).json();
  return data.find(target=>target.type==='page');
});
const socket=new WebSocket(page.webSocketDebuggerUrl);
await new Promise((resolve,reject)=>{
  socket.addEventListener('open',resolve,{once:true});socket.addEventListener('error',reject,{once:true});
});
try {
  let id=0;
  const pending=new Map();
  socket.addEventListener('message',event=>{
    const reply=JSON.parse(event.data), job=pending.get(reply.id);
    if(!job) return;
    pending.delete(reply.id);
    if(reply.error) job.reject(new Error(reply.error.message)); else job.resolve(reply.result);
  });
  const send=(method,params={})=>new Promise((resolve,reject)=>{
    const number=++id;pending.set(number,{resolve,reject});socket.send(JSON.stringify({id:number,method,params}));
  });
  const read=async()=>{
    const res=await send('Runtime.evaluate',{expression:'window.foundryCheckpoint || null',returnByValue:true});
    return res.result.value;
  };
  const key=(code,type)=>send('Input.dispatchKeyEvent',{
    code:'Key'+code,key:code.toLowerCase(),type,windowsVirtualKeyCode:code.charCodeAt(0)
  });
  const tap=async code=>{await key(code,'keyDown');await key(code,'keyUp')};
  const capture=async name=>{
    const {data}=await send('Page.captureScreenshot',{format:'png',fromSurface:true});
    await fs.writeFile(path.join(output,name),Buffer.from(data,'base64'));
  };
  await send('Emulation.setDeviceMetricsOverride',{width:960,height:600,deviceScaleFactor:1,mobile:false});
  await send('Page.navigate',{url});
  const before=await wait(async()=>{const s=await read();return s?.renderer>0&&s.frames>1?s:null});
  await capture('hall-entry.png');
  await tap('E');await pause(150);
  const outOfReach=await read();
  if(outOfReach.state.active) throw new Error('Beacon activated out of reach');
  await key('W','keyDown');
  await wait(async()=>{const s=await read();return s.state.x>=1.99?s:null});
  await key('W','keyUp');
  await tap('E');
  const activated=await wait(async()=>{const s=await read();return s.state.active&&s.hud==='1 / 1'?s:null});
  await capture('hall-beacon-active.png');
  await tap('R');
  const reset=await wait(async()=>{const s=await read();return !s.state.active&&s.hud==='0 / 1'&&s.state.x===before.state.x?s:null});
  if(reset.trustedKeyDowns<4||activated.state.x-before.state.x<1.4) throw new Error('Missing trusted key or movement evidence');
  await capture('hall-reset.png');
  await fs.writeFile(path.join(output,'browser.json'),JSON.stringify({
    status:'passed',scope:'Chromium WebGL prototype with browser-dispatched trusted keyboard input',
    state:{before,outOfReach,activated,reset}
  },null,2)+'\n');
} finally {
  socket.close();
}
