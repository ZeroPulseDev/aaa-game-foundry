/* Engine-neutral consumers of the Foundry metric world manifest. No renderer required. */
import {baseHeight, rayBoxes, CAMERA_DEFAULTS, CONTROLLER_DEFAULTS, controllerStep,
  newControllerState, orbitCameraStep, PathFollower} from './foundry-character.mjs';
import {canonicalJSON, hudBind, newVehicleState, resolveInput, roadRoute, saveRoundtrip, TrafficSim,
  vehicleParams, vehicleStep, World} from './foundry-runtime.mjs';

const chunkId = (axes) => axes.join('_');
const compare = (a, b) => a < b ? -1 : + (a > b);
const rowOrder = (a, b) => a.map((v, i) => compare(v, b[i])).find(x => x !== 0) ?? 0;
const sorted = (values) => [...values].sort();
const difference = (a, b) => sorted([...a].filter(e => !b.has(e)));
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));

export function coordinates(terrain, position) {
  return position.map((v, i) => Math.floor((v-terrain.origin[i])/terrain.chunk_size_m));
}

export function surface(world, [x, y]) {
  let closest = Infinity;
  let height = baseHeight(world.ground, x, y);
  for (const profile of world.roads.profiles ?? []) {
    const points = profile.centerline;
    for (let i = 1; i < points.length; i++) {
      const [a, b] = [points[i-1], points[i]];
      const dx = b[0]-a[0], dy = b[1]-a[1];
      const t = clamp(((x-a[0])*dx+(y-a[1])*dy)/(dx*dx+dy*dy), 0, 1);
      const distance = Math.hypot(x-a[0]-t*dx, y-a[1]-t*dy);
      if (distance <= profile.half_width_m && distance < closest) {
        closest = distance;
        height = a[2]+t*(b[2]-a[2]);
      }
    }
  }
  const kind = Number.isFinite(closest) ? 'road' : 'ground';
  return {kind, height_m: height, friction: world.friction[kind]};
}

export function worldQuery(world, query) {
  const {terrain} = world;
  const chunk = query.xy ? coordinates(terrain, query.xy) : query.chunk;
  const lower = chunk.map((v, i) => terrain.origin[i]+v*terrain.chunk_size_m);
  const local = query.xy ? query.xy.map((v, i) => v-lower[i]) : query.local_xy;
  if (!query.xy && local.some(v => v < 0 || v >= terrain.chunk_size_m)) throw new Error('Expected half-open chunk coordinates');
  const xy = query.xy ?? local.map((v, i) => v+lower[i]);
  const id = chunkId(chunk), candidates = new Set();
  if (query.bounds) {
    const box = query.bounds;
    const [lo, hi] = box.map(v => coordinates(terrain, v.slice(0, 2)));
    for (const tile of Object.values(world.chunks)) {
      if (tile.grid.every((v, i) => v >= lo[i] && v <= hi[i])) {
        for (const eid of [...tile.owned, ...tile.overlap]) candidates.add(eid);
      }
    }
    for (const eid of candidates) {
      const [low, high] = world.entities[eid].bounds;
      if (!low.every((v, i) => v <= box[1][i] && high[i] >= box[0][i])) candidates.delete(eid);
    }
  }
  let hit = null;
  if (query.ray) {
    const {origin, direction, distance_m: limit = 100} = query.ray;
    const length = Math.hypot(...direction);
    if (!length) throw new Error('Expected a nonzero ray direction');
    const [distance, entity] = rayBoxes(world.ground, origin, direction.map(v => v/length), limit);
    if (distance !== null) hit = {distance_m: distance, entity};
  }
  return {chunk, chunk_id: id, inside: Object.hasOwn(world.chunks, id), world_xy: xy, local_xy: local,
    surface: surface(world, xy), entities: sorted(candidates), hit};
}

function modificationsFor(world, changes) {
  for (const [id, data] of Object.entries(changes)) {
    if (!Object.hasOwn(world.entities, id) || !data || Array.isArray(data) || typeof data !== 'object') {
      throw new Error(`Invalid persistent entity state for ${id}`);
    }
  }
  return Object.fromEntries(Object.entries(changes).sort(([a], [b]) => compare(a, b)));
}

