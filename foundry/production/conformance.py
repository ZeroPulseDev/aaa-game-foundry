"""Cross-runtime conformance: run identical deterministic fixtures through the Python reference implementations, the
JavaScript runtime adapter (runtime/threejs) and the standalone C++ vehicle model (runtime/cpp), and compare with
documented tolerances. Missing toolchains are reported as ``blocked`` (never as passed).

Tolerances (absolute):
  exact      grid paths, route node / edge sequences, input actions, fixed-step counts, schema verdicts, traffic counters
  1e-9       route lengths, route progress, traffic vehicle s / v / x / y, chase-camera positions, HUD rects, ECS values
  1e-6       vehicle state after 8.5 s (transcendental functions may differ by ~1 ulp between libm implementations)
  1e-9       character sections (FK, skinning, constraints, IK, FABRIK, foot placement, clip sampling / blending, animator,
             retargeting, controller, orbit camera, targeting, interaction); animator states / events and targeting order are exact
"""
from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from . import fixtures as FX
from . import animation, characters, gameplay, ik, locomotion, navigation, retarget, rig, schemas, traffic, vehicle

ROOT = Path(__file__).resolve().parents[2]
JS_DIR = ROOT / "runtime" / "threejs"
CPP_DIR = ROOT / "runtime" / "cpp"
TOL = {"character": 1e-9, "route": 1e-9, "progress": 1e-9, "traffic": 1e-9, "camera": 1e-9, "hud": 1e-9, "ecs": 1e-9, "vehicle": 1e-6, "fixed": 1e-12}

ECS = {"entities": [{"transform": {"x": 0.0, "y": 0.0}, "velocity": {"vx": 3.0, "vy": -1.25}, "drag": {"k": 0.4}},
                    {"transform": {"x": 5.0, "y": 2.0, "z": 1.0}, "velocity": {"vx": -0.5, "vz": 0.25}, "lifetime": {"t": 0.0}},
                    {"lifetime": {"t": 1.5}}],
       "systems": ["linear_drag", "integrate_velocity", "lifetime"], "steps": 240, "dt": 1 / 60}
SAVE = {"state": {"money": 1200, "cars": ["car_coupe"], "progress": {"intro": True}, "settings": {"invert_y": False, "volume": 7}},
        "version": 2, "required": ["money", "cars"], "migrations": {"1": {"to": 2, "rename": {"credits": "money"}, "add": {"cars": []}}},
        "legacy": {"version": 1, "state": {"credits": 300}}}
PRESSED = [{"keyboard:W": 1}, {"keyboard:W": 1, "keyboard:A": 1, "keyboard:D": 1}, {"gamepad:RightTrigger": 0.6, "gamepad:LeftStickX": -0.35},
           {"keyboard:S": 1, "keyboard:Space": 1, "gamepad:LeftStickX": 0.9, "keyboard:D": 1}, {}]
SCHEMA_CASES = [("road_network", FX.CITY, ""), ("vehicle", {"params": FX.VEHICLE, "segments": FX.VEHICLE_SCHEDULE}, ""),
                ("vehicle", {"segments": [{"duration_s": -1, "throttle": 2}], "params": {"drive": "4wd", "bogus": 1}}, ""),
                ("vehicle", {"x": 0, "y": 0, "yaw": 0, "vx": -1, "vy": 0, "yaw_rate": 0, "steer": 0, "gear": 0, "t": 0, "odometer": 0}, "/$defs/state"),
                ("input_map", FX.INPUT_MAP, ""), ("hud_layout", {"widgets": FX.HUD_BOUND}, ""), ("traffic", {"network": FX.CITY, "signals": FX.CITY_SIGNALS}, ""),
                ("navigation", {"grid": FX.NAV_GRID, "start": [0, 0], "goal": [4, 3]}, ""), ("navigation", {"grid": [], "start": [0], "goal": "x"}, ""),
                ("material", FX.MATERIALS[3], ""), ("material", {"name": "bad name", "base_color": "#zzzzzz", "metallic": 2}, ""),
                ("animation_graph", FX.LOCOMOTION_GRAPH, ""),
                ("animation_graph", {"initial": "a", "states": {"a": {"clip": "x"}}, "transitions": [{"from": "a", "to": "b", "interrupt": "sometimes", "exit_time": 2}]}, ""),
                ("skeleton", {"joints": [{"name": "a", "head": [0, 0, 0], "tail": [0, 0, 1], "constraint": {"type": "hinge"}}, {"name": "b", "head": [0, 0, 1], "tail": [0, 0, 2],
                                                                                                                              "rest_rotation": [0, 0, 1]}]}, ""),
                ("character_controller", {"inputs": [{"move": [0, 1], "jump": True}], "terrain": FX.ARENA, "params": {"radius": -1, "slope_limit_deg": 120}}, "")]
