// Foundry character runtime prototype (rendering): a skinned PROTOTYPE mannequin exported by character.to_gltf whose
// bones are driven by the Foundry animator, moved by the deterministic controller, followed by the obstruction-aware
// orbit camera, with an NPC on a nav.grid_path route, target cycling, interaction prompts and a socket-attached prop.
// Behaviour lives in sim.mjs / ../foundry-character.mjs (conformance-tested against the Python contracts); three.js only
// renders. ?selftest=1 runs the scripted fixed-step session plus renderer checks (glTF load, glTF animation playback vs
// the Foundry sampler, renderer skinning vs rig.lbs) and writes a JSON verdict to #selftest and document.title.
import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import * as SkeletonUtils from "three/addons/utils/SkeletonUtils.js";
import * as C from "../foundry-character.mjs";
import { createSim, runScript, checkReset } from "./sim.mjs";

const SELFTEST = new URLSearchParams(location.search).has("selftest");
const data = await (await fetch("data/character.json")).json();
const sim = createSim(data), rig = sim.rig;
// Foundry z-up (facing -Y) -> three.js y-up (facing +Z): (x, y, z) -> (x, z, -y); quaternions likewise.
const v3 = (p) => new THREE.Vector3(p[0], p[2], -p[1]);
const q3 = (q) => new THREE.Quaternion(q[0], q[2], -q[1], q[3]);
const fromThree = (v) => [v.x, -v.z, v.y];

// ------------------------------------------------------------------------------------------------- scene
const renderer = new THREE.WebGLRenderer({ antialias: !SELFTEST, preserveDrawingBuffer: SELFTEST });
renderer.setPixelRatio(SELFTEST ? 1 : Math.min(devicePixelRatio, 2));
renderer.setSize(innerWidth, innerHeight);
document.body.appendChild(renderer.domElement);
const scene = new THREE.Scene();
scene.background = new THREE.Color(0x8fb3cf);
const camera = new THREE.PerspectiveCamera(60, innerWidth / innerHeight, 0.05, 200);
scene.add(new THREE.HemisphereLight(0xdfefff, 0x404830, 1.5));
const sun = new THREE.DirectionalLight(0xffffff, 1.5); sun.position.set(8, 20, 6); scene.add(sun);
const floor = new THREE.Mesh(new THREE.PlaneGeometry(25, 25), new THREE.MeshLambertMaterial({ color: 0x5d6b55 }));
floor.rotation.x = -Math.PI / 2; scene.add(floor);
const grid = new THREE.GridHelper(24, 24, 0x3a4436, 0x46523f); grid.position.y = 0.002; scene.add(grid);
const boxMat = new THREE.MeshLambertMaterial({ color: 0x9a8f80 });
for (const b of data.terrain.boxes) {
  const s = [b.max[0] - b.min[0], b.max[1] - b.min[1], b.max[2] - b.min[2]];
  const m = new THREE.Mesh(new THREE.BoxGeometry(s[0], s[2], s[1]), boxMat);
  m.position.copy(v3([(b.min[0] + b.max[0]) / 2, (b.min[1] + b.max[1]) / 2, (b.min[2] + b.max[2]) / 2])); scene.add(m);
}
scene.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(data.npc_path.map(p => v3([p[0], p[1], 0.03]))), new THREE.LineBasicMaterial({ color: 0x4fc3ff })));
const dummyMat = new THREE.MeshLambertMaterial({ color: 0xc7a23a });
for (const t of data.targets) { const m = new THREE.Mesh(new THREE.CylinderGeometry(0.25, 0.3, 1.7, 12), dummyMat); m.position.copy(v3([t.position[0], t.position[1], 0.85])); scene.add(m); }
const interactMeshes = {};
for (const it of data.interactables) {
  const m = new THREE.Mesh(new THREE.SphereGeometry(0.12, 12, 8), new THREE.MeshBasicMaterial({ color: 0x22dd88 }));
  m.position.copy(v3(it.position)); scene.add(m); interactMeshes[it.id] = m;
}
const marker = new THREE.Mesh(new THREE.RingGeometry(0.45, 0.6, 24), new THREE.MeshBasicMaterial({ color: 0xff4040, side: THREE.DoubleSide }));
marker.rotation.x = -Math.PI / 2; marker.visible = false; scene.add(marker);

