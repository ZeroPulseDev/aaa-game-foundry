"""Character locomotion and third-person gameplay reference systems (deterministic, fixed timestep).

Character controller: kinematic capsule (feet position, radius, height) on a terrain (plane / heightfield base and
axis-aligned boxes). Grounded acceleration / deceleration toward walk / run / sprint target speeds, air control,
gravity, jumping with coyote time, ground detection and snapping, step-up onto box tops below step_height, slope
limit (steeper base terrain blocks uphill motion), wall collision as circle-vs-box push-out with velocity sliding,
ceiling clamp, facing that turns toward the movement direction at a limited rate (or follows the camera in strafe
mode), camera-relative input.

Assumptions / limitations: kinematic (no rigid-body dynamics, no mass, no pushing), walls are axis-aligned boxes,
the base terrain is never a wall (only too steep), one iteration of slide resolution per box (3 passes), no moving
platforms, no crouch or swim. Facing convention: yaw = rotation about +z of the model (0 = facing -Y), facing vector
(sin yaw, -cos yaw); camera yaw uses the same convention.

Third-person: orbit camera (yaw / pitch / distance, shoulder offset, obstruction pull-in against boxes and terrain,
smooth recovery), target selection (cone, distance, line of sight, cycling), interaction detection, NPC path following
on navigation output, and a combat hit-query interface (hitbox / hurtbox capsules on joints, timing windows from
animation events). The combat interface detects hits; health, reactions, blocking and combos are NOT implemented.
"""
from __future__ import annotations

import hashlib
import json
import math

from ..modeling.registry import OpError, op
from . import ground as GR
from .rig import Rig, tapply, tmul, qaxis, vadd, vdot, vlen, vnorm, vscale, vsub

CONTROLLER_DEFAULTS = {"radius": 0.35, "height": 1.8, "walk_speed": 1.4, "run_speed": 3.5, "sprint_speed": 6.0, "accel": 14.0, "decel": 18.0,
                       "air_accel": 3.0, "turn_rate_deg": 720.0, "gravity": 9.81, "jump_height": 1.1, "coyote_s": 0.12, "step_height": 0.35,
                       "snap_down": 0.3, "slope_limit_deg": 45.0, "strafe": False}


def params_with_defaults(p):
    out = dict(CONTROLLER_DEFAULTS, **(p or {}))
    unknown = sorted(set(out) - set(CONTROLLER_DEFAULTS))
    if unknown:
        raise OpError("E_PARAM", f"unknown controller parameters {unknown}", f"use {sorted(CONTROLLER_DEFAULTS)}")
    for k in ("radius", "height", "walk_speed", "run_speed", "sprint_speed", "accel", "decel", "gravity"):
        if not float(out[k]) > 0:
            raise OpError("E_PARAM", f"{k} must be > 0", "use positive SI values")
    if out["radius"] * 2 > out["height"]:
        raise OpError("E_PARAM", "capsule radius larger than half its height", "radius <= height / 2")
    return out


def new_state(position=(0.0, 0.0, 0.0), yaw=0.0):
    return {"pos": [float(c) for c in position], "vel": [0.0, 0.0, 0.0], "yaw": float(yaw), "grounded": True, "air_time": 0.0, "jump_held": False, "t": 0.0}


def _wrap(a):
    while a > math.pi:
        a -= 2 * math.pi
    while a < -math.pi:
        a += 2 * math.pi
    return a


def camera_basis(cam_yaw):
    f = [math.sin(cam_yaw), -math.cos(cam_yaw)]
    r = [f[1], -f[0]]
    return f, r


def _walls(terrain, z, p):
    lo, hi = z + p["step_height"] + 1e-6, z + p["height"]
    return [b for b in terrain.get("boxes", []) if b["max"][2] > lo and b["min"][2] < hi]


