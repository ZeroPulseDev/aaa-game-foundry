// AAA Game Foundry — JavaScript runtime adapter (ES module, no dependencies; Node >= 18 and modern browsers).
//
// Implements the engine-neutral Foundry contracts whose Python reference implementations live in
// foundry/production/*.py. Operation order mirrors the Python code so results agree to the tolerances documented in
// runtime/threejs/README.md (most paths are bit-identical; transcendental functions may differ by ~1 ulp).
// Data shapes follow foundry/schemas/departments/*.schema.json (validated with the same schema subset below).

export class FoundryError extends Error {
  constructor(code, message, hint = "") { super(`${code}: ${message}`); this.code = code; this.detail = { code, message, hint }; }
}

// ------------------------------------------------------------------------------------------------ utilities
export class Mulberry32 {
  constructor(seed) { this.a = seed >>> 0; }
  next() {
    this.a = (this.a + 0x6D2B79F5) >>> 0;
    let t = this.a;
    t = Math.imul(t ^ (t >>> 15), t | 1) >>> 0;
    t = (t ^ ((t + (Math.imul(t ^ (t >>> 7), t | 61) >>> 0)) >>> 0)) >>> 0;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  }
}

class Heap { // binary min-heap on lexicographically compared key arrays
  constructor() { this.a = []; }
  static less(x, y) { for (let i = 0; i < x.length; i++) { if (x[i] < y[i]) return true; if (x[i] > y[i]) return false; } return false; }
  push(v) { const a = this.a; a.push(v); let i = a.length - 1; while (i > 0) { const p = (i - 1) >> 1; if (Heap.less(a[i], a[p])) { [a[i], a[p]] = [a[p], a[i]]; i = p; } else break; } }
  pop() {
    const a = this.a, top = a[0], last = a.pop();
    if (a.length) { a[0] = last; let i = 0; for (;;) { const l = 2 * i + 1, r = l + 1; let m = i;
      if (l < a.length && Heap.less(a[l], a[m])) m = l; if (r < a.length && Heap.less(a[r], a[m])) m = r;
      if (m === i) break; [a[i], a[m]] = [a[m], a[i]]; i = m; } }
    return top;
  }
  get size() { return this.a.length; }
}

const dist3 = (a, b) => { const dx = b[0] - a[0], dy = b[1] - a[1], dz = b[2] - a[2]; return Math.sqrt(dx * dx + dy * dy + dz * dz); };
export function polylineLength(P) { let t = 0; for (let i = 0; i + 1 < P.length; i++) t += dist3(P[i], P[i + 1]); return t; }
export function pointAt(P, s) {
  let acc = 0;
  for (let i = 0; i + 1 < P.length; i++) {
    const a = P[i], b = P[i + 1], L = dist3(a, b);
    if (acc + L >= s && L > 0) { const t = (s - acc) / L; return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t]; }
    acc += L;
  }
  return P[P.length - 1].slice();
}

// --------------------------------------------------------------------------------------------- navigation
const SQRT2 = Math.sqrt(2.0);
const DEFAULT_LEGEND = { "#": null, ".": 1.0, "~": 3.0, ",": 1.5, "=": 1.0 };
const ORTHO = [[1, 0], [-1, 0], [0, 1], [0, -1]], DIAG = [[1, 1], [1, -1], [-1, 1], [-1, -1]];

export function parseGrid(grid, legend = null) {
  const lg = Object.assign({}, DEFAULT_LEGEND, legend || {});
  const rows = grid.map(r => typeof r === "string"
    ? [...r].map(ch => { if (!(ch in lg)) throw new FoundryError("E_SCHEMA", `grid character ${ch} not in legend`, "add it to legend"); return lg[ch] === null ? null : lg[ch]; })
    : r.map(c => (c === null || c <= 0) ? null : c));
  const w = rows[0].length;
  if (rows.some(r => r.length !== w)) throw new FoundryError("E_SCHEMA", "grid rows differ in length", "pad every row to the same width");
  return { rows, w, h: rows.length };
}

function checkCell(c, g, what) {
  const [x, y] = c;
  if (!(x >= 0 && x < g.w && y >= 0 && y < g.h)) throw new FoundryError("E_BOUNDS", `${what} [${x}, ${y}] outside the grid`, "use [column, row] inside the grid");
  if (g.rows[y][x] === null) throw new FoundryError("E_BLOCKED_ENDPOINT", `${what} [${x}, ${y}] is an obstacle`, "move it to a traversable cell");
  return [x, y];
}

function* neighbors(g, x, y, diagonal) {
  for (const [dx, dy] of ORTHO) { const nx = x + dx, ny = y + dy; if (nx >= 0 && nx < g.w && ny >= 0 && ny < g.h && g.rows[ny][nx] !== null) yield [nx, ny, 1.0]; }
  if (diagonal) for (const [dx, dy] of DIAG) { const nx = x + dx, ny = y + dy;
    if (nx >= 0 && nx < g.w && ny >= 0 && ny < g.h && g.rows[ny][nx] !== null && g.rows[y][nx] !== null && g.rows[ny][x] !== null) yield [nx, ny, SQRT2]; }
}

function heur(x, y, gx, gy, diagonal, cmin) {
  const dx = Math.abs(x - gx), dy = Math.abs(y - gy);
  return diagonal ? ((dx + dy) + (SQRT2 - 2.0) * Math.min(dx, dy)) * cmin : (dx + dy) * cmin;
}