TRAFFIC_STEPS = 1200


def character_case():
    ch = characters.build({})
    short = characters.build(FX.CHAR_SHORT)
    mesh = characters.build_mesh(ch, sides=6, rings=2)
    clips = animation.procedural_clips(ch, fps=20)
    src, dst = rig.Rig(ch["skeleton"]), rig.Rig(short["skeleton"])
    mp, err, _, _ = retarget.plan_mapping(src, dst)
    assert not err, err
    pose = {"spine": {"r": [0.06, 0.02, -0.03, 0.9975]}, "upperarm_L": {"r": [0.1, -0.35, 0.25, 0.9]}, "forearm_L": {"r": [0.0, 0.0, -0.55, 0.83]},
            "thigh_R": {"r": [-0.3, 0.05, 0.0, 0.95]}, "shin_R": {"r": [0.45, 0.0, 0.0, 0.89]}, "hips": {"t": [0.02, -0.05, 0.95]}}
    bad = {"shin_L": {"r": [-0.5, 0.0, 0.0, 0.8660254]}, "forearm_L": {"r": [0.3826834, 0.0, 0.0, 0.9238795]}, "upperarm_R": {"r": [0.0, 0.8, 0.0, 0.6]}}
    cam_yaws = [0.0] * 90 + [0.0] * 90 + [1.2] * 150 + [0.4] * 90
    moves = ([{"move": [0.0, 1.0]}] * 90 + [{"move": [-1.0, 0.5], "sprint": True}] * 90 + [{"move": [0.0, 1.0], "jump": True}] * 2
             + [{"move": [0.3, 1.0]}] * 148 + [{"move": [0.0, 0.0]}] * 30 + [{"move": [1.0, 0.0], "walk": True}] * 60)
    inputs = [dict(m, camera_yaw=c) for m, c in zip(moves, cam_yaws)]
    return {
        "skeleton": ch["skeleton"], "short": short["skeleton"], "mapping": mp, "mesh": {k: mesh[k] for k in ("positions", "joints", "weights")},
        "pose": pose, "bad_pose": bad, "clips": clips, "graph": FX.LOCOMOTION_GRAPH, "timeline": FX.LOCOMOTION_TIMELINE, "dt": 1 / 60,
        "ik": [{"upper": "upperarm_L", "mid": "forearm_L", "end": "hand_L", "target": [0.45, -0.35, 1.25], "pole": [0.6, 0.3, 1.2]},
               {"upper": "thigh_R", "mid": "shin_R", "end": "foot_R", "target": [-0.12, -0.25, 0.35], "pole": [-0.1, -1.0, 0.5]},
               {"upper": "upperarm_R", "mid": "forearm_R", "end": "hand_R", "target": [-2.0, 0.0, 1.4], "pole": None}],
        "fabrik": {"points": [[0, 0, 0], [0, 0, 1], [0, 0, 2], [0, 0, 3]], "target": [1.5, 0.2, 2.0], "max_angle_deg": 60},
        "foot": {"terrain": {"base": {"type": "plane", "z": 0.0, "slope": [0.0, 0.12]}, "boxes": [{"id": "step", "min": [0.0, -0.5, 0.0], "max": [0.5, 0.5, 0.18]}]},
                 "legs": [{"thigh": "thigh_L", "shin": "shin_L", "foot": "foot_L"}, {"thigh": "thigh_R", "shin": "shin_R", "foot": "foot_R"}]},
        "sample": {"clip": "walk", "times": [0.0, 0.37, 0.81, 1.9]},
        "controller": {"inputs": inputs, "terrain": FX.ARENA, "dt": 1 / 60},
        "camera": {"targets": [[0.0, -6.0 - 0.05 * k, 0.0] for k in range(80)], "looks": [[0.02, 0.004 * ((k % 7) - 3)] for k in range(80)],
                   "terrain": FX.ARENA, "initial": {"yaw": 3.0, "pitch": 0.25, "dist": 4.0}, "dt": 1 / 60},
        "targets": {"origin": [0.0, 0.0, 0.0], "yaw": 3.14159, "terrain": FX.ARENA,
                    "candidates": [{"id": "a", "position": [0.5, 4.0, 0.0]}, {"id": "b", "position": [-0.5, 7.0, 0.0]}, {"id": "c", "position": [2.5, 5.0, 0.0], "priority": 1},
                                   {"id": "d", "position": [0.0, -3.0, 0.0]}, {"id": "e", "position": [3.0, 3.5, 0.0], "enabled": False}]},
        "interact": {"origin": [-2.0, -4.25, 0.0], "yaw": -1.5707963, "terrain": FX.ARENA,
                     "items": [{"id": "crate", "position": [-3.2, -4.25, 0.6], "radius": 1.6, "prompt": "open crate"}, {"id": "door", "position": [-2.0, -3.2, 1.0]},
                               {"id": "far", "position": [-9.0, -4.0, 0.5]}, {"id": "behind", "position": [-0.8, -4.25, 0.5]}]},
    }


