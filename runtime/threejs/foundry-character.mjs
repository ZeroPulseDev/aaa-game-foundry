// AAA Game Foundry — character and animation runtime (dependency-free ES module).
// JavaScript port of foundry/production/{rig,ik,animation,retarget,ground,locomotion}.py, mirroring the Python
// operation order so results agree to ~1e-12 (conformance tolerance 1e-9, see runtime/threejs/README.md).
// Data (skeletons, meshes, clips, graphs) is produced by the Python contracts and consumed here.
// Conventions: z up, metres, right-handed, characters face -Y with left on +X, quaternions [x, y, z, w],
// poses are local absolute {joint: {r, t}}, yaw = model rotation about +z (facing (sin yaw, -cos yaw)).

export class FoundryError extends Error {
  constructor(code, message, hint = "") { super(`${code}: ${message}`); this.detail = { code, message, hint }; }
}

// ------------------------------------------------------------------------------------------------ vectors
export const vadd = (a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
export const vsub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
export const vscale = (a, s) => [a[0] * s, a[1] * s, a[2] * s];
export const vdot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
export const vcross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
export const vlen = (a) => Math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2]);
export function vnorm(a) { const n = vlen(a); return n < 1e-12 ? [0, 0, 0] : [a[0] / n, a[1] / n, a[2] / n]; }
export const vlerp = (a, b, t) => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t];

// -------------------------------------------------------------------------------------------- quaternions
export const ID_Q = [0, 0, 0, 1];
export function qmul(a, b) {
  const [ax, ay, az, aw] = a, [bx, by, bz, bw] = b;
  return [aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx, aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz];
}
export const qconj = (q) => [-q[0], -q[1], -q[2], q[3]];
export function qnormalize(q) {
  const n = Math.sqrt(q[0] * q[0] + q[1] * q[1] + q[2] * q[2] + q[3] * q[3]);
  return n < 1e-12 ? [0, 0, 0, 1] : [q[0] / n, q[1] / n, q[2] / n, q[3] / n];
}
export function qrot(q, v) {
  const [x, y, z, w] = q;
  const tx = 2.0 * (y * v[2] - z * v[1]), ty = 2.0 * (z * v[0] - x * v[2]), tz = 2.0 * (x * v[1] - y * v[0]);
  return [v[0] + w * tx + (y * tz - z * ty), v[1] + w * ty + (z * tx - x * tz), v[2] + w * tz + (x * ty - y * tx)];
}
export function qaxis(axis, angle) { const a = vnorm(axis), s = Math.sin(angle * 0.5); return [a[0] * s, a[1] * s, a[2] * s, Math.cos(angle * 0.5)]; }
export const qdot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2] + a[3] * b[3];
function ortho(u) { const a = Math.abs(u[0]) < 0.9 ? [1, 0, 0] : [0, 1, 0]; return vnorm(vcross(u, a)); }
export function qbetween(u, v) {
  const a = vnorm(u), b = vnorm(v), d = vdot(a, b);
  if (d > 1.0 - 1e-12) return [0, 0, 0, 1];
  if (d < -1.0 + 1e-12) return qaxis(ortho(a), Math.PI);
  const c = vcross(a, b);
  return qnormalize([c[0], c[1], c[2], 1.0 + d]);
}
export function qslerp(a, b, t) {
  let d = qdot(a, b);
  if (d < 0.0) { b = [-b[0], -b[1], -b[2], -b[3]]; d = -d; }
  if (d > 0.9995) return qnormalize([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t, a[3] + (b[3] - a[3]) * t]);
  const th = Math.acos(d), s = Math.sin(th), wa = Math.sin((1.0 - t) * th) / s, wb = Math.sin(t * th) / s;
  return [a[0] * wa + b[0] * wb, a[1] * wa + b[1] * wb, a[2] * wa + b[2] * wb, a[3] * wa + b[3] * wb];
}
export const qangle = (q) => 2.0 * Math.acos(Math.min(1.0, Math.abs(q[3])));
export function swingTwist(q, axis) {
  const p = vdot([q[0], q[1], q[2]], axis);
  let tw = [axis[0] * p, axis[1] * p, axis[2] * p, q[3]];
  const n = Math.sqrt(tw[0] * tw[0] + tw[1] * tw[1] + tw[2] * tw[2] + tw[3] * tw[3]);
  tw = n < 1e-12 ? [0, 0, 0, 1] : [tw[0] / n, tw[1] / n, tw[2] / n, tw[3] / n];
  if (tw[3] < 0.0) tw = [-tw[0], -tw[1], -tw[2], -tw[3]];
  const ang = 2.0 * Math.atan2(vdot([tw[0], tw[1], tw[2]], axis), tw[3]);
  return [qmul(q, qconj(tw)), tw, ang];
}

// ---------------------------------------------------------------------------------------------- transforms
export const tmul = (a, b) => [qmul(a[0], b[0]), vadd(qrot(a[0], b[1]), a[1])];
export function tinv(a) { const qi = qconj(a[0]); return [qi, vscale(qrot(qi, a[1]), -1.0)]; }
export const tapply = (a, p) => vadd(qrot(a[0], p), a[1]);
const DEG = Math.PI / 180;

// ------------------------------------------------------------------------------------------------ skeleton
export class Rig {
  constructor(sk) {
    if (!sk || !sk.joints || !sk.joints.length) throw new FoundryError("E_SCHEMA", "skeleton has no joints", "pass {joints: [...]}");
    if ((sk.handedness || "right") !== "right") throw new FoundryError("E_COORDINATES", `handedness ${sk.handedness} unsupported`, "convert first");
    const up = sk.up || "z";
    if (up !== "z" && up !== "y") throw new FoundryError("E_COORDINATES", `up axis ${up} unsupported`, "use z or y");
    const conv = up === "y" ? (p) => [+p[0], -p[2], +p[1]] : (p) => [+p[0], +p[1], +p[2]];
    const qconv = up === "y" ? (q) => qnormalize([+q[0], -q[2], +q[1], +q[3]]) : (q) => qnormalize(q.map(Number));
    const J = sk.joints.map(j => ({ ...j, head: conv(j.head), tail: conv(j.tail), ...(j.rest_rotation ? { rest_rotation: qconv(j.rest_rotation) } : {}) }));
    this.sk = sk; this.joints = J;
    this.names = J.map(j => j.name);
    this.index = Object.fromEntries(this.names.map((n, i) => [n, i]));
    this.parent = J.map(j => (j.parent ? this.index[j.parent] : -1));
    if (this.parent.some(p => p === undefined)) throw new FoundryError("E_SKELETON", "unknown parent", "fix the skeleton");
    this.children = J.map(() => []);
    this.parent.forEach((p, i) => { if (p >= 0) this.children[p].push(i); });
    const order = [], seen = new Set();
    const visit = (i) => { if (seen.has(i)) return; if (this.parent[i] >= 0) visit(this.parent[i]); seen.add(i); order.push(i); };
    for (let i = 0; i < J.length; i++) visit(i);
    this.order = order;
    this.head = J.map(j => j.head); this.tail = J.map(j => j.tail);
    this.restQ = J.map(j => j.rest_rotation || [0, 0, 0, 1]);
    this.restGlobal = J.map((j, i) => [this.restQ[i], this.head[i]]);
    this.restLocal = J.map((j, i) => (this.parent[i] < 0 ? this.restGlobal[i] : tmul(tinv(this.restGlobal[this.parent[i]]), this.restGlobal[i])));
    this.tailLocal = J.map((j, i) => qrot(qconj(this.restQ[i]), vsub(this.tail[i], this.head[i])));
    this.length = J.map((j, i) => vlen(vsub(this.tail[i], this.head[i])));
    this.root = this.parent.indexOf(-1);
    this.constraints = {};
    J.forEach(j => { if (j.constraint) this.constraints[j.name] = j.constraint; });
  }
  j(name) { const i = this.index[name]; if (i === undefined) throw new FoundryError("E_JOINT", `unknown joint ${name}`, "use skeleton joint names"); return i; }
  subtree(name) {
    const out = [], stack = [this.j(name)];
    while (stack.length) { const i = stack.pop(); out.push(this.names[i]); stack.push(...this.children[i]); }
    return out.sort((a, b) => this.index[a] - this.index[b]);
  }
  local(pose, i) {
    const [rq, rt] = this.restLocal[i];
    const e = pose ? pose[this.names[i]] : undefined;
    if (!e) return [rq, rt];
    return [e.r != null ? qnormalize(e.r) : rq, e.t != null ? e.t.map(Number) : rt];
  }
  fk(pose) {
    const G = new Array(this.names.length);
    for (const i of this.order) { const L = this.local(pose, i); G[i] = this.parent[i] < 0 ? L : tmul(G[this.parent[i]], L); }
    return G;
  }
  poseFromGlobals(Gq, rootT = null) {
    const pose = {};
    for (const i of this.order) {
      const p = this.parent[i];
      if (p < 0) pose[this.names[i]] = { r: Gq[i], t: [...(rootT || this.restLocal[i][1])] };
      else pose[this.names[i]] = { r: qnormalize(qmul(qconj(Gq[p]), Gq[i])), t: [...this.restLocal[i][1]] };
    }
    return pose;
  }
}

