import * as THREE from 'three';
import {FixedStepper} from '../foundry-runtime.mjs';
import {snapshot, WorldSimulation} from '../foundry-world.mjs';

const status = document.querySelector('#status');
const hud = document.querySelector('#hud');
const mode = document.querySelector('#mode');

function buffer(data) {
  const geom = new THREE.BufferGeometry();
  geom.setAttribute('position', new THREE.Float32BufferAttribute(data.vertices.flat(), 3));
  geom.setIndex(data.triangles.flat());
  if (data.normals) geom.setAttribute('normal', new THREE.Float32BufferAttribute(data.normals.flat(), 3));
  else geom.computeVertexNormals();
  return geom;
}

function release(group) {
  group.removeFromParent();
  group.traverse(object => {
    if (!object.isMesh) return;
    object.dispose?.();
    object.geometry.dispose();
    object.material.dispose();
  });
}

function material(color) {
  return new THREE.MeshStandardMaterial({color, roughness: .9});
}

function solid(dimensions, color, position) {
  const object = new THREE.Mesh(new THREE.BoxGeometry(...dimensions), material(color));
  object.position.set(...position);
  return object;
}

function buildEntity(data) {
  const group = new THREE.Group();
  if (data.parts) {
    for (const p of data.parts) {
      const dims = p.max.map((v, i) => v-p.min[i]);
      const center = p.max.map((v, i) => (v+p.min[i])*.5);
      group.add(solid(dims, p.kind === 'roof' ? 0x6d5749 : p.kind === 'exterior' ? 0xc2a17a : 0xa9967f, center));
    }
    if (data.roof_mesh) group.add(new THREE.Mesh(buffer(data.roof_mesh), material(0x6d5749)));
  }
  for (const [kind, mesh] of Object.entries(data.sections ?? {})) {
    const road = kind === 'road' || kind === 'junction';
    const finish = material(road ? 0x343e48 : 0xa4a19a);
    Object.assign(finish, {polygonOffset: true, polygonOffsetFactor: -1, polygonOffsetUnits: -2});
    group.add(new THREE.Mesh(buffer(mesh), finish));
  }
  return group;
}

function vegetation(asset, entities) {
  let geom;
  let color;
  if (asset.kind === 'vegetation') {
    geom = new THREE.ConeGeometry(.7, 2.7, 6).rotateX(Math.PI/2).translate(0, 0, 1.35);
    color = 0x335f43;
  } else if (asset.kind === 'rock') {
    geom = new THREE.OctahedronGeometry(.52).translate(0, 0, .4);
    color = 0x737b7e;
  } else {
    geom = new THREE.TetrahedronGeometry(.28).translate(0, 0, .2);
    color = 0x95a05a;
  }
  const objects = new THREE.InstancedMesh(geom, material(color), entities.length);
  const dummy = new THREE.Object3D();
  for (const [i, e] of entities.entries()) {
    dummy.position.set(...e.position);
    dummy.rotation.z = e.yaw_rad;
    dummy.scale.setScalar(e.scale);
    dummy.updateMatrix();
    objects.setMatrixAt(i, dummy.matrix);
  }
  objects.computeBoundingSphere();
  return objects;
}

