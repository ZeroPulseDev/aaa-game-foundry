import fs from 'node:fs';
import assert from 'node:assert/strict';
import {run,restore} from '../foundry-gameplay.mjs';

const load=p=>JSON.parse(fs.readFileSync(new URL(p,import.meta.url),'utf8'));
const scene=load('../../../workspace/stage6-runtime/scene.json');
const schedule=load('../../../examples/stage6-gameplay/service-run.json');
const oracle=load('../../../workspace/stage6-runtime/oracle.json');
const result=run(scene,schedule);
let compared=0,max_diff=0;
function compare(oracle,actual,path='root') {
  if(typeof oracle==='number') {
    compared++;
    const delta=Math.abs(oracle-actual);
    max_diff=Math.max(max_diff,delta);
    assert.ok(typeof actual==='number'&&delta<=1e-9,`${path} Python ${oracle} JS ${actual}`);
  } else if(oracle&&typeof oracle==='object') {
    assert.deepEqual(Object.keys(oracle).sort(),Object.keys(actual).sort(),path);
    for(const k in oracle) compare(oracle[k],actual[k],`${path}.${k}`);
  } else assert.equal(actual,oracle,path);
}
for(const key of ['state','history','hud','save','widgets']) compare(oracle[key],result[key],key);
assert.equal(result.hud.count,3);
assert.equal(result.hud.checkpoint,'restore_pump');
assert.equal(result.state.objects.service_gate.progress,1);
assert.deepEqual(restore(scene,result.save),result.state);
const reset=run(scene,[{control:{reset:true}}],result.save);
assert.equal(reset.hud.count,0);
assert.deepEqual(reset.state.player.pos,scene.spawn);
console.log(JSON.stringify({status:'passed',samples:compared,max_abs_difference:max_diff,
  objectives:result.hud.count,scope:'Node state, event and HUD parity; no browser rendering'}));