export function gridPath(grid, start, goal, diagonal = true, legend = null) {
  const g = parseGrid(grid, legend);
  const [sx, sy] = checkCell(start, g, "start"), [gx, gy] = checkCell(goal, g, "goal");
  let cmin = Infinity; for (const r of g.rows) for (const c of r) if (c !== null && c < cmin) cmin = c;
  const key = (x, y) => y * g.w + x;
  const G = new Map([[key(sx, sy), 0.0]]), parent = new Map(), closed = new Set();
  const pq = new Heap(); const h0 = heur(sx, sy, gx, gy, diagonal, cmin); pq.push([h0, h0, sy, sx]);
  let expanded = 0;
  while (pq.size) {
    const [, , y, x] = pq.pop(); const k = key(x, y);
    if (closed.has(k)) continue;
    closed.add(k); expanded++;
    if (x === gx && y === gy) {
      const path = [[x, y]]; let c = k;
      while (parent.has(c)) { c = parent.get(c); path.push([c % g.w, Math.floor(c / g.w)]); }
      path.reverse();
      let length = 0; for (let i = 0; i + 1 < path.length; i++) length += (path[i][0] !== path[i + 1][0] && path[i][1] !== path[i + 1][1]) ? SQRT2 : 1.0;
      return { path, cost: G.get(k), length, expanded };
    }
    const gc = G.get(k);
    for (const [nx, ny, step] of neighbors(g, x, y, diagonal)) {
      const nk = key(nx, ny); if (closed.has(nk)) continue;
      const ng = gc + step * g.rows[ny][nx];
      if (ng < (G.has(nk) ? G.get(nk) : Infinity)) { G.set(nk, ng); parent.set(nk, k); const nh = heur(nx, ny, gx, gy, diagonal, cmin); pq.push([ng + nh, nh, ny, nx]); }
    }
  }
  throw new FoundryError("E_UNREACHABLE", `goal [${gx}, ${gy}] is not reachable from [${sx}, ${sy}] (${closed.size} cells reachable)`,
    "remove obstacles between start and goal, enable diagonal moves, or choose a goal in the reachable region");
}

function edgePoly(net, e) { const N = net.nodes; return [N[e.a].map(Number), ...(e.points || []).map(p => p.map(Number)), N[e.b].map(Number)]; }

export function arcs(net) {
  const out = [];
  for (const e of net.edges) {
    const L = polylineLength(edgePoly(net, e)), v = (e.speed_kph ?? 50.0) / 3.6, d = e.direction || "both";
    if (d === "both" || d === "forward") out.push([e.a, e.b, e.id, "f", L, v, e.lanes_forward ?? e.lanes ?? 1]);
    if (d === "both" || d === "reverse") out.push([e.b, e.a, e.id, "r", L, v, e.lanes_reverse ?? e.lanes ?? 1]);
  }
  return out;
}

export function roadRoute(net, start, goal, metric = "distance", avoidEdges = []) {
  if (!(start in net.nodes) || !(goal in net.nodes)) throw new FoundryError("E_NODE", `unknown start or goal node (${start}, ${goal})`, "use node ids from network.nodes");
  const avoid = new Set(avoidEdges), adj = {};
  for (const [a, b, eid, d, L, v, n] of arcs(net)) { if (avoid.has(eid) || n < 1) continue; (adj[a] ||= []).push([b, eid, d, L, metric === "time" ? L / v : L, v]); }
  const dist = new Map([[start, 0.0]]), prev = new Map(), pq = new Heap(); pq.push([0.0, start]);
  while (pq.size) {
    const [c, u] = pq.pop(); if (c > dist.get(u)) continue; if (u === goal) break;
    for (const [b, eid, d, L, w, v] of adj[u] || []) { const nc = c + w; if (nc < (dist.has(b) ? dist.get(b) : Infinity)) { dist.set(b, nc); prev.set(b, [u, eid, d, L, v]); pq.push([nc, b]); } }
  }
  if (!dist.has(goal)) throw new FoundryError("E_UNREACHABLE", `node ${goal} is not reachable from ${start} along directed roads`, "check one-way directions, closed edges and lane counts");
  const nodes = [goal], edges = []; let length = 0, time = 0, u = goal;
  while (u !== start) { const [p, eid, d, L, v] = prev.get(u); edges.push({ id: eid, dir: d }); length += L; time += L / v; nodes.push(p); u = p; }
  nodes.reverse(); edges.reverse();
  return { nodes, edges, length_m: length, time_s: time, cost: dist.get(goal) };
}

export function routeProgress(points, position, offRouteM = 5.0) {
  let best = null, acc = 0; const px = position[0], py = position[1];
  for (let i = 0; i + 1 < points.length; i++) {
    const a = points[i], b = points[i + 1], dx = b[0] - a[0], dy = b[1] - a[1], L2 = dx * dx + dy * dy, L = Math.sqrt(L2);
    const t = L2 === 0 ? 0 : Math.max(0, Math.min(1, ((px - a[0]) * dx + (py - a[1]) * dy) / L2));
    const qx = a[0] + dx * t, qy = a[1] + dy * t, d = Math.sqrt((px - qx) * (px - qx) + (py - qy) * (py - qy));
    const lat = L === 0 ? 0 : (dx * (py - a[1]) - dy * (px - a[0])) / L;
    if (best === null || d < best[0] - 1e-12) best = [d, acc + t * L, i, lat];
    acc += L;
  }
  const [d, s, i, lat] = best;
  return { s, total: acc, remaining: acc - s, fraction: acc ? s / acc : 1, segment: i, lateral_m: lat, distance_m: d, off_route: d > offRouteM };
}

