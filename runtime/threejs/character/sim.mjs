// Character fixture simulation (renderer-independent): player controller + animator, orbit camera, NPC path follower,
// targeting, interaction and reset, all through ../foundry-character.mjs. Used by main.mjs (three.js rendering) and by
// tests/test_character_integration.py through Node (node character/sim_selftest.mjs), so the scripted scenario is
// verified even when the browser test is deferred.
import * as R from "../foundry-runtime.mjs";
import * as C from "../foundry-character.mjs";

export const LOOK_RATE = 2.6; // rad/s at full look deflection

export function createSim(data) {
  const rig = new C.Rig(data.skeleton), DT = data.dt;
  const P = { ...C.CONTROLLER_DEFAULTS, ...data.controller }, CAM = { ...C.CAMERA_DEFAULTS, ...data.camera };
  const sim = { rig, DT, P, CAM, data, stepper: new R.FixedStepper(DT, 8), lastCam: null, prompt: null };
  const rising = (name, v) => { const r = v && !sim.latches[name]; sim.latches[name] = v; return r; };

  sim.reset = () => {
    sim.ps = C.newControllerState(data.player_start, 0.0);
    sim.cs = { ...data.camera_initial };
    sim.npcForward = true; sim.follower = new C.PathFollower({}, data.npc_path, data.terrain);
    sim.player = new C.Animator(rig, data.clips, data.graph); sim.npc = new C.Animator(rig, data.clips, data.graph);
    sim.targetId = null; sim.eventLog = []; sim.time = 0; sim.latches = {}; sim.opened = {}; sim.lastCam = null;
    sim.flags = { states: new Set(), events: new Set(), apex: 0, camObstructed: false, npcLoops: 0, blendSeen: false };
  };
  sim.reset();
  sim.candidates = () => [...data.targets, { id: "npc", position: sim.follower.s.pos, height: 1.5 }];

  sim.fixedStep = (a, look) => {
    const ps = sim.ps, f = sim.flags;
    const ev = C.controllerStep(P, ps, { move: [a.move_x, a.move_y], sprint: a.sprint, walk: a.walk, jump: a.jump }, data.terrain, DT, sim.cs.yaw);
    const hs = Math.hypot(ps.vel[0], ps.vel[1]);
    const upd = { speed: hs, grounded: ps.grounded, vertical_speed: ps.vel[2], turn: 0.0 };
    if (ev.includes("jump")) Object.assign(upd, { jump: true, grounded: true }); // the jump starts from the ground this tick
    if (rising("turn_left", a.turn_left) && hs < 0.2) upd.turn = 1.0;
    if (rising("turn_right", a.turn_right) && hs < 0.2) upd.turn = -1.0;
    const r = sim.player.step(upd, DT);
    ps.yaw += r.root_yaw_delta; // turn-in-place clips rotate the character through their root motion
    for (const e of [...ev, ...r.events]) { sim.eventLog.push(`${sim.time.toFixed(2)} ${e}`); f.events.add(e.startsWith("enter:") ? e : e.replace(/_[LR]$/, "")); }
    if (sim.eventLog.length > 7) sim.eventLog.splice(0, sim.eventLog.length - 7);
    f.states.add(r.state); f.apex = Math.max(f.apex, ps.pos[2]); f.blendSeen = f.blendSeen || r.blend < 1.0;
    const cam = C.orbitCameraStep(CAM, sim.cs, ps.pos, look, data.terrain, DT);
    f.camObstructed = f.camObstructed || cam.obstructed;
    if (sim.follower.step(DT)) { // NPC walks the nav path back and forth
      const path = sim.npcForward ? [...data.npc_path].reverse() : data.npc_path;
      sim.npcForward = !sim.npcForward; f.npcLoops++;
      sim.follower = new C.PathFollower({}, path, data.terrain, { start: sim.follower.s.pos });
    }
    sim.npc.step({ speed: Math.hypot(sim.follower.s.vel[0], sim.follower.s.vel[1]), grounded: true, vertical_speed: 0.0, turn: 0.0 }, DT);
    sim.time += DT;
    return cam;
  };

  sim.update = (frameDt, pressed) => {
    const a = R.resolveInput(data.input_map, "on_foot", pressed);
    if (rising("reset", a.reset)) sim.reset();
    if (rising("target", a.target)) sim.targetId = C.selectTargets(sim.ps.pos, sim.ps.yaw, sim.candidates(), 15.0, 120.0, data.terrain, 1.5, sim.targetId, sim.targetId ? 1 : 0).selected;
    sim.prompt = C.interaction(sim.ps.pos, sim.ps.yaw, data.interactables, data.terrain).available;
    if (rising("interact", a.interact) && sim.prompt) { sim.opened[sim.prompt.id] = !sim.opened[sim.prompt.id]; sim.eventLog.push(`${sim.time.toFixed(2)} interact:${sim.prompt.id}`); sim.flags.events.add("interact"); }
    let first = true;
    sim.stepper.advance(frameDt, () => {
      const k = Math.max(frameDt, DT) * LOOK_RATE, look = first ? [a.look_x * k, a.look_y * k * 0.6] : [0, 0];
      first = false; sim.lastCam = sim.fixedStep(a, look);
    });
    return a;
  };
  return sim;
}

