import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {performance} from 'node:perf_hooks';
import {AssetScheduler, ChunkAssets, Resources} from '../foundry-streaming.mjs';
import {T,applyWetness,buildMaterial,reflectionSelect,weatherStep,wetSurface} from '../foundry-graphics.mjs';

const start=performance.now(), turn=()=>new Promise(resolve=>setImmediate(resolve));
const scene=JSON.parse(readFileSync(new URL('./scene.json',import.meta.url),'utf8'));
const world=JSON.parse(readFileSync(new URL('../world/scene.json',import.meta.url),'utf8')).world;
const history=[], tokens=[], deleted=[];
const scheduler=new AssetScheduler((id,{signal})=>new Promise(resolve=>tokens.push({id,signal,resolve})),
  data=>deleted.push(data),{concurrency:1,retries:0,cache_entries:0});
const chunks=new ChunkAssets(scheduler,(id)=>history.push('+'+id),(id)=>history.push('-'+id));
const [a,b]=Object.keys(world.chunks), source=world.chunks[a].assets[0], next=world.chunks[b].assets[0];
const old=chunks.reconcile([{id:a,assets:[source]}]); await turn();
const arriving=chunks.reconcile([{id:b,assets:[next]}]); await turn();
assert.equal(tokens[0].signal.aborted,true);
assert.equal(tokens.length,1);
tokens[0].resolve('stale'); await turn();
assert.deepEqual(history,[]); assert.deepEqual(deleted,['stale']);
assert.equal(tokens.length,2); tokens[1].resolve('fresh');
await Promise.all([old,arriving]); await turn();
assert.deepEqual(history,['+'+b]); await chunks.reconcile([]);
assert.deepEqual(history,['+'+b,'-'+b]); assert.deepEqual(deleted,['stale','fresh']);

const order=[], pool=new AssetScheduler(async(id,{attempt})=>{
  order.push(`${id}:${attempt}`);
  if(id==='retry'&&attempt===1) throw Error('transient');
  if(id==='denied') throw Object.assign(Error('missing texture'),{retryable:false});
  return {id};
},()=>{},{concurrency:1,retries:1,cache_entries:1});
const slow=pool.request('low','l',20), fast=pool.request('retry','a',1), fast2=pool.request('retry','b',4);
assert.equal(fast,fast2); await Promise.all([slow,fast,fast2]); await turn();
assert.deepEqual(order,['retry:1','retry:2','low:1']);
pool.release('a'); assert.equal(pool.counters().references,2);
pool.release('b'); const cache=await pool.request('retry','c'); assert.equal(cache.id,'retry');
await assert.rejects(pool.request('denied','d'),/missing texture/);
assert.equal(order.filter(x=>x.startsWith('denied')).length,1);
pool.release('c'); pool.release('l'); assert.equal(pool.counters().cached,1); pool.clear(); await turn();
assert.equal(pool.counters().resident,0);

const resources=new Resources();
let resourcesReleased=0;
for(let i=0;i<20;i++) {
  const clean=()=>resourcesReleased++;
  const kinds=['geometry','material','texture','environment-target','render-target','instances','post-material'];
  for(const kind of kinds) {
    const resource={}; resources.keep('first',resource,kind,clean); resources.keep('second',resource,kind,clean);
  }
  resources.release('first'); assert.equal(resources.counters().live.texture,1);
  assert.equal(resourcesReleased,i*kinds.length);
  resources.release('second'); assert.deepEqual(resources.counters().live,{});
  assert.equal(resourcesReleased,(i+1)*kinds.length);
}

const m=scene.materials.asphalt;
const textures=new Map(Object.entries(m.textures).map(([slot,id])=>{
  const data=scene.manifest.textures[id], t=new T.DataTexture(new Uint8Array(16),2,2);
  t.colorSpace=data.encoding==='srgb'?T.SRGBColorSpace:T.NoColorSpace;
  return [id,t];
}));
const {material,limitations}=buildMaterial(m,textures);
assert(material.isMeshPhysicalMaterial && !limitations.length);
assert.equal(material.roughnessMap,material.aoMap);
assert.equal(material.metalnessMap,material.aoMap);
assert.equal(material.map.colorSpace,T.SRGBColorSpace);
const glass=buildMaterial(scene.materials.glass).material;
assert(glass.transmission>.9 && glass.thickness>0);
const entries=[
  {state:{hour:4,wetness:.05,rain:.1},target:{rain:.8,cloud:.7,wind_mps:[12,3,0]},dt:13},
  {state:{hour:12,wetness:.9,rain:.0},target:{rain:0,hours_per_s:0},dt:40},
  {state:{hour:22},target:{cloud:.8,rain:.4,hours_per_s:1.4},dt:5}
];
const states=entries.map(x=>weatherStep(x.state,x.target,x.dt)), wet=states.map(x=>wetSurface(m,x));
applyWetness(material,m,states[0]); assert(material.roughness<.96);
assert.equal(reflectionSelect(scene.lighting,[22,14,1]).probe,'storefront');
assert.equal(reflectionSelect(scene.lighting,[80,85,1]).asset,'sky');
material.dispose();glass.dispose(); for(const t of textures.values()) t.dispose();
console.log(JSON.stringify({ok:true,entries,states,wet,history,stream:scheduler.counters(),resources:resources.counters(),
  measurement:{elapsed_ms:performance.now()-start,rss_bytes:process.memoryUsage.rss()}}));