export function skinTransforms(rig, G) { return G.map((g, i) => tmul(g, tinv(rig.restGlobal[i]))); }

export function lbs(rig, mesh, pose, out = null) {
  const G = rig.fk(pose), S = skinTransforms(rig, G);
  const P = mesh.positions, res = out || new Array(P.length);
  for (let vi = 0; vi < P.length; vi++) {
    const p = P[vi], js = mesh.joints[vi], ws = mesh.weights[vi];
    let x = 0, y = 0, z = 0;
    for (let k = 0; k < js.length; k++) {
      const w = ws[k];
      if (w === 0.0) continue;
      const s = S[js[k]], q = qrot(s[0], p);
      x += w * (q[0] + s[1][0]); y += w * (q[1] + s[1][1]); z += w * (q[2] + s[1][2]);
    }
    res[vi] = [x, y, z];
  }
  return { positions: res, globals: G };
}

export function constrainLocal(rig, i, qLocal) {
  const c = rig.constraints[rig.names[i]];
  if (!c) return [qLocal, 0.0];
  const r0 = rig.restLocal[i][0];
  let d = qnormalize(qmul(qconj(r0), qLocal));
  if (d[3] < 0) d = [-d[0], -d[1], -d[2], -d[3]];
  if (c.type === "hinge") {
    const ax = vnorm(c.axis);
    const [swing, , ang] = swingTwist(d, ax);
    const lo = (c.min_deg ?? -180) * DEG, hi = (c.max_deg ?? 180) * DEG;
    const ca = Math.min(Math.max(ang, lo), hi);
    const viol = qangle(swing) / DEG + Math.abs(ang - ca) / DEG;
    return [qmul(r0, qaxis(ax, ca)), viol];
  }
  if (c.type === "ball") {
    const tax = vnorm(c.twist_axis || rig.tailLocal[i]);
    let [swing, , ang] = swingTwist(d, tax);
    const smax = (c.swing_deg ?? 180) * DEG, tmax = (c.twist_deg ?? 180) * DEG;
    const sa = qangle(swing);
    let viol = 0.0;
    if (sa > smax) { viol += (sa - smax) / DEG; swing = qslerp(ID_Q, swing, smax / sa); }
    const ca = Math.min(Math.max(ang, -tmax), tmax);
    viol += Math.abs(ang - ca) / DEG;
    return [qmul(r0, qmul(swing, qaxis(tax, ca))), viol];
  }
  throw new FoundryError("E_CONSTRAINT", `unknown constraint ${c.type}`, "use hinge or ball");
}

export function applyConstraints(rig, pose) {
  const out = {}, viol = {};
  rig.names.forEach((n, i) => { const L = rig.local(pose, i); const [q, v] = constrainLocal(rig, i, L[0]); out[n] = { r: q, t: L[1] }; if (v > 1e-6) viol[n] = v; });
  return { pose: out, violations: viol };
}

export function socketWorld(rig, G, sock) {
  return tmul(G[rig.j(sock.joint)], [qnormalize(sock.rotation || ID_Q), (sock.offset || [0, 0, 0]).map(Number)]);
}

// ------------------------------------------------------------------------------------------------- ground
export function baseHeight(terrain, x, y) {
  const b = terrain.base || { type: "plane", z: 0 };
  if (b.type === "plane") { const s = b.slope || [0, 0]; return +(b.z || 0) + s[0] * x + s[1] * y; }
  const H = b.heights, c = +b.cell_m, [x0, y0] = b.origin || [0, 0];
  const fx = Math.min(Math.max((x - x0) / c, 0.0), H[0].length - 1.000001), fy = Math.min(Math.max((y - y0) / c, 0.0), H.length - 1.000001);
  const i = Math.trunc(fx), j = Math.trunc(fy), tx = fx - i, ty = fy - j;
  const z00 = H[j][i], z10 = H[j][i + 1], z01 = H[j + 1][i], z11 = H[j + 1][i + 1];
  return (z00 * (1 - tx) + z10 * tx) * (1 - ty) + (z01 * (1 - tx) + z11 * tx) * ty;
}
export function baseNormal(terrain, x, y) {
  const b = terrain.base || { type: "plane", z: 0 };
  let gx, gy;
  if (b.type === "plane") [gx, gy] = b.slope || [0, 0];
  else {
    const e = +b.cell_m * 0.5;
    gx = (baseHeight(terrain, x + e, y) - baseHeight(terrain, x - e, y)) / (2 * e);
    gy = (baseHeight(terrain, x, y + e) - baseHeight(terrain, x, y - e)) / (2 * e);
  }
  const n = Math.sqrt(gx * gx + gy * gy + 1.0);
  return [-gx / n, -gy / n, 1.0 / n];
}
export function ground(terrain, x, y, zRef = Infinity, maxRise = Infinity) {
  let z = baseHeight(terrain, x, y), hit = null;
  for (const bx of terrain.boxes || []) {
    if (bx.min[0] <= x && x <= bx.max[0] && bx.min[1] <= y && y <= bx.max[1]) {
      const top = bx.max[2];
      if (top > z && top <= zRef + maxRise) { z = top; hit = bx.id ?? "box"; }
    }
  }
  return [z, hit !== null ? [0, 0, 1] : baseNormal(terrain, x, y), hit];
}
export function rayBoxes(terrain, o, d, maxT) {
  let best = null, bid = null;
  for (const bx of terrain.boxes || []) {
    let t0 = 0.0, t1 = maxT, ok = true;
    for (let k = 0; k < 3; k++) {
      if (Math.abs(d[k]) < 1e-12) { if (o[k] < bx.min[k] || o[k] > bx.max[k]) { ok = false; break; } }
      else {
        let a = (bx.min[k] - o[k]) / d[k], b = (bx.max[k] - o[k]) / d[k];
        if (a > b) [a, b] = [b, a];
        t0 = Math.max(t0, a); t1 = Math.min(t1, b);
        if (t0 > t1) { ok = false; break; }
      }
    }
    if (ok && (best === null || t0 < best)) { best = t0; bid = bx.id ?? "box"; }
  }
  return [best, bid];
}

