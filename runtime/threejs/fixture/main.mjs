// Foundry runtime prototype: drivable vehicle (Foundry vehicle model), chase camera, input map, traffic simulation on
// the lane graph, HUD data binding and reset — all through runtime/threejs/foundry-runtime.mjs. Simple geometry only.
// ?selftest=1 runs a scripted, fixed-frame-time session and writes a JSON verdict to #selftest and document.title.
import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import * as R from "../foundry-runtime.mjs";

const SELFTEST = new URLSearchParams(location.search).has("selftest");
const data = await (await fetch("data/city.json")).json();
const toThree = (x, y, z = 0) => new THREE.Vector3(x, z, -y); // Foundry z-up (x, y) ground -> three.js y-up

// ------------------------------------------------------------------------------------------------- scene
const renderer = new THREE.WebGLRenderer({ antialias: !SELFTEST, preserveDrawingBuffer: SELFTEST });
renderer.setPixelRatio(SELFTEST ? 1 : Math.min(devicePixelRatio, 2));
renderer.setSize(innerWidth, innerHeight);
document.body.appendChild(renderer.domElement);
const scene = new THREE.Scene();
scene.background = new THREE.Color(0x8fb3cf);
scene.fog = new THREE.Fog(0x8fb3cf, 250, 900);
const camera = new THREE.PerspectiveCamera(65, innerWidth / innerHeight, 0.1, 2000);
scene.add(new THREE.HemisphereLight(0xdfefff, 0x404830, 1.6));
const sun = new THREE.DirectionalLight(0xffffff, 1.4); sun.position.set(100, 200, 80); scene.add(sun);
const ground = new THREE.Mesh(new THREE.PlaneGeometry(1400, 1400), new THREE.MeshLambertMaterial({ color: 0x55704a }));
ground.rotation.x = -Math.PI / 2; ground.position.set(150, -0.05, -75); scene.add(ground);

const roadMat = new THREE.MeshLambertMaterial({ color: 0x34383d }), connMat = new THREE.LineBasicMaterial({ color: 0xd9d27a });
function ribbon(points, width, mat, lift = 0.02) {
  const pos = [], idx = [];
  for (let i = 0; i < points.length; i++) {
    const a = points[Math.max(i - 1, 0)], b = points[Math.min(i + 1, points.length - 1)];
    let dx = b[0] - a[0], dy = b[1] - a[1]; const L = Math.hypot(dx, dy) || 1; dx /= L; dy /= L;
    const l = toThree(points[i][0] - dy * width / 2, points[i][1] + dx * width / 2, lift), r = toThree(points[i][0] + dy * width / 2, points[i][1] - dx * width / 2, lift);
    pos.push(l.x, l.y, l.z, r.x, r.y, r.z);
    if (i) { const k = 2 * i; idx.push(k - 2, k - 1, k, k - 1, k + 1, k); }
  }
  const g = new THREE.BufferGeometry(); g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3)); g.setIndex(idx); g.computeVertexNormals();
  return new THREE.Mesh(g, mat);
}
for (const lane of Object.values(data.lane_graph.lanes)) scene.add(ribbon(lane.points, data.lane_graph.lane_width, roadMat));
for (const [id, n] of Object.entries(data.network.nodes)) {
  const deg = data.lane_graph.nodes[id].gate ? 0 : 1;
  if (deg) { const pad = new THREE.Mesh(new THREE.CircleGeometry(data.lane_graph.junction_radius + 4, 24), roadMat); pad.rotation.x = -Math.PI / 2; pad.position.copy(toThree(n[0], n[1], 0.01)); scene.add(pad); }
}
for (const c of Object.values(data.lane_graph.connectors)) scene.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(c.points.map(p => toThree(p[0], p[1], 0.05))), connMat));
const routeLine = new THREE.Line(new THREE.BufferGeometry().setFromPoints(data.player_route.map(p => toThree(p[0], p[1], 0.08))), new THREE.LineBasicMaterial({ color: 0x4fc3ff }));
scene.add(routeLine);