// ------------------------------------------------------------------------------------------ vehicle dynamics
export const G = 9.81;
export const VEHICLE_DEFAULTS = { mass_kg: 1400.0, wheelbase_m: 2.6, cg_to_front_m: 1.15, yaw_inertia_kgm2: 2200.0, max_steer_deg: 32.0, steer_rate_deg_s: 360.0,
  steer_speed_reduction: 0.0, cornering_stiffness_front: 80000.0, cornering_stiffness_rear: 90000.0, mu: 1.0, cda_m2: 0.68, air_density: 1.225,
  rolling_resistance: 0.012, wheel_radius_m: 0.33, max_torque_nm: 400.0, max_power_kw: 220.0, gear_ratios: [3.5, 2.3, 1.6, 1.25, 1.0, 0.82], final_drive: 3.7,
  drivetrain_efficiency: 0.9, shift_rpm: 6500.0, drive: "rwd", awd_front_share: 0.4, max_brake_decel_g: 1.2, brake_bias_front: 0.65, kinematic_blend_mps: [1.5, 3.0],
  traction_control: 0.8, abs_fraction: 0.9, steer_grip_assist: 0.0 };
export const STATE_KEYS = ["x", "y", "yaw", "vx", "vy", "yaw_rate", "steer", "gear", "t", "odometer"];
export const vehicleParams = (p) => Object.assign({}, VEHICLE_DEFAULTS, p || {});
export const newVehicleState = (x = 0, y = 0, yaw = 0, vx = 0) => ({ x, y, yaw, vx, vy: 0, yaw_rate: 0, steer: 0, gear: 1, t: 0, odometer: 0 });
const clamp = (v, lo, hi) => Math.min(Math.max(v, lo), hi);

export function vehicleStep(p, s, throttle, brake, steer, mu, dt) {
  const m = p.mass_kg, L = p.wheelbase_m, a = p.cg_to_front_m, b = L - a;
  throttle = clamp(throttle, 0, 1); brake = clamp(brake, 0, 1); steer = clamp(steer, -1, 1);
  let vx = s.vx, vy = s.vy, r = s.yaw_rate;
  let target = -steer * p.max_steer_deg * Math.PI / 180.0 / (1.0 + p.steer_speed_reduction * vx); // input +1 = right
  if (p.steer_grip_assist > 0.0 && vx > 1.0) { const lim = Math.atan(L * p.steer_grip_assist * mu * G / (vx * vx)); target = Math.max(-lim, Math.min(lim, target)); }
  const dmax = p.steer_rate_deg_s * Math.PI / 180.0 * dt;
  const d = s.steer + clamp(target - s.steer, -dmax, dmax);
  const fzf = m * G * b / L, fzr = m * G * a / L;
  const wheelRpm = vx / p.wheel_radius_m * 60.0 / (2.0 * Math.PI), ratios = p.gear_ratios;
  let gear = ratios.length;
  for (let i = 0; i < ratios.length; i++) if (wheelRpm * ratios[i] * p.final_drive <= p.shift_rpm) { gear = i + 1; break; }
  const rpm = wheelRpm * ratios[gear - 1] * p.final_drive;
  let fdrive = 0.0;
  if (rpm <= p.shift_rpm * 1.02) {
    const fTorque = p.max_torque_nm * ratios[gear - 1] * p.final_drive * p.drivetrain_efficiency / p.wheel_radius_m;
    const fPower = p.max_power_kw * 1000.0 * p.drivetrain_efficiency / Math.max(vx, 0.5);
    fdrive = throttle * Math.min(fTorque, fPower);
  }
  let dr, df;
  if (p.drive === "rwd") { dr = fdrive; df = 0.0; } else if (p.drive === "fwd") { dr = 0.0; df = fdrive; } else { df = fdrive * p.awd_front_share; dr = fdrive - df; }
  const fb = vx > 0.0 ? brake * m * G * p.max_brake_decel_g : 0.0;
  const tc = p.traction_control, ab = p.abs_fraction;
  let fxf = Math.min(df, tc * mu * fzf) - Math.min(fb * p.brake_bias_front, ab * mu * fzf);
  let fxr = Math.min(dr, tc * mu * fzr) - Math.min(fb * (1.0 - p.brake_bias_front), ab * mu * fzr);
  fxf = Math.max(-mu * fzf, Math.min(mu * fzf, fxf)); fxr = Math.max(-mu * fzr, Math.min(mu * fzr, fxr));
  const vxe = Math.max(vx, 0.5);
  const af = d - Math.atan2(vy + a * r, vxe), ar = -Math.atan2(vy - b * r, vxe);
  const fyfMax = Math.sqrt(Math.max(0.0, (mu * fzf) * (mu * fzf) - fxf * fxf)), fyrMax = Math.sqrt(Math.max(0.0, (mu * fzr) * (mu * fzr) - fxr * fxr));
  const fyf = Math.max(-fyfMax, Math.min(fyfMax, p.cornering_stiffness_front * af)), fyr = Math.max(-fyrMax, Math.min(fyrMax, p.cornering_stiffness_rear * ar));
  const fdrag = 0.5 * p.air_density * p.cda_m2 * vx * Math.abs(vx), froll = vx > 0.0 ? p.rolling_resistance * m * G : 0.0;
  const cd = Math.cos(d), sd = Math.sin(d);
  const ax = (fxr + fxf * cd - fyf * sd - fdrag - froll) / m + vy * r;
  const ay = (fyr + fyf * cd + fxf * sd) / m - vx * r;
  const rdot = (a * (fyf * cd + fxf * sd) - b * fyr) / p.yaw_inertia_kgm2;
  vx = vx + ax * dt; vy = vy + ay * dt; r = r + rdot * dt;
  if (vx < 0.0) vx = 0.0;
  const [lo, hi] = p.kinematic_blend_mps, w = clamp((vx - lo) / (hi - lo), 0.0, 1.0), rk = vx * Math.tan(d) / L;
  vy = w * vy + (1.0 - w) * b * rk; r = w * r + (1.0 - w) * rk;
  const yaw = s.yaw + r * dt, cy = Math.cos(yaw), sy = Math.sin(yaw);
  s.x += (vx * cy - vy * sy) * dt; s.y += (vx * sy + vy * cy) * dt;
  s.yaw = yaw; s.vx = vx; s.vy = vy; s.yaw_rate = r; s.steer = d; s.gear = gear; s.t += dt; s.odometer += Math.sqrt(vx * vx + vy * vy) * dt;
  return { a_lat: (fyr + fyf * cd + fxf * sd) / m, rpm };
}