def _push_out(x, y, r, walls):
    hits = []
    for _ in range(3):
        moved = False
        for b in walls:
            cx = min(max(x, b["min"][0]), b["max"][0])
            cy = min(max(y, b["min"][1]), b["max"][1])
            dx, dy = x - cx, y - cy
            d2 = dx * dx + dy * dy
            if d2 >= r * r:
                continue
            if d2 < 1e-18:  # centre inside the box: leave by the nearest face
                opts = [(x - b["min"][0], -1.0, 0.0), (b["max"][0] - x, 1.0, 0.0), (y - b["min"][1], 0.0, -1.0), (b["max"][1] - y, 0.0, 1.0)]
                dist, nx, ny = min(opts)
                x, y = x + nx * (dist + r), y + ny * (dist + r)
            else:
                d = math.sqrt(d2)
                nx, ny = dx / d, dy / d
                x, y = cx + nx * r, cy + ny * r
            hits.append((nx, ny, b.get("id", "box")))
            moved = True
        if not moved:
            break
    return x, y, hits


def controller_step(p, s, inp, terrain, dt, cam_yaw=0.0):
    """Advance the controller state s in place by dt. inp: {move: [x right, y forward], sprint, walk, jump}."""
    ev = []
    mv = inp.get("move", [0.0, 0.0])
    mx, my = float(mv[0]), float(mv[1])
    mag = math.sqrt(mx * mx + my * my)
    if mag > 1.0:
        mx, my, mag = mx / mag, my / mag, 1.0
    f, r = camera_basis(cam_yaw)
    wx, wy = r[0] * mx + f[0] * my, r[1] * mx + f[1] * my
    speed = p["sprint_speed"] if inp.get("sprint") else (p["walk_speed"] if inp.get("walk") else p["run_speed"])
    tvx, tvy = wx * speed, wy * speed  # wx, wy already scaled by stick magnitude
    vx, vy, vz = s["vel"]
    if s["grounded"]:
        a = p["accel"] if mag > 1e-6 else p["decel"]
    else:
        a = p["air_accel"]
    dvx, dvy = tvx - vx, tvy - vy
    dv = math.sqrt(dvx * dvx + dvy * dvy)
    lim = a * dt
    if dv > lim:
        dvx, dvy = dvx * lim / dv, dvy * lim / dv
    vx, vy = vx + dvx, vy + dvy
    # facing
    want = None
    if p["strafe"]:
        want = cam_yaw
    elif mag > 1e-3:
        want = math.atan2(wx, -wy)
    if want is not None:
        d = _wrap(want - s["yaw"])
        mt = math.radians(p["turn_rate_deg"]) * dt
        s["yaw"] = _wrap(s["yaw"] + max(-mt, min(mt, d)))
    # jump
    jump = bool(inp.get("jump"))
    if jump and not s["jump_held"] and (s["grounded"] or s["air_time"] <= p["coyote_s"]) and vz <= 1e-9:
        vz = math.sqrt(2.0 * p["gravity"] * p["jump_height"])
        s["grounded"] = False
        s["air_time"] = p["coyote_s"] + 1.0
        ev.append("jump")
    s["jump_held"] = jump
    x, y, z = s["pos"]
    # horizontal move with slope limit and walls
    nx, ny = x + vx * dt, y + vy * dt
    if s["grounded"]:
        n = GR.base_normal(terrain, nx, ny)
        gz_box = GR.ground(terrain, nx, ny, z, p["step_height"])
        if gz_box[2] is None and math.degrees(math.acos(max(-1.0, min(1.0, n[2])))) > p["slope_limit_deg"]:
            up = vnorm([-n[0], -n[1], 0.0])  # horizontal uphill direction
            dot = vx * up[0] + vy * up[1]
            if dot > 0:
                vx, vy = vx - dot * up[0], vy - dot * up[1]
                nx, ny = x + vx * dt, y + vy * dt
                ev.append("slope_blocked")
    nx, ny, hits = _push_out(nx, ny, p["radius"], _walls(terrain, z, p))
    for hx, hy, _ in hits:
        dot = vx * hx + vy * hy
        if dot < 0:
            vx, vy = vx - dot * hx, vy - dot * hy
    if hits:
        ev.append("wall")
    # vertical
    was = s["grounded"]
    nz = z + vz * dt - 0.5 * p["gravity"] * dt * dt  # exact ballistic step (apex = jump_height)
    vz -= p["gravity"] * dt
    if vz > 0:  # ceiling
        for b in terrain.get("boxes", []):
            if b["min"][2] >= z + p["height"] - 1e-9 and b["min"][2] < nz + p["height"]:
                cx = min(max(nx, b["min"][0]), b["max"][0])
                cy = min(max(ny, b["min"][1]), b["max"][1])
                if (nx - cx) ** 2 + (ny - cy) ** 2 < p["radius"] * p["radius"]:
                    nz, vz = b["min"][2] - p["height"], 0.0
                    ev.append("ceiling")
                    break
    gz, gn, gbox = GR.ground(terrain, nx, ny, max(z, nz), p["step_height"])
    if nz <= gz or (was and vz <= 0 and nz - gz <= p["snap_down"]):
        if not was:
            ev.append("land")
        if was and gz > z + 1e-6:
            ev.append("step_up")
        nz, vz = gz, 0.0
        s["grounded"], s["air_time"] = True, 0.0
    else:
        s["grounded"] = False
        s["air_time"] += dt
    s["pos"], s["vel"] = [nx, ny, nz], [vx, vy, vz]
    s["t"] += dt
    hs = math.sqrt(vx * vx + vy * vy)
    gait = "idle" if hs < 0.15 else ("walk" if hs < 0.5 * (p["walk_speed"] + p["run_speed"]) else ("run" if hs < 0.5 * (p["run_speed"] + p["sprint_speed"]) else "sprint"))
    s["gait"] = gait if s["grounded"] else ("jump" if vz > 0 else "fall")
    return ev


