"""Generate the data consumed by the Three.js runtime prototype fixture (runtime/threejs/fixture/data/).

Everything is produced by Foundry ops from the deterministic fixtures and validated before it is written:
road network + lane graph (nav.lane_graph), signal plan (traffic.signal_plan_validate), vehicle parameters
(vehicle.validate_params), input map (gameplay.input_map_validate), HUD layout (ui.hud_layout_validate) and a
diagnostic skinned glTF (rig.to_gltf_skin + gltf.validate). The fixture is a runtime prototype labelled as such;
its simple geometry is not a production asset.

The character fixture (runtime/threejs/character/data/) is produced the same way: prototype mannequin skeleton and
mesh (character.build_skeleton / build_mesh), procedural engineering clips (anim.procedural_clips, validated), the
locomotion graph (validated), the on-foot input map (validated), the arena terrain, an NPC navigation path
(nav.grid_path) and the skinned, animated glTF (character.to_gltf, structure-validated and deformation-checked).
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

from foundry.modeling.registry import OpError
from .png_contract import same_gltf_fixture

from . import fixtures as FX
from . import animation, characters, gameplay, gltf, gltf_character, locomotion, navigation, schemas, traffic, vehicle

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "runtime" / "threejs" / "fixture" / "data"
CHAR_OUT = ROOT / "runtime" / "threejs" / "character" / "data"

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


CHAR_INPUT = copy.deepcopy(FX.INPUT_MAP_ON_FOOT)
CHAR_INPUT["actions"].update({"turn_left": {"type": "button"}, "turn_right": {"type": "button"}, "reset": {"type": "button"}})
for _b in CHAR_INPUT["contexts"]["on_foot"]:
    if _b["action"] == "interact" and _b["device"] == "keyboard":
        _b["key"] = "F"  # Q / E turn in place in the fixture
CHAR_INPUT["contexts"]["on_foot"] += [
    {"action": "turn_left", "device": "keyboard", "key": "Q"}, {"action": "turn_right", "device": "keyboard", "key": "E"},
    {"action": "turn_left", "device": "gamepad", "key": "LeftShoulder"}, {"action": "turn_right", "device": "gamepad", "key": "FaceButtonRight"},
    {"action": "reset", "device": "keyboard", "key": "R"}, {"action": "reset", "device": "gamepad", "key": "Select"}]
CHAR_TARGETS = [{"id": "dummy_a", "position": [2.0, 6.0, 0.0]}, {"id": "dummy_b", "position": [-6.0, 2.0, 0.0]}, {"id": "dummy_c", "position": [7.0, 0.0, 0.0], "priority": 1}]
CHAR_INTERACT = [{"id": "crate", "position": [-3.2, -4.25, 0.6], "radius": 1.6, "prompt": "open crate"},
                 {"id": "lever", "position": [8.0, 8.0, 1.0], "radius": 1.5, "prompt": "pull lever"}]


def arena_grid(terrain, cell=1.0, origin=(-12.0, -12.0), size=(24, 24), inflate=0.45):
    """Occupancy grid of the arena for nav.grid_path: cells overlapping any box (inflated by the NPC radius) block."""
    rows = []
    for j in range(size[1]):
        y0, y1 = origin[1] + j * cell, origin[1] + (j + 1) * cell
        row = ""
        for i in range(size[0]):
            x0, x1 = origin[0] + i * cell, origin[0] + (i + 1) * cell
            hit = any(b["min"][0] - inflate < x1 and b["max"][0] + inflate > x0 and b["min"][1] - inflate < y1 and b["max"][1] + inflate > y0 for b in terrain["boxes"])
            row += "#" if hit else "."
        rows.append(row)
    return rows


def build_character():
    ch = characters.build({"name": "prototype_mannequin"})
    mesh = characters.build_mesh(ch)
    clips = animation.procedural_clips(ch, fps=30)
    bad = [(c["name"], v["errors"]) for c in clips if not (v := animation.validate_clip(c))["valid"]]
    g = animation.validate_graph(FX.LOCOMOTION_GRAPH, {c["name"]: c for c in clips})
    im = gameplay.input_map_validate(CHAR_INPUT)
    if bad or not g["valid"] or im["errors"]:
        raise OpError("E_FIXTURE", f"character fixture data failed validation: {bad or g.get('errors') or im['errors']}", "fix the fixture definitions")
    exp = gltf_character.character_to_gltf(ch, mesh, clips, texture="embedded")
    if not exp["validation"]["valid"] or exp["deformation_check"]["max_error_m"] > 1e-5:
        raise OpError("E_FIXTURE", f"character glTF failed: {exp['validation']['errors'][:1]} deformation {exp['deformation_check']['max_error_m']}", "fix character.to_gltf")
    grid = arena_grid(FX.ARENA)
    nav = navigation.grid_path(grid, [3, 21], [21, 3])
    path = locomotion.grid_path_to_world(nav["path"], 1.0, (-12.0, -12.0))
    sample = list(range(0, len(mesh["positions"]), max(1, len(mesh["positions"]) // 24)))
    data = {"schema": "aaa-foundry/character-runtime-fixture/1", "quality": "prototype",
            "label": "PROTOTYPE character - engineering demonstration of Foundry character / animation contracts, not a production or photoreal character",
            "skeleton": ch["skeleton"], "sockets": ch["sockets"], "dimensions": ch["dimensions"], "clips": clips, "graph": FX.LOCOMOTION_GRAPH,
            "input_map": CHAR_INPUT, "terrain": FX.ARENA, "controller": dict(locomotion.CONTROLLER_DEFAULTS), "camera": dict(locomotion.CAMERA_DEFAULTS),
            "camera_initial": {"yaw": 0.0, "pitch": 0.3, "dist": locomotion.CAMERA_DEFAULTS["distance"]}, "dt": 1 / 60,
            "player_start": [0.0, 2.0, 0.0], "npc_path": path, "npc_grid": grid, "targets": CHAR_TARGETS, "interactables": CHAR_INTERACT,
            "equipment": [{"id": "sword", "socket": "grip_R", "kind": "rigid", "size_m": {"width": 0.04, "thickness": 0.02, "length": 0.9}, "blade_axis": "forward (-Y) in the socket frame"}],
            "skin_check": {"indices": sample, "positions": [mesh["positions"][i] for i in sample], "joints": [mesh["joints"][i] for i in sample],
                           "weights": [mesh["weights"][i] for i in sample]},
            "gltf_report": {"valid": exp["validation"]["valid"], "joints": exp["joints"], "vertices": exp["vertices"], "triangles": exp["triangles"],
                            "animations": exp["animations"], "deformation_max_error_m": exp["deformation_check"]["max_error_m"]}}
    return data, exp["gltf"]


def _dump(obj):
    return json.dumps(obj, separators=(",", ":"))


def write(out_dir=OUT, char_dir=CHAR_OUT):
    out_dir, char_dir = Path(out_dir), Path(char_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    char_dir.mkdir(parents=True, exist_ok=True)
    city, skin = build()
    (out_dir / "city.json").write_text(_dump(city), encoding="utf-8")
    (out_dir / "humanoid_skin.gltf").write_text(_dump(skin), encoding="utf-8")
    chd, chg = build_character()
    (char_dir / "character.json").write_text(_dump(chd), encoding="utf-8")
    (char_dir / "mannequin.gltf").write_text(_dump(chg), encoding="utf-8")
    files = [out_dir / "city.json", out_dir / "humanoid_skin.gltf", char_dir / "character.json", char_dir / "mannequin.gltf"]
    return {"written": [str(f.relative_to(ROOT).as_posix()) if f.is_relative_to(ROOT) else str(f) for f in files]}


def in_sync(out_dir=OUT, char_dir=CHAR_OUT):
    city, skin = build()
    chd, chg = build_character()
    want = {Path(out_dir) / "city.json": city, Path(out_dir) / "humanoid_skin.gltf": skin, Path(char_dir) / "character.json": chd, Path(char_dir) / "mannequin.gltf": chg}
    try:
        for path, value in want.items():
            actual, expected = json.loads(path.read_text(encoding="utf-8")), json.loads(json.dumps(value))
            if not (same_gltf_fixture(actual, expected) if path.suffix == '.gltf' else actual == expected):
                return False
        return True
    except (OSError, ValueError, TypeError, AttributeError):
        return False