// ------------------------------------------------------------------------------------------------------ IK
function perp(v, ref) { return vnorm(vsub(v, vscale(ref, vdot(v, ref)))); }

export function solveTwoBone(a, b, c, target, pole = null) {
  const L1 = vlen(vsub(b, a)), L2 = vlen(vsub(c, b));
  if (L1 < 1e-9 || L2 < 1e-9) throw new FoundryError("E_CHAIN", "zero-length bone in the IK chain", "use non-zero bones");
  const to = vsub(target, a), draw = vlen(to), lo = Math.abs(L1 - L2), hi = L1 + L2;
  const reachable = lo - 1e-9 <= draw && draw <= hi + 1e-9;
  const dt = draw > 1e-9 ? vnorm(to) : vnorm(vsub(c, a));
  const d = Math.min(Math.max(draw, lo + 1e-9), hi - 1e-9);
  const ref = pole !== null ? vsub(pole, a) : vsub(b, a);
  let bend = perp(ref, dt);
  if (vlen(bend) < 1e-9) {
    bend = perp(vsub(b, a), dt);
    if (vlen(bend) < 1e-9) bend = Math.abs(dt[2]) < 0.9 ? vnorm(vcross(dt, [0, 0, 1])) : vnorm(vcross(dt, [1, 0, 0]));
  }
  const cosA = Math.min(1.0, Math.max(-1.0, (L1 * L1 + d * d - L2 * L2) / (2.0 * L1 * d)));
  const sinA = Math.sqrt(Math.max(0.0, 1.0 - cosA * cosA));
  const mid = vadd(a, vadd(vscale(dt, L1 * cosA), vscale(bend, L1 * sinA)));
  return { mid, end: vadd(a, vscale(dt, d)), reachable, distance: draw, max_reach: hi, min_reach: lo, bend, dir: dt };
}

function quatFromCols(cols) {
  const [[m00, m10, m20], [m01, m11, m21], [m02, m12, m22]] = cols;
  const tr = m00 + m11 + m22;
  let q, s;
  if (tr > 0) { s = Math.sqrt(tr + 1.0) * 2; q = [(m21 - m12) / s, (m02 - m20) / s, (m10 - m01) / s, 0.25 * s]; }
  else if (m00 > m11 && m00 > m22) { s = Math.sqrt(1.0 + m00 - m11 - m22) * 2; q = [0.25 * s, (m01 + m10) / s, (m02 + m20) / s, (m21 - m12) / s]; }
  else if (m11 > m22) { s = Math.sqrt(1.0 + m11 - m00 - m22) * 2; q = [(m01 + m10) / s, 0.25 * s, (m12 + m21) / s, (m02 - m20) / s]; }
  else { s = Math.sqrt(1.0 + m22 - m00 - m11) * 2; q = [(m02 + m20) / s, (m12 + m21) / s, 0.25 * s, (m10 - m01) / s]; }
  return qnormalize(q);
}
export function frameRotation(x0, y0, x1, y1) {
  const A = [x0, y0, vcross(x0, y0)], B = [x1, y1, vcross(x1, y1)], cols = [];
  for (let k = 0; k < 3; k++) cols.push([0, 1, 2].map(r => B[0][r] * A[0][k] + B[1][r] * A[1][k] + B[2][r] * A[2][k]));
  return quatFromCols(cols);
}
const clonePose = (pose) => Object.fromEntries(Object.entries(pose || {}).map(([k, v]) => [k, { ...v }]));

export function limbIK(rig, pose, upper, mid, end, target, pole = null, endRotation = null, keepEndRotation = true, respectConstraints = true) {
  pose = clonePose(pose);
  const iu = rig.j(upper), im = rig.j(mid), ie = rig.j(end);
  if (rig.parent[im] !== iu || rig.parent[ie] !== im) throw new FoundryError("E_CHAIN", `${upper} -> ${mid} -> ${end} is not a parent chain`, "pass three consecutive joints");
  let G = rig.fk(pose);
  const a = G[iu][1], b = G[im][1], c = G[ie][1];
  const s = solveTwoBone(a, b, c, target, pole);
  const uOld = vnorm(vsub(b, a)), uNew = vnorm(vsub(s.mid, a)), lNew = vnorm(vsub(s.end, s.mid));
  let hinge = respectConstraints ? rig.constraints[mid] : null;
  if (!(hinge && hinge.type === "hinge")) hinge = null;
  const axisNew = vnorm(vcross(s.bend, s.dir));
  let axisOld;
  if (hinge) axisOld = vnorm(qrot(qmul(G[iu][0], rig.restLocal[im][0]), vnorm(hinge.axis)));
  else { const lOld = vsub(c, b); const ax = vcross(uOld, lOld); axisOld = vlen(ax) > 1e-9 ? vnorm(ax) : axisNew; }
  const y0 = perp(axisOld, uOld), y1 = perp(axisNew, uNew);
  const R = (vlen(y0) < 1e-9 || vlen(y1) < 1e-9) ? qbetween(uOld, uNew) : frameRotation(uOld, y0, uNew, y1);
  const GuQ = qnormalize(qmul(R, G[iu][0]));
  const p = rig.parent[iu];
  const Pq = p >= 0 ? G[p][0] : ID_Q;
  let lu = qnormalize(qmul(qconj(Pq), GuQ));
  const viol = {};
  if (respectConstraints) { const [lu2, v] = constrainLocal(rig, iu, lu); if (v > 1e-6) { viol[upper] = v; lu = lu2; } }
  (pose[upper] = pose[upper] || {}).r = lu;
  G = rig.fk(pose);
  let lm;
  if (hinge) {
    const frame = qmul(G[iu][0], rig.restLocal[im][0]);
    const kw = vnorm(qrot(frame, hinge.axis));
    const b0 = perp(qrot(frame, rig.tailLocal[im]), kw), lp = perp(lNew, kw);
    const ang = Math.atan2(vdot(kw, vcross(b0, lp)), vdot(b0, lp));
    const lo = (hinge.min_deg ?? -180) * DEG, hi = (hinge.max_deg ?? 180) * DEG;
    const ca = Math.min(Math.max(ang, lo), hi);
    if (Math.abs(ca - ang) > 1e-9) viol[mid] = Math.abs(ca - ang) / DEG;
    lm = qmul(rig.restLocal[im][0], qaxis(hinge.axis, ca));
  } else {
    const cur = vnorm(qrot(G[im][0], rig.tailLocal[im]));
    const GmQ = qnormalize(qmul(qbetween(cur, lNew), G[im][0]));
    lm = qnormalize(qmul(qconj(G[iu][0]), GmQ));
    if (respectConstraints) { const [lm2, v] = constrainLocal(rig, im, lm); if (v > 1e-6) { viol[mid] = v; lm = lm2; } }
  }
  (pose[mid] = pose[mid] || {}).r = lm;
  let G2 = rig.fk(pose);
  const wantEnd = endRotation !== null ? endRotation : (keepEndRotation ? G[ie][0] : null);
  if (wantEnd !== null) {
    (pose[end] = pose[end] || {}).r = qnormalize(qmul(qconj(G2[im][0]), qnormalize(wantEnd)));
    G2 = rig.fk(pose);
  }
  const err = vlen(vsub(G2[ie][1], target));
  return { pose, reachable: s.reachable, reached: err < 1e-6, error_m: err, end_position: G2[ie][1], mid_position: G2[im][1], constraint_violations: viol };
}