def state_checksum(states):
    return hashlib.sha256(json.dumps([[round(c, 9) + 0.0 for c in st] for st in states]).encode()).hexdigest()[:16]


def simulate_controller(params, inputs, terrain, dt=1 / 60, state=None, cam_yaws=None, sample_every=1):
    p = params_with_defaults(params)
    GR.check_terrain(terrain)
    s = dict(state) if state else new_state()
    s.setdefault("jump_held", False)
    samples, events, rows = [], [], []
    for k, inp in enumerate(inputs):
        cy = cam_yaws[k] if cam_yaws is not None else float(inp.get("camera_yaw", 0.0))
        ev = controller_step(p, s, inp, terrain, dt, cy)
        for e in ev:
            events.append({"tick": k, "event": e})
        rows.append(s["pos"] + s["vel"] + [s["yaw"]])
        if sample_every and (k + 1) % sample_every == 0:
            samples.append({"t": round(s["t"], 9), "pos": list(s["pos"]), "vel": list(s["vel"]), "yaw": s["yaw"], "grounded": s["grounded"], "gait": s["gait"]})
    return {"state": s, "samples": samples, "events": events, "checksum": state_checksum(rows)}


# --------------------------------------------------------------------------------------------- orbit camera
CAMERA_DEFAULTS = {"distance": 4.0, "min_distance": 0.6, "pivot_height": 1.6, "shoulder": 0.4, "pitch_min_deg": -60.0, "pitch_max_deg": 75.0,
                   "probe_radius": 0.2, "recover_speed": 4.0, "terrain_step": 0.1}


