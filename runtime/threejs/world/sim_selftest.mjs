import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {performance} from 'node:perf_hooks';
import {snapshot, streamTick, worldQuery, WorldSimulation} from '../foundry-world.mjs';

const start = performance.now();
const fixture = JSON.parse(readFileSync(new URL('./scene.json', import.meta.url), 'utf8'));
const {world} = fixture;
const first = Object.values(world.entities).find(e => e.asset === 'tree' && e.owner === '0_0');
assert(first);
const policy = {load_radius_m: 1, hysteresis_m: 4, prefetch_s: 1, active_limit: 2, load_per_tick: 1, unload_per_tick: 1};
const views = [{position: [24, 24]}, {position: [24, 24], velocity: [42, 0]}, {position: [78, 24]},
  {position: [78, 24]}, {position: [24, 24]}, {position: [24, 24]}];
const modifications = {[first.id]: {hidden: true, visits: 7}};
let state = null;
const ticks = views.map((viewer, i) => {
  const result = streamTick(world, viewer, policy, state, i === 0 ? modifications : {});
  state = result.state;
  return result;
});
assert(ticks.some(t => t.events.unload.length));
assert(ticks.some(t => t.events.dispose_assets.length));
assert(ticks.slice(2).some(t => t.events.activate.some(e => e.id === first.id && e.restore.visits === 7)));
assert(ticks.every(t => t.metrics.active_chunks <= policy.active_limit));
assert.deepEqual(snapshot(world, snapshot(world, state).json).state, state);

const queries = [{xy: [8, 12], bounds: [[7, 6, -1], [50, 12, 2]]},
  {chunk: [1, 1], local_xy: [2, 2]}, {xy: [24, 24], ray: {origin: [29.5, 10, 1], direction: [0, 1, 0], distance_m: 25}}];
const results = queries.map(q => worldQuery(world, q));
assert.equal(results[0].surface.kind, 'road');
assert.deepEqual(results[1].world_xy, [50, 50]);
assert(results[2].hit);

const sim = new WorldSimulation(fixture);
const startCharacter = [...sim.character.pos];
const originCar = [sim.car.x, sim.car.y];
for (let i = 0; i < 40; i++) sim.step({'keyboard:KeyW': 1});
assert(Math.hypot(sim.character.pos[0]-startCharacter[0], sim.character.pos[1]-startCharacter[1]) > 1);
sim.mode = 'vehicle';
for (let i = 0; i < 40; i++) sim.step({'keyboard:KeyW': 1});
assert(Math.hypot(sim.car.x-originCar[0], sim.car.y-originCar[1]) > 1);
assert(sim.traffic.report().speed_samples === undefined && sim.traffic.report().time_s > 0);
assert(sim.camera.position.every(Number.isFinite) && sim.hud.unresolved.length === 0);
assert.equal(sim.ecs.query('transform', 'surface').length, 2);
assert(sim.save().ok);
const npc = sim.npc;
for (let i = 0; i < 750 && !npc.reached; i++) npc.step(.05);
assert(npc.reached);

console.log(JSON.stringify({ok: true, policy, views, modifications, ticks, queries, results,
  evidence: {ticks: sim.tick, npc_steps: npc.steps, traffic: sim.traffic.report(),
    peak_active_chunks: Math.max(...ticks.map(r => r.metrics.active_chunks)),
    resource_disposals: ticks.reduce((count, r) => count+r.events.dispose_assets.length, 0)},
  measurements: {elapsed_ms: performance.now()-start, rss_bytes: process.memoryUsage.rss()}}));