const roundHalfEven = (x) => { const f = Math.floor(x), r = x - f; return r > 0.5 ? f + 1 : r < 0.5 ? f : (f % 2 === 0 ? f : f + 1); }; // as Python round()
export function expandSegments(segments, dt) {
  const out = [];
  for (const sg of segments) { const n = roundHalfEven(sg.duration_s / dt); for (let i = 0; i < n; i++) out.push([sg.throttle ?? 0, sg.brake ?? 0, sg.steer ?? 0, sg.mu ?? null]); }
  return out;
}

export function vehicleSimulate(params, segments, dt = 1 / 120, state = null, sampleEvery = 0) {
  const p = vehicleParams(params), s = state ? Object.assign({}, state) : newVehicleState(), samples = [];
  expandSegments(segments, dt).forEach(([th, br, st, mu], i) => {
    vehicleStep(p, s, th, br, st, mu === null ? p.mu : mu, dt);
    if (sampleEvery && (i + 1) % sampleEvery === 0) samples.push([s.t, s.x, s.y, s.yaw, s.vx, s.vy, s.yaw_rate, s.steer, s.gear]);
  });
  return { state: s, samples };
}
export const serializeVehicleState = (s) => JSON.stringify({ schema: "aaa-foundry/vehicle-state/1", state: Object.fromEntries(STATE_KEYS.map(k => [k, s[k]])) });
export function deserializeVehicleState(blob) {
  const d = JSON.parse(blob);
  if (d.schema !== "aaa-foundry/vehicle-state/1") throw new FoundryError("E_SCHEMA", `unsupported vehicle state schema ${d.schema}`, "serialise with schema aaa-foundry/vehicle-state/1");
  return d.state;
}

// --------------------------------------------------------------------------------------------------- traffic
export const IDM_DEFAULTS = { a: 1.4, b: 2.5, T: 1.3, s0: 2.0, length: 4.5, b_max: 9.0 };

export function signalStates(signals, t) {
  const out = {};
  for (const node of Object.keys(signals).sort()) {
    const sp = signals[node], y = sp.yellow_s ?? 3.0; let cycle = 0.0;
    for (const ph of sp.phases) cycle += ph.duration_s + y;
    let tt = (t + (sp.offset_s ?? 0.0)) % cycle; const st = {};
    for (const ph of sp.phases) for (const e of ph.green) if (!(e in st)) st[e] = "red";
    for (const ph of sp.phases) {
      const d = ph.duration_s;
      if (tt < d) { for (const e of ph.green) st[e] = "green"; break; }
      if (tt < d + y) { for (const e of ph.green) st[e] = "yellow"; break; }
      tt -= d + y;
    }
    out[node] = st;
  }
  return out;
}

function idm(p, v, v0, gap, vl) {
  const sStar = p.s0 + Math.max(0.0, v * p.T + v * (v - vl) / (2.0 * Math.sqrt(p.a * p.b)));
  const r = v / v0, g = Math.max(gap, 0.1);
  return p.a * (1.0 - r * r * r * r - (sStar / g) * (sStar / g));
}