def orbit_camera_step(cfg, cs, target_pos, look, terrain, dt):
    """cs: {yaw, pitch, dist}; look: [dyaw, dpitch] in radians this tick. Returns camera pose dict."""
    c = cfg
    cs["yaw"] = _wrap(cs["yaw"] + look[0])
    cs["pitch"] = min(max(cs["pitch"] + look[1], math.radians(c["pitch_min_deg"])), math.radians(c["pitch_max_deg"]))
    f, r = camera_basis(cs["yaw"])
    cp = math.cos(cs["pitch"])
    fwd = [f[0] * cp, f[1] * cp, -math.sin(cs["pitch"])]
    pivot = [target_pos[0] + r[0] * c["shoulder"], target_pos[1] + r[1] * c["shoulder"], target_pos[2] + c["pivot_height"]]
    back = vscale(fwd, -1.0)
    limit = c["distance"]
    t_hit, hit = GR.ray_boxes(terrain, pivot, back, c["distance"] + c["probe_radius"])
    if t_hit is not None:
        limit = min(limit, t_hit - c["probe_radius"])
        hit = hit
    k, st = 1, c["terrain_step"]
    while k * st <= c["distance"] + c["probe_radius"]:  # terrain below the camera ray
        q = vadd(pivot, vscale(back, k * st))
        if q[2] < GR.base_height(terrain, q[0], q[1]) + c["probe_radius"] * 0.5:
            if k * st - c["probe_radius"] < limit:
                limit = k * st - c["probe_radius"]
                hit = hit or "terrain"
            break
        k += 1
    limit = max(c["min_distance"], limit)
    obstructed = limit < c["distance"] - 1e-9
    if limit < cs["dist"]:
        cs["dist"] = limit  # pull in immediately (never clip through)
    else:
        cs["dist"] = min(limit, cs["dist"] + c["recover_speed"] * dt)
    pos = vadd(pivot, vscale(back, cs["dist"]))
    return {"position": pos, "look_at": pivot, "forward": fwd, "distance": cs["dist"], "obstructed": obstructed, "hit": hit if obstructed else None,
            "yaw": cs["yaw"], "pitch": cs["pitch"]}


# ---------------------------------------------------------------------------------- targeting / interaction
def _los(terrain, a, b):
    d = vsub(b, a)
    L = vlen(d)
    if L < 1e-9:
        return True
    t, _ = GR.ray_boxes(terrain, a, vscale(d, 1.0 / L), L)
    return t is None


def select_targets(origin, yaw, candidates, max_distance=15.0, fov_deg=90.0, terrain=None, eye_height=1.5, current=None, cycle=0, distance_weight=0.5):
    f = [math.sin(yaw), -math.cos(yaw)]
    eye = [origin[0], origin[1], origin[2] + eye_height]
    ok = []
    for c in candidates:
        p = c["position"]
        dx, dy = p[0] - origin[0], p[1] - origin[1]
        dist = math.sqrt(dx * dx + dy * dy)
        if dist > max_distance or c.get("enabled", True) is False:
            continue
        ang = 0.0 if dist < 1e-9 else math.degrees(math.acos(max(-1.0, min(1.0, (dx * f[0] + dy * f[1]) / dist))))
        if ang > fov_deg / 2:
            continue
        aim = [p[0], p[1], p[2] + c.get("height", eye_height)]
        if terrain is not None and not _los(terrain, eye, aim):
            continue
        score = (ang / (fov_deg / 2)) * (1 - distance_weight) + (dist / max_distance) * distance_weight - 0.1 * c.get("priority", 0)
        ok.append({"id": c["id"], "distance": dist, "angle_deg": ang, "score": score})
    ok.sort(key=lambda e: (e["score"], e["id"]))
    sel = None
    if ok:
        ids = [e["id"] for e in ok]
        if current in ids and cycle:
            sel = ids[(ids.index(current) + cycle) % len(ids)]
        else:
            sel = ids[0]
    return {"selected": sel, "candidates": ok}