function residency(world, keys) {
  const refs = {}, entities = new Set();
  for (const key of sorted(keys)) {
    const tile = world.chunks[key];
    for (const id of [...tile.owned, ...tile.overlap]) entities.add(id);
    for (const asset of tile.assets) refs[asset] = (refs[asset] ?? 0)+1;
  }
  return [refs, entities];
}

export function streamTick(world, viewer, policy, state = null, modifications = {}) {
  if (state && state.revision !== world.revision) throw new Error('Stream state belongs to a different world revision');
  const {load_radius_m: radius = world.terrain.chunk_size_m, hysteresis_m: slack = radius*.25,
    prefetch_s: horizon = 1.5, active_limit: capacity = 8, load_per_tick: loads = 2, unload_per_tick: unloads = 2} = policy;
  const active = new Set(state?.active ?? []);
  const at = viewer.position;
  const futurePoint = at.map((v, i) => v+(viewer.velocity?.[i] ?? 0)*horizon);
  const distances = point => Object.fromEntries(Object.entries(world.chunks).map(([key, tile]) => [key,
    Math.hypot(...point.map((v, i) => v-clamp(v, tile.bounds[0][i], tile.bounds[1][i])))]));
  const now = distances(at), future = distances(futurePoint);
  if (active.size > capacity || [...active].some(k => !Object.hasOwn(now, k))) throw new Error('Invalid active chunks');
  const inside = chunkId(coordinates(world.terrain, at));
  const priority = key => [key !== inside, now[key] > radius, Math.min(now[key], future[key]), now[key], key];
  const rank = key => [key !== inside, now[key] > radius && !active.has(key), ...priority(key).slice(1)];
  const eligible = Object.keys(now).filter(k => now[k] <= radius+(active.has(k) ? slack : 0) || future[k] <= radius);
  eligible.sort((a, b) => rowOrder(rank(a), rank(b)));
  const desired = new Set(eligible.slice(0, capacity));
  const remove = difference(active, desired).sort((a, b) => now[b]-now[a] || compare(a, b));
  const add = difference(desired, active).sort((a, b) => rowOrder(priority(a), priority(b)));
  const evicted = remove.slice(0, unloads);
  const retained = difference(active, new Set(evicted));
  const admitted = add.slice(0, Math.max(0, Math.min(loads, capacity-retained.length)));
  const updated = sorted([...retained, ...admitted]);
  const [oldRefs, oldEntities] = residency(world, active);
  const [refs, entities] = residency(world, updated);
  const changes = modificationsFor(world, {...state?.modifications, ...modifications});
  const queues = {load: add.slice(admitted.length), unload: remove.slice(evicted.length)};
  return {state: {schema: 'aaa-foundry/world-state/1', revision: world.revision, tick: (state?.tick ?? 0)+1,
    active: updated, modifications: changes}, queues,
    events: {load: admitted, unload: evicted,
      acquire_assets: difference(Object.keys(refs), new Set(Object.keys(oldRefs))),
      dispose_assets: difference(Object.keys(oldRefs), new Set(Object.keys(refs))),
      activate: difference(entities, oldEntities).map(id => ({id, restore: changes[id] ?? {}})),
      deactivate: difference(oldEntities, entities)},
    metrics: {active_chunks: updated.length, active_entities: entities.size, asset_refs: refs,
      queued_load: queues.load.length, queued_unload: queues.unload.length}};
}

export function snapshot(world, stateOrJSON) {
  const value = typeof stateOrJSON === 'string' ? JSON.parse(stateOrJSON) : stateOrJSON;
  if (value.schema !== 'aaa-foundry/world-state/1' || value.revision !== world.revision ||
      !Number.isSafeInteger(value.tick) || value.tick < 0 || new Set(value.active).size !== value.active.length ||
      value.active.some(k => !Object.hasOwn(world.chunks, k))) throw new Error('Invalid world-state snapshot');
  const state = {schema: value.schema, revision: value.revision, active: sorted(value.active), tick: value.tick,
    modifications: modificationsFor(world, value.modifications ?? {})};
  return {state, json: canonicalJSON(state)};
}