export class TrafficSim {
  // laneGraph: output of nav.lane_graph (Python authoring) — the runtime consumes it, it does not rebuild it.
  constructor({ network, laneGraph, signals = {}, spawns = [], initialVehicles = [], seed = 1, dt = 0.05, driver = null, maxVehicles = 40, lookaheadM = 120.0, ttcRiskS = 1.5 }) {
    Object.assign(this, { net: network, lg: laneGraph, sig: signals, dt, spawns, maxv: maxVehicles, look: lookaheadM, ttcRisk: ttcRiskS });
    this.seg = Object.assign({}, laneGraph.lanes, laneGraph.connectors);
    this.p = Object.assign({}, IDM_DEFAULTS, driver || {});
    this.rng = new Mulberry32(seed);
    this.gates = Object.keys(laneGraph.nodes).filter(k => laneGraph.nodes[k].gate).sort();
    for (const s of spawns) if (!this.gates.includes(s.node)) throw new FoundryError("E_SPAWN", `spawn node ${s.node} is not a gate`, "spawn at a degree-1 node");
    this.v = []; this.nextId = 1; this.stepI = 0; this.res = new Map();
    this.m = { spawned: 0, despawned: 0, spawn_blocked: 0, unroutable: 0, collisions: 0, junction_conflicts: 0, risk_vehicle_steps: 0, red_entries: 0,
      stop_line_overruns: 0, min_gap_m: null, min_ttc_s: null, max_speed_ratio: 0.0, speed_sum: 0.0, speed_samples: 0 };
    for (const iv of initialVehicles) this._spawn(iv.origin, iv.destination, iv.lane_index ?? 0, iv.factor ?? 1.0, iv.s ?? 0.0, iv.v ?? 0.0);
  }
  _plan(origin, dest, lanePref) {
    const r = roadRoute(this.net, origin, dest), path = []; let prev = null;
    for (const ed of r.edges) {
      let n = null; for (const L of Object.values(this.lg.lanes)) if (L.edge === ed.id && L.dir === ed.dir) { n = L.lanes; break; }
      const lid = `${ed.id}:${ed.dir}:${Math.min(lanePref, n - 1)}`;
      if (prev !== null) { const cid = `${this.seg[prev].to_node}|${prev}>${lid}`; if (!(cid in this.seg)) throw new FoundryError("E_ROUTE", `no junction connector ${cid}`, "routes must not U-turn"); path.push(cid); }
      path.push(lid); prev = lid;
    }
    return path;
  }
  _spawn(origin, dest, laneIndex, factor, s = 0.0, v = null) {
    let path; try { path = this._plan(origin, dest, laneIndex); } catch (e) { this.m.unroutable++; return null; }
    const seg0 = path[0];
    for (const o of this.v) if (o.path[o.k] === seg0 && Math.abs(o.s - s) < 25.0) { this.m.spawn_blocked++; return null; }
    const v0 = this.seg[seg0].speed_mps * factor;
    const veh = { id: this.nextId++, origin, dest, path, k: 0, s, v: v === null ? 0.5 * v0 : v, factor, reserved: null };
    this.v.push(veh); this.m.spawned++; return veh;
  }
  _occupancy() {
    const occ = new Map();
    for (const o of this.v) { const k = o.path[o.k]; if (!occ.has(k)) occ.set(k, []); occ.get(k).push([o.s, o.id]); }
    for (const l of occ.values()) l.sort((x, y) => (x[0] - y[0]) || (x[1] - y[1]));
    return occ;
  }
  _leader(veh, occ, by) {
    let base = -veh.s;
    for (let j = veh.k; j < Math.min(veh.path.length, veh.k + 5); j++) {
      const sid = veh.path[j];
      for (const [so, oid] of occ.get(sid) || []) {
        if (oid === veh.id) continue;
        if (j === veh.k && (so < veh.s || (so === veh.s && oid > veh.id))) continue;
        return [base + so - this.p.length, by.get(oid).v];
      }
      base += this.seg[sid].length;
      if (base > this.look) break;
    }
    return [null, null];
  }
  _release(veh) { if (veh.reserved !== null && this.res.get(veh.reserved) === veh.id) this.res.delete(veh.reserved); veh.reserved = null; }
  _junction(veh, occ, sig) {
    const k = veh.k, cur = this.seg[veh.path[k]];
    if (cur.kind !== "road" || k + 1 >= veh.path.length) return null;
    const cid = veh.path[k + 1], c = this.seg[cid], dist = cur.length - veh.s, v = veh.v, b = this.p.b, stopd = v * v / (2.0 * b);
    const state = (c.node in sig) ? (sig[c.node][cur.edge] ?? "green") : "green";
    const resOf = (x) => this.res.has(x) ? this.res.get(x) : veh.id;
    if (veh.reserved === cid) {
      if (state === "red" || (state === "yellow" && stopd <= dist - 1.0)) { if (stopd <= dist - 1.0) { this._release(veh); return dist - 1.0; } }
      return null;
    }
    let ok = state === "green" || (state === "yellow" && stopd > dist - 1.0);
    if (ok) for (const x of c.conflicts) if (resOf(x) !== veh.id) { ok = false; break; }
    if (ok && resOf(cid) !== veh.id) ok = false;
    if (ok) { const ex = occ.get(c.to); if (ex && ex.length && ex[0][0] < this.p.length + this.p.s0 + 1.0) ok = false; }
    if (ok && dist <= stopd + 6.0) { this.res.set(cid, veh.id); veh.reserved = cid; return null; }
    if (ok) return null;
    return dist - 1.0;
  }
  step() {
    const dt = this.dt, p = this.p, t = this.stepI * dt, sig = signalStates(this.sig, t);
    for (const sp of this.spawns) {
      const u = this.rng.next();
      if (u < sp.rate_per_min / 60.0 * dt) {
        const others = this.gates.filter(g => g !== sp.node);
        const dest = others[Math.floor(this.rng.next() * others.length)], li = Math.floor(this.rng.next() * 2), fac = 0.85 + 0.15 * this.rng.next();
        if (this.v.length >= this.maxv) this.m.spawn_blocked++; else this._spawn(sp.node, dest, li, fac);
      }
    }
    this.v.sort((x, y) => x.id - y.id);
    const by = new Map(this.v.map(o => [o.id, o])), occ = this._occupancy(), acc = new Map(), stopline = new Map();
    for (const veh of this.v) {
      const seg = this.seg[veh.path[veh.k]], v0 = seg.speed_mps * veh.factor, r = veh.v / v0;
      let a = p.a * (1.0 - r * r * r * r);
      if (veh.k + 1 < veh.path.length) {
        const vn = this.seg[veh.path[veh.k + 1]].speed_mps * veh.factor, d = seg.length - veh.s;
        if (veh.v > vn && d > 0.0) { const need = (veh.v * veh.v - vn * vn) / (2.0 * d); if (need >= 0.5 * p.b) a = Math.min(a, -need); }
      }
      const [gap, vl] = this._leader(veh, occ, by);
      if (gap !== null) a = Math.min(a, idm(p, veh.v, v0, gap, vl));
      const sg = this._junction(veh, occ, sig); stopline.set(veh.id, sg);
      if (sg !== null) a = Math.min(a, idm(p, veh.v, v0, sg, 0.0));
      acc.set(veh.id, Math.max(-p.b_max, Math.min(p.a, a)));
    }
    const keep = [];
    for (const veh of this.v) {
      const v1 = Math.max(0.0, veh.v + acc.get(veh.id) * dt); let ds = 0.5 * (veh.v + v1) * dt; veh.v = v1;
      const seg = this.seg[veh.path[veh.k]];
      if (stopline.get(veh.id) !== null && veh.s + ds > seg.length) { this.m.stop_line_overruns++; ds = seg.length - veh.s - 0.01; veh.v = 0.0; }
      veh.s += ds; let gone = false;
      while (veh.s > this.seg[veh.path[veh.k]].length) {
        const cur = this.seg[veh.path[veh.k]]; veh.s -= cur.length;
        if (cur.kind === "connector") this._release(veh);
        veh.k++;
        if (veh.k >= veh.path.length) { gone = true; break; }
        const nxt = this.seg[veh.path[veh.k]];
        if (nxt.kind === "connector") {
          if (veh.reserved !== veh.path[veh.k]) { this.res.set(veh.path[veh.k], veh.id); veh.reserved = veh.path[veh.k]; }
          if ((sig[nxt.node] || {})[cur.edge] === "red") this.m.red_entries++;
        }
      }
      if (gone) { this._release(veh); this.m.despawned++; } else keep.push(veh);
    }
    this.v = keep; this.stepI++; this._measure();
  }
  _measure() {
    const by = new Map(this.v.map(o => [o.id, o])), occ = this._occupancy(), m = this.m;
    for (const veh of this.v) {
      const [gap, vl] = this._leader(veh, occ, by), seg = this.seg[veh.path[veh.k]];
      m.max_speed_ratio = Math.max(m.max_speed_ratio, veh.v / seg.speed_mps); m.speed_sum += veh.v; m.speed_samples++;
      if (gap === null) continue;
      if (gap < 0.0) m.collisions++;
      m.min_gap_m = m.min_gap_m === null ? gap : Math.min(m.min_gap_m, gap);
      if (veh.v > vl) { const ttc = Math.max(gap, 0.0) / (veh.v - vl); m.min_ttc_s = m.min_ttc_s === null ? ttc : Math.min(m.min_ttc_s, ttc); if (ttc < this.ttcRisk) m.risk_vehicle_steps++; }
    }
    const on = new Map();
    for (const veh of this.v) { const sid = veh.path[veh.k]; if (this.seg[sid].kind === "connector") { const n = this.seg[sid].node; if (!on.has(n)) on.set(n, []); on.get(n).push(sid); } }
    for (const cs of on.values()) for (let i = 0; i < cs.length; i++) for (let j = i + 1; j < cs.length; j++) if (this.seg[cs[i]].conflicts.includes(cs[j])) m.junction_conflicts++;
  }
  vehicles() { return this.v.map(o => { const sid = o.path[o.k], [x, y, z] = pointAt(this.seg[sid].points, o.s); return { id: o.id, segment: sid, s: o.s, v: o.v, x, y, z, dest: o.dest }; }); }
  heading(o) { const P = this.seg[o.path[o.k]].points, a = pointAt(P, Math.max(o.s - 0.5, 0)), b = pointAt(P, o.s + 0.5); return Math.atan2(b[1] - a[1], b[0] - a[0]); }
  report() {
    const m = Object.assign({}, this.m), n = m.speed_samples; delete m.speed_samples;
    m.mean_speed_mps = n ? m.speed_sum / n : 0.0; delete m.speed_sum;
    return Object.assign(m, { steps: this.stepI, time_s: this.stepI * this.dt, active: this.v.length });
  }
}