export function fabrikChain(points, target, iterations = 32, tolerance = 1e-5, maxAngleDeg = null) {
  const P = points.map(p => p.map(Number));
  if (P.length < 2) throw new FoundryError("E_CHAIN", "FABRIK needs at least two joints", "pass a chain");
  const L = []; for (let i = 0; i < P.length - 1; i++) L.push(vlen(vsub(P[i + 1], P[i])));
  const root = [...P[0]], reach = L.reduce((a, b) => a + b, 0), dist = vlen(vsub(target, root));
  const lim = maxAngleDeg !== null ? maxAngleDeg * DEG : null;
  if (dist > reach) {
    const d = vnorm(vsub(target, root));
    for (let i = 0; i < L.length; i++) P[i + 1] = vadd(P[i], vscale(d, L[i]));
    return { positions: P, iterations: 0, error_m: vlen(vsub(P[P.length - 1], target)), reachable: false, reach_m: reach };
  }
  let it = 0, err = vlen(vsub(P[P.length - 1], target));
  while (it < iterations && err > tolerance) {
    it += 1;
    P[P.length - 1] = [...target];
    for (let i = P.length - 2; i >= 0; i--) P[i] = vadd(P[i + 1], vscale(vnorm(vsub(P[i], P[i + 1])), L[i]));
    P[0] = [...root];
    for (let i = 0; i < P.length - 1; i++) {
      let d = vnorm(vsub(P[i + 1], P[i]));
      if (lim !== null && i > 0) {
        const prev = vnorm(vsub(P[i], P[i - 1]));
        const ang = Math.acos(Math.max(-1.0, Math.min(1.0, vdot(prev, d))));
        if (ang > lim) { let ax = vcross(prev, d); ax = vlen(ax) > 1e-12 ? vnorm(ax) : vnorm(vcross(prev, [0, 0, 1])); d = qrot(qaxis(ax, lim), prev); }
      }
      P[i + 1] = vadd(P[i], vscale(d, L[i]));
    }
    err = vlen(vsub(P[P.length - 1], target));
  }
  return { positions: P, iterations: it, error_m: err, reachable: true, reach_m: reach, converged: err <= tolerance };
}

export function footPlacement(rig, pose, terrain, legs, forward = [0, -1, 0], maxPelvisDrop = 0.35, alignFeet = true, maxTiltDeg = 35.0, pelvis = "hips") {
  pose = clonePose(pose);
  let G = rig.fk(pose);
  const rest = rig.fk({});
  const plans = legs.map(leg => {
    const it = rig.j(leg.thigh), ish = rig.j(leg.shin), ift = rig.j(leg.foot);
    const ankle = G[ift][1], sole = rest[ift][1][2];
    const [gz, n, hit] = ground(terrain, ankle[0], ankle[1], ankle[2], 0.6);
    return { leg, ankle, target: [ankle[0], ankle[1], gz + sole], normal: n, ground_z: gz, box: hit, hip: G[it][1], reach: rig.length[it] + rig.length[ish] };
  });
  let drop = 0.0;
  for (const pl of plans) {
    let need = 0.0;
    const h = pl.hip, t = pl.target, r = pl.reach * 0.995;
    const horiz = Math.hypot(t[0] - h[0], t[1] - h[1]);
    if (horiz < r) { const zmax = Math.sqrt(r * r - horiz * horiz); if (h[2] - t[2] > zmax) need = (h[2] - t[2]) - zmax; }
    drop = Math.max(drop, need);
  }
  drop = Math.min(drop, maxPelvisDrop);
  const ip = rig.j(pelvis);
  if (drop > 0) {
    const L = rig.local(pose, ip);
    const pq = rig.parent[ip] >= 0 ? G[rig.parent[ip]][0] : ID_Q;
    const dl = qrot(qconj(pq), [0, 0, -drop]);
    pose[pelvis] = pose[pelvis] || {};
    pose[pelvis].t = vadd(L[1], dl);
    if (pose[pelvis].r == null) pose[pelvis].r = L[0];
  }
  const fwd = vnorm(forward), feet = [];
  for (const pl of plans) {
    const leg = pl.leg;
    G = rig.fk(pose);
    const knee = G[rig.j(leg.shin)][1], pole = vadd(knee, vscale(fwd, 0.5));
    let footQ = G[rig.j(leg.foot)][0], tilt = 0.0;
    if (alignFeet) {
      const n = pl.normal, ang = Math.acos(Math.max(-1.0, Math.min(1.0, n[2]))), lim = maxTiltDeg * DEG;
      const nn = ang <= lim ? n : vnorm(vadd(vscale([0, 0, 1], Math.cos(lim)), vscale(perp(n, [0, 0, 1]), Math.sin(lim))));
      tilt = Math.min(ang, lim) / DEG;
      footQ = qnormalize(qmul(qbetween([0, 0, 1], nn), footQ));
    }
    const r = limbIK(rig, pose, leg.thigh, leg.shin, leg.foot, pl.target, pole, footQ);
    pose = r.pose;
    feet.push({ foot: leg.foot, ground_z: pl.ground_z, on_box: pl.box, target: pl.target, reached: r.reached, error_m: r.error_m, tilt_deg: tilt, constraint_violations: r.constraint_violations });
  }
  return { pose, pelvis_drop_m: drop, feet, all_reached: feet.every(f => f.reached) };
}