async function launch() {
  const response = await fetch('./scene.json');
  if (!response.ok) throw new Error(`World fixture returned ${response.status}`);
  const fixture = await response.json();
  const sim = new WorldSimulation(fixture), {world} = sim;
  const renderer = new THREE.WebGLRenderer({antialias: true});
  renderer.setPixelRatio(Math.min(devicePixelRatio, 1.5));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  document.body.prepend(renderer.domElement);
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x87a7ba);
  scene.fog = new THREE.Fog(0x87a7ba, 40, 140);
  scene.add(new THREE.HemisphereLight(0xe6f7ff, 0x46573e, 2.1));
  const sun = new THREE.DirectionalLight(0xffe7ca, 2);
  sun.position.set(-28, -20, 40);
  scene.add(sun);
  const camera = new THREE.PerspectiveCamera(64, 1, .12, 160);
  camera.up.set(0, 0, 1);
  const terrainMeshes = new Map(), entityMeshes = new Map(), instancedGroups = new Map(), trafficMeshes = new Map();
  const person = solid([.52, .52, 1.65], 0xe8ce75, [0, 0, .825]);
  const car = solid([2.9, 1.5, .84], 0xde7151, [0, 0, .42]);
  const npc = solid([.46, .46, 1.55], 0x82d3cb, [0, 0, .775]);
  scene.add(person, car, npc);

  function sync(loaded) {
    const used = new Set(loaded);
    for (const [id, obj] of terrainMeshes) if (!used.has(id)) { release(obj); terrainMeshes.delete(id); }
    const active = new Set();
    for (const id of loaded) {
      if (!terrainMeshes.has(id)) {
        const object = new THREE.Mesh(buffer(world.terrain.chunks[id].lods[0]), material(0x718a61));
        terrainMeshes.set(id, object);
        scene.add(object);
      }
      for (const eid of [...world.chunks[id].owned, ...world.chunks[id].overlap]) active.add(eid);
    }
    for (const [id, object] of entityMeshes) if (!active.has(id)) { release(object); entityMeshes.delete(id); }
    const batches = new Map();
    for (const id of [...active].sort()) {
      const e = world.entities[id];
      const change = sim.lifecycle?.state.modifications[id] ?? {};
      if (change.hidden) {
        if (entityMeshes.has(id)) { release(entityMeshes.get(id)); entityMeshes.delete(id); }
        continue;
      }
      if (world.assets[e.asset].instanced) {
        if (!batches.has(e.asset)) batches.set(e.asset, []);
        batches.get(e.asset).push(e);
      } else if (!entityMeshes.has(id)) {
        const object = buildEntity(e);
        entityMeshes.set(id, object);
        scene.add(object);
      }
    }
    for (const [asset, group] of instancedGroups) if (!batches.has(asset)) { release(group.object); instancedGroups.delete(asset); }
    for (const [asset, entries] of batches) {
      const key = entries.map(e => e.id).join(',');
      if (instancedGroups.get(asset)?.key === key) continue;
      if (instancedGroups.has(asset)) release(instancedGroups.get(asset).object);
      const object = vegetation(world.assets[asset], entries);
      instancedGroups.set(asset, {key, object});
      scene.add(object);
    }
  }

  const pressed = {};
  function toggle() {
    sim.mode = sim.mode === 'character' ? 'vehicle' : 'character';
    mode.textContent = sim.mode === 'character' ? 'Drive' : 'Walk';
  }
  mode.addEventListener('click', toggle);
  const controlled = new Set(['KeyW','KeyA','KeyS','KeyD','Space','ArrowLeft','ArrowRight','ArrowUp','ArrowDown']);
  window.addEventListener('keydown', event => {
    if (event.target instanceof HTMLButtonElement || event.ctrlKey || event.metaKey || event.altKey) return;
    if (event.code === 'KeyV' && !event.repeat) toggle();
    if (controlled.has(event.code)) { event.preventDefault(); pressed[`keyboard:${event.code}`] = 1; }
  });
  window.addEventListener('keyup', event => { delete pressed[`keyboard:${event.code}`]; });
  window.addEventListener('blur', () => Object.keys(pressed).forEach(k => delete pressed[k]));
  const saveKey = `foundry.world.${world.id}`;
  document.querySelector('#save').addEventListener('click', () => {
    try {
      if (!sim.lifecycle) return;
      localStorage.setItem(saveKey, snapshot(world, sim.lifecycle.state).json);
      status.textContent = 'Streaming snapshot saved.';
    } catch (error) { status.textContent = error.message; }
  });
  document.querySelector('#restore').addEventListener('click', () => {
    try {
      const saved = localStorage.getItem(saveKey);
      if (!saved) { status.textContent = 'No local snapshot is available.'; return; }
      sim.lifecycle = {...sim.lifecycle, state: snapshot(world, saved).state};
      sync(sim.lifecycle.state.active);
      status.textContent = 'Streaming snapshot restored at the current viewpoint.';
    } catch (error) { status.textContent = error.message; }
  });
  function resize() {
    renderer.setSize(innerWidth, innerHeight);
    camera.aspect = innerWidth/innerHeight;
    camera.updateProjectionMatrix();
  }
  window.addEventListener('resize', resize);
  resize();
  const stepper = new FixedStepper(.05, 4);
  const axis = (positive, negative) => (pressed[`keyboard:${positive}`] ?? 0)-(pressed[`keyboard:${negative}`] ?? 0);
  let previous = performance.now();
  renderer.setAnimationLoop(now => {
    stepper.advance(Math.min(.2, (now-previous)/1000), dt => {
      const record = sim.step(pressed, dt, [.07*axis('ArrowLeft', 'ArrowRight'), .04*axis('ArrowUp', 'ArrowDown')]);
      if (record) sync(record.state.active);
    });
    previous = now;
    if (!sim.camera) return;
    person.position.set(sim.character.pos[0], sim.character.pos[1], sim.character.pos[2]+.825);
    car.position.set(sim.car.x, sim.car.y, sim.vehicleSurface.height_m+.42);
    car.rotation.z = sim.car.yaw;
    npc.visible = Boolean(sim.npc);
    if (sim.npc) npc.position.set(sim.npc.s.pos[0], sim.npc.s.pos[1], sim.npc.s.pos[2]+.775);
    const traffic = sim.traffic.vehicles(), ids = new Set(traffic.map(v => v.id));
    for (const [id, object] of trafficMeshes) if (!ids.has(id)) { release(object); trafficMeshes.delete(id); }
    for (const v of traffic) {
      if (!trafficMeshes.has(v.id)) {
        const object = solid([2.6, 1.35, .78], 0x6594bc, [0, 0, 0]);
        trafficMeshes.set(v.id, object);
        scene.add(object);
      }
      trafficMeshes.get(v.id).position.set(v.x, v.y, v.z+.39);
    }
    camera.position.set(...sim.camera.position);
    camera.lookAt(...sim.camera.look_at);
    renderer.render(scene, camera);
    const m = sim.lifecycle.metrics, info = renderer.info;
    hud.textContent = `${sim.mode} · ${m.active_chunks} chunks · ${m.active_entities} entities · `+
      `${Object.keys(m.asset_refs).length} referenced assets · queues +${m.queued_load}/−${m.queued_unload} · `+
      `${info.render.calls} draw calls · ${info.memory.geometries} geometries`;
  });
}

launch().catch(error => { hud.textContent = 'Unable to start the world fixture.'; status.textContent = error.message; });