def interaction(origin, yaw, interactables, terrain=None, eye_height=1.5):
    f = [math.sin(yaw), -math.cos(yaw)]
    best = None
    out = []
    for it in interactables:
        p = it["position"]
        dx, dy, dz = p[0] - origin[0], p[1] - origin[1], p[2] - origin[2]
        dist = math.sqrt(dx * dx + dy * dy)
        if dist > it.get("radius", 1.5) or abs(dz) > it.get("max_height_diff", 1.5):
            continue
        ang = 0.0 if dist < 1e-9 else math.degrees(math.acos(max(-1.0, min(1.0, (dx * f[0] + dy * f[1]) / dist))))
        if ang > it.get("facing_deg", 70.0):
            continue
        if terrain is not None and not _los(terrain, [origin[0], origin[1], origin[2] + eye_height], [p[0], p[1], p[2] + 0.05]):
            continue
        e = {"id": it["id"], "prompt": it.get("prompt", "interact"), "distance": dist, "angle_deg": ang}
        out.append(e)
        if best is None or (dist, ang, it["id"]) < (best["distance"], best["angle_deg"], best["id"]):
            best = e
    return {"available": best, "in_range": sorted(out, key=lambda e: (e["distance"], e["id"]))}


# ------------------------------------------------------------------------------------------ NPC following
def follow_path(params, path, terrain, dt=1 / 60, max_steps=6000, arrive_radius=0.3, lookahead=0.8, speed_scale=1.0, start=None):
    p = params_with_defaults(params)
    if len(path) < 2:
        raise OpError("E_PATH", "path needs at least two points", "pass the navigation path as world points")
    s = new_state(start or [path[0][0], path[0][1], GR.ground(terrain, path[0][0], path[0][1])[0]])
    s["yaw"] = math.atan2(path[1][0] - path[0][0], -(path[1][1] - path[0][1]))
    wp = 1
    traj = []
    for k in range(max_steps):
        x, y = s["pos"][0], s["pos"][1]
        while wp < len(path) - 1 and math.hypot(path[wp][0] - x, path[wp][1] - y) < lookahead:
            wp += 1
        tx, ty = path[wp][0] - x, path[wp][1] - y
        dist_end = math.hypot(path[-1][0] - x, path[-1][1] - y)
        if wp == len(path) - 1 and dist_end < arrive_radius and math.hypot(s["vel"][0], s["vel"][1]) < 0.2:
            return {"reached": True, "steps": k, "time_s": k * dt, "trajectory": traj, "final": list(s["pos"])}
        d = math.hypot(tx, ty)
        mag = min(1.0, speed_scale * (dist_end / 1.5 if wp == len(path) - 1 else 1.0))
        mv_world = [tx / d * mag, ty / d * mag] if d > 1e-9 else [0.0, 0.0]
        f, r = camera_basis(0.0)  # camera yaw 0: forward = -Y, right = -X
        mv = [mv_world[0] * r[0] + mv_world[1] * r[1], mv_world[0] * f[0] + mv_world[1] * f[1]]
        controller_step(p, s, {"move": mv, "walk": True}, terrain, dt, 0.0)
        if k % 6 == 0:
            traj.append([round(s["pos"][0], 6), round(s["pos"][1], 6), round(s["pos"][2], 6)])
    return {"reached": False, "steps": max_steps, "time_s": max_steps * dt, "trajectory": traj, "final": list(s["pos"])}


def grid_path_to_world(path, cell_m=1.0, origin=(0.0, 0.0), z=0.0):
    return [[origin[0] + (c[0] + 0.5) * cell_m, origin[1] + (c[1] + 0.5) * cell_m, z] for c in path]


# ----------------------------------------------------------------------------------------------- combat
def seg_seg_dist(p1, q1, p2, q2):
    d1, d2, r = vsub(q1, p1), vsub(q2, p2), vsub(p1, p2)
    a, e, f = vdot(d1, d1), vdot(d2, d2), vdot(d2, r)
    if a <= 1e-12 and e <= 1e-12:
        return vlen(r)
    if a <= 1e-12:
        s, t = 0.0, min(max(f / e, 0.0), 1.0)
    else:
        c = vdot(d1, r)
        if e <= 1e-12:
            s, t = min(max(-c / a, 0.0), 1.0), 0.0
        else:
            b = vdot(d1, d2)
            den = a * e - b * b
            s = min(max((b * f - c * e) / den, 0.0), 1.0) if den > 1e-12 else 0.0
            t = (b * s + f) / e
            if t < 0.0:
                s, t = min(max(-c / a, 0.0), 1.0), 0.0
            elif t > 1.0:
                s, t = min(max((b - c) / a, 0.0), 1.0), 1.0
    c1, c2 = vadd(p1, vscale(d1, s)), vadd(p2, vscale(d2, t))
    return vlen(vsub(c1, c2))