// signal heads: one small sphere per signalised approach, coloured by state
const signalHeads = [];
for (const [node, sp] of Object.entries(data.signals)) {
  for (const lid of data.lane_graph.nodes[node].incoming) {
    const lane = data.lane_graph.lanes[lid], end = lane.points[lane.points.length - 1];
    const m = new THREE.Mesh(new THREE.SphereGeometry(0.7, 12, 8), new THREE.MeshBasicMaterial({ color: 0xff0000 }));
    m.position.copy(toThree(end[0], end[1], 4.0)); scene.add(m); signalHeads.push({ node, edge: lane.edge, mesh: m });
  }
}
const SIGNAL_COLOR = { green: 0x22dd44, yellow: 0xffcc00, red: 0xff2222 };

function carMesh(color, scale = 1) {
  const g = new THREE.Group();
  const body = new THREE.Mesh(new THREE.BoxGeometry(4.4 * scale, 1.0, 1.8), new THREE.MeshLambertMaterial({ color })); body.position.y = 0.75; g.add(body);
  const cab = new THREE.Mesh(new THREE.BoxGeometry(2.2 * scale, 0.6, 1.6), new THREE.MeshLambertMaterial({ color: 0x223344 })); cab.position.set(-0.2, 1.5, 0); g.add(cab);
  const wg = new THREE.CylinderGeometry(0.33, 0.33, 0.25, 14); wg.rotateX(Math.PI / 2);
  const wm = new THREE.MeshLambertMaterial({ color: 0x111111 }), wheels = [];
  for (const [x, z] of [[1.3, 0.85], [1.3, -0.85], [-1.3, 0.85], [-1.3, -0.85]]) { const w = new THREE.Mesh(wg, wm); w.position.set(x * scale, 0.33, z); g.add(w); wheels.push(w); }
  g.userData.wheels = wheels;
  return g;
}

// ------------------------------------------------------------------------------------------- simulation
const vp = R.vehicleParams(data.vehicle_params);
let player, traffic, cam, vStepper, tStepper, simTime, lastDiag, camPos = null;
const playerMesh = carMesh(0xd23a2a); scene.add(playerMesh);
const trafficMeshes = new Map();
function reset() {
  player = R.newVehicleState(data.player_start.x, data.player_start.y, data.player_start.yaw);
  traffic = new R.TrafficSim({ network: data.network, laneGraph: data.lane_graph, signals: data.signals, spawns: data.spawns,
    initialVehicles: data.initial_vehicles, seed: data.seed, dt: data.traffic_dt });
  cam = new R.ChaseCamera(data.camera);
  vStepper = new R.FixedStepper(data.vehicle_dt, 8); tStepper = new R.FixedStepper(data.traffic_dt, 4);
  simTime = 0; lastDiag = { rpm: 0 }; camPos = null;
  for (const m of trafficMeshes.values()) scene.remove(m);
  trafficMeshes.clear();
}
reset();

// input: keyboard + gamepad -> {'device:key': value} -> resolveInput(input map)
const keys = new Set();
const KEYNAME = (e) => e.code.startsWith("Key") ? e.code.slice(3) : e.code;
addEventListener("keydown", e => { keys.add(KEYNAME(e)); if (["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Space"].includes(e.code)) e.preventDefault(); });
addEventListener("keyup", e => keys.delete(KEYNAME(e)));
document.getElementById("reset").addEventListener("click", () => reset());
function devicePressed(scripted) {
  if (scripted) return scripted;
  const p = {}; for (const k of keys) p[`keyboard:${k}`] = 1;
  const gp = (navigator.getGamepads ? navigator.getGamepads() : [])[0];
  if (gp) { p["gamepad:LeftStickX"] = gp.axes[0] || 0; p["gamepad:RightTrigger"] = gp.buttons[7]?.value || 0; p["gamepad:LeftTrigger"] = gp.buttons[6]?.value || 0; p["gamepad:Select"] = gp.buttons[8]?.pressed ? 1 : 0; }
  return p;
}

