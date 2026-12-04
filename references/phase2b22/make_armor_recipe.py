"""Writes references/phase2b22/armor_panel_recipe.json (a data file: the recipe itself contains
only op calls and parameter expressions; nothing here is executed at build time)."""
import json
import math
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
N_SEC = 17
ANG = [-72, -58, -40, -18, -7, 0, 7, 18, 40, 58, 72]          # degrees around the limb axis
LIFT = [0, 0, 0, 0, 0.55, 1.0, 0.55, 0, 0, 0, 0]               # spine ridge profile (fraction of spine_height)
STATIONS = {"edge_r": 0.0, "r1": 0.12, "r2": 0.27, "split": 0.40, "spine_lo": 0.46, "spine": 0.5, "spine_hi": 0.54,
            "f0": 0.60, "f1": 0.66, "f2": 0.72, "f3": 0.78, "f4": 0.84, "r5": 0.92, "edge_l": 1.0}
M1 = len(STATIONS) - 1  # construction uv: v = row index / M1, u = section index / (N_SEC - 1)


def sec_points(i):
    f = i / (N_SEC - 1)
    R = f"(r_front+(r_rear-r_front)*{f:.4f})"
    flare = f"(flare*{max(0.0, (f - 0.7) / 0.3) ** 2:.4f})"  # rear flare
    pts = []
    for a, l in zip(ANG, LIFT):
        rr = f"({R}+{flare}+spine_height*{l})"
        pts.append([f"=length*{f:.4f}", f"={rr}*sin(radians({a}))", f"={rr}*cos(radians({a}))"])
    return pts


def rounded_rect(u0, v0, u1, v1, r, n=5):
    c = [(u1 - r, v1 - r, 0), (u0 + r, v1 - r, 90), (u0 + r, v0 + r, 180), (u1 - r, v0 + r, 270)]
    out = []
    for cx, cy, a0 in c:
        for k in range(n + 1):
            a = math.radians(a0 + 90 * k / n)
            out.append([round(cx + r * math.cos(a), 5), round(cy + r * math.sin(a), 5)])
    return out


steps = []
for i in range(N_SEC):
    steps.append({"id": f"s{i}", "op": "curve.interpolate", "args": {"points": sec_points(i), "samples": 160, "degree": 3}})
steps += [
    {"id": "cage0", "op": "cage.from_sections", "args": {"sections": [f"$s{i}" for i in range(N_SEC)], "stations": STATIONS, "tag": "guard"}},
    {"id": "cage1", "op": "cage.orient", "args": {"mesh": "$cage0", "outward": [0, 0, 1]}},
    {"id": "cage2", "op": "cage.crease", "args": {"mesh": "$cage1", "path": [f"spine@{i}" for i in range(N_SEC)], "sharpness": 3.0}},
]
# three cooling vents on the left flank (through openings, rounded slots), in the cage's
# construction uv (u = section index / 16, v = row index / 13)
v0, v1 = 7.4 / M1, 10.6 / M1   # rows f0 .. f4
vents = [rounded_rect(0.21, v0, 0.40, v1, 0.035), rounded_rect(0.4375, v0, 0.6275, v1, 0.035), rounded_rect(0.665, v0, 0.855, v1, 0.035)]
prev = "$cage2"
for k, o in enumerate(vents):
    steps.append({"id": f"vent{k}", "op": "cage.open", "args": {"mesh": prev, "shape": "cage", "outline_uv": o, "depth": 0.0, "lip": 0.004,
                                                               "name": f"vent{k}", "crease_rim": 1.5}})
    prev = f"$vent{k}"