def _world(rig, G, root_tf, joint, a, b):
    i = rig.j(joint)
    T = tmul(root_tf, G[i])
    return tapply(T, a), tapply(T, b)


def hit_query(attacker, defenders, attack, frames):
    """attacker / defenders: {skeleton, position, yaw}; attack: {hitboxes: [{joint, a, b, radius}], window: [t0, t1] | events: [start, end], damage};
    frames: [{t, attacker_pose, defender_poses: {id: pose}}]."""
    ra = Rig(attacker["skeleton"])
    rds = {d["id"]: Rig(d["skeleton"]) for d in defenders}
    w = attack.get("window")
    if not (isinstance(w, (list, tuple)) and len(w) == 2 and w[1] >= w[0]):
        raise OpError("E_ATTACK", "attack window must be [start_s, end_s]", "derive it from the clip's animation events (e.g. hit_start / hit_end)")
    for d in defenders:
        if not d.get("hurtboxes") or not all(isinstance(h, dict) and "joint" in h and "radius" in h for h in d["hurtboxes"]):
            raise OpError("E_HURTBOX", f"defender {d.get('id')!r} needs hurtboxes [{{joint, radius}}]", "use the character's collision.hurtboxes (character.build_skeleton)")
    if not attack.get("hitboxes"):
        raise OpError("E_ATTACK", "attack needs hitboxes [{joint, radius}]", "attach hitbox capsules to the striking joints")
    ta = (qaxis([0.0, 0.0, 1.0], attacker.get("yaw", 0.0)), list(attacker.get("position", [0, 0, 0])))
    hits, done, checks = [], set(), 0
    for fr in frames:
        if not (w[0] <= fr["t"] <= w[1]):
            continue
        Ga = ra.fk(fr.get("attacker_pose") or {})
        hb = [(_world(ra, Ga, ta, h["joint"], h.get("a", [0, 0, 0]), h.get("b", ra.tail_local[ra.j(h["joint"])])), h["radius"], h["joint"]) for h in attack["hitboxes"]]
        for d in defenders:
            if d["id"] in done:
                continue
            rd = rds[d["id"]]
            Gd = rd.fk((fr.get("defender_poses") or {}).get(d["id"]) or {})
            td = (qaxis([0.0, 0.0, 1.0], d.get("yaw", 0.0)), list(d.get("position", [0, 0, 0])))
            for hz in d["hurtboxes"]:
                i = rd.j(hz["joint"])
                A = tapply(tmul(td, Gd[i]), [0.0, 0.0, 0.0])
                B = tapply(tmul(td, Gd[i]), rd.tail_local[i])
                for (p, q), rad, hj in hb:
                    checks += 1
                    if seg_seg_dist(p, q, A, B) <= rad + hz["radius"]:
                        hits.append({"t": fr["t"], "defender": d["id"], "hitbox": hj, "hurtbox": hz["joint"], "damage": attack.get("damage", 0)})
                        done.add(d["id"])
                        break
                if d["id"] in done:
                    break
    return {"hits": hits, "checks": checks, "window": list(w),
            "note": "hit detection interface only: health, hit reactions, blocking, combos and networking are not implemented"}


# -------------------------------------------------------------------------------------------------- ops
_TERRAIN = {"type": "object", "default": {"base": {"type": "plane", "z": 0.0}}, "doc": "{base: plane|heightfield, boxes: [{min, max, id}]}"}


