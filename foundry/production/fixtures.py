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

# ------------------------------------------------------------------------------------- Batch 3: characters
CHAR_SHORT = {"name": "short_a_pose", "height_m": 1.55, "rest_pose": "A", "a_pose_deg": 40, "build": 1.3, "prefix": "mixamorig:", "side_style": "Left",
              "proportions": {"hip_height": 0.48, "head": 0.15, "shoulder_width": 0.26, "thigh": 0.22, "shin": 0.215}}

ARENA = {"base": {"type": "plane", "z": 0.0},
         "boxes": [{"id": "wall_n", "min": [-12, -12.5, 0], "max": [12, -12, 3]}, {"id": "wall_s", "min": [-12, 12, 0], "max": [12, 12.5, 3]},
                   {"id": "wall_w", "min": [-12.5, -12, 0], "max": [-12, 12, 3]}, {"id": "wall_e", "min": [12, -12, 0], "max": [12.5, 12, 3]},
                   {"id": "step1", "min": [3, -6, 0], "max": [6, -3, 0.25]}, {"id": "step2", "min": [3.6, -5.4, 0.25], "max": [5.4, -3.6, 0.5]},
                   {"id": "crate", "min": [-5, -5, 0], "max": [-3.5, -3.5, 1.2]}, {"id": "pillar", "min": [-1, 4, 0], "max": [0, 5, 3]}]}

INPUT_MAP_ON_FOOT = {
    "actions": {"move_x": {"type": "axis"}, "move_y": {"type": "axis"}, "look_x": {"type": "axis"}, "look_y": {"type": "axis"}, "sprint": {"type": "button"},
                "walk": {"type": "button"}, "jump": {"type": "button"}, "interact": {"type": "button"}, "target": {"type": "button"}},
    "contexts": {"on_foot": [
        {"action": "move_y", "device": "keyboard", "key": "W", "scale": 1}, {"action": "move_y", "device": "keyboard", "key": "S", "scale": -1},
        {"action": "move_x", "device": "keyboard", "key": "D", "scale": 1}, {"action": "move_x", "device": "keyboard", "key": "A", "scale": -1},
        {"action": "look_x", "device": "keyboard", "key": "ArrowRight", "scale": 1}, {"action": "look_x", "device": "keyboard", "key": "ArrowLeft", "scale": -1},
        {"action": "look_y", "device": "keyboard", "key": "ArrowDown", "scale": 1}, {"action": "look_y", "device": "keyboard", "key": "ArrowUp", "scale": -1},
        {"action": "look_x", "device": "mouse", "key": "DeltaX", "scale": 1}, {"action": "look_y", "device": "mouse", "key": "DeltaY", "scale": 1},
        {"action": "sprint", "device": "keyboard", "key": "Shift"}, {"action": "walk", "device": "keyboard", "key": "Control"},
        {"action": "jump", "device": "keyboard", "key": "Space"}, {"action": "interact", "device": "keyboard", "key": "E"}, {"action": "target", "device": "keyboard", "key": "Tab"},
        {"action": "move_x", "device": "gamepad", "key": "LeftStickX", "scale": 1}, {"action": "move_y", "device": "gamepad", "key": "LeftStickY", "scale": 1},
        {"action": "look_x", "device": "gamepad", "key": "RightStickX", "scale": 1}, {"action": "look_y", "device": "gamepad", "key": "RightStickY", "scale": 1},
        {"action": "sprint", "device": "gamepad", "key": "LeftStickPress"}, {"action": "walk", "device": "gamepad", "key": "DPadDown"},
        {"action": "jump", "device": "gamepad", "key": "FaceButtonBottom"}, {"action": "interact", "device": "gamepad", "key": "FaceButtonLeft"},
        {"action": "target", "device": "gamepad", "key": "RightShoulder"}]}}

LOCOMOTION_GRAPH = {
    "initial": "locomotion", "parameters": {"speed": 0.0, "grounded": True, "jump": False, "vertical_speed": 0.0, "turn": 0.0}, "triggers": ["jump"],
    "states": {"locomotion": {"blend_space": {"parameter": "speed", "points": [[0.0, "idle"], [1.4, "walk"], [3.5, "run"], [6.0, "run"]]}},
               "jump": {"clip": "jump"}, "fall": {"clip": "fall"}, "turn_left": {"clip": "turn_left"}, "turn_right": {"clip": "turn_right"}},
    "transitions": [
        {"from": "locomotion", "to": "jump", "when": [["jump", "eq", True], ["grounded", "eq", True]], "blend_s": 0.08, "priority": 10},
        {"from": "turn_left", "to": "jump", "when": [["jump", "eq", True]], "blend_s": 0.08, "priority": 10, "interrupt": "any"},
        {"from": "jump", "to": "locomotion", "when": [["grounded", "eq", True]], "blend_s": 0.2, "exit_time": 1.0},
        {"from": "jump", "to": "fall", "when": [["grounded", "eq", False], ["vertical_speed", "lt", -1.0]], "blend_s": 0.15, "exit_time": 0.55},
        {"from": "locomotion", "to": "fall", "when": [["grounded", "eq", False], ["vertical_speed", "lt", -1.0]], "blend_s": 0.2, "priority": 5},
        {"from": "fall", "to": "locomotion", "when": [["grounded", "eq", True]], "blend_s": 0.15, "priority": 6, "interrupt": "any"},
        {"from": "locomotion", "to": "turn_left", "when": [["turn", "gt", 0.5], ["speed", "lt", 0.2]], "blend_s": 0.1},
        {"from": "locomotion", "to": "turn_right", "when": [["turn", "lt", -0.5], ["speed", "lt", 0.2]], "blend_s": 0.1},
        {"from": "turn_left", "to": "locomotion", "when": [], "blend_s": 0.15, "exit_time": 1.0},
        {"from": "turn_right", "to": "locomotion", "when": [], "blend_s": 0.15, "exit_time": 1.0}]}

LOCOMOTION_TIMELINE = ([{"speed": 0.0}] * 30 + [{"speed": 1.4}] * 60 + [{"speed": 3.5}] * 60 + [{"speed": 0.0}] * 30 + [{"turn": 1.0}] + [{"turn": 0.0}] * 59
                       + [{"jump": True}] + [{"grounded": False, "vertical_speed": 3.0}] * 25 + [{"grounded": False, "vertical_speed": -3.0}] * 25
                       + [{"grounded": True, "vertical_speed": 0.0}] * 40)

EQUIPMENT = [{"id": "sword", "slot": "main_hand", "kind": "rigid", "socket": "grip_R"}, {"id": "shield", "slot": "off_hand", "kind": "rigid", "socket": "grip_L"},
             {"id": "scabbard", "slot": "back", "kind": "rigid", "socket": "back", "requires": ["sword"]},
             {"id": "jacket", "slot": "torso", "kind": "skinned", "joints": ["spine", "chest", "upperarm_L", "upperarm_R"]}]