// HUD
const hudEls = {};
for (const w of data.hud) { const d = document.createElement("div"); d.className = "hud"; d.id = `hud-${w.id}`; document.body.appendChild(d); hudEls[w.id] = d; }
let resetLatch = false;

function update(frameDt, scripted = null) {
  const actions = R.resolveInput(data.input_map, "driving", devicePressed(scripted));
  if (actions.reset && !resetLatch) { reset(); resetLatch = true; } else if (!actions.reset) resetLatch = false;
  vStepper.advance(frameDt, dt => { lastDiag = R.vehicleStep(vp, player, actions.throttle, actions.brake, actions.steer, vp.mu, dt); });
  tStepper.advance(frameDt, () => traffic.step());
  simTime += frameDt;
  camPos = cam.update([player.x, player.y, 0], player.yaw, frameDt);
  return actions;
}

function render(frameDt) {
  playerMesh.position.copy(toThree(player.x, player.y, 0));
  playerMesh.rotation.y = player.yaw;
  for (const w of playerMesh.userData.wheels) w.rotation.z -= player.vx * frameDt / 0.33;
  const live = new Set();
  let nearest = Infinity;
  for (const o of traffic.v) {
    live.add(o.id);
    let m = trafficMeshes.get(o.id);
    if (!m) { m = carMesh(new THREE.Color().setHSL((o.id * 0.137) % 1, 0.55, 0.5).getHex()); trafficMeshes.set(o.id, m); scene.add(m); }
    const [x, y] = R.pointAt(traffic.seg[o.path[o.k]].points, o.s);
    m.position.copy(toThree(x, y, 0)); m.rotation.y = traffic.heading(o);
    nearest = Math.min(nearest, Math.hypot(x - player.x, y - player.y));
  }
  for (const [id, m] of trafficMeshes) if (!live.has(id)) { scene.remove(m); trafficMeshes.delete(id); }
  const sig = R.signalStates(data.signals, traffic.stepI * traffic.dt);
  for (const h of signalHeads) h.mesh.material.color.setHex(SIGNAL_COLOR[sig[h.node][h.edge] || "red"]);
  const c = camPos || [player.x - 7, player.y, 3];
  camera.position.copy(toThree(c[0], c[1], c[2])); camera.lookAt(toThree(player.x, player.y, 1.2));
  const prog = R.routeProgress(data.player_route, [player.x, player.y], 15);
  const rep = traffic.report();
  const bound = R.hudBind(data.hud, { vehicle: { speed_kph: Math.hypot(player.vx, player.vy) * 3.6, gear: player.gear, rpm: lastDiag.rpm || 0 },
    sim: { time_s: simTime }, traffic: { active: rep.active, collisions: rep.collisions }, player: { nearest_traffic_m: Number.isFinite(nearest) ? nearest : 0, route_remaining_m: prog.remaining } },
    [innerWidth, innerHeight]);
  for (const [id, w] of Object.entries(bound.widgets)) {
    const el = hudEls[id], [x0, y0, x1, y1] = w.rect;
    Object.assign(el.style, { left: `${x0}px`, top: `${y0}px`, width: `${x1 - x0}px`, height: `${y1 - y0}px` }); el.textContent = w.text ?? "—";
  }
  renderer.render(scene, camera);
  return { nearest, prog, bound };
}

addEventListener("resize", () => { camera.aspect = innerWidth / innerHeight; camera.updateProjectionMatrix(); renderer.setSize(innerWidth, innerHeight); });