// --------------------------------------------------------------------------------------------- characters
const gltf = await new GLTFLoader().loadAsync("data/mannequin.gltf");
const clipsByName = Object.fromEntries(data.clips.map(c => [c.name, c]));
function actor(tint) {
  const root = new THREE.Group(), model = SkeletonUtils.clone(gltf.scene), bones = {};
  let skinned = null;
  model.traverse(o => { if (o.isBone) bones[o.name] = o; if (o.isSkinnedMesh) { skinned = o; o.material = o.material.clone(); o.material.color.setHex(tint); o.frustumCulled = false; } });
  root.add(model); scene.add(root);
  return { root, bones, skinned, pose: null,
    apply(pose, pos, yaw) {
      this.pose = pose;
      for (const [n, e] of Object.entries(pose)) { const b = bones[n]; if (b) { b.quaternion.copy(q3(e.r)); b.position.copy(v3(e.t)); } }
      root.position.copy(v3(pos)); root.rotation.y = yaw;
    } };
}
const player = actor(0xe0d6c8), npc = actor(0x8fa6c8);
const SW = data.equipment[0].size_m;  // prototype prop: a box whose blade runs along the socket's forward axis (Foundry -Y = three +Z)
const sword = new THREE.Mesh(new THREE.BoxGeometry(SW.width, SW.thickness, SW.length), new THREE.MeshLambertMaterial({ color: 0xb8c4cc }));
sword.geometry.translate(0, 0, SW.length / 2);
player.root.add(sword);
const swordSocket = data.sockets.find(s => s.name === data.equipment[0].socket);

