"""Small deterministic fixtures for the production departments (op examples, recipes, Tier-1/2 tests)."""
from __future__ import annotations


def humanoid(prefix="", side_style="_L"):
    """A 20-joint humanoid in metres (z up, +x left side), rest T-pose."""
    L, R = side_style, {"_L": "_R", ".L": ".R", "Left": "Right"}[side_style]
    j = lambda n, p, h, t: {"name": prefix + n, "parent": (prefix + p) if p else None, "head": h, "tail": t}  # noqa: E731
    out = [j("root", None, [0, 0, 0], [0, 0, 0.1]), j("hips", "root", [0, 0, 0.95], [0, 0, 1.05]), j("spine", "hips", [0, 0, 1.05], [0, 0, 1.25]),
           j("chest", "spine", [0, 0, 1.25], [0, 0, 1.45]), j("neck", "chest", [0, 0, 1.45], [0, 0, 1.55]), j("head", "neck", [0, 0, 1.55], [0, 0, 1.75])]
    for s, sx in ((L, 1), (R, -1)):
        out += [j("upperarm" + s, "chest", [0.18 * sx, 0, 1.42], [0.45 * sx, 0, 1.42]), j("forearm" + s, "upperarm" + s, [0.45 * sx, 0, 1.42], [0.70 * sx, 0, 1.42]),
                j("hand" + s, "forearm" + s, [0.70 * sx, 0, 1.42], [0.80 * sx, 0, 1.42]),
                j("thigh" + s, "hips", [0.10 * sx, 0, 0.95], [0.10 * sx, 0, 0.52]), j("shin" + s, "thigh" + s, [0.10 * sx, 0, 0.52], [0.10 * sx, 0, 0.09]),
                j("foot" + s, "shin" + s, [0.10 * sx, 0, 0.09], [0.10 * sx, 0.14, 0.02]), j("toe" + s, "foot" + s, [0.10 * sx, 0.14, 0.02], [0.10 * sx, 0.20, 0.02])]
    return {"name": "humanoid", "up": "z", "joints": out}


LOCOMOTION = {
    "initial": "idle", "parameters": {"speed": 0.0, "grounded": True, "jump": False},
    "states": {"idle": {"clip": "idle", "loop": True}, "walk": {"clip": "walk", "loop": True}, "run": {"clip": "run", "loop": True},
               "jump": {"clip": "jump"}, "fall": {"clip": "fall", "loop": True}},
    "transitions": [
        {"from": "idle", "to": "walk", "when": [["speed", ">", 0.2]], "blend_s": 0.2},
        {"from": "walk", "to": "idle", "when": [["speed", "<=", 0.2]], "blend_s": 0.25},
        {"from": "walk", "to": "run", "when": [["speed", ">", 3.0]], "blend_s": 0.2},
        {"from": "run", "to": "walk", "when": [["speed", "<=", 3.0]], "blend_s": 0.2},
        {"from": "*", "to": "jump", "when": [["jump", "eq", True], ["grounded", "eq", True]], "blend_s": 0.05, "priority": 10},
        {"from": "jump", "to": "fall", "when": [["grounded", "eq", False]], "blend_s": 0.1, "min_time_s": 0.1},
        {"from": "fall", "to": "idle", "when": [["grounded", "eq", True]], "blend_s": 0.15}]}

MATERIALS = [
    {"name": "car_paint_red", "base_color": "#8c0a08", "metallic": 0.0, "roughness": 0.35, "clearcoat": 1.0, "clearcoat_roughness": 0.03, "category": "paint"},
    {"name": "brushed_aluminium", "base_color": [0.91, 0.92, 0.92], "metallic": 1.0, "roughness": 0.3, "category": "metal",
     "textures": {"normal": "textures/brushed_n.png", "orm": "textures/brushed_orm.png"}},
    {"name": "asphalt_wet", "base_color": "#3a3a3a", "metallic": 0.0, "roughness": 0.15, "category": "ground",
     "textures": {"base_color": "textures/asphalt_bc.png", "orm": "textures/asphalt_orm.png", "normal": "textures/asphalt_n.png"},
     "texel_density_px_per_m": 512},
    {"name": "headlamp_lens", "base_color": [1.0, 1.0, 1.0], "metallic": 0.0, "roughness": 0.02, "opacity": 0.15, "alpha_mode": "blend", "category": "glass"},
]

