"""Generate the data consumed by the Three.js runtime prototype fixture (runtime/threejs/fixture/data/).

Everything is produced by Foundry ops from the deterministic fixtures and validated before it is written:
road network + lane graph (nav.lane_graph), signal plan (traffic.signal_plan_validate), vehicle parameters
(vehicle.validate_params), input map (gameplay.input_map_validate), HUD layout (ui.hud_layout_validate) and a
diagnostic skinned glTF (rig.to_gltf_skin + gltf.validate). The fixture is a runtime prototype labelled as such;
its simple geometry is not a production asset.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

from foundry.modeling.registry import OpError

from . import fixtures as FX
from . import gameplay, gltf, navigation, schemas, traffic, vehicle

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "runtime" / "threejs" / "fixture" / "data"

FIXTURE_INPUT = copy.deepcopy(FX.INPUT_MAP)
FIXTURE_INPUT["actions"]["reset"] = {"type": "button"}
FIXTURE_INPUT["contexts"]["driving"] += [
    {"action": "throttle", "device": "keyboard", "key": "ArrowUp", "scale": 1}, {"action": "brake", "device": "keyboard", "key": "ArrowDown", "scale": 1},
    {"action": "steer", "device": "keyboard", "key": "ArrowLeft", "scale": -1}, {"action": "steer", "device": "keyboard", "key": "ArrowRight", "scale": 1},
    {"action": "reset", "device": "keyboard", "key": "R"}, {"action": "reset", "device": "gamepad", "key": "Select"}]

FIXTURE_HUD = [
    {"id": "speed", "anchor": "bottom_right", "size": [0.18, 0.09], "offset": [-0.06, -0.06], "bind": "vehicle.speed_kph", "format": "{value:.0f} km/h"},
    {"id": "gear", "anchor": "bottom_right", "size": [0.18, 0.05], "offset": [-0.06, -0.16], "bind": "vehicle.gear", "format": "gear {value:d}"},
    {"id": "rpm", "anchor": "bottom_right", "size": [0.18, 0.05], "offset": [-0.06, -0.22], "bind": "vehicle.rpm", "format": "{value:.0f} rpm"},
    {"id": "sim", "anchor": "top_left", "size": [0.26, 0.05], "offset": [0.06, 0.12], "bind": "sim.time_s", "format": "sim t = {value:.1f} s"},
    {"id": "traffic", "anchor": "top_left", "size": [0.26, 0.05], "offset": [0.06, 0.18], "bind": "traffic.active", "format": "{value} traffic vehicles"},
    {"id": "risk", "anchor": "top_left", "size": [0.26, 0.05], "offset": [0.06, 0.24], "bind": "traffic.collisions", "format": "{value} traffic collisions"},
    {"id": "nearest", "anchor": "top_right", "size": [0.22, 0.05], "offset": [-0.06, 0.12], "bind": "player.nearest_traffic_m", "format": "nearest car {value:.0f} m"},
    {"id": "route", "anchor": "top_right", "size": [0.22, 0.05], "offset": [-0.06, 0.18], "bind": "player.route_remaining_m", "format": "route {value:.0f} m left"}]


def build():
    net = FX.CITY
    lg = navigation.lane_graph(net)
    sp = traffic.signal_plan_validate(net, FX.CITY_SIGNALS)
    vp = vehicle.validate_params(dict(FX.VEHICLE, steer_speed_reduction=0.05, steer_grip_assist=0.7, traction_control=0.6))  # digital keyboard steering: speed-reduced, grip-capped lock
    im = gameplay.input_map_validate(FIXTURE_INPUT)
    hud = gameplay.hud_layout_validate(FIXTURE_HUD)
    problems = [("signals", sp["errors"]), ("vehicle", vp["errors"]), ("input", im["errors"]), ("hud", hud["errors"]), ("lanes", lg["warnings"])]
    bad = [(k, e) for k, e in problems if e]
    if bad:
        raise OpError("E_FIXTURE", f"fixture data failed validation: {bad[0][0]}: {bad[0][1][0]}", "fix the fixture definition in foundry/production/fixtures.py")
    for name, data in (("road_network", net), ("input_map", FIXTURE_INPUT), ("hud_layout", {"widgets": FIXTURE_HUD}), ("vehicle", {"params": FX.VEHICLE, "segments": FX.VEHICLE_SCHEDULE})):
        r = schemas.validate(name, data)
        if not r["valid"]:
            raise OpError("E_FIXTURE", f"{name} fails its schema: {r['errors'][0]}", "fix the fixture")
    start_lane = lg["lanes"]["w0:f:0"]
    route = navigation.road_route(net, "gW", "gE")
    city = {"schema": "aaa-foundry/runtime-fixture/1", "quality": "prototype", "label": "Runtime prototype - engineering fixture, not an AAA visual benchmark",
            "network": net, "lane_graph": lg, "signals": FX.CITY_SIGNALS, "spawns": FX.CITY_SPAWNS, "initial_vehicles": FX.CITY_INITIAL, "seed": 7,
            "traffic_dt": 0.05, "vehicle_dt": 1 / 120, "vehicle_params": vp["params"], "input_map": FIXTURE_INPUT, "hud": FIXTURE_HUD,
            "player_start": {"x": start_lane["points"][0][0], "y": start_lane["points"][0][1], "yaw": 0.0}, "player_route": route["polyline"],
            "camera": {"distance": 7.0, "height": 2.6, "stiffness": 10.0}}
    skin = gltf.skin_to_gltf(FX.humanoid(), [{"name": "wave", "channels": [
        {"joint": "forearm_L", "path": "rotation", "times": [0.0, 0.5, 1.0], "values": [[0, 0, 0, 1], [0, 0.3826834, 0, 0.9238795], [0, 0, 0, 1]]}]}])
    v = gltf.validate_doc(skin["gltf"])
    if not v["valid"]:
        raise OpError("E_FIXTURE", f"skin glTF invalid: {v['errors'][0]}", "fix rig.to_gltf_skin")
    return city, skin["gltf"]


def write(out_dir=OUT):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    city, skin = build()
    (out_dir / "city.json").write_text(json.dumps(city, separators=(",", ":")), encoding="utf-8")
    (out_dir / "humanoid_skin.gltf").write_text(json.dumps(skin, separators=(",", ":")), encoding="utf-8")
    return {"written": [str((out_dir / n).relative_to(ROOT).as_posix()) for n in ("city.json", "humanoid_skin.gltf")]}


def in_sync(out_dir=OUT):
    city, skin = build()
    try:
        a = json.loads((Path(out_dir) / "city.json").read_text(encoding="utf-8"))
        b = json.loads((Path(out_dir) / "humanoid_skin.gltf").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return False
    return a == json.loads(json.dumps(city)) and b == json.loads(json.dumps(skin))