steps += [
    {"id": "split", "op": "cage.split_panels", "args": {"mesh": prev, "row": "split", "gap": "${gap}", "support": 0.15}},
    {"id": "shell", "op": "cage.solidify", "args": {"mesh": "$split", "thickness": "${thickness}", "crease_rim": 2.0}},
    {"id": "guard", "op": "subd.evaluate", "args": {"mesh": "$shell", "levels": 2}},
    # mounting bracket: a plate laid out under the spine at the rear (world coordinates), conformed
    # to the guard's inner skin by shrinkwrap (seated with a small designed preload), then solidified
    {"id": "b0", "op": "cage.from_rows", "args": {"rows": [
        [["=length*0.82-0.03", -0.025, "=r_rear-0.02"], ["=length*0.82", -0.025, "=r_rear-0.02"], ["=length*0.82+0.03", -0.025, "=r_rear-0.02"]],
        [["=length*0.82-0.03", 0.0, "=r_rear-0.02"], ["=length*0.82", 0.0, "=r_rear-0.02"], ["=length*0.82+0.03", 0.0, "=r_rear-0.02"]],
        [["=length*0.82-0.03", 0.025, "=r_rear-0.02"], ["=length*0.82", 0.025, "=r_rear-0.02"], ["=length*0.82+0.03", 0.025, "=r_rear-0.02"]]],
        "row_names": ["b_lo", "b_mid", "b_hi"], "tag": "bracket"}},
    {"id": "b1", "op": "cage.orient", "args": {"mesh": "$b0", "outward": [0, 0, 1]}},
    {"id": "b1s", "op": "cage.shrinkwrap", "args": {"mesh": "$b1", "target": "$guard", "offset": "${preload}"}},
    {"id": "b2", "op": "cage.solidify", "args": {"mesh": "$b1s", "thickness": 0.004, "crease_rim": 3.0}},
    {"id": "bracket", "op": "subd.evaluate", "args": {"mesh": "$b2", "levels": 2}},
    {"id": "check_guard", "op": "validate.mesh", "args": {"mesh": "$guard", "check_self_intersections": True}},
    {"id": "check_bracket", "op": "validate.mesh", "args": {"mesh": "$bracket", "check_self_intersections": True}},
    {"id": "asm", "op": "assembly.build", "args": {
        "name": "forearm_guard",
        "nodes": [
            {"name": "guard", "mesh": "$guard", "lane": "B", "materials": ["armor_paint", "armor_inner"],
             "provenance": "recipe armor_panel_v1 (cage.from_sections + vents + split + solidify)"},
            {"name": "bracket", "mesh": "$bracket", "lane": "B", "parent": "guard", "materials": ["bracket_metal"],
             "pivot": ["=length*0.82", 0.0, "=r_rear"], "provenance": "recipe armor_panel_v1 (bracket plate, shrinkwrapped to the inner skin)"}],
        "interfaces": [{"a": "guard", "b": "bracket", "kind": "seated_contact", "region_min": ["=length*0.82-0.04", -0.035, "=r_rear-0.03"],
                        "region_max": ["=length*0.82+0.04", 0.035, "=r_rear+0.03"], "max_depth_m": 0.0015,
                        "reason": "bracket plate is seated against the inner skin under the spine (designed preload <= 1.5 mm)"}]}},
]
recipe = {
    "schema": "aaa-foundry/modeling-recipe/1", "recipe": "armor_panel_v1", "units": "m",
    "description": "Robotic forearm guard: tapered curved plate with a creased spine ridge, rear flare, three through vents, a split line "
                   "separating two panels, 5 mm shell thickness, and a mounting bracket assembled under an interface contract. "
                   "Built only from Foundry modeling ops (no object-specific engine code).",
    "params": {"length": 0.42, "r_front": 0.068, "r_rear": 0.085, "flare": 0.012, "spine_height": 0.008, "thickness": 0.005, "gap": 0.003,
               "preload": -0.0005},
    "steps": steps,
    "outputs": {"guard": "$guard", "bracket": "$bracket", "assembly": "$asm", "cage": "$shell", "check_guard": "$check_guard",
                "check_bracket": "$check_bracket"},
}
out = ROOT / "references/phase2b22/armor_panel_recipe.json"
out.write_text(json.dumps(recipe, indent=1) + "\n", encoding="utf-8")
print(out, len(steps), "steps")