@op("character.controller_simulate", "L", "Deterministic kinematic character controller: camera-relative input, walk / run / sprint speeds with acceleration and deceleration, air control, gravity, jumping with coyote time, ground detection and snapping, step-up, slope limit, wall sliding against boxes, ceiling clamp, rate-limited facing (or strafe), fixed timestep.",
    params={"inputs": {"type": "list", "doc": "per tick: {move: [right, forward] in camera space, sprint, walk, jump, camera_yaw}"}, "terrain": _TERRAIN,
            "params": {"type": "object", "default": None, "doc": "overrides of " + ", ".join(CONTROLLER_DEFAULTS)},
            "dt": {"type": "number", "min": 1e-4, "max": 0.1, "default": 1 / 60}, "state": {"type": "object", "default": None},
            "sample_every": {"type": "integer", "min": 0, "default": 1}},
    returns={"type": "object", "doc": "{state, samples: [{t, pos, vel, yaw, grounded, gait}], events: [{tick, event}], checksum}"},
    validation=["jump apex = jump_height within 2 %", "never ends inside a wall box", "same inputs give the same checksum"],
    failure_modes=[{"code": "E_PARAM", "when": "unknown or non-positive parameter", "hint": "see the defaults list"},
                   {"code": "E_TERRAIN", "when": "terrain malformed", "hint": "pass {base, boxes}"}])
def controller_simulate(inputs, terrain=None, params=None, dt=1 / 60, state=None, sample_every=1):
    return simulate_controller(params, inputs, terrain or {"base": {"type": "plane", "z": 0.0}}, dt, state, None, sample_every)


@op("camera.orbit_follow", "L", "Third-person orbit camera over a target trajectory: yaw / pitch from look input with pitch limits, shoulder offset, obstruction handling (pull in against boxes and terrain, never through geometry; smooth recovery), returning camera position, look-at and the ground-plane basis for camera-relative movement.",
    params={"targets": {"type": "list", "doc": "target (character feet) positions per tick"}, "look": {"type": "list", "default": None, "doc": "[dyaw, dpitch] radians per tick"},
            "terrain": _TERRAIN, "config": {"type": "object", "default": None, "doc": "overrides of " + ", ".join(CAMERA_DEFAULTS)},
            "initial": {"type": "object", "default": None, "doc": "{yaw, pitch_deg}"}, "dt": {"type": "number", "min": 1e-4, "max": 0.1, "default": 1 / 60}},
    returns={"type": "object", "doc": "{frames: [{position, look_at, distance, obstructed, hit, yaw, pitch}], obstructed_frames, min_distance}"},
    validation=["camera segment pivot -> position never intersects a box", "pitch stays within limits"])
def orbit_follow(targets, terrain=None, look=None, config=None, initial=None, dt=1 / 60):
    cfg = dict(CAMERA_DEFAULTS, **(config or {}))
    terrain = GR.check_terrain(terrain or {"base": {"type": "plane", "z": 0.0}})
    ini = initial or {}
    cs = {"yaw": float(ini.get("yaw", 0.0)), "pitch": math.radians(float(ini.get("pitch_deg", 15.0))), "dist": cfg["distance"]}
    frames = []
    for k, tp in enumerate(targets):
        lk = look[k] if look and k < len(look) else [0.0, 0.0]
        frames.append(orbit_camera_step(cfg, cs, tp, lk, terrain, dt))
    return {"frames": frames, "obstructed_frames": sum(1 for f in frames if f["obstructed"]), "min_distance": min((f["distance"] for f in frames), default=None)}


@op("gameplay.target_select", "L", "Target selection for third-person / action games: candidates within distance and a facing cone, optional line of sight against terrain boxes, scored by angle and distance (plus priority), with deterministic cycling from the current target.",
    params={"origin": {"type": "list"}, "yaw": {"type": "number"}, "candidates": {"type": "list", "doc": "[{id, position, height?, priority?, enabled?}]"},
            "max_distance": {"type": "number", "min": 0.1, "default": 15.0}, "fov_deg": {"type": "number", "min": 1.0, "max": 360.0, "default": 90.0},
            "terrain": {"type": "object", "default": None}, "current": {"type": "string", "default": None}, "cycle": {"type": "integer", "default": 0}},
    returns={"type": "object", "doc": "{selected, candidates: [{id, distance, angle_deg, score}]}"})