def character_python(c):
    """Python reference results for the character sections (shapes mirrored by runtime/threejs/conformance.mjs)."""
    R, S = rig.Rig(c["skeleton"]), rig.Rig(c["short"])
    out = {}
    G = R.fk(c["pose"])
    out["fk"] = [[list(g[0]), list(g[1])] for g in G]
    out["skin"] = rig.lbs(R, c["mesh"], c["pose"])[0]
    cp, viol = rig.apply_constraints_pose(R, c["bad_pose"])
    out["constraints"] = {"pose": cp, "violations": viol}
    out["ik"] = []
    for k in c["ik"]:
        r = ik.limb_ik(R, {}, k["upper"], k["mid"], k["end"], k["target"], k["pole"])
        out["ik"].append({"pose": r["pose"], "reachable": r["reachable"], "reached": r["reached"], "error_m": r["error_m"], "end_position": r["end_position"]})
    f = c["fabrik"]
    r = ik.fabrik_chain(f["points"], f["target"], max_angle_deg=f["max_angle_deg"])
    out["fabrik"] = {"positions": r["positions"], "iterations": r["iterations"], "error_m": r["error_m"]}
    r = ik.foot_placement_pose(R, {}, c["foot"]["terrain"], c["foot"]["legs"])
    out["foot"] = {"pose": r["pose"], "pelvis_drop_m": r["pelvis_drop_m"], "feet": r["feet"]}
    clips = {cl["name"]: cl for cl in c["clips"]}
    out["sample"] = [animation.fill_pose(R, animation.sample_clip(clips[c["sample"]["clip"]], t)) for t in c["sample"]["times"]]
    walk, run = (animation.fill_pose(R, animation.sample_clip(clips[n], 0.3)) for n in ("walk", "run"))
    idle = animation.fill_pose(R, animation.sample_clip(clips["idle"], 0.7))
    b = animation.blend_poses([walk, run], [0.35, 0.65])
    b = animation.apply_layer(b, idle, 0.6, animation.mask_joints(R, "upper_body"), "override")
    b = animation.apply_layer(b, animation.additive_delta(run, walk), 0.5, animation.mask_joints(R, "lower_body"), "additive")
    out["blend"] = b
    a = animation.run_animator(R, c["clips"], c["graph"], c["timeline"], c["dt"])
    out["animator"] = {"states": [t["state"] for t in a["trace"]], "events": [t["events"] for t in a["trace"]], "phases": [t["phase"] for t in a["trace"]],
                       "blends": [t["blend"] for t in a["trace"]], "root_motion": a["root_motion"], "final_pose": a["final_pose"]}
    out["retarget"] = retarget.retarget_pose_rigs(R, S, c["mapping"], c["pose"])
    p = locomotion.params_with_defaults({})
    s = locomotion.new_state()
    rows, events = [], []
    for k, inp in enumerate(c["controller"]["inputs"]):
        for e in locomotion.controller_step(p, s, inp, c["controller"]["terrain"], c["controller"]["dt"], float(inp.get("camera_yaw", 0.0))):
            events.append([k, e])
        rows.append(s["pos"] + s["vel"] + [s["yaw"]])
    out["controller"] = {"rows": rows, "events": events}
    cam = c["camera"]
    cfg, cs = dict(locomotion.CAMERA_DEFAULTS), dict(cam["initial"])
    out["camera"] = []
    for tgt, look in zip(cam["targets"], cam["looks"]):
        r = locomotion.orbit_camera_step(cfg, cs, tgt, look, cam["terrain"], cam["dt"])
        out["camera"].append({"position": r["position"], "distance": r["distance"], "obstructed": r["obstructed"], "hit": r["hit"]})
    t = c["targets"]
    out["targets"] = locomotion.select_targets(t["origin"], t["yaw"], t["candidates"], terrain=t["terrain"])
    t = c["interact"]
    out["interact"] = locomotion.interaction(t["origin"], t["yaw"], t["items"], terrain=t["terrain"])
    return out