// -------------------------------------------------------------------------------------- camera / input / HUD
export function chaseCamera(targetPath, dt = 1 / 60, distance = 6.0, height = 2.0, stiffness = 8.0) {
  const P = targetPath, n = P.length, out = [], want = [];
  for (let k = 0; k < n; k++) {
    const prev = k === 0 ? [P[0][0] - (P[1][0] - P[0][0]), P[0][1] - (P[1][1] - P[0][1]), 0] : P[k - 1];
    let hx = P[k][0] - prev[0], hy = P[k][1] - prev[1]; const nr = Math.sqrt(hx * hx + hy * hy);
    if (nr > 1e-9) { hx /= Math.max(nr, 1e-9); hy /= Math.max(nr, 1e-9); } else { hx = 1; hy = 0; }
    want.push([P[k][0] - hx * distance, P[k][1] - hy * distance, P[k][2] + height]);
  }
  return springFollow(want, dt, stiffness).map(x => x);
}
export function springFollow(want, dt, w) { // exact critically damped update; also used per frame by ChaseCamera
  let x = want[0].slice(), v = [0, 0, 0]; const out = [];
  for (const tw of want) { const e = Math.exp(-w * dt);
    const xn = [0, 1, 2].map(i => { const d = x[i] - tw[i]; return tw[i] + (d + (v[i] + w * d) * dt) * e; });
    v = [0, 1, 2].map(i => { const d = x[i] - tw[i]; return (v[i] - w * (v[i] + w * d) * dt) * e; });
    x = xn; out.push(x.slice()); }
  return out;
}
export class ChaseCamera { // incremental form for the browser runtime
  constructor({ distance = 6.0, height = 2.0, stiffness = 8.0 } = {}) { Object.assign(this, { distance, height, w: stiffness }); this.x = null; this.v = [0, 0, 0]; }
  reset() { this.x = null; this.v = [0, 0, 0]; }
  update(target, yaw, dt) {
    const tw = [target[0] - Math.cos(yaw) * this.distance, target[1] - Math.sin(yaw) * this.distance, target[2] + this.height];
    if (this.x === null) { this.x = tw.slice(); return this.x; }
    const e = Math.exp(-this.w * dt), w = this.w;
    const xn = [0, 1, 2].map(i => { const d = this.x[i] - tw[i]; return tw[i] + (d + (this.v[i] + w * d) * dt) * e; });
    this.v = [0, 1, 2].map(i => { const d = this.x[i] - tw[i]; return (this.v[i] - w * (this.v[i] + w * d) * dt) * e; });
    this.x = xn; return this.x;
  }
}

export function resolveInput(inputMap, context, pressed) {
  const A = inputMap.actions || {}, C = inputMap.contexts || {};
  if (!(context in C)) throw new FoundryError("E_CONTEXT", `unknown input context ${context}`, "use a context from input_map.contexts");
  const out = {}; for (const a of Object.keys(A).sort()) out[a] = A[a].type === "axis" ? 0.0 : false;
  for (const b of C[context]) {
    let raw = pressed[`${b.device}:${b.key}`]; if (raw === undefined || raw === null || !(b.action in A)) continue;
    raw = Number(raw); const dz = b.deadzone ?? 0.0; if (Math.abs(raw) <= dz) continue;
    if (A[b.action].type === "axis") out[b.action] = out[b.action] + (b.scale ?? 1.0) * raw; else out[b.action] = out[b.action] || raw >= 0.5;
  }
  for (const a in out) if (A[a].type === "axis") out[a] = Math.max(-1.0, Math.min(1.0, out[a]));
  return out;
}