// ---------------------------------------------------------------------------------------------- run modes
if (!SELFTEST) {
  let last = performance.now();
  const loop = (now) => { const dt = Math.min((now - last) / 1000, 0.25); last = now; update(dt); render(dt); requestAnimationFrame(loop); };
  requestAnimationFrame(loop);
} else {
  const out = { checks: {}, metrics: {} };
  const check = (k, ok, v) => { out.checks[k] = { ok: !!ok, value: v }; };
  const gl = renderer.getContext();
  check("webgl_context", gl && !gl.isContextLost(), renderer.capabilities.isWebGL2 ? "webgl2" : "webgl1");
  const FR = 1 / 60, script = (f) => f < 360 ? { "keyboard:W": 1 } : f < 450 ? { "keyboard:W": 1, "keyboard:D": 1 } : f < 570 ? { "keyboard:S": 1 } : {};
  const start = { x: player.x, y: player.y };
  let vMax = 0, vBrakeStart = 0, vBrakeEnd = 0, yawAtTurn0 = 0, yawAtTurn1 = 0, camMin = Infinity, camMax = 0, finite = true, trafficMax = 0, rendered = 0;
  for (let f = 0; f < 660; f++) {
    update(FR, script(f));
    const v = Math.hypot(player.vx, player.vy); vMax = Math.max(vMax, v);
    if (f === 360) yawAtTurn0 = player.yaw; if (f === 449) yawAtTurn1 = player.yaw;
    if (f === 450) vBrakeStart = v; if (f === 569) vBrakeEnd = v;
    trafficMax = Math.max(trafficMax, traffic.v.length);
    finite = finite && R.STATE_KEYS.every(k => Number.isFinite(player[k]));
    if (f % 30 === 0 || f === 659) { render(FR); rendered++; const cd = camera.position.distanceTo(toThree(player.x, player.y, 0)); if (f > 30) { camMin = Math.min(camMin, cd); camMax = Math.max(camMax, cd); } }
  }
  const moved = Math.hypot(player.x - start.x, player.y - start.y), rep = traffic.report();
  check("player_moved_m", moved > 60, moved);
  check("player_top_speed_kph", vMax * 3.6 > 60, vMax * 3.6);
  check("steering_changes_yaw_rad", Math.abs(yawAtTurn1 - yawAtTurn0) > 0.1, yawAtTurn1 - yawAtTurn0);
  check("braking_reduces_speed", vBrakeEnd < vBrakeStart * 0.5, [vBrakeStart, vBrakeEnd]);
  check("state_finite", finite, finite);
  check("chase_camera_distance_m", camMin > 3 && camMax < 20, [camMin, camMax]);
  check("traffic_vehicles_simulated", trafficMax >= 4, trafficMax);
  check("traffic_no_collisions", rep.collisions === 0 && rep.junction_conflicts === 0, [rep.collisions, rep.junction_conflicts]);
  check("frames_rendered", rendered > 0 && renderer.info.render.triangles > 0, [rendered, renderer.info.render.triangles]);
  const hudText = document.getElementById("hud-speed").textContent;
  check("hud_bound", /km\/h$/.test(hudText), hudText);
  update(FR, { "keyboard:R": 1 }); update(FR, {});
  check("reset_restores_start", Math.hypot(player.x - start.x, player.y - start.y) < 1.0 && traffic.stepI <= 1, [player.x, player.y, traffic.stepI]);
  try {
    const gltf = await new GLTFLoader().loadAsync("data/humanoid_skin.gltf");
    let bones = 0, skinned = 0; gltf.scene.traverse(o => { if (o.isSkinnedMesh) { skinned++; bones = o.skeleton.bones.length; } });
    check("gltf_skin_loaded_bones", skinned === 1 && bones === 20 && gltf.animations.length === 1, { skinned, bones, animations: gltf.animations.length });
  } catch (e) { check("gltf_skin_loaded_bones", false, String(e)); }
  out.metrics = { traffic: rep, player: { x: player.x, y: player.y } };
  out.pass = Object.values(out.checks).every(c => c.ok);
  document.getElementById("selftest").textContent = JSON.stringify(out);
  document.title = out.pass ? "SELFTEST:PASS" : "SELFTEST:FAIL";
}
