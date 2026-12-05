// Conformance runner: node runtime/threejs/conformance.mjs <case.json> [schemaDir]
// Executes the JavaScript runtime on a case written by tests/test_runtime_integration.py and prints JSON results that
// the Python test compares with the Python reference implementations (tolerances: runtime/threejs/README.md).
import { readFileSync } from "node:fs";
import { join } from "node:path";
import * as R from "./foundry-runtime.mjs";

const c = JSON.parse(readFileSync(process.argv[2], "utf8"));
const schemaDir = process.argv[3];
const out = {};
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
process.stdout.write(JSON.stringify(out));