// ------------------------------------------------------------------------------------------------ clips
function findKey(times, t) {
  let lo = 0, hi = times.length - 1;
  if (t <= times[0]) return [0, 0, 0.0];
  if (t >= times[hi]) return [hi, hi, 0.0];
  while (hi - lo > 1) { const m = (lo + hi) >> 1; if (times[m] <= t) lo = m; else hi = m; }
  return [lo, hi, (t - times[lo]) / (times[hi] - times[lo])];
}
export function clipTime(clip, t) {
  const D = +clip.duration_s;
  if (clip.loop) return t - Math.floor(t / D) * D;
  return Math.min(Math.max(t, 0.0), D);
}
export function sampleTrack(tr, t, rot) {
  const [i, j, f] = findKey(tr.times, t), a = tr.values[i], b = tr.values[j];
  if (tr.interpolation === "STEP" || i === j) return rot ? qnormalize(a) : [...a];
  return rot ? qslerp(qnormalize(a), qnormalize(b), f) : vlerp(a, b, f);
}
export function sampleClip(clip, t) {
  const tt = clipTime(clip, t), pose = {};
  for (const [jn, tr] of Object.entries(clip.tracks)) {
    const e = {};
    if (tr.r) e.r = sampleTrack(tr.r, tt, true);
    if (tr.t) e.t = sampleTrack(tr.t, tt, false);
    pose[jn] = e;
  }
  return pose;
}
export function fillPose(rig, pose) {
  const out = {};
  rig.names.forEach((n, i) => { const L = rig.local(pose, i); out[n] = { r: [...L[0]], t: [...L[1]] }; });
  return out;
}
export function blendPoses(poses, weights) {
  const tw = weights.reduce((a, b) => a + b, 0);
  if (tw <= 0) throw new FoundryError("E_WEIGHTS", "blend weights sum to zero", "give a positive weight");
  const ws = weights.map(w => w / tw), out = {};
  for (const n of Object.keys(poses[0])) {
    const q0 = poses[0][n].r;
    let x = 0, y = 0, z = 0, w = 0, tx = 0, ty = 0, tz = 0;
    for (let k = 0; k < poses.length; k++) {
      const q = poses[k][n].r, wt = ws[k], s = qdot(q0, q) >= 0 ? wt : -wt;
      x += q[0] * s; y += q[1] * s; z += q[2] * s; w += q[3] * s;
      const t = poses[k][n].t;
      tx += t[0] * wt; ty += t[1] * wt; tz += t[2] * wt;
    }
    out[n] = { r: qnormalize([x, y, z, w]), t: [tx, ty, tz] };
  }
  return out;
}
export function additiveDelta(pose, ref) {
  const out = {};
  for (const n of Object.keys(pose)) out[n] = { r: qnormalize(qmul(qconj(ref[n].r), pose[n].r)), t: [0, 1, 2].map(k => pose[n].t[k] - ref[n].t[k]) };
  return out;
}
export function applyLayer(base, layer, weight, mask = null, mode = "override") {
  const out = {};
  for (const [n, e] of Object.entries(base)) {
    const jw = (mask === null || mask.has(n)) ? weight : 0.0;
    if (jw <= 0 || !(n in layer)) { out[n] = { r: [...e.r], t: [...e.t] }; continue; }
    const L = layer[n];
    if (mode === "additive") out[n] = { r: qnormalize(qmul(e.r, qslerp(ID_Q, L.r, jw))), t: [0, 1, 2].map(k => e.t[k] + jw * L.t[k]) };
    else out[n] = { r: qslerp(e.r, L.r, jw), t: vlerp(e.t, L.t, jw) };
  }
  return out;
}
export function baseName(n) {
  n = n.split(":").pop();
  for (const pre of ["rig_", "mixamorig", "def_"]) if (n.startsWith(pre)) n = n.slice(pre.length);
  for (const suf of ["_L", "_R", ".L", ".R", "Left", "Right"]) if (n.endsWith(suf)) return n.slice(0, -suf.length);
  return n;
}
export function maskJoints(rig, mask) {
  if (mask == null || mask === "full") return new Set(rig.names);
  if (Array.isArray(mask)) return new Set(mask);
  const spine = rig.names.find(n => baseName(n) === "spine");
  if (!spine) throw new FoundryError("E_MASK", "mask needs a joint named spine", "pass a joint list");
  const up = new Set(rig.subtree(spine));
  if (mask === "upper_body") return up;
  if (mask === "lower_body") return new Set(rig.names.filter(n => !up.has(n)));
  throw new FoundryError("E_MASK", `unknown mask ${mask}`, "use full, upper_body, lower_body or a joint list");
}
export function rootMotion(clip, t0, t1) {
  const tr = clip.tracks[clip.root_joint || "root"] || {}, D = +clip.duration_s;
  const pos = (t) => (tr.t ? sampleTrack(tr.t, t, false) : [0, 0, 0]);
  const yaw = (t) => { if (!tr.r) return 0.0; const f = qrot(sampleTrack(tr.r, t, true), [0, -1, 0]); return Math.atan2(f[0], -f[1]); };
  if (clip.loop) {
    const c0 = Math.floor(t0 / D), c1 = Math.floor(t1 / D), a = t0 - c0 * D, b = t1 - c1 * D;
    const pD = pos(D), p0 = pos(0.0), cyc = [0, 1, 2].map(k => pD[k] - p0[k]), cy = yaw(D) - yaw(0.0), n = c1 - c0;
    const pb = pos(b), pa = pos(a);
    return [[0, 1, 2].map(k => pb[k] - pa[k] + n * cyc[k]), yaw(b) - yaw(a) + n * cy];
  }
  const a = Math.min(Math.max(t0, 0.0), D), b = Math.min(Math.max(t1, 0.0), D), pb = pos(b), pa = pos(a);
  return [[0, 1, 2].map(k => pb[k] - pa[k]), yaw(b) - yaw(a)];
}
export function stripRootMotion(pose, clip, rig) {
  const rj = clip.root_joint || "root";
  if (rj in pose) {
    const e = pose[rj], restT = rig ? rig.restLocal[rig.j(rj)][1] : [0, 0, 0];
    pose[rj] = { r: [0, 0, 0, 1], t: [restT[0], restT[1], (e.t || restT)[2]] };
  }
  return pose;
}
export function eventsBetween(clip, t0, t1) {
  const D = +clip.duration_s, evs = clip.events || [];
  if (!evs.length || t1 <= t0) return [];
  if (clip.loop) {
    const out = [];
    let c = Math.floor(t0 / D);
    while (c * D < t1) { for (const e of evs) { const te = c * D + e.t; if (t0 < te && te <= t1) out.push([te, e.name]); } c += 1; }
    out.sort((a, b) => (a[0] - b[0]) || (a[1] < b[1] ? -1 : a[1] > b[1] ? 1 : 0));
    return out.map(x => x[1]);
  }
  return [...evs].sort((a, b) => a.t - b.t).filter(e => (t0 < e.t && e.t <= t1) || (t0 === 0.0 && e.t === 0.0 && t1 > 0)).map(e => e.name);
}

const OPS = { ">": (a, b) => a > b, ">=": (a, b) => a >= b, "<": (a, b) => a < b, "<=": (a, b) => a <= b, "==": (a, b) => a === b, "!=": (a, b) => a !== b };
Object.assign(OPS, { gt: OPS[">"], ge: OPS[">="], lt: OPS["<"], le: OPS["<="], eq: OPS["=="], ne: OPS["!="] });
const matchT = (t, params) => (t.when || []).every(([k, o, v]) => OPS[o](params[k], v));