def character_compare(py, js):
    rep = {}
    for k in ("fk", "skin", "constraints", "ik", "fabrik", "foot", "sample", "blend", "retarget", "controller", "camera", "targets", "interact"):
        d = _maxdiff(py[k], js[k])
        rep[k] = {"ok": d <= TOL["character"], "max_abs_diff": d, "tolerance": TOL["character"]}
    pa, ja = py["animator"], js["animator"]
    exact = pa["states"] == ja["states"] and pa["events"] == ja["events"]
    d = _maxdiff({k: pa[k] for k in ("phases", "blends", "root_motion", "final_pose")}, {k: ja[k] for k in ("phases", "blends", "root_motion", "final_pose")})
    rep["animator"] = {"ok": exact and d <= TOL["character"], "max_abs_diff": d, "tolerance": TOL["character"], "note": f"{len(pa['states'])} ticks; states and events equal: {exact}"}
    return rep


def build_case():
    lg = navigation.lane_graph(FX.CITY)
    cam_path = [[i * 0.5, 0.02 * i * i * 0.01, 0.0] for i in range(120)]
    return {
        "nav": {"grid": FX.NAV_GRID, "start": [0, 0], "goal": [11, 7]},
        "nav_unreachable": {"grid": ["..#..", "..#..", "..#.."], "start": [0, 0], "goal": [4, 0]},
        "route": {"network": FX.CITY, "start": "gS2", "goal": "gW", "metric": "time"},
        "progress": {"points": [[0, 0, 0], [100, 0, 0], [100, 50, 0], [40, 80, 0]], "position": [97.0, 31.5]},
        "vehicle": {"params": FX.VEHICLE, "segments": FX.VEHICLE_SCHEDULE, "dt": 1 / 120, "sample_every": 60},
        "vehicle_resume": {"params": FX.VEHICLE, "segments_a": FX.VEHICLE_SCHEDULE[:2], "segments_b": FX.VEHICLE_SCHEDULE[2:], "dt": 1 / 120},
        "traffic": {"network": FX.CITY, "lane_graph": lg, "signals": FX.CITY_SIGNALS, "spawns": FX.CITY_SPAWNS, "initial_vehicles": FX.CITY_INITIAL,
                    "seed": 7, "dt": 0.05, "steps": TRAFFIC_STEPS},
        "camera": {"path": cam_path, "dt": 1 / 60, "distance": 6.0, "height": 2.0, "stiffness": 8.0},
        "input": {"input_map": FX.INPUT_MAP, "context": "driving", "pressed_list": PRESSED},
        "ecs": ECS, "save": SAVE,
        "hud": {"widgets": FX.HUD_BOUND, "data": {"vehicle": {"speed_kph": 87.4, "gear": 3}, "race": {"position": 2}, "traffic": {"active": 12}},
                "resolution": [2560, 1080]},
        "fixed": {"frame_dts": [0.016, 0.017, 0.033, 0.25, 0.008, 0.0, 0.1], "dt": 1 / 120, "max_substeps": 8},
        "schema": [{"name": n, "data": d, "fragment": f} for n, d, f in SCHEMA_CASES],
        "character": character_case(),
    }