const ANCHORS = { top_left: [0, 0], top: [0.5, 0], top_right: [1, 0], left: [0, 0.5], center: [0.5, 0.5], right: [1, 0.5], bottom_left: [0, 1], bottom: [0.5, 1], bottom_right: [1, 1] };
export function hudRect(w, res) {
  const [ax, ay] = ANCHORS[w.anchor], [W, H] = res, rel = w.relative ?? true;
  const pw = w.size[0] * (rel ? W : 1), ph = w.size[1] * (rel ? H : 1);
  let [ox, oy] = w.offset || [0, 0]; if (rel) { ox = ox * W; oy = oy * H; }
  const x = ax * W - ax * pw + ox, y = ay * H - ay * ph + oy;
  return [x, y, x + pw, y + ph];
}
export function formatValue(fmt, value) {
  return fmt.replace(/\{value(?::(\.[0-9]f|d))?\}/g, (_, spec) => {
    if (!spec) return String(value);
    if (spec === "d") return String(Math.round(value));
    return Number(value).toFixed(Number(spec[1]));
  });
}
export function hudBind(widgets, data, resolution = [1920, 1080]) {
  const out = {}, unresolved = [];
  for (const w of widgets) {
    let text = null;
    if (w.bind) { let cur = data; for (const k of w.bind.split(".")) cur = (cur && typeof cur === "object" && k in cur) ? cur[k] : null;
      if (cur === null || cur === undefined) unresolved.push(w.id); else text = formatValue(w.format || "{value}", cur); }
    out[w.id] = { rect: hudRect(w, resolution), text };
  }
  return { widgets: out, unresolved };
}

// ------------------------------------------------------------------------------- ECS, save data, fixed step
export class World {
  constructor() { this.nextId = 1; this.components = {}; this.systems = []; }
  spawn(comps) { const e = this.nextId++; for (const [k, v] of Object.entries(comps)) (this.components[k] ||= new Map()).set(e, Object.assign({}, v)); return e; }
  despawn(e) { for (const m of Object.values(this.components)) m.delete(e); }
  query(...types) { if (!types.length) return []; let ids = [...(this.components[types[0]] || new Map()).keys()];
    for (const t of types.slice(1)) { const m = this.components[t] || new Map(); ids = ids.filter(i => m.has(i)); } return ids.sort((a, b) => a - b); }
  addSystem(name, requires, fn) { this.systems.push([name, requires, fn]); }
  step(dt) { for (const [, req, fn] of this.systems) for (const e of this.query(...req)) fn(this, e, dt); }
  snapshot() { const out = {}; for (const t of Object.keys(this.components).sort()) { out[t] = {}; for (const e of [...this.components[t].keys()].sort((a, b) => a - b)) out[t][String(e)] = this.components[t].get(e); } return out; }
}
export const BUILTIN_SYSTEMS = {
  integrate_velocity: [["transform", "velocity"], (w, e, dt) => { const t = w.components.transform.get(e), v = w.components.velocity.get(e);
    Object.assign(t, { x: (t.x ?? 0) + (v.vx ?? 0) * dt, y: (t.y ?? 0) + (v.vy ?? 0) * dt, z: (t.z ?? 0) + (v.vz ?? 0) * dt }); }],
  linear_drag: [["velocity", "drag"], (w, e, dt) => { const v = w.components.velocity.get(e), k = w.components.drag.get(e).k ?? 0;
    for (const c of ["vx", "vy", "vz"]) v[c] = (v[c] ?? 0) * Math.exp(-k * dt); }],
  lifetime: [["lifetime"], (w, e, dt) => { const l = w.components.lifetime.get(e); l.t = (l.t ?? 0) + dt; }],
};
export function ecsSimulate(entities, systems, steps, dt = 1 / 60) {
  const w = new World(); for (const c of entities) w.spawn(c);
  for (const s of systems) { if (!(s in BUILTIN_SYSTEMS)) throw new FoundryError("E_SYSTEM", `unknown system ${s}`, "use a built-in system name"); w.addSystem(s, ...BUILTIN_SYSTEMS[s]); }
  for (let i = 0; i < steps; i++) w.step(dt);
  return { snapshot: w.snapshot(), entities: w.nextId - 1, steps };
}

export function canonicalJSON(v) {
  if (Array.isArray(v)) return "[" + v.map(canonicalJSON).join(",") + "]";
  if (v && typeof v === "object") return "{" + Object.keys(v).sort().map(k => JSON.stringify(k) + ":" + canonicalJSON(v[k])).join(",") + "}";
  return JSON.stringify(v);
}
function migrate(data, migrations) {
  const d = JSON.parse(JSON.stringify(data));
  while (String(d.version) in migrations) {
    const m = migrations[String(d.version)]; d.state ||= {};
    for (const [k, v] of Object.entries(m.add || {})) if (!(k in d.state)) d.state[k] = v;
    for (const [o, n] of Object.entries(m.rename || {})) if (o in d.state) { d.state[n] = d.state[o]; delete d.state[o]; }
    for (const k of m.remove || []) delete d.state[k];
    d.version = m.to;
  }
  return d;
}
export function saveRoundtrip(state, version, required = [], migrations = {}, legacy = null) {
  const blob = canonicalJSON({ version, state }), back = JSON.parse(blob);
  const out = { ok: true, bytes: blob.length, roundtrip_equal: canonicalJSON(back.state) === canonicalJSON(state), missing_required: required.filter(k => !(k in state)) };
  if (legacy !== null) { const mig = migrate(legacy, migrations); out.migrated_version = mig.version; out.migrated_state = mig.state;
    out.migrated_missing_required = required.filter(k => !(k in (mig.state || {}))); out.ok = out.ok && mig.version === version && !out.migrated_missing_required.length; }
  out.ok = out.ok && out.roundtrip_equal && !out.missing_required.length;
  return { ...out, blob };
}