export class Animator {
  constructor(rig, clips, graph) {
    this.rig = rig; this.clips = Object.fromEntries(clips.map(c => [c.name, c])); this.g = graph;
    this.params = { ...(graph.parameters || {}) };
    this.triggers = new Set(graph.triggers || []);
    this.state = graph.initial; this.phase = 0.0; this.timeIn = 0.0; this.prev = null;
    this.layers = graph.layers || [];
    const T = graph.transitions || [];
    this.order = T.map((_, i) => i).sort((a, b) => (-(T[a].priority || 0) + (T[b].priority || 0)) || (a - b));
    this.masks = this.layers.map(L => maskJoints(rig, L.mask));
  }
  stateClips(name) {
    const st = this.g.states[name];
    if (st.blend_space) {
      const bs = st.blend_space;
      const pts = bs.points.map(([a, c]) => [+a, c]).sort((x, y) => (x[0] - y[0]) || (x[1] < y[1] ? -1 : x[1] > y[1] ? 1 : 0));
      const v = +(this.params[bs.parameter] ?? 0.0);
      if (v <= pts[0][0]) return [[pts[0][1], 1.0]];
      if (v >= pts[pts.length - 1][0]) return [[pts[pts.length - 1][1], 1.0]];
      for (let i = 0; i < pts.length - 1; i++) {
        const [a, ca] = pts[i], [b, cb] = pts[i + 1];
        if (a <= v && v <= b) { const w = (v - a) / (b - a); return [[ca, 1.0 - w], [cb, w]]; }
      }
    }
    return [[st.clip, 1.0]];
  }
  rate(name) { const sp = +(this.g.states[name].speed ?? 1.0); let s = 0; for (const [c, w] of this.stateClips(name)) s += w / +this.clips[c].duration_s; return sp * s; }
  loops(name) { return this.stateClips(name).every(([c]) => this.clips[c].loop); }
  statePose(name, phase) {
    const cl = this.stateClips(name), poses = [], ws = [];
    for (const [c, w] of cl) {
      const clip = this.clips[c], D = +clip.duration_s, t = phase * D;
      let p = sampleClip(clip, clip.loop ? t : Math.min(t, D));
      if (clip.root_motion && (this.g.extract_root_motion ?? true)) p = stripRootMotion(p, clip, this.rig);
      poses.push(fillPose(this.rig, p)); ws.push(w);
    }
    return poses.length === 1 ? poses[0] : blendPoses(poses, ws);
  }
  advance(name, phase, dt) {
    let nw = phase + this.rate(name) * dt;
    if (!this.loops(name)) nw = Math.min(nw, 1.0);
    let ev = [], rd = [0, 0, 0], ry = 0.0;
    for (const [c, w] of this.stateClips(name)) {
      const clip = this.clips[c], D = +clip.duration_s, t0 = phase * D, t1 = nw * D;
      if (w >= 0.5) ev = ev.concat(eventsBetween(clip, t0, t1));
      if (clip.root_motion) { const [d, y] = rootMotion(clip, t0, t1); rd = [0, 1, 2].map(k => rd[k] + w * d[k]); ry += w * y; }
    }
    return [nw, ev, rd, ry];
  }
  blendWeight() { const p = this.prev; return p.duration <= 0 ? 1.0 : Math.min(1.0, p.elapsed / p.duration); }
  step(updates, dt) {
    Object.assign(this.params, updates || {});
    let fired = null;
    const blending = this.prev !== null;
    for (const i of this.order) {
      const t = this.g.transitions[i];
      if (!(t.from === this.state || t.from === "*") || t.to === this.state) continue;
      if (!matchT(t, this.params) || this.timeIn < +(t.min_time_s || 0)) continue;
      if (t.exit_time != null && this.phase < +t.exit_time - 1e-12) continue;
      if (blending) { const rule = t.interrupt || "none"; if (rule === "none" || (rule === "higher_priority" && (t.priority || 0) <= this.prev.priority)) continue; }
      fired = [i, t]; break;
    }
    const events = [];
    if (fired) {
      const t = fired[1];
      if (blending) this.prev = { pose: this.pose(), state: null, phase: 0.0, duration: +(t.blend_s || 0), elapsed: 0.0, priority: t.priority || 0, from: this.state };
      else this.prev = { pose: null, state: this.state, phase: this.phase, duration: +(t.blend_s || 0), elapsed: 0.0, priority: t.priority || 0, from: this.state };
      for (const [k] of t.when || []) if (this.triggers.has(k)) this.params[k] = false;
      this.state = t.to; this.phase = 0.0; this.timeIn = 0.0;
      events.push(`enter:${t.to}`);
    }
    let ev, rd, ry;
    [this.phase, ev, rd, ry] = this.advance(this.state, this.phase, dt);
    let w = 1.0;
    if (this.prev !== null) {
      this.prev.elapsed += dt;
      w = this.blendWeight();
      if (this.prev.state !== null && w < 1.0) {
        let ev2, rd2, ry2;
        [this.prev.phase, ev2, rd2, ry2] = this.advance(this.prev.state, this.prev.phase, dt);
        ev = ev.concat(ev2.filter(() => (1.0 - w) >= 0.5));
        rd = [0, 1, 2].map(k => rd[k] * w + rd2[k] * (1.0 - w));
        ry = ry * w + ry2 * (1.0 - w);
      }
      if (w >= 1.0) this.prev = null;
    }
    this.timeIn += dt;
    return { state: this.state, phase: this.phase, blend: w, events: events.concat(ev), root_delta: rd, root_yaw_delta: ry };
  }
  pose() {
    let cur = this.statePose(this.state, this.phase);
    if (this.prev !== null) {
      const w = this.blendWeight();
      const src = this.prev.pose !== null ? this.prev.pose : this.statePose(this.prev.state, this.prev.phase);
      if (w < 1.0) cur = blendPoses([src, cur], [1.0 - w, w]);
    }
    this.layers.forEach((L, i) => {
      const wt = L.weight_parameter ? +(this.params[L.weight_parameter] ?? L.weight ?? 1.0) : +(L.weight ?? 1.0);
      if (wt <= 0) return;
      const clip = this.clips[L.clip];
      let lp = fillPose(this.rig, sampleClip(clip, clip.loop ? this.timeIn : Math.min(this.timeIn, clip.duration_s)));
      if ((L.mode || "override") === "additive") lp = additiveDelta(lp, fillPose(this.rig, sampleClip(clip, 0.0)));
      cur = applyLayer(cur, lp, wt, this.masks[i], L.mode || "override");
    });
    return cur;
  }
}

export function runAnimator(rig, clips, graph, timeline, dt, poseEvery = 0) {
  const an = new Animator(rig, clips, graph), trace = [], poses = [];
  let root = [0, 0, 0], yaw = 0.0;
  timeline.forEach((upd, k) => {
    const r = an.step(upd, dt);
    const c = Math.cos(yaw), s = Math.sin(yaw), d = r.root_delta;
    root = [root[0] + c * d[0] - s * d[1], root[1] + s * d[0] + c * d[1], root[2] + d[2]];
    yaw += r.root_yaw_delta;
    trace.push({ tick: k, state: r.state, phase: r.phase, blend: r.blend, events: r.events });
    if (poseEvery && (k + 1) % poseEvery === 0) poses.push({ tick: k, pose: an.pose() });
  });
  return { final_state: an.state, trace, root_motion: { position: root, yaw }, poses, final_pose: an.pose() };
}

// -------------------------------------------------------------------------------------------- retargeting
const dirOf = (rig, i) => vnorm(vsub(rig.tail[i], rig.head[i]));
function hipsIndex(rig) {
  for (const n of rig.names) { const b = n.toLowerCase().split(":").pop(); if (b.endsWith("hips") || b.endsWith("pelvis")) return rig.index[n]; }
  return rig.root;
}
export function retargetPose(src, dst, mapping, pose, rootMode = "scaled") {
  const Gs = src.fk(pose), inv = {};
  for (const [s, d] of Object.entries(mapping)) inv[dst.index[d]] = src.index[s];
  const Gq = new Array(dst.names.length);
  for (const i of dst.order) {
    if (i in inv) {
      const si = inv[i];
      const delta = qmul(Gs[si][0], qconj(src.restGlobal[si][0])), align = qbetween(dirOf(dst, i), dirOf(src, si));
      Gq[i] = qnormalize(qmul(qmul(delta, align), dst.restGlobal[i][0]));
    } else {
      const p = dst.parent[i];
      Gq[i] = p >= 0 ? qnormalize(qmul(Gq[p], dst.restLocal[i][0])) : dst.restGlobal[i][0];
    }
  }
  const out = dst.poseFromGlobals(Gq);
  const hs = hipsIndex(src), hd = hipsIndex(dst);
  if (rootMode !== "none" && src.names[hs] in mapping) {
    let disp = vsub(Gs[hs][1], src.restGlobal[hs][1]);
    if (rootMode === "scaled") disp = vscale(disp, dst.restGlobal[hd][1][2] / Math.max(src.restGlobal[hs][1][2], 1e-9));
    const want = vadd(dst.restGlobal[hd][1], disp), p = dst.parent[hd];
    if (p >= 0) { const Gp = dst.fk(out)[p]; out[dst.names[hd]].t = qrot(qconj(Gp[0]), vsub(want, Gp[1])); }
    else out[dst.names[hd]].t = want;
  }
  return out;
}

