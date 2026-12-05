// Conformance runner: node runtime/threejs/conformance.mjs <case.json> [schemaDir]
// Executes the JavaScript runtime on a case written by tests/test_runtime_integration.py and prints JSON results that
// the Python test compares with the Python reference implementations (tolerances: runtime/threejs/README.md).
import { readFileSync } from "node:fs";
import { join } from "node:path";
import * as R from "./foundry-runtime.mjs";
import * as C from "./foundry-character.mjs";

const c = JSON.parse(readFileSync(process.argv[2], "utf8"));
const schemaDir = process.argv[3];
const out = {};
const r9 = (x) => Math.round(x * 1e9) / 1e9;  // the Python trace rounds phase / blend to 9 digits
const guard = (k, f) => { try { out[k] = f(); } catch (e) { out[k] = { error: e.detail || { code: "E_JS", message: String(e && e.stack || e) } }; } };

if (c.nav) guard("nav", () => R.gridPath(c.nav.grid, c.nav.start, c.nav.goal, c.nav.diagonal ?? true));
if (c.nav_unreachable) guard("nav_unreachable", () => R.gridPath(c.nav_unreachable.grid, c.nav_unreachable.start, c.nav_unreachable.goal));
if (c.route) guard("route", () => R.roadRoute(c.route.network, c.route.start, c.route.goal, c.route.metric || "distance", c.route.avoid_edges || []));
if (c.progress) guard("progress", () => R.routeProgress(c.progress.points, c.progress.position));
if (c.vehicle) guard("vehicle", () => R.vehicleSimulate(c.vehicle.params, c.vehicle.segments, c.vehicle.dt, null, c.vehicle.sample_every || 0));
if (c.vehicle_resume) guard("vehicle_resume", () => {
  const a = R.vehicleSimulate(c.vehicle_resume.params, c.vehicle_resume.segments_a, c.vehicle_resume.dt);
  const s = R.deserializeVehicleState(R.serializeVehicleState(a.state));
  return R.vehicleSimulate(c.vehicle_resume.params, c.vehicle_resume.segments_b, c.vehicle_resume.dt, s);
});
if (c.traffic) guard("traffic", () => {
  const t = c.traffic;
  const sim = new R.TrafficSim({ network: t.network, laneGraph: t.lane_graph, signals: t.signals, spawns: t.spawns, initialVehicles: t.initial_vehicles, seed: t.seed, dt: t.dt });
  for (let i = 0; i < t.steps; i++) sim.step();
  return { metrics: sim.report(), vehicles: sim.vehicles() };
});
if (c.camera) guard("camera", () => R.chaseCamera(c.camera.path, c.camera.dt, c.camera.distance, c.camera.height, c.camera.stiffness));
if (c.input) guard("input", () => c.input.pressed_list.map(p => R.resolveInput(c.input.input_map, c.input.context, p)));
if (c.ecs) guard("ecs", () => R.ecsSimulate(c.ecs.entities, c.ecs.systems, c.ecs.steps, c.ecs.dt));
if (c.save) guard("save", () => R.saveRoundtrip(c.save.state, c.save.version, c.save.required, c.save.migrations, c.save.legacy));
if (c.hud) guard("hud", () => R.hudBind(c.hud.widgets, c.hud.data, c.hud.resolution));
if (c.fixed) guard("fixed", () => R.fixedSteps(c.fixed.frame_dts, c.fixed.dt, c.fixed.max_substeps));
if (c.schema && schemaDir) guard("schema", () => c.schema.map(s => {
  const doc = JSON.parse(readFileSync(join(schemaDir, `${s.name}.schema.json`), "utf8"));
  const r = R.validateSchema(doc, s.data, s.fragment || "");
  return { valid: r.valid, errors: r.errors.map(e => [e.path, e.code]).sort() };
}));
if (c.character) guard("character", () => {
  const k = c.character, rig = new C.Rig(k.skeleton), short = new C.Rig(k.short), r = {};
  r.fk = rig.fk(k.pose).map(g => [g[0], g[1]]);
  r.skin = C.lbs(rig, k.mesh, k.pose).positions;
  r.constraints = C.applyConstraints(rig, k.bad_pose);
  r.ik = k.ik.map(t => { const o = C.limbIK(rig, {}, t.upper, t.mid, t.end, t.target, t.pole); return { pose: o.pose, reachable: o.reachable, reached: o.reached, error_m: o.error_m, end_position: o.end_position }; });
  const f = C.fabrikChain(k.fabrik.points, k.fabrik.target, 32, 1e-5, k.fabrik.max_angle_deg);
  r.fabrik = { positions: f.positions, iterations: f.iterations, error_m: f.error_m };
  const fp = C.footPlacement(rig, {}, k.foot.terrain, k.foot.legs);
  r.foot = { pose: fp.pose, pelvis_drop_m: fp.pelvis_drop_m, feet: fp.feet };
  const clips = Object.fromEntries(k.clips.map(x => [x.name, x]));
  r.sample = k.sample.times.map(t => C.fillPose(rig, C.sampleClip(clips[k.sample.clip], t)));
  const walk = C.fillPose(rig, C.sampleClip(clips.walk, 0.3)), run = C.fillPose(rig, C.sampleClip(clips.run, 0.3)), idle = C.fillPose(rig, C.sampleClip(clips.idle, 0.7));
  let b = C.blendPoses([walk, run], [0.35, 0.65]);
  b = C.applyLayer(b, idle, 0.6, C.maskJoints(rig, "upper_body"), "override");
  r.blend = C.applyLayer(b, C.additiveDelta(run, walk), 0.5, C.maskJoints(rig, "lower_body"), "additive");
  const a = C.runAnimator(rig, k.clips, k.graph, k.timeline, k.dt);
  r.animator = { states: a.trace.map(t => t.state), events: a.trace.map(t => t.events), phases: a.trace.map(t => r9(t.phase)), blends: a.trace.map(t => r9(t.blend)), root_motion: a.root_motion, final_pose: a.final_pose };
  r.retarget = C.retargetPose(rig, short, k.mapping, k.pose);
  const sim = C.simulateController({}, k.controller.inputs, k.controller.terrain, k.controller.dt);
  r.controller = { rows: sim.rows, events: sim.events.map(e => [e.tick, e.event]) };
  const cfg = { ...C.CAMERA_DEFAULTS }, cs = { ...k.camera.initial };
  r.camera = k.camera.targets.map((t, i) => { const o = C.orbitCameraStep(cfg, cs, t, k.camera.looks[i], k.camera.terrain, k.camera.dt); return { position: o.position, distance: o.distance, obstructed: o.obstructed, hit: o.hit }; });
  r.targets = C.selectTargets(k.targets.origin, k.targets.yaw, k.targets.candidates, 15.0, 90.0, k.targets.terrain);
  r.interact = C.interaction(k.interact.origin, k.interact.yaw, k.interact.items, k.interact.terrain);
  return r;
});
process.stdout.write(JSON.stringify(out));