def python_results(case):
    out = {}

    def guard(k, f):
        try:
            out[k] = f()
        except Exception as e:  # noqa: BLE001  (OpError carries code / message / hint)
            out[k] = {"error": e.as_dict() if hasattr(e, "as_dict") else {"code": "E_PY", "message": str(e)}}
    c = case
    guard("nav", lambda: navigation.grid_path(c["nav"]["grid"], c["nav"]["start"], c["nav"]["goal"]))
    guard("nav_unreachable", lambda: navigation.grid_path(c["nav_unreachable"]["grid"], c["nav_unreachable"]["start"], c["nav_unreachable"]["goal"]))
    guard("route", lambda: navigation.route(c["route"]["network"], c["route"]["start"], c["route"]["goal"], c["route"]["metric"]))
    guard("progress", lambda: navigation.progress([list(map(float, p)) for p in c["progress"]["points"]], c["progress"]["position"]))

    def veh():
        s, samples, _, _ = vehicle.run(c["vehicle"]["params"], c["vehicle"]["segments"], c["vehicle"]["dt"], None, c["vehicle"]["sample_every"])
        return {"state": s, "samples": samples}
    guard("vehicle", veh)

    def resume():
        vr = c["vehicle_resume"]
        a, _, _, _ = vehicle.run(vr["params"], vr["segments_a"], vr["dt"])
        b, _, _, _ = vehicle.run(vr["params"], vr["segments_b"], vr["dt"], vehicle.deserialize_state(vehicle.serialize_state(a)))
        return {"state": b}
    guard("vehicle_resume", resume)

    def traf():
        t = c["traffic"]
        sim = traffic.TrafficSim(t["network"], t["signals"], t["spawns"], t["initial_vehicles"], t["seed"], t["dt"], lane_graph_data=t["lane_graph"])
        for _ in range(t["steps"]):
            sim.step()
        return {"metrics": sim.report(), "vehicles": sim.vehicles()}
    guard("traffic", traf)
    guard("camera", lambda: gameplay.chase_camera(c["camera"]["path"], c["camera"]["dt"], c["camera"]["distance"], c["camera"]["height"], c["camera"]["stiffness"])["positions"])
    guard("input", lambda: [gameplay.resolve_input(c["input"]["input_map"], c["input"]["context"], p) for p in c["input"]["pressed_list"]])
    guard("ecs", lambda: {k: v for k, v in gameplay.ecs_simulate(**c["ecs"]).items() if k != "checksum"})
    guard("save", lambda: gameplay.save_roundtrip(**c["save"]))
    guard("hud", lambda: gameplay.hud_bind(c["hud"]["widgets"], c["hud"]["data"], c["hud"]["resolution"]))
    guard("fixed", lambda: gameplay.fixed_steps(c["fixed"]["frame_dts"], c["fixed"]["dt"], c["fixed"]["max_substeps"]))
    guard("schema", lambda: [{"valid": (r := schemas.validate(s["name"] + ("#" + s["fragment"] if s["fragment"] else ""), s["data"]))["valid"],
                              "errors": sorted([e["path"], e["code"]] for e in r["errors"] if e["code"] != "E_SCHEMA_VERSION")} for s in c["schema"]])
    if "character" in c:
        guard("character", lambda: character_python(c["character"]))
    return out