// ------------------------------------------------------------------------------------- character controller
export const CONTROLLER_DEFAULTS = { radius: 0.35, height: 1.8, walk_speed: 1.4, run_speed: 3.5, sprint_speed: 6.0, accel: 14.0, decel: 18.0, air_accel: 3.0,
  turn_rate_deg: 720.0, gravity: 9.81, jump_height: 1.1, coyote_s: 0.12, step_height: 0.35, snap_down: 0.3, slope_limit_deg: 45.0, strafe: false };
export const newControllerState = (pos = [0, 0, 0], yaw = 0.0) => ({ pos: pos.map(Number), vel: [0, 0, 0], yaw: +yaw, grounded: true, air_time: 0.0, jump_held: false, t: 0.0, gait: "idle" });
function wrap(a) { while (a > Math.PI) a -= 2 * Math.PI; while (a < -Math.PI) a += 2 * Math.PI; return a; }
export function cameraBasis(camYaw) { const f = [Math.sin(camYaw), -Math.cos(camYaw)]; return [f, [f[1], -f[0]]]; }
function walls(terrain, z, p) { const lo = z + p.step_height + 1e-6, hi = z + p.height; return (terrain.boxes || []).filter(b => b.max[2] > lo && b.min[2] < hi); }
function pushOut(x, y, r, ws) {
  const hits = [];
  for (let pass = 0; pass < 3; pass++) {
    let moved = false;
    for (const b of ws) {
      const cx = Math.min(Math.max(x, b.min[0]), b.max[0]), cy = Math.min(Math.max(y, b.min[1]), b.max[1]);
      const dx = x - cx, dy = y - cy, d2 = dx * dx + dy * dy;
      if (d2 >= r * r) continue;
      let nx, ny;
      if (d2 < 1e-18) {
        const opts = [[x - b.min[0], -1.0, 0.0], [b.max[0] - x, 1.0, 0.0], [y - b.min[1], 0.0, -1.0], [b.max[1] - y, 0.0, 1.0]];
        opts.sort((p, q) => (p[0] - q[0]) || (p[1] - q[1]) || (p[2] - q[2]));
        const [dist, ox, oy] = opts[0];
        nx = ox; ny = oy; x = x + nx * (dist + r); y = y + ny * (dist + r);
      } else { const d = Math.sqrt(d2); nx = dx / d; ny = dy / d; x = cx + nx * r; y = cy + ny * r; }
      hits.push([nx, ny, b.id ?? "box"]); moved = true;
    }
    if (!moved) break;
  }
  return [x, y, hits];
}
export function controllerStep(p, s, inp, terrain, dt, camYaw = 0.0) {
  const ev = [];
  const mv = inp.move || [0, 0];
  let mx = +mv[0], my = +mv[1], mag = Math.sqrt(mx * mx + my * my);
  if (mag > 1.0) { mx /= mag; my /= mag; mag = 1.0; }
  const [f, r] = cameraBasis(camYaw);
  const wx = r[0] * mx + f[0] * my, wy = r[1] * mx + f[1] * my;
  const speed = inp.sprint ? p.sprint_speed : (inp.walk ? p.walk_speed : p.run_speed);
  const tvx = wx * speed, tvy = wy * speed;
  let [vx, vy, vz] = s.vel;
  const a = s.grounded ? (mag > 1e-6 ? p.accel : p.decel) : p.air_accel;
  let dvx = tvx - vx, dvy = tvy - vy;
  const dv = Math.sqrt(dvx * dvx + dvy * dvy), lim = a * dt;
  if (dv > lim) { dvx = dvx * lim / dv; dvy = dvy * lim / dv; }
  vx += dvx; vy += dvy;
  let want = null;
  if (p.strafe) want = camYaw; else if (mag > 1e-3) want = Math.atan2(wx, -wy);
  if (want !== null) { const d = wrap(want - s.yaw), mt = p.turn_rate_deg * DEG * dt; s.yaw = wrap(s.yaw + Math.max(-mt, Math.min(mt, d))); }
  const jump = !!inp.jump;
  if (jump && !s.jump_held && (s.grounded || s.air_time <= p.coyote_s) && vz <= 1e-9) {
    vz = Math.sqrt(2.0 * p.gravity * p.jump_height); s.grounded = false; s.air_time = p.coyote_s + 1.0; ev.push("jump");
  }
  s.jump_held = jump;
  const [x, y, z] = s.pos;
  let nx = x + vx * dt, ny = y + vy * dt;
  if (s.grounded) {
    const n = baseNormal(terrain, nx, ny), gb = ground(terrain, nx, ny, z, p.step_height);
    if (gb[2] === null && Math.acos(Math.max(-1.0, Math.min(1.0, n[2]))) / DEG > p.slope_limit_deg) {
      const up = vnorm([-n[0], -n[1], 0.0]), dot = vx * up[0] + vy * up[1];
      if (dot > 0) { vx -= dot * up[0]; vy -= dot * up[1]; nx = x + vx * dt; ny = y + vy * dt; ev.push("slope_blocked"); }
    }
  }
  let hits;
  [nx, ny, hits] = pushOut(nx, ny, p.radius, walls(terrain, z, p));
  for (const [hx, hy] of hits) { const dot = vx * hx + vy * hy; if (dot < 0) { vx -= dot * hx; vy -= dot * hy; } }
  if (hits.length) ev.push("wall");
  const was = s.grounded;
  let nz = z + vz * dt - 0.5 * p.gravity * dt * dt;
  vz -= p.gravity * dt;
  if (vz > 0) {
    for (const b of terrain.boxes || []) {
      if (b.min[2] >= z + p.height - 1e-9 && b.min[2] < nz + p.height) {
        const cx = Math.min(Math.max(nx, b.min[0]), b.max[0]), cy = Math.min(Math.max(ny, b.min[1]), b.max[1]);
        if ((nx - cx) ** 2 + (ny - cy) ** 2 < p.radius * p.radius) { nz = b.min[2] - p.height; vz = 0.0; ev.push("ceiling"); break; }
      }
    }
  }
  const [gz] = ground(terrain, nx, ny, Math.max(z, nz), p.step_height);
  if (nz <= gz || (was && vz <= 0 && nz - gz <= p.snap_down)) {
    if (!was) ev.push("land");
    if (was && gz > z + 1e-6) ev.push("step_up");
    nz = gz; vz = 0.0; s.grounded = true; s.air_time = 0.0;
  } else { s.grounded = false; s.air_time += dt; }
  s.pos = [nx, ny, nz]; s.vel = [vx, vy, vz]; s.t += dt;
  const hs = Math.sqrt(vx * vx + vy * vy);
  const gait = hs < 0.15 ? "idle" : (hs < 0.5 * (p.walk_speed + p.run_speed) ? "walk" : (hs < 0.5 * (p.run_speed + p.sprint_speed) ? "run" : "sprint"));
  s.gait = s.grounded ? gait : (vz > 0 ? "jump" : "fall");
  return ev;
}
export function simulateController(params, inputs, terrain, dt = 1 / 60, state = null) {
  const p = { ...CONTROLLER_DEFAULTS, ...(params || {}) };
  const s = state ? { ...state } : newControllerState();
  const rows = [], events = [];
  inputs.forEach((inp, k) => {
    for (const e of controllerStep(p, s, inp, terrain, dt, +(inp.camera_yaw || 0))) events.push({ tick: k, event: e });
    rows.push([...s.pos, ...s.vel, s.yaw]);
  });
  return { state: s, rows, events };
}