ROADS = {"nodes": {"a": [0, 0, 0], "b": [200, 0, 2], "c": [400, 150, 6], "d": [200, -250, 0]},
         "edges": [{"id": "ab", "a": "a", "b": "b", "speed_kph": 80, "lanes": 2},
                   {"id": "bc", "a": "b", "b": "c", "points": [[300, 20, 4], [360, 80, 5]], "speed_kph": 60, "lanes": 2},
                   {"id": "bd", "a": "b", "b": "d", "points": [[220, -120, 1]], "speed_kph": 50, "lanes": 1}]}

BIOMES = [{"name": "beach", "altitude_m": [0, 5], "slope_deg": [0, 90], "moisture": [0, 1], "priority": 3},
          {"name": "cliff", "altitude_m": [0, 400], "slope_deg": [35, 90], "moisture": [0, 1], "priority": 2},
          {"name": "forest", "altitude_m": [5, 300], "slope_deg": [0, 35], "moisture": [0.4, 1], "priority": 1},
          {"name": "grassland", "altitude_m": [5, 300], "slope_deg": [0, 35], "moisture": [0, 0.4], "priority": 1},
          {"name": "alpine", "altitude_m": [300, 400], "slope_deg": [0, 35], "moisture": [0, 1], "priority": 1}]
BIOME_DOMAIN = {"altitude_m": [0, 400], "slope_deg": [0, 90], "moisture": [0, 1]}

INPUT_MAP = {"actions": {"throttle": {"type": "axis"}, "steer": {"type": "axis"}, "brake": {"type": "axis"}, "handbrake": {"type": "button"},
                         "pause": {"type": "button"}, "camera_cycle": {"type": "button"}},
             "contexts": {"driving": [
                 {"action": "throttle", "device": "keyboard", "key": "W", "scale": 1}, {"action": "brake", "device": "keyboard", "key": "S", "scale": 1},
                 {"action": "steer", "device": "keyboard", "key": "A", "scale": -1}, {"action": "steer", "device": "keyboard", "key": "D", "scale": 1},
                 {"action": "handbrake", "device": "keyboard", "key": "Space"}, {"action": "pause", "device": "keyboard", "key": "Escape"},
                 {"action": "camera_cycle", "device": "keyboard", "key": "C"},
                 {"action": "throttle", "device": "gamepad", "key": "RightTrigger", "scale": 1}, {"action": "brake", "device": "gamepad", "key": "LeftTrigger", "scale": 1},
                 {"action": "steer", "device": "gamepad", "key": "LeftStickX", "scale": 1}, {"action": "handbrake", "device": "gamepad", "key": "FaceButtonBottom"},
                 {"action": "pause", "device": "gamepad", "key": "Start"}, {"action": "camera_cycle", "device": "gamepad", "key": "FaceButtonTop"}]}}

MISSIONS = {"items": ["car_coupe", "track_coast", "track_city"], "start": ["intro"],
            "missions": [{"id": "intro", "unlocks": ["car_coupe"]}, {"id": "coast_sprint", "requires": ["intro"], "unlocks": ["track_coast"]},
                         {"id": "city_circuit", "requires": ["intro"], "unlocks": ["track_city"]},
                         {"id": "championship", "requires": ["coast_sprint", "city_circuit"]}]}

HUD = [{"id": "speedometer", "anchor": "bottom_right", "size": [0.16, 0.2], "offset": [-0.06, -0.06], "min_px": [160, 160]},
       {"id": "minimap", "anchor": "bottom_left", "size": [0.16, 0.25], "offset": [0.06, -0.06], "min_px": [160, 160]},
       {"id": "position", "anchor": "top_left", "size": [0.12, 0.08], "offset": [0.06, 0.06]},
       {"id": "lap_timer", "anchor": "top_right", "size": [0.14, 0.08], "offset": [-0.06, 0.06]}]

# ------------------------------------------------------------------ Batch 2: navigation / traffic / vehicle
NAV_GRID = ["............",
            "..####......",
            "..#..#..~~..",
            "..#..#..~~..",
            "..#.....~~..",
            "..######....",
            "......,,,,..",
            "............"]