export function fixedSteps(frameDts, dt, maxSubsteps = 8) {
  let acc = 0.0, dropped = 0; const steps = [], alphas = [];
  for (const f of frameDts) { acc += f; let n = 0; while (acc >= dt && n < maxSubsteps) { acc -= dt; n++; }
    if (acc >= dt) { const k = Math.trunc(acc / dt); dropped += k; acc = Math.max(acc - k * dt, 0.0); }
    steps.push(n); alphas.push(acc / dt); }
  return { steps, alphas, dropped_steps: dropped, total_steps: steps.reduce((a, b) => a + b, 0) };
}
export class FixedStepper { // real-time loop helper: advance(frameDt, stepFn) -> alpha
  constructor(dt, maxSubsteps = 8) { Object.assign(this, { dt, maxSubsteps }); this.acc = 0.0; this.dropped = 0; }
  advance(frameDt, stepFn) { this.acc += frameDt; let n = 0; while (this.acc >= this.dt && n < this.maxSubsteps) { this.acc -= this.dt; n++; stepFn(this.dt); }
    if (this.acc >= this.dt) { const k = Math.trunc(this.acc / this.dt); this.dropped += k; this.acc = Math.max(this.acc - k * this.dt, 0.0); }
    return this.acc / this.dt; }
}

// ------------------------------------------------------------------------------------- schema validation
function typeOk(v, t) {
  switch (t) { case "null": return v === null; case "boolean": return typeof v === "boolean"; case "integer": return typeof v === "number" && Number.isInteger(v);
    case "number": return typeof v === "number"; case "string": return typeof v === "string"; case "array": return Array.isArray(v);
    case "object": return v !== null && typeof v === "object" && !Array.isArray(v); default: return false; }
}
const resolveRef = (root, ref) => ref.slice(2).split("/").reduce((n, p) => n[p], root);
export function validateAgainst(sch, v, root = sch, path = "", errs = []) {
  const e = (code, message) => errs.push({ path: path || "/", code, message });
  if (sch.$ref) return validateAgainst(resolveRef(root, sch.$ref), v, root, path, errs);
  if (sch.anyOf || sch.oneOf) { const alts = sch.anyOf || sch.oneOf, ok = alts.filter(a => !validateAgainst(a, v, root, path, []).length);
    if (!ok.length || (sch.oneOf && ok.length !== 1)) e("E_SCHEMA_ALT", `matches ${ok.length} of ${alts.length} alternatives`); return errs; }
  if (sch.type) { const ts = Array.isArray(sch.type) ? sch.type : [sch.type]; if (!ts.some(t => typeOk(v, t))) { e("E_SCHEMA_TYPE", `expected ${ts.join("/")}`); return errs; } }
  if ("const" in sch && canonicalJSON(v) !== canonicalJSON(sch.const)) e("E_SCHEMA_CONST", "const mismatch");
  if (sch.enum && !sch.enum.some(x => canonicalJSON(x) === canonicalJSON(v))) e("E_SCHEMA_ENUM", `${JSON.stringify(v)} not allowed`);
  if (typeof v === "number") { if ("minimum" in sch && v < sch.minimum) e("E_SCHEMA_RANGE", `< minimum ${sch.minimum}`);
    if ("maximum" in sch && v > sch.maximum) e("E_SCHEMA_RANGE", `> maximum ${sch.maximum}`);
    if ("exclusiveMinimum" in sch && v <= sch.exclusiveMinimum) e("E_SCHEMA_RANGE", `<= exclusiveMinimum ${sch.exclusiveMinimum}`); }
  if (typeof v === "string") { if ("minLength" in sch && v.length < sch.minLength) e("E_SCHEMA_LENGTH", "too short");
    if (sch.pattern && !new RegExp(sch.pattern).test(v)) e("E_SCHEMA_PATTERN", `does not match ${sch.pattern}`); }
  if (Array.isArray(v)) { if ("minItems" in sch && v.length < sch.minItems) e("E_SCHEMA_ITEMS", "too few items"); if ("maxItems" in sch && v.length > sch.maxItems) e("E_SCHEMA_ITEMS", "too many items");
    if (sch.items) v.forEach((x, i) => validateAgainst(sch.items, x, root, `${path}/${i}`, errs)); }
  if (typeOk(v, "object")) {
    for (const k of sch.required || []) if (!(k in v)) errs.push({ path: `${path}/${k}`, code: "E_SCHEMA_REQUIRED", message: `missing ${k}` });
    const props = sch.properties || {}, ap = sch.additionalProperties ?? true;
    for (const [k, x] of Object.entries(v)) { if (k in props) validateAgainst(props[k], x, root, `${path}/${k}`, errs);
      else if (ap === false) errs.push({ path: `${path}/${k}`, code: "E_SCHEMA_UNKNOWN", message: `unknown field ${k}` });
      else if (typeof ap === "object") validateAgainst(ap, x, root, `${path}/${k}`, errs); }
  }
  return errs;
}
export function validateSchema(schemaDoc, data, fragment = "") {
  const sch = fragment ? resolveRef(schemaDoc, "#" + fragment) : schemaDoc;
  const errors = validateAgainst(sch, data, schemaDoc);
  return { schema: schemaDoc.$id, valid: !errors.length, errors };
}