// ------------------------------------------------------------------------------------------- scripted test
const W = { "keyboard:W": 1 };
export const SCRIPT_FRAMES = 720;
export function script(f) {
  // idle, run, sprint, jump, stop, turn in place (Q), swing the camera ~180 deg (look right), run back towards the
  // target dummies (camera-relative W), cycle the target (Tab), idle
  return f < 30 ? {} : f < 150 ? W : f < 210 ? { ...W, "keyboard:Shift": 1 } : f === 210 ? { ...W, "keyboard:Space": 1 } : f < 300 ? W : f < 360 ? {} : f === 360 ? { "keyboard:Q": 1 }
    : f < 450 ? {} : f < 523 ? { "keyboard:ArrowRight": 1 } : f < 640 ? W : f === 640 ? { "keyboard:Tab": 1 } : {};
}

/** Run the scripted session at a fixed 60 Hz frame time; onFrame(f) lets the renderer draw. Returns {checks, metrics}. */
export function runScript(sim, onFrame = null) {
  const FR = 1 / 60, P = sim.P, CAM = sim.CAM, out = { checks: {}, metrics: {} };
  const check = (k, ok, v) => { out.checks[k] = { ok: !!ok, value: v }; };
  let runSpeed = 0, sprintSpeed = 0, finite = true, yaw0 = 0, cam0 = 0, camMin = Infinity, camMax = 0;
  const npcStart = [...sim.follower.s.pos];
  for (let f = 0; f < SCRIPT_FRAMES; f++) {
    sim.update(FR, script(f));
    const ps = sim.ps, hs = Math.hypot(ps.vel[0], ps.vel[1]);
    if (f === 149) runSpeed = hs;
    if (f === 209) sprintSpeed = hs;
    if (f === 359) yaw0 = ps.yaw;
    if (f === 449) { out.metrics.turn_yaw_deg = (ps.yaw - yaw0) * 180 / Math.PI; cam0 = sim.cs.yaw; }
    if (f === 480) out.metrics.camera_yaw_change = sim.cs.yaw - cam0;
    finite = finite && [...ps.pos, ...ps.vel, ps.yaw].every(Number.isFinite);
    if (sim.lastCam) { camMin = Math.min(camMin, sim.lastCam.distance); camMax = Math.max(camMax, sim.lastCam.distance); }
    if (onFrame) onFrame(f);
  }
  const fl = sim.flags;
  check("run_speed_mps", Math.abs(runSpeed - P.run_speed) < 0.05, runSpeed);
  check("sprint_speed_mps", Math.abs(sprintSpeed - P.sprint_speed) < 0.05, sprintSpeed);
  check("jump_apex_m", fl.apex > 1.0 && fl.apex < 1.2, fl.apex);
  check("animator_states_visited", ["locomotion", "jump", "turn_left"].every(s => fl.states.has(s)), [...fl.states].sort());
  check("animator_blending", fl.blendSeen, fl.blendSeen);
  check("footstep_events", fl.events.has("footstep"), [...fl.events].sort());
  check("turn_in_place_root_motion_deg", Math.abs(out.metrics.turn_yaw_deg - 90) < 2, out.metrics.turn_yaw_deg);
  check("camera_look_changes_yaw", Math.abs(out.metrics.camera_yaw_change) > 0.5, out.metrics.camera_yaw_change);
  check("camera_distance_m", camMin >= CAM.min_distance - 1e-9 && camMax <= CAM.distance + 1e-9, [camMin, camMax]);
  check("npc_moved_on_nav_path_m", Math.hypot(sim.follower.s.pos[0] - npcStart[0], sim.follower.s.pos[1] - npcStart[1]) > 3 || fl.npcLoops > 0, sim.follower.s.pos);
  check("target_selected", sim.targetId !== null, sim.targetId);
  check("state_finite", finite, finite);
  out.metrics.final = { pos: sim.ps.pos, yaw: sim.ps.yaw, state: sim.player.state, npc: sim.follower.s.pos, time_s: sim.time };
  return out;
}

export function checkReset(sim) {
  sim.update(1 / 60, { "keyboard:R": 1 }); sim.update(1 / 60, {});
  const d = Math.hypot(sim.ps.pos[0] - sim.data.player_start[0], sim.ps.pos[1] - sim.data.player_start[1]);
  return { ok: d < 0.1, value: sim.ps.pos };
}