def target_select(origin, yaw, candidates, max_distance=15.0, fov_deg=90.0, terrain=None, current=None, cycle=0):
    return select_targets(origin, yaw, candidates, max_distance, fov_deg, terrain, current=current, cycle=cycle)


@op("gameplay.interaction_query", "L", "Interaction detection: interactables within their radius and height band, inside a facing cone and with line of sight; returns the best prompt and everything in range.",
    params={"origin": {"type": "list"}, "yaw": {"type": "number"}, "interactables": {"type": "list", "doc": "[{id, position, radius, facing_deg, prompt, max_height_diff}]"},
            "terrain": {"type": "object", "default": None}},
    returns={"type": "object", "doc": "{available: {id, prompt, distance, angle_deg} | null, in_range}"})
def interaction_query(origin, yaw, interactables, terrain=None):
    return interaction(origin, yaw, interactables, terrain)


@op("gameplay.npc_follow_path", "L", "NPC movement along a navigation path: drives the character controller with look-ahead waypoint steering and arrival slowdown over a world-space path (or a grid path from nav.grid_path with cell size), on the same terrain; reports arrival, time and trajectory.",
    params={"path": {"type": "list", "doc": "world points [[x, y, z], ...] or grid cells [[x, y], ...] with cell_m"}, "terrain": _TERRAIN,
            "cell_m": {"type": "number", "default": None, "doc": "set when path holds grid cells"}, "origin": {"type": "list", "default": [0.0, 0.0]},
            "params": {"type": "object", "default": None}, "dt": {"type": "number", "min": 1e-4, "max": 0.1, "default": 1 / 60},
            "max_steps": {"type": "integer", "min": 1, "max": 200000, "default": 6000}, "arrive_radius": {"type": "number", "min": 0.05, "default": 0.3},
            "lookahead": {"type": "number", "min": 0.1, "default": 0.8}},
    returns={"type": "object", "doc": "{reached, steps, time_s, trajectory, final}"},
    failure_modes=[{"code": "E_PATH", "when": "fewer than two points", "hint": "pass a navigation path"}])
def npc_follow_path(path, terrain=None, cell_m=None, origin=(0.0, 0.0), params=None, dt=1 / 60, max_steps=6000, arrive_radius=0.3, lookahead=0.8):
    terrain = GR.check_terrain(terrain or {"base": {"type": "plane", "z": 0.0}})
    pts = grid_path_to_world(path, cell_m, origin) if cell_m else path
    return follow_path(params, pts, terrain, dt, max_steps, arrive_radius, lookahead)


@op("combat.hit_query", "L", "Combat-system interface: hitbox capsules on attacker joints vs hurtbox capsules on defender joints over posed frames, active only inside the attack timing window (from animation events), one hit per defender per attack; reports hit time, joints and the declared damage. Health, reactions, blocking and combos are not implemented.",
    params={"attacker": {"type": "object", "doc": "{skeleton, position, yaw}"}, "defenders": {"type": "list", "doc": "[{id, skeleton, position, yaw, hurtboxes: [{joint, radius}]}]"},
            "attack": {"type": "object", "doc": "{hitboxes: [{joint, radius, a?, b?}], window: [start_s, end_s], damage}"},
            "frames": {"type": "list", "doc": "[{t, attacker_pose, defender_poses: {id: pose}}]"}},
    returns={"type": "object", "doc": "{hits: [{t, defender, hitbox, hurtbox, damage}], checks, window, note}"},
    failure_modes=[{"code": "E_ATTACK", "when": "missing or inverted timing window, or no hitboxes", "hint": "derive the window from the clip's hit events"},
                   {"code": "E_HURTBOX", "when": "a defender has no hurtboxes", "hint": "use the character's collision.hurtboxes"}])
def combat_hit_query(attacker, defenders, attack, frames):
    return hit_query(attacker, defenders, attack, frames)