// ------------------------------------------------------------------------------------------------- input
const keys = new Set();
const KEYNAME = (e) => e.key === "Shift" ? "Shift" : e.key === "Control" ? "Control" : e.code.startsWith("Key") ? e.code.slice(3) : e.code;
addEventListener("keydown", e => { keys.add(KEYNAME(e)); if (["Space", "Tab", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"].includes(e.code)) e.preventDefault(); });
addEventListener("keyup", e => keys.delete(KEYNAME(e)));
addEventListener("blur", () => keys.clear());
let mouseDX = 0, mouseDY = 0;
renderer.domElement.addEventListener("click", () => renderer.domElement.requestPointerLock?.());
addEventListener("mousemove", e => { if (document.pointerLockElement === renderer.domElement) { mouseDX += e.movementX; mouseDY += e.movementY; } });
document.getElementById("reset").addEventListener("click", () => sim.reset());
function devicePressed() {
  const p = {}; for (const k of keys) p[`keyboard:${k}`] = 1;
  p["mouse:DeltaX"] = mouseDX / 40; p["mouse:DeltaY"] = mouseDY / 40; mouseDX = 0; mouseDY = 0;
  const gp = (navigator.getGamepads ? navigator.getGamepads() : [])[0];
  if (gp) {
    const dz = (v) => Math.abs(v) < 0.15 ? 0 : v, b = (i) => gp.buttons[i]?.pressed ? 1 : 0;
    Object.assign(p, { "gamepad:LeftStickX": dz(gp.axes[0] || 0), "gamepad:LeftStickY": -dz(gp.axes[1] || 0), "gamepad:RightStickX": dz(gp.axes[2] || 0), "gamepad:RightStickY": dz(gp.axes[3] || 0),
      "gamepad:FaceButtonBottom": b(0), "gamepad:FaceButtonRight": b(1), "gamepad:FaceButtonLeft": b(2), "gamepad:LeftShoulder": b(4), "gamepad:RightShoulder": b(5),
      "gamepad:Select": b(8), "gamepad:LeftStickPress": b(10), "gamepad:DPadDown": b(13) });
  }
  return p;
}

// ------------------------------------------------------------------------------------------------ render
function render() {
  const ps = sim.ps, fo = sim.follower.s;
  player.apply(sim.player.pose(), ps.pos, ps.yaw);
  npc.apply(sim.npc.pose(), fo.pos, fo.yaw);
  const sw = C.socketWorld(rig, rig.fk(player.pose), swordSocket);
  sword.position.copy(v3(sw[1])); sword.quaternion.copy(q3(sw[0]));
  const tgt = sim.targetId === "npc" ? fo.pos : data.targets.find(t => t.id === sim.targetId)?.position;
  marker.visible = !!tgt; if (tgt) marker.position.copy(v3([tgt[0], tgt[1], 0.02]));
  for (const [id, m] of Object.entries(interactMeshes)) m.material.color.setHex(sim.opened[id] ? 0xff9933 : 0x22dd88);
  const c = sim.lastCam || { position: [ps.pos[0], ps.pos[1] + 4, 2.5], look_at: [ps.pos[0], ps.pos[1], 1.6], distance: 4, obstructed: false };
  camera.position.copy(v3(c.position)); camera.lookAt(v3(c.look_at));
  const an = sim.player;
  document.getElementById("hud").textContent = [
    `state     ${an.state}${an.prev ? `  (blend from ${an.prev.from} ${(an.blendWeight() * 100).toFixed(0)}%)` : ""}`,
    `gait      ${ps.gait}   speed ${Math.hypot(ps.vel[0], ps.vel[1]).toFixed(2)} m/s   ${ps.grounded ? "grounded" : "airborne"}`,
    `position  ${ps.pos.map(x => x.toFixed(2)).join(", ")}   yaw ${(ps.yaw * 180 / Math.PI).toFixed(0)}°`,
    `camera    ${c.distance.toFixed(2)} m${c.obstructed ? `  obstructed (${c.hit})` : ""}`,
    `target    ${sim.targetId ?? "-"}      npc ${sim.npc.state}, path loops ${sim.flags.npcLoops}`,
    `t = ${sim.time.toFixed(1)} s   events:`, ...sim.eventLog.map(e => `  ${e}`)].join("\n");
  const pe = document.getElementById("prompt");
  pe.style.display = sim.prompt ? "block" : "none"; if (sim.prompt) pe.textContent = `F: ${sim.prompt.prompt}`;
  renderer.render(scene, camera);
}
addEventListener("resize", () => { camera.aspect = innerWidth / innerHeight; camera.updateProjectionMatrix(); renderer.setSize(innerWidth, innerHeight); });

// ---------------------------------------------------------------------------------------------- run modes
if (!SELFTEST) {
  let last = performance.now();
  const loop = (now) => { const dt = Math.min((now - last) / 1000, 0.25); last = now; sim.update(dt, devicePressed()); render(); requestAnimationFrame(loop); };
  requestAnimationFrame(loop);
} else {
  const check = (out, k, ok, v) => { out.checks[k] = { ok: !!ok, value: v }; };
  let rendered = 0;
  const out = runScript(sim, (f) => { if (f % 40 === 0 || f === 719) { render(); rendered++; } });
  const gl = renderer.getContext();
  check(out, "webgl_context", gl && !gl.isContextLost(), renderer.capabilities.isWebGL2 ? "webgl2" : "webgl1");
  let bones = 0, skinnedCount = 0; gltf.scene.traverse(o => { if (o.isSkinnedMesh) { skinnedCount++; bones = o.skeleton.bones.length; } });
  check(out, "gltf_character_loaded", skinnedCount === 1 && bones === rig.names.length && gltf.animations.length === data.clips.length, { skinnedCount, bones, animations: gltf.animations.length });
  { // glTF animation playback (three.js AnimationMixer on the exported samplers) agrees with the Foundry clip sampler
    const probe = SkeletonUtils.clone(gltf.scene), pb = {}; probe.traverse(o => { if (o.isBone) pb[o.name] = o; });
    const mixer = new THREE.AnimationMixer(probe);
    mixer.clipAction(gltf.animations.find(a => a.name === "walk")).play(); mixer.setTime(0.37);
    const ref = C.fillPose(rig, C.sampleClip(clipsByName.walk, 0.37));
    let err = 0; for (const n of rig.names) err = Math.max(err, 1 - Math.abs(q3(ref[n].r).dot(pb[n].quaternion)));
    check(out, "gltf_animation_playback_matches_sampler", err < 1e-6, err);
  }
  { // renderer skinning (three.js SkinnedMesh) equals the Foundry linear-blend-skinning contract for the same pose
    render(); player.root.updateMatrixWorld(true);
    const sk = data.skin_check, ref = C.lbs(rig, sk, player.pose).positions, v = new THREE.Vector3();
    let err = 0;
    sk.indices.forEach((vi, k) => { player.skinned.getVertexPosition(vi, v); const p = fromThree(v); err = Math.max(err, Math.hypot(p[0] - ref[k][0], p[1] - ref[k][1], p[2] - ref[k][2])); });
    check(out, "renderer_skinning_matches_lbs_m", err < 1e-4, err);
  }
  check(out, "frames_rendered", rendered > 0 && renderer.info.render.triangles > 0, [rendered, renderer.info.render.triangles]);
  out.checks.reset_restores_start = checkReset(sim);
  out.pass = Object.values(out.checks).every(c => c.ok);
  document.getElementById("selftest").textContent = JSON.stringify(out);
  document.title = out.pass ? "SELFTEST:PASS" : "SELFTEST:FAIL";
}