// ------------------------------------------------------------------------------------------- orbit camera
export const CAMERA_DEFAULTS = { distance: 4.0, min_distance: 0.6, pivot_height: 1.6, shoulder: 0.4, pitch_min_deg: -60.0, pitch_max_deg: 75.0, probe_radius: 0.2,
  recover_speed: 4.0, terrain_step: 0.1 };
export function orbitCameraStep(c, cs, target, look, terrain, dt) {
  cs.yaw = wrap(cs.yaw + look[0]);
  cs.pitch = Math.min(Math.max(cs.pitch + look[1], c.pitch_min_deg * DEG), c.pitch_max_deg * DEG);
  const [f, r] = cameraBasis(cs.yaw), cp = Math.cos(cs.pitch);
  const fwd = [f[0] * cp, f[1] * cp, -Math.sin(cs.pitch)];
  const pivot = [target[0] + r[0] * c.shoulder, target[1] + r[1] * c.shoulder, target[2] + c.pivot_height];
  const back = vscale(fwd, -1.0);
  let limit = c.distance;
  let [tHit, hit] = rayBoxes(terrain, pivot, back, c.distance + c.probe_radius);
  if (tHit !== null) limit = Math.min(limit, tHit - c.probe_radius);
  let k = 1;
  const st = c.terrain_step;
  while (k * st <= c.distance + c.probe_radius) {
    const q = vadd(pivot, vscale(back, k * st));
    if (q[2] < baseHeight(terrain, q[0], q[1]) + c.probe_radius * 0.5) {
      if (k * st - c.probe_radius < limit) { limit = k * st - c.probe_radius; hit = hit || "terrain"; }
      break;
    }
    k += 1;
  }
  limit = Math.max(c.min_distance, limit);
  const obstructed = limit < c.distance - 1e-9;
  if (limit < cs.dist) cs.dist = limit; else cs.dist = Math.min(limit, cs.dist + c.recover_speed * dt);
  return { position: vadd(pivot, vscale(back, cs.dist)), look_at: pivot, forward: fwd, distance: cs.dist, obstructed, hit: obstructed ? hit : null, yaw: cs.yaw, pitch: cs.pitch };
}

// --------------------------------------------------------------------------------- targeting / interaction
function los(terrain, a, b) { const d = vsub(b, a), L = vlen(d); if (L < 1e-9) return true; return rayBoxes(terrain, a, vscale(d, 1.0 / L), L)[0] === null; }
export function selectTargets(origin, yaw, candidates, maxDistance = 15.0, fovDeg = 90.0, terrain = null, eyeHeight = 1.5, current = null, cycle = 0, distanceWeight = 0.5) {
  const f = [Math.sin(yaw), -Math.cos(yaw)], eye = [origin[0], origin[1], origin[2] + eyeHeight], ok = [];
  for (const c of candidates) {
    const p = c.position, dx = p[0] - origin[0], dy = p[1] - origin[1], dist = Math.sqrt(dx * dx + dy * dy);
    if (dist > maxDistance || c.enabled === false) continue;
    const ang = dist < 1e-9 ? 0.0 : Math.acos(Math.max(-1.0, Math.min(1.0, (dx * f[0] + dy * f[1]) / dist))) / DEG;
    if (ang > fovDeg / 2) continue;
    if (terrain !== null && !los(terrain, eye, [p[0], p[1], p[2] + (c.height ?? eyeHeight)])) continue;
    ok.push({ id: c.id, distance: dist, angle_deg: ang, score: (ang / (fovDeg / 2)) * (1 - distanceWeight) + (dist / maxDistance) * distanceWeight - 0.1 * (c.priority || 0) });
  }
  ok.sort((a, b) => (a.score - b.score) || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
  let sel = null;
  if (ok.length) { const ids = ok.map(e => e.id); sel = (ids.includes(current) && cycle) ? ids[(((ids.indexOf(current) + cycle) % ids.length) + ids.length) % ids.length] : ids[0]; }
  return { selected: sel, candidates: ok };
}
export function interaction(origin, yaw, items, terrain = null, eyeHeight = 1.5) {
  const f = [Math.sin(yaw), -Math.cos(yaw)], out = [];
  let best = null;
  for (const it of items) {
    const p = it.position, dx = p[0] - origin[0], dy = p[1] - origin[1], dz = p[2] - origin[2], dist = Math.sqrt(dx * dx + dy * dy);
    if (dist > (it.radius ?? 1.5) || Math.abs(dz) > (it.max_height_diff ?? 1.5)) continue;
    const ang = dist < 1e-9 ? 0.0 : Math.acos(Math.max(-1.0, Math.min(1.0, (dx * f[0] + dy * f[1]) / dist))) / DEG;
    if (ang > (it.facing_deg ?? 70.0)) continue;
    if (terrain !== null && !los(terrain, [origin[0], origin[1], origin[2] + eyeHeight], [p[0], p[1], p[2] + 0.05])) continue;
    const e = { id: it.id, prompt: it.prompt || "interact", distance: dist, angle_deg: ang };
    out.push(e);
    if (best === null || dist < best.distance || (dist === best.distance && (ang < best.angle_deg || (ang === best.angle_deg && it.id < best.id)))) best = e;
  }
  out.sort((a, b) => (a.distance - b.distance) || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
  return { available: best, in_range: out };
}

// ------------------------------------------------------------------------------------------ NPC following
export class PathFollower {
  constructor(params, path, terrain, opts = {}) {
    this.p = { ...CONTROLLER_DEFAULTS, ...(params || {}) }; this.path = path; this.terrain = terrain;
    this.arrive = opts.arrive_radius ?? 0.3; this.look = opts.lookahead ?? 0.8; this.speedScale = opts.speed_scale ?? 1.0;
    this.s = newControllerState(opts.start || [path[0][0], path[0][1], ground(terrain, path[0][0], path[0][1])[0]]);
    this.s.yaw = Math.atan2(path[1][0] - path[0][0], -(path[1][1] - path[0][1]));
    this.wp = 1; this.reached = false; this.steps = 0;
  }
  step(dt) {
    if (this.reached) return true;
    const s = this.s, P = this.path, x = s.pos[0], y = s.pos[1];
    while (this.wp < P.length - 1 && Math.hypot(P[this.wp][0] - x, P[this.wp][1] - y) < this.look) this.wp += 1;
    const tx = P[this.wp][0] - x, ty = P[this.wp][1] - y, end = P[P.length - 1];
    const distEnd = Math.hypot(end[0] - x, end[1] - y);
    if (this.wp === P.length - 1 && distEnd < this.arrive && Math.hypot(s.vel[0], s.vel[1]) < 0.2) { this.reached = true; return true; }
    const d = Math.hypot(tx, ty), mag = Math.min(1.0, this.speedScale * (this.wp === P.length - 1 ? distEnd / 1.5 : 1.0));
    const mw = d > 1e-9 ? [tx / d * mag, ty / d * mag] : [0, 0];
    const [f, r] = cameraBasis(0.0);
    controllerStep(this.p, s, { move: [mw[0] * r[0] + mw[1] * r[1], mw[0] * f[0] + mw[1] * f[1]], walk: true }, this.terrain, dt, 0.0);
    this.steps += 1;
    return false;
  }
}