export function advanceVehicle(world, params, car, controls, dt) {
  const {x, y} = car;
  const before = surface(world, [x, y]);
  vehicleStep(params, car, controls.throttle, controls.brake, controls.steer, before.friction, dt);
  const [distance, hit] = rayBoxes(world.ground, [x, y, before.height_m+.55], [car.x-x, car.y-y, 0], 1);
  if (distance !== null) Object.assign(car, {x, y, vx: 0, vy: 0});
  return {...surface(world, [car.x, car.y]), collision: hit};
}

const input = {actions: {forward: {type: 'axis'}, right: {type: 'axis'}, jump: {type: 'button'}},
  contexts: {play: [['KeyW', 'forward', 1], ['KeyS', 'forward', -1], ['KeyD', 'right', 1], ['KeyA', 'right', -1],
    ['Space', 'jump', 1]].map(([key, action, scale]) => ({device: 'keyboard', key, action, scale}))}};

export class WorldSimulation {
  constructor(fixture) {
    const {world, runtime, buildings} = fixture;
    Object.assign(this, {world, runtime, mode: 'character', tick: 0, lifecycle: null});
    this.character = newControllerState(runtime.spawn);
    this.car = newVehicleState(...runtime.spawn.slice(0, 2), runtime.yaw);
    this.carParams = vehicleParams();
    this.cameraState = {yaw: runtime.yaw+Math.PI/2, pitch: .2, dist: 4};
    this.traffic = new TrafficSim({network: world.roads.network, laneGraph: world.roads.lane_graph,
      initialVehicles: runtime.traffic, seed: world.seed});
    this.route = roadRoute(world.roads.network, runtime.route.nodes[0], runtime.route.nodes.at(-1));
    const nodes = buildings[0]?.nav.nodes;
    this.npc = nodes && new PathFollower(CONTROLLER_DEFAULTS, [nodes.entry, nodes['0:hall:0'], nodes['0:room:1:0']], world.ground,
      {lookahead: .2, speed_scale: .7});
    this.ecs = new World();
    this.players = [this.ecs.spawn({transform: {}, surface: {}}), this.ecs.spawn({transform: {}, surface: {}})];
    this.ecs.addSystem('sample_world_surface', ['transform', 'surface'], (store, id) => {
      Object.assign(store.components.surface.get(id), surface(world, store.components.transform.get(id).position));
    });
  }

  save() {
    const stream = snapshot(this.world, this.lifecycle.state).state;
    return saveRoundtrip({stream, character: this.character, vehicle: this.car}, 1, ['stream', 'character', 'vehicle']);
  }

  step(pressed = {}, dt = .05, look = [0, 0]) {
    const keys = resolveInput(input, 'play', pressed), {world} = this;
    const driving = this.mode === 'vehicle';
    controllerStep(CONTROLLER_DEFAULTS, this.character, driving ? {} : {move: [keys.right, keys.forward], jump: keys.jump},
      world.ground, dt, this.cameraState.yaw);
    this.vehicleSurface = advanceVehicle(world, this.carParams, this.car, driving ?
      {throttle: Math.max(0, keys.forward), brake: Math.max(0, -keys.forward), steer: -keys.right} :
      {throttle: 0, brake: .35, steer: 0}, dt);
    const carPosition = [this.car.x, this.car.y, this.vehicleSurface.height_m];
    const at = driving ? carPosition : this.character.pos;
    this.camera = orbitCameraStep(CAMERA_DEFAULTS, this.cameraState, at, look, world.ground, dt);
    this.npc?.step(dt);
    this.traffic.step();
    this.ecs.components.transform.get(this.players[0]).position = this.character.pos;
    this.ecs.components.transform.get(this.players[1]).position = carPosition;
    this.ecs.components.surface.get(this.players[1]).collision = this.vehicleSurface.collision;
    this.ecs.step(dt);
    if (this.tick++ % 5 !== 0 && this.lifecycle) return null;
    const velocity = driving ? [Math.cos(this.car.yaw)*this.car.vx, Math.sin(this.car.yaw)*this.car.vx] : this.character.vel.slice(0, 2);
    this.lifecycle = streamTick(world, {position: at.slice(0, 2), velocity}, this.runtime.policy, this.lifecycle?.state);
    this.hud = hudBind([{id: 'stream', bind: 'active_chunks', format: '{value}', anchor: 'top_left', size: [120, 24], relative: false}],
      this.lifecycle.metrics);
    return this.lifecycle;
  }
}