def _maxdiff(a, b):
    """Max abs difference between two nested numeric structures (inf if shapes differ)."""
    if isinstance(a, bool) or isinstance(b, bool):
        return 0.0 if a == b else math.inf
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b))
    if isinstance(a, dict) and isinstance(b, dict):
        if set(a) != set(b):
            return math.inf
        return max([_maxdiff(a[k], b[k]) for k in a] or [0.0])
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        if len(a) != len(b):
            return math.inf
        return max([_maxdiff(x, y) for x, y in zip(a, b)] or [0.0])
    return 0.0 if a == b else math.inf


def compare(py, js):
    rep = {}

    def put(k, ok, diff=None, tol=None, note=""):
        rep[k] = {"ok": bool(ok), "max_abs_diff": diff, "tolerance": tol, **({"note": note} if note else {})}
    for k in ("nav",):
        put(k, py[k]["path"] == js[k]["path"] and py[k]["cost"] == js[k]["cost"] and py[k]["expanded"] == js[k]["expanded"], 0.0 if py[k] == js[k] else None, "exact")
    put("nav_unreachable", py["nav_unreachable"].get("error", {}).get("code") == js["nav_unreachable"].get("error", {}).get("code") == "E_UNREACHABLE", None, "exact error code")
    d = _maxdiff(py["route"]["length_m"], js["route"]["length_m"]) + _maxdiff(py["route"]["time_s"], js["route"]["time_s"])
    put("route", py["route"]["nodes"] == js["route"]["nodes"] and py["route"]["edges"] == js["route"]["edges"] and d <= TOL["route"], d, TOL["route"])
    d = _maxdiff({k: py["progress"][k] for k in ("s", "total", "lateral_m")}, {k: js["progress"][k] for k in ("s", "total", "lateral_m")})
    put("progress", d <= TOL["progress"] and py["progress"]["segment"] == js["progress"]["segment"], d, TOL["progress"])
    for k in ("vehicle", "vehicle_resume"):
        d = _maxdiff({x: py[k]["state"][x] for x in vehicle.STATE_KEYS}, {x: js[k]["state"][x] for x in vehicle.STATE_KEYS})
        if k == "vehicle":
            d = max(d, _maxdiff(py[k]["samples"], js[k]["samples"]))
        put(k, d <= TOL["vehicle"], d, TOL["vehicle"])
    pm, jm = py["traffic"]["metrics"], js["traffic"]["metrics"]
    counters = [x for x in pm if isinstance(pm[x], int) and not isinstance(pm[x], bool)]
    cnt_ok = all(pm[x] == jm.get(x) for x in counters)
    pv = [[v["id"], v["segment"], v["s"], v["v"], v["x"], v["y"]] for v in py["traffic"]["vehicles"]]
    jv = [[v["id"], v["segment"], v["s"], v["v"], v["x"], v["y"]] for v in js["traffic"]["vehicles"]]
    d = _maxdiff(pv, jv)
    put("traffic", cnt_ok and d <= TOL["traffic"], d, TOL["traffic"], f"{len(pv)} active vehicles after {TRAFFIC_STEPS} steps; counters equal: {cnt_ok}")
    d = _maxdiff(py["camera"], js["camera"])
    put("camera", d <= TOL["camera"], d, TOL["camera"])
    put("input", py["input"] == js["input"], 0.0 if py["input"] == js["input"] else None, "exact")
    d = _maxdiff(py["ecs"]["snapshot"], js["ecs"]["snapshot"])
    put("ecs", d <= TOL["ecs"], d, TOL["ecs"])
    ps, jsv = py["save"], js["save"]
    put("save", ps["ok"] == jsv["ok"] and ps["roundtrip_equal"] == jsv["roundtrip_equal"] and ps["bytes"] == jsv["bytes"] and ps.get("migrated_version") == jsv.get("migrated_version"),
        None, "exact")
    pr = {k: v["rect"] for k, v in py["hud"]["widgets"].items()}
    jr = {k: v["rect"] for k, v in js["hud"]["widgets"].items()}
    d = _maxdiff(pr, jr)
    texts = {k: v["text"] for k, v in py["hud"]["widgets"].items()} == {k: v["text"] for k, v in js["hud"]["widgets"].items()}
    put("hud", d <= TOL["hud"] and texts and py["hud"]["unresolved"] == js["hud"]["unresolved"], d, TOL["hud"])
    d = _maxdiff(py["fixed"]["alphas"], js["fixed"]["alphas"])
    put("fixed", py["fixed"]["steps"] == js["fixed"]["steps"] and py["fixed"]["dropped_steps"] == js["fixed"]["dropped_steps"] and d <= TOL["fixed"], d, TOL["fixed"])
    put("schema", py["schema"] == js["schema"], None, "exact verdicts and (path, code) error sets")
    if "character" in py:
        for k, v in character_compare(py["character"], js["character"]).items():
            rep["character." + k] = v
    return rep