# two-intersection signalised street grid with five gates (degree-1 nodes) as traffic sources / sinks
CITY = {"nodes": {"j00": [0, 0, 0], "j10": [150, 0, 0], "j20": [300, 0, 0], "j01": [0, 150, 0], "j11": [150, 150, 0], "j21": [300, 150, 0],
                  "gW": [-120, 0, 0], "gS": [150, -120, 0], "gS2": [300, -120, 0], "gN": [150, 270, 0], "gE": [420, 150, 0]},
        "edges": [{"id": "w0", "a": "gW", "b": "j00", "speed_kph": 50, "lanes": 1},
                  {"id": "h00", "a": "j00", "b": "j10", "speed_kph": 50, "lanes": 2},
                  {"id": "h01", "a": "j10", "b": "j20", "speed_kph": 50, "lanes": 2},
                  {"id": "h10", "a": "j01", "b": "j11", "speed_kph": 40, "lanes": 1},
                  {"id": "h11", "a": "j11", "b": "j21", "speed_kph": 40, "lanes": 1},
                  {"id": "v0", "a": "j00", "b": "j01", "speed_kph": 40, "lanes": 1},
                  {"id": "v1", "a": "j10", "b": "j11", "speed_kph": 50, "lanes": 1},
                  {"id": "v2", "a": "j20", "b": "j21", "speed_kph": 40, "lanes": 1, "direction": "forward"},
                  {"id": "s1", "a": "gS", "b": "j10", "speed_kph": 50, "lanes": 1},
                  {"id": "s2", "a": "gS2", "b": "j20", "speed_kph": 40, "lanes": 1},
                  {"id": "n1", "a": "j11", "b": "gN", "speed_kph": 50, "lanes": 1},
                  {"id": "e1", "a": "j21", "b": "gE", "speed_kph": 50, "lanes": 1}]}
CITY_SIGNALS = {"j10": {"phases": [{"green": ["h00", "h01"], "duration_s": 20}, {"green": ["v1", "s1"], "duration_s": 15}], "yellow_s": 4},
                "j11": {"phases": [{"green": ["h10", "h11"], "duration_s": 18}, {"green": ["v1", "n1"], "duration_s": 14}], "yellow_s": 4, "offset_s": 10}}
CITY_SPAWNS = [{"node": "gW", "rate_per_min": 6}, {"node": "gS", "rate_per_min": 5}, {"node": "gS2", "rate_per_min": 4},
               {"node": "gN", "rate_per_min": 5}, {"node": "gE", "rate_per_min": 6}]
CITY_INITIAL = [{"origin": "gW", "destination": "gE", "lane_index": 0, "s": 30.0, "v": 10.0},
                {"origin": "gE", "destination": "gS", "lane_index": 0, "s": 20.0, "v": 8.0},
                {"origin": "gN", "destination": "gW", "lane_index": 0, "s": 10.0, "v": 5.0},
                {"origin": "gS2", "destination": "gN", "lane_index": 0, "s": 15.0, "v": 6.0}]

VEHICLE = {"mass_kg": 1400.0, "wheelbase_m": 2.6, "cg_to_front_m": 1.15, "max_power_kw": 220.0, "mu": 1.0}
VEHICLE_SCHEDULE = [{"duration_s": 4.0, "throttle": 1.0}, {"duration_s": 2.0, "throttle": 0.5, "steer": 0.15},
                    {"duration_s": 1.5, "brake": 0.6, "steer": -0.1, "mu": 0.7}, {"duration_s": 1.0, "throttle": 0.3}]

HUD_BOUND = [{"id": "speed", "anchor": "bottom_right", "size": [0.16, 0.1], "offset": [-0.06, -0.06], "bind": "vehicle.speed_kph", "format": "{value:.0f} km/h"},
             {"id": "gear", "anchor": "bottom_right", "size": [0.06, 0.06], "offset": [-0.06, -0.17], "bind": "vehicle.gear", "format": "G{value:d}"},
             {"id": "position", "anchor": "top_left", "size": [0.12, 0.08], "offset": [0.06, 0.06], "bind": "race.position", "format": "P{value}"},
             {"id": "traffic", "anchor": "top_right", "size": [0.2, 0.08], "offset": [-0.06, 0.06], "bind": "traffic.active", "format": "{value} vehicles"}]