def run_js(case, timeout=120):
    node = shutil.which("node")
    if not node:
        return {"blocked": "Node.js not found on PATH"}
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "case.json"
        p.write_text(json.dumps(case), encoding="utf-8")
        r = subprocess.run([node, str(JS_DIR / "conformance.mjs"), str(p), str(schemas.SCHEMA_DIR)], capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        return {"error": (r.stderr or r.stdout)[-2000:]}
    return {"results": json.loads(r.stdout), "node": node}


def python_vs_js():
    case = build_case()
    py = python_results(case)
    js = run_js(case)
    if "results" not in js:
        return {"status": "blocked" if "blocked" in js else "error", **js}
    errs = {k: v["error"] for k, v in js["results"].items() if isinstance(v, dict) and "error" in v and k != "nav_unreachable"}
    if errs:
        return {"status": "error", "js_errors": errs}
    rep = compare(py, js["results"])
    return {"status": "pass" if all(v["ok"] for v in rep.values()) else "fail", "sections": rep}


def character_vs_js():
    """Character sections only (Python vs runtime/threejs/foundry-character.mjs); blocked when Node.js is missing."""
    case = {"character": character_case()}
    py = character_python(case["character"])
    js = run_js(case)
    if "results" not in js:
        return {"status": "blocked" if "blocked" in js else "error", **js}
    jr = js["results"].get("character", {})
    if "error" in jr:
        return {"status": "error", "js_errors": jr["error"]}
    rep = character_compare(py, jr)
    return {"status": "pass" if all(v["ok"] for v in rep.values()) else "fail", "sections": rep}


# ---------------------------------------------------------------------------------------------------- C++
def find_msvc():
    """vcvars64.bat of a locally installed Visual Studio (detected, never installed)."""
    if os.name != "nt":
        return None
    vswhere = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
    cands = []
    if vswhere.is_file():
        r = subprocess.run([str(vswhere), "-all", "-products", "*", "-requires", "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-property", "installationPath"],
                           capture_output=True, text=True)
        cands += [Path(x.strip()) for x in r.stdout.splitlines() if x.strip()]
    for c in cands:
        b = c / "VC" / "Auxiliary" / "Build" / "vcvars64.bat"
        if b.is_file():
            return b
    return None


def find_cxx():
    for n in ("g++", "clang++"):
        p = shutil.which(n)
        if p:
            return ("gnu", p)
    v = find_msvc()
    return ("msvc", str(v)) if v else None


def build_cpp(out_dir):
    tc = find_cxx()
    if not tc:
        return {"blocked": "no C++ toolchain found (g++, clang++ or Visual Studio C++ tools)"}
    out_dir = Path(out_dir)
    exe = out_dir / ("vehicle_sim.exe" if os.name == "nt" else "vehicle_sim")
    src = CPP_DIR / "src" / "vehicle_sim_main.cpp"
    inc = CPP_DIR / "include"
    if tc[0] == "gnu":
        cmd = [tc[1], "-std=c++17", "-O2", "-ffp-contract=off", "-I", str(inc), str(src), "-o", str(exe)]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    else:
        bat = out_dir / "build.bat"
        bat.write_text(f'@echo off\r\ncall "{tc[1]}" >nul\r\ncl /nologo /std:c++17 /O2 /fp:precise /EHsc /I "{inc}" "{src}" /Fe:"{exe}" /Fo:"{out_dir}\\\\"\r\n', encoding="utf-8")
        r = subprocess.run(["cmd", "/c", str(bat)], capture_output=True, text=True, timeout=300, cwd=out_dir)
    if r.returncode != 0 or not exe.is_file():
        return {"error": (r.stdout + r.stderr)[-3000:], "toolchain": tc[0]}
    return {"exe": str(exe), "toolchain": tc[0]}


def cpp_case_text(params, segments, dt):
    p, _ = vehicle.params_with_defaults(params)
    lines = [f"dt {dt!r}"]
    for k, v in sorted(p.items()):
        if k == "gear_ratios":
            lines.append("gear_ratios " + " ".join(repr(float(x)) for x in v))
        elif k == "kinematic_blend_mps":
            lines.append(f"kinematic_blend_mps {float(v[0])!r} {float(v[1])!r}")
        elif k == "drive":
            lines.append(f"drive {v}")
        else:
            lines.append(f"{k} {float(v)!r}")
    for sg in segments:
        mu = sg.get("mu")
        lines.append(f"segment {float(sg['duration_s'])!r} {float(sg.get('throttle', 0))!r} {float(sg.get('brake', 0))!r} {float(sg.get('steer', 0))!r} "
                     f"{repr(float(mu)) if mu is not None else 'default'}")
    return "\n".join(lines) + "\n"


def python_vs_cpp(work_dir=None):
    td = tempfile.TemporaryDirectory() if work_dir is None else None
    wd = Path(work_dir or td.name)
    try:
        b = build_cpp(wd)
        if "exe" not in b:
            return {"status": "blocked" if "blocked" in b else "error", **b}
        cases = {"schedule": (FX.VEHICLE, FX.VEHICLE_SCHEDULE), "slalom_wet": (dict(FX.VEHICLE, drive="awd", mu=0.7),
                 [{"duration_s": 3.0, "throttle": 0.8}, {"duration_s": 1.0, "throttle": 0.5, "steer": 0.6}, {"duration_s": 1.0, "throttle": 0.5, "steer": -0.6},
                  {"duration_s": 2.0, "brake": 1.0, "steer": 0.2}])}
        rep = {}
        for name, (params, segs) in cases.items():
            f = wd / f"{name}.txt"
            f.write_text(cpp_case_text(params, segs, 1 / 120), encoding="utf-8")
            r = subprocess.run([b["exe"], str(f)], capture_output=True, text=True, timeout=60)
            if r.returncode != 0:
                rep[name] = {"ok": False, "error": r.stderr[-500:]}
                continue
            cpp = json.loads(r.stdout)
            s, samples, _, _ = vehicle.run(params, segs, 1 / 120, None, 60)
            d = max(_maxdiff({k: s[k] for k in vehicle.STATE_KEYS}, {k: cpp["state"][k] for k in vehicle.STATE_KEYS}), _maxdiff(samples, cpp["samples"]))
            rep[name] = {"ok": d <= TOL["vehicle"] and cpp["serialization_roundtrip"], "max_abs_diff": d, "tolerance": TOL["vehicle"], "steps": cpp["steps"],
                         "serialization_roundtrip": cpp["serialization_roundtrip"]}
        return {"status": "pass" if all(v["ok"] for v in rep.values()) else "fail", "toolchain": b["toolchain"], "cases": rep}
    finally:
        if td is not None:
            td.cleanup()
