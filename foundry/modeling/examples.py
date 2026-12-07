"""One runnable example per op (attached to each op contract by ``ops.py``).

An example is a mini recipe: ``setup`` steps build the inputs, then the op runs with ``args``
(which may reference setup results as ``$id``). ``context`` names demo shapes supplied by
``DEMO_SHAPES`` (ops whose ``shape`` argument is a callable take it from the recipe context).
``run_example(name)`` executes it; the regression tests execute every example."""

from __future__ import annotations

import numpy as np

from ..production import fixtures as FX
from ..production.world_examples import EXAMPLES as WORLD_EXAMPLES
from ..production.graphics_examples import EXAMPLES as GRAPHICS_EXAMPLES
from ..production.native_examples import EXAMPLES as NATIVE_EXAMPLES
from ..production.intelligence_examples import EXAMPLES as INTEL_EXAMPLES
from ..production.production_examples import EXAMPLES as PRODUCTION_EXAMPLES
from ..production.fidelity_examples import EXAMPLES as FIDELITY_EXAMPLES
from ..production.gameplay_examples import EXAMPLES as GAMEPLAY_EXAMPLES
from ..production.character_stage7_examples import EXAMPLES as CHARACTER_STAGE7_EXAMPLES
from .recipe import run as run_recipe


def _dome(u, v):
    u, v = np.asarray(u, float), np.asarray(v, float)
    x, y = u, v
    z = 0.06 * (1 - (2 * u - 1) ** 2) * (1 - (2 * v - 1) ** 2)
    return np.stack(np.broadcast_arrays(x, y, z), -1)


DEMO_SHAPES = {"dome": _dome}


def _rows(n, m, z=None):
    return [[[i / (n - 1), j / (m - 1), (0.0 if z is None else float(z(i / (n - 1), j / (m - 1))))] for i in range(n)] for j in range(m)]


G3 = {"id": "g", "op": "cage.from_rows", "args": {"rows": _rows(3, 3, lambda u, v: 0.05 if (u, v) == (0.5, 0.5) else 0.0),
                                                   "row_names": ["r0", "r1", "r2"], "tag": "demo"}}
G5 = {"id": "g5", "op": "cage.from_rows", "args": {"rows": _rows(7, 7, lambda u, v: 0.04 * (1 - (2 * u - 1) ** 2) * (1 - (2 * v - 1) ** 2)),
                                                    "row_names": [f"r{j}" for j in range(7)], "tag": "demo"}}
S = {"id": "s", "op": "subd.evaluate", "args": {"mesh": "$g", "levels": 2}}
SEC = [[[0.0, 0.0, 0.0], [0.0, 0.5, 0.05], [0.0, 1.0, 0.0]], [[0.5, 0.0, 0.02], [0.5, 0.5, 0.08], [0.5, 1.0, 0.02]],
       [[1.0, 0.0, 0.0], [1.0, 0.5, 0.05], [1.0, 1.0, 0.0]]]
P = {"id": "p", "op": "nurbs.from_sections", "args": {"sections": SEC, "samples": 6, "degree": 2, "name": "demo"}}
P2 = {"id": "p2", "op": "nurbs.from_sections", "args": {"sections": [[[x + 1.0, y, z] for x, y, z in s] for s in SEC], "samples": 6, "degree": 2,
                                                         "name": "demo2"}}
# a flanged round duct (aperture rim r = 30 mm at z = 0) and a plug standing in it, for the interface examples
DUCT = {"id": "duct", "op": "radial.revolve", "args": {"profile": [[0.06, 0.0], [0.03, 0.0], [0.03, -0.05]], "segments": 48, "tag": "duct"}}
PLUG = {"id": "plug", "op": "radial.revolve", "args": {"profile": [[0.0, -0.02], [0.02, -0.02], [0.02, -0.005], [0.0, -0.005]], "segments": 32, "tag": "plug"}}
# the outline on the flange skin sits 2 mm outside the duct wall (as an aperture outline does above its entry roll)
RIM_SKIN = [[0.032 * float(np.cos(t)), 0.032 * float(np.sin(t)), 0.0] for t in np.linspace(0, 2 * np.pi, 48, endpoint=False)]
RIM = [[0.03 * float(np.cos(t)), 0.03 * float(np.sin(t)), 0.0] for t in np.linspace(0, 2 * np.pi, 48, endpoint=False)]
WHEEL = {"centre": [0.0, 0.80, 0.33], "radius": 0.33, "width": 0.25, "rim_radius": 0.25, "side": 1, "steer_lock_deg": 30.0, "bump_m": 0.05,
         "rebound_m": 0.06, "kingpin": {"inclination_deg": 12.0, "caster_deg": 6.5, "scrub_radius_m": 0.012}, "n_steer": 3, "n_travel": 2}
ARCH_SHELL = {"id": "arch", "op": "radial.revolve", "args": {"profile": [[0.42, -0.2], [0.42, 0.2]], "segments": 64, "origin": [0.0, 0.80, 0.33],
                                                             "axis": [0.0, 1.0, 0.0], "tag": "arch"}}
P3 = {"id": "p3", "op": "nurbs.from_sections", "args": {"sections": [[[x, y + 1.0, z] for x, y, z in s] for s in SEC], "samples": 6, "degree": 2,
                                                         "name": "demo3"}}
SQUARE = [[0.35, 0.35], [0.65, 0.35], [0.65, 0.65], [0.35, 0.65]]


def _ring(z, r, n=8):
    import math
    return [[round(r * math.cos(2 * math.pi * k / n), 6), round(r * math.sin(2 * math.pi * k / n), 6), z] for k in range(n)]


RING = {"id": "ring", "op": "cage.from_rows", "args": {"rows": [_ring(0.0, 0.1), _ring(0.05, 0.09), _ring(0.1, 0.06)],
                                                        "row_names": ["lo", "mid", "hi"], "closed_u": True, "tag": "demo"}}


def _rounded_square(u0=0.3, u1=0.7, r=0.06, n=6):
    import math
    pts = []
    for cx, cy, a0 in ((u1 - r, u0 + r, -90), (u1 - r, u1 - r, 0), (u0 + r, u1 - r, 90), (u0 + r, u0 + r, 180)):
        for k in range(n + 1):
            a = math.radians(a0 + 90 * k / n)
            pts.append([round(cx + r * math.cos(a), 5), round(cy + r * math.sin(a), 5)])
    return pts


ROUNDED_SQUARE = _rounded_square()
LINE = lambda y, z=0.0: [[0.0, y, z], [0.5, y, z + 0.02], [1.0, y, z]]  # noqa: E731

LOOP6 = [[round(0.3 * float(np.cos(a * np.pi / 30)), 6), round(0.2 * float(np.sin(a * np.pi / 30)), 6), 0.0] for a in range(60)]  # closed ellipse, 60 pts
NET_JOINS = [{"a": "demo", "a_edge": "v1", "b": "demo2", "b_edge": "v0", "continuity": "G1"}]
NET_OPEN = [["demo", "u0"], ["demo", "u1"], ["demo", "v0"], ["demo2", "u0"], ["demo2", "u1"], ["demo2", "v1"]]
NET = {"id": "net", "op": "network.build", "args": {"patches": ["$p", "$p2"], "joins": NET_JOINS, "open_edges": NET_OPEN}}

CH = {"id": "c", "op": "character.build_skeleton", "args": {}}
MESH = {"id": "m", "op": "character.build_mesh", "args": {"character": "$c", "sides": 8, "rings": 4}}
CLIPS = {"id": "clips", "op": "anim.procedural_clips", "args": {"character": "$c", "which": ["idle", "walk"], "fps": 20}}

EXAMPLES = {
    **PRODUCTION_EXAMPLES,
    **FIDELITY_EXAMPLES,
    **GAMEPLAY_EXAMPLES,
    **CHARACTER_STAGE7_EXAMPLES,
    **INTEL_EXAMPLES,
    **NATIVE_EXAMPLES,
    **GRAPHICS_EXAMPLES,
    **WORLD_EXAMPLES,
    "assembly.build": {"setup": [G3, S], "args": {"name": "demo", "nodes": [{"name": "a", "mesh": "$s"},
                                                                            {"name": "b", "mesh": "$s", "translate": [0, 0, 0.2], "materials": ["paint"]}],
                                                    "interfaces": []}},
    "cage.cap": {"setup": [RING], "args": {"mesh": "$ring", "row": "hi", "tag": "cap"}},
    "cage.corner": {"setup": [G3], "args": {"mesh": "$g", "vertices": ["r2@1"]}},
    "cage.project_uv": {"setup": [G5], "args": {"mesh": "$g5", "points": [[0.4, 0.4, 0.03], [0.6, 0.45, 0.03]], "levels": 2, "tol": 0.02}},
    "cage.crease": {"setup": [G3], "args": {"mesh": "$g", "path": ["r1@0", "r1@1", "r1@2"], "sharpness": 3.0}},
    "cage.extrude_boundary": {"setup": [G3, {"id": "path", "op": "cage.row_path", "args": {"mesh": "$g", "row": "r0"}}],
                              "args": {"mesh": "$g", "path": "$path", "offset": [0, 0, -0.03], "segments": 2}},
    "cage.fit_limit": {"setup": [G5], "args": {"mesh": "$g5", "levels": 2, "iterations": 20}},
    "cage.fit_surface": {"setup": [G5], "context": ["dome"], "args": {"mesh": "$g5", "shape": "$dome", "levels": 2, "smooth": 0.02}},
    "cage.from_rows": {"setup": [], "args": {"rows": [[[0, 0, 0], [1, 0, 0]], [[0, 0, 1], [1, 0, 1]]]}},
    "cage.from_sections": {"setup": [], "args": {"sections": [[[0, 0, 0], [0, 0, 1]], [[1, 0, 0], [1, 0, 1]]], "stations": {"bottom": 0, "mid": 0.5, "top": 1}}},
    "cage.insert_loop": {"setup": [G3], "args": {"mesh": "$g", "a": "r0@0", "b": "r1@0", "t": 0.5, "name": "loop"}},
    "cage.crease_to_angle": {"setup": [G5], "args": {"mesh": "$g5", "path": ["r3@0", "r3@1", "r3@2", "r3@3", "r3@4", "r3@5", "r3@6"],
                                                     "target_deg": 1.2, "levels": 2, "tol_deg": 0.1, "quantize": "none"}},
    "cage.move_to_target": {"setup": [G5], "args": {"mesh": "$g5", "targets": {"r3@3": [0.5, 0.5, 0.06]}, "radius": 0.3, "levels": 2,
                                                     "lock_boundary": True, "lock": []}},
    "cage.move": {"setup": [G5], "args": {"mesh": "$g5", "vertices": ["r3@3"], "delta": [0, 0, 0.01], "radius": 0.3}},
    "cage.offset_rows": {"setup": [G3], "args": {"mesh": "$g", "rows": ["r1"], "delta": [0, 0, 0.01], "profile": [0, 0.5, 1]}},
    "cage.open": {"setup": [G5], "args": {"mesh": "$g5", "shape": "cage", "outline_uv": SQUARE, "depth": 0.02, "draft_deg": 6, "lip": 0.01,
                                          "name": "pocket", "crease_rim": 2.0}},
    "cage.orient": {"setup": [G3], "args": {"mesh": "$g", "outward": [0, 0, -1]}},
    "cage.radial_band": {"setup": [], "context": ["dome"],
                         "args": {"inner_uv": [[0.3, 0.0], [0.35, 0.15], [0.5, 0.22], [0.65, 0.15], [0.7, 0.0]],
                                  "outer_uv": [[0, 0], [0, 1], [1, 1], [1, 0]], "columns": 9, "row_fracs": [0, 0.4, 1.0], "shape": "$dome",
                                  "row_names": ["arch", "mid", "border"]}},
    "cage.row_path": {"setup": [G3], "args": {"mesh": "$g", "row": "r1"}},
    "cage.set_positions": {"setup": [G3], "args": {"mesh": "$g", "positions": {"r1@1": [0.5, 0.5, 0.1]}}},
    "cage.set_uv": {"setup": [G3], "args": {"mesh": "$g", "uv": [[i / 2, j / 2] for j in range(3) for i in range(3)]}},
    "cage.shrinkwrap": {"setup": [G3, S], "args": {"mesh": "$g", "target": "$s", "offset": 0.0}},
    "cage.solidify": {"setup": [G3], "args": {"mesh": "$g", "thickness": 0.01, "crease_rim": 2.0}},
    "cage.split_panels": {"setup": [G5], "args": {"mesh": "$g5", "row": "r3", "gap": 0.004, "support": 0.15}},
    "cage.support_loops": {"setup": [G3], "args": {"mesh": "$g", "row": "r1", "offset": 0.15}},
    "candidate.gate": {"setup": [G3, S], "args": {"mesh": "$s", "expected_size": [1.0, 1.0, 0.03], "size_tolerance": 0.5}},
    "candidate.reconstruct": {"setup": [G3, S], "args": {"candidate": "$s", "cage": "$g", "levels": 2, "iterations": 1}},
    "curve.arc": {"setup": [], "args": {"center": [0, 0, 0], "radius": 0.5, "start_deg": 0, "end_deg": 90, "samples": 16}},
    "curve.closed_spline_uv": {"setup": [], "args": {"points_uv": [[0.3, 0.35], [0.6, 0.3], [0.7, 0.6], [0.4, 0.65]], "samples": 64,
                                                      "scale_uv": [1.0, 1.0]}},
    "curve.rounded_outline": {"setup": [], "args": {"corners_uv": SQUARE, "radii_m": [0.0, 0.03, 0.06, 0.03], "scale_uv": [1.0, 1.0], "per_corner": 8}},
    "curve.surface_metric": {"setup": [P], "args": {"surface": "$p", "lo": [0.3, 0.3], "hi": [0.7, 0.7]}},
    "curve.interpolate": {"setup": [], "args": {"points": [[0, 0, 0], [0.5, 0.2, 0], [1, 0, 0]], "samples": 20}},
    "mesh.join": {"setup": [G3, S], "args": {"meshes": ["$g", "$s"], "weld_tol": 0.0}},
    "mesh.shell": {"setup": [P, {"id": "t", "op": "nurbs.tessellate", "args": {"surface": "$p", "max_edge": 0.05, "max_angle_deg": 5.0}}],
                   "args": {"mesh": "$t", "thickness": 0.004, "side": "inside", "mode": "clamp", "frac": 0.8, "min_thickness": 0.0, "slope": 0.5}},
    "mesh.panel_edge": {"setup": [P, {"id": "t", "op": "nurbs.tessellate", "args": {"surface": "$p", "max_edge": 0.05, "max_angle_deg": 5.0}}],
                        "args": {"mesh": "$t", "gap": 0.0035, "radius": 0.0018, "depth": 0.009, "roll_rows": 3, "loops": "outer"}},
    "network.build": {"setup": [P, P2], "args": {"patches": ["$p", "$p2"], "joins": NET_JOINS, "open_edges": NET_OPEN, "snap": True, "tol": 0.002}},
    "network.cap": {"setup": [P], "args": {"patches": ["$p"], "loop": [["demo", "v0"], ["demo", "u1"], ["demo", "v1"], ["demo", "u0"]],
                                           "crown_point": None, "name": "cap"}},
    "network.enforce_g1": {"setup": [P, P2, NET], "args": {"network": "$net", "free_span": 3, "ratio": 0.0}},
    "network.tessellate": {"setup": [P, P2, NET], "args": {"network": "$net", "max_edge": 0.05, "max_angle_deg": 5.0, "groups": [],
                                                           "trim_max_edge": 0.02, "tag": "demo"}},
    "network.measure": {"setup": [P, P2, NET], "args": {"network": "$net"}},
    "network.crown_surface": {"args": {"loop": LOOP6, "crown_point": [0.0, 0.0, 0.08], "axis": "z", "controls": [8, 8], "margin": 0.04,
                                       "smooth": 1e-4, "name": "crown"}},
    "network.fill_loop": {"setup": [{"id": "cs", "op": "network.crown_surface", "args": {"loop": LOOP6, "crown_point": [0.0, 0.0, 0.08], "controls": [8, 8]}}],
                          "args": {"surface": "$cs", "loop": LOOP6, "max_edge": 0.04, "max_angle_deg": 5.0, "margin": 0.8, "tag": "cap"}},
    "nurbs.align_g1": {"setup": [P, P2], "args": {"a": "$p", "b": "$p2", "a_edge": "v1", "b_edge": "v0", "ratio": 1.0, "free_ends": ["end"],
                                                  "free_span": 2}},
    "nurbs.blend": {"setup": [], "args": {"curve_a": LINE(0.0), "tangent_a": [[0, 1, 0]] * 3, "curve_b": LINE(1.0, 0.1), "tangent_b": [[0, 1, 0]] * 3,
                                          "samples": 8}},
    "nurbs.composite": {"setup": [P, P3], "args": {"surfaces": ["$p", "$p3"], "tol": 1e-5, "name": "demo"}},
    "nurbs.coons": {"setup": [], "args": {"bottom": LINE(0.0), "top": LINE(1.0), "left": [[0, 0, 0], [0, 0.5, 0.03], [0, 1, 0]],
                                          "right": [[1, 0, 0], [1, 0.5, 0.03], [1, 1, 0]], "samples": 8}},
    "nurbs.from_sections": {"setup": [], "args": {"sections": [[[0, 0, 0], [1, 0, 0]], [[0, 0, 1], [1, 0, 1]]], "degree": 1}},
    "nurbs.gordon": {"setup": [], "args": {"u_curves": [LINE(0.0), LINE(0.5, 0.02), LINE(1.0)],
                                           "v_curves": [[[0, 0, 0], [0, 0.5, 0.02], [0, 1, 0]], [[0.5, 0, 0.02], [0.5, 0.5, 0.04], [0.5, 1, 0.02]],
                                                        [[1, 0, 0], [1, 0.5, 0.02], [1, 1, 0]]], "samples": 8}},
    "nurbs.insert_knot": {"setup": [P], "args": {"surface": "$p", "direction": "u", "t": 0.37}},
    "nurbs.move_controls": {"setup": [P], "args": {"surface": "$p", "center": [0.5, 0.5, 0.08], "radius": 0.4, "delta": [0, 0, 0.01]}},
    "nurbs.project_uv": {"setup": [P], "args": {"surface": "$p", "points": [[0.4, 0.5, 0.075], [0.6, 0.4, 0.07]], "tol": 0.02}},
    "nurbs.move_to_target": {"setup": [P], "args": {"surface": "$p", "targets": [{"point": [0.5, 0.5, 0.0715], "target": [0.5, 0.5, 0.08]}],
                                                    "radius": 0.4}},
    "nurbs.swap_uv": {"setup": [P], "args": {"surface": "$p"}},
    "nurbs.tessellate": {"setup": [P], "args": {"surface": "$p", "max_edge": 0.05, "max_angle_deg": 5.0, "tag": "demo"}},
    "nurbs.trimmed_recess": {"setup": [P], "args": {"surface": "$p", "outline_uv": ROUNDED_SQUARE, "depth": 0.02,
                                                    "draft_deg": 6, "entry_radius": 0.004, "max_edge": 0.03, "tag": "demo", "trim_max_edge": 0.02}},
    "nurbs.trimmed_openings": {"setup": [P], "args": {"surface": "$p", "openings": [
        {"name": "a", "outline_uv": _rounded_square(0.2, 0.42, 0.05), "depth": 0.015, "draft_deg": 6, "entry_radius": 0.003},
        {"name": "b", "outline_uv": [[x + 0.38, y] for x, y in _rounded_square(0.2, 0.42, 0.05)], "depth": 0.01, "draft_deg": 4, "entry_radius": 0.003,
         "through": True}], "max_edge": 0.03, "max_angle_deg": 4.0, "trim_max_edge": 0.02, "grade": 0.3, "tag": "demo", "u_samples": None, "v_samples": None}},
    "nurbs.trimmed_return": {"setup": [P], "args": {"surface": "$p", "outline_uv": [[0.3, -0.1], [0.3, 0.3], [0.5, 0.4], [0.7, 0.3], [0.7, -0.1]],
                                                    "roll_radius": 0.004, "return_depth": 0.02, "max_edge": 0.03, "tag": "demo"}},
    "procedural.surfacing_panel": {"setup": [], "args": {"kind": "hood", "params": {}, "finished": False}},
    "procedural.wheel_package": {"setup": [], "args": {"spec_path": "references/phase2b/zp_kestrel_gt_v2/design_spec.json", "corner": "FL"}},
    "sculpt.brush": {"setup": [G3, S], "args": {"mesh": "$s", "kind": "draw", "center": [0.5, 0.5, 0.03], "radius": 0.3, "strength": 0.004}},
    "subd.evaluate": {"setup": [G3], "args": {"mesh": "$g", "levels": 2}},
    "radial.revolve": {"args": {"profile": [[0.0, 0.0], [0.02, 0.0], [0.022, 0.012], [0.018, 0.026], [0.0, 0.03]], "segments": 32,
                                "origin": [0.0, 0.0, 0.0], "axis": [0.0, 0.0, 1.0], "ref": [1.0, 0.0, 0.0], "closed_profile": False, "tag": "projector"}},
    "radial.sweep": {"args": {"path": [[0.1 * float(np.cos(t)), 0.05 * float(np.sin(t)), 0.0] for t in np.linspace(0, 2 * np.pi, 120, endpoint=False)],
                              "section": [[0.0045 * float(np.cos(t)), 0.0045 * float(np.sin(t))] for t in np.linspace(0, 2 * np.pi, 12, endpoint=False)],
                              "closed_path": True, "closed_section": True, "up": [0.0, 0.0, 1.0], "caps": False, "tag": "light_guide"}},
    "interface.seat_loop": {"setup": [DUCT], "args": {"host": "$duct", "outline": RIM_SKIN, "depth": 0.005, "clearance": 0.001, "direction": [0.0, 0.0, 1.0]}},
    "interface.span_aperture": {"setup": [DUCT], "args": {"host": "$duct", "outline": RIM, "direction": [0.0, 0.0, 1.0], "levels": [0.35, 0.65],
                                                          "back": 0.01, "embed": 0.001, "axis": [0.0, 1.0, 0.0]}},
    "interface.clearance": {"setup": [DUCT, PLUG], "args": {"a": "$duct", "b": "$plug", "radius": 0.05}},
    "interface.seam_metrics": {"args": {"edge_a": [[x, -0.00355, 0.0] for x in np.linspace(0, 0.2, 11).tolist()], "normals_a": [[0.0, 0.0, 1.0]] * 11,
                                        "edge_b": [[x, 0.0, -0.00355] for x in np.linspace(0, 0.2, 11).tolist()], "normals_b": [[0.0, 1.0, 0.0]] * 11,
                                        "edge_radius": 0.0018, "inset": 0.00355}},
    "package.wheel_envelope": {"args": WHEEL},
    "package.envelope_clearance": {"setup": [ARCH_SHELL], "args": dict({k: v for k, v in WHEEL.items() if not k.startswith("n_")}, obstacles=["$arch"], min_clearance=0.01)},
    "package.arch_requirement": {"setup": [{"id": "env", "op": "package.wheel_envelope", "args": WHEEL}],
                                 "args": {"points": "$env.points", "cx": 0.0, "cz": 0.33, "y_band": [0.6, 0.95], "clearance": 0.01}},
    # production departments (fixtures: foundry/production/fixtures.py)
    "material.validate": {"args": {"material": FX.MATERIALS[0]}},
    "material.library_validate": {"args": {"materials": FX.MATERIALS}},
    "material.to_threejs": {"args": {"material": FX.MATERIALS[2]}},
    "material.to_unreal": {"args": {"material": FX.MATERIALS[1]}},
    "rig.validate_skeleton": {"args": {"skeleton": FX.humanoid()}},
    "rig.retarget_map": {"args": {"source": FX.humanoid("mixamorig:", "Left"), "target": FX.humanoid()}},
    "anim.state_machine_validate": {"args": {"machine": FX.LOCOMOTION}},
    "anim.state_machine_simulate": {"args": {"machine": FX.LOCOMOTION, "timeline": [{"speed": 0.0}, {"speed": 1.0}, {"speed": 4.0}, {"speed": 4.0}], "dt": 0.1}},
    "anim.blend_space": {"args": {"points": [[0.0, "idle"], [1.5, "walk"], [5.0, "run"]], "value": 2.0}},
    "world.heightfield": {"args": {"size_m": 1024.0, "resolution": 65, "seed": 7, "height_m": 120.0}},
    "world.biome_validate": {"args": {"biomes": FX.BIOMES, "domain": FX.BIOME_DOMAIN, "samples": 8}},
    "world.road_network_validate": {"args": {"network": FX.ROADS}},
    "world.chunk_stream_set": {"args": {"position": [130.0, 40.0, 0.0], "chunk_size_m": 128.0, "lod_radii_m": [128.0, 384.0]}},
    "gameplay.ecs_simulate": {"args": {"entities": [{"transform": {"x": 0}, "velocity": {"vx": 10}, "drag": {"k": 0.5}}], "systems": ["linear_drag", "integrate_velocity"],
                                       "steps": 60}},
    "gameplay.input_map_validate": {"args": {"input_map": FX.INPUT_MAP}},
    "gameplay.chase_camera": {"args": {"target_path": [[0.5 * i, 0.0, 0.0] for i in range(60)], "dt": 1 / 60}},
    "gameplay.mission_graph_validate": {"args": {"graph": FX.MISSIONS}},
    "gameplay.save_roundtrip": {"args": {"state": {"money": 1200, "cars": ["car_coupe"], "progress": {"intro": True}}, "version": 2, "required": ["money", "cars"],
                                         "migrations": {"1": {"to": 2, "rename": {"credits": "money"}, "add": {"cars": []}}},
                                         "legacy": {"version": 1, "state": {"credits": 300}}}},
    "ui.hud_layout_validate": {"args": {"widgets": FX.HUD}},
    "gameplay.input_resolve": {"args": {"input_map": FX.INPUT_MAP, "context": "driving", "pressed": {"keyboard:W": 1, "keyboard:D": 1, "gamepad:LeftStickX": -0.4}}},
    "ui.hud_bind": {"args": {"widgets": FX.HUD_BOUND, "data": {"vehicle": {"speed_kph": 87.4, "gear": 3}, "race": {"position": 2}}}},
    "gameplay.fixed_step_schedule": {"args": {"frame_dts": [0.016, 0.017, 0.033, 0.25, 0.008], "dt": 0.008333333333333333, "max_substeps": 8}},
    "nav.grid_path": {"args": {"grid": FX.NAV_GRID, "start": [0, 0], "goal": [4, 3]}},
    "nav.grid_reachability": {"args": {"grid": FX.NAV_GRID, "start": [0, 0], "goals": [[4, 3], [11, 7]]}},
    "nav.grid_replan": {"args": {"grid": FX.NAV_GRID, "path": [[0, 6], [1, 6], [2, 6], [3, 6], [4, 6]], "index": 0, "changes": [{"cell": [2, 6], "cost": None}]}},
    "nav.road_route": {"args": {"network": FX.CITY, "start": "gW", "goal": "gE", "metric": "time"}},
    "nav.lane_graph": {"args": {"network": FX.CITY, "compact": True}},
    "nav.route_progress": {"args": {"points": [[0, 0, 0], [100, 0, 0], [100, 50, 0]], "position": [100.5, 20.0]}},
    "traffic.simulate": {"args": {"network": FX.CITY, "signals": FX.CITY_SIGNALS, "spawns": FX.CITY_SPAWNS, "initial_vehicles": FX.CITY_INITIAL, "steps": 400, "seed": 7}},
    "traffic.signal_plan_validate": {"args": {"network": FX.CITY, "signals": FX.CITY_SIGNALS}},
    "vehicle.validate_params": {"args": {"params": FX.VEHICLE}},
    "vehicle.simulate": {"args": {"params": FX.VEHICLE, "segments": FX.VEHICLE_SCHEDULE, "sample_every": 60}},
    "material.to_gltf": {"args": {"materials": FX.MATERIALS}},
    "rig.to_gltf_skin": {"args": {"skeleton": FX.humanoid(), "animations": [{"name": "wave", "channels": [
        {"joint": "forearm_L", "path": "rotation", "times": [0.0, 0.5, 1.0], "values": [[0, 0, 0, 1], [0, 0.3826834, 0, 0.9238795], [0, 0, 0, 1]]}]}]}},
    "gltf.validate": {"setup": [{"id": "skin", "op": "rig.to_gltf_skin", "args": {"skeleton": FX.humanoid()}}], "args": {"gltf": "$skin.gltf"}},
    "schema.validate": {"args": {"name": "road_network", "data": FX.CITY}},
    "schema.catalog": {"args": {}},
    # Batch 3: character and animation engineering
    "character.build_skeleton": {"args": {"spec": FX.CHAR_SHORT}},
    "character.build_mesh": {"setup": [CH], "args": {"character": "$c", "sides": 8, "rings": 4}},
    "character.assemble": {"setup": [CH], "args": {"character": "$c", "components": FX.EQUIPMENT}},
    "rig.rest_matrices": {"setup": [CH], "args": {"skeleton": "$c.skeleton"}},
    "rig.forward_kinematics": {"setup": [CH], "args": {"skeleton": "$c.skeleton", "pose": {"forearm_L": {"r": [0.0, 0.0, -0.7071068, 0.7071068]}}, "sockets": "$c.sockets"}},
    "rig.apply_constraints": {"setup": [CH], "args": {"skeleton": "$c.skeleton", "pose": {"shin_L": {"r": [-0.5, 0.0, 0.0, 0.8660254]}, "forearm_L": {"r": [0.3826834, 0.0, 0.0, 0.9238795]}}}},
    "rig.skin_weights_validate": {"setup": [CH, MESH], "args": {"skeleton": "$c.skeleton", "mesh": "$m", "distant_factor": 2.0}},
    "rig.normalize_weights": {"setup": [CH], "args": {"skeleton": "$c.skeleton", "mesh": {"positions": [[0.5, 0, 1.45], [0.1, 0, 0.7]], "joints": [[8, 9, 9], [15, 99]], "weights": [[0.6, 0.3, 0.3], [-1.0, 0.5]]}}},
    "rig.skin_mesh": {"setup": [CH, MESH], "args": {"skeleton": "$c.skeleton", "mesh": "$m", "pose": {"forearm_L": {"r": [0.0, 0.0, -0.7071068, 0.7071068]}}}},
    "ik.two_bone": {"args": {"root": [0, 0, 1], "mid": [0.3, 0, 1], "end": [0.6, 0, 1], "target": [0.3, -0.3, 0.8], "pole": [0.3, 0.5, 1.0]}},
    "ik.limb": {"setup": [CH], "args": {"skeleton": "$c.skeleton", "upper": "upperarm_L", "mid": "forearm_L", "end": "hand_L", "target": [0.45, -0.35, 1.25], "pole": [0.6, 0.3, 1.2]}},
    "ik.fabrik": {"args": {"points": [[0, 0, 0], [0, 0, 1], [0, 0, 2], [0, 0, 3]], "target": [1.5, 0, 2], "max_angle_deg": 60}},
    "ik.foot_placement": {"setup": [CH], "args": {"skeleton": "$c.skeleton", "terrain": {"base": {"type": "plane", "z": 0.0}, "boxes": [{"id": "step", "min": [0.0, -0.5, 0.0], "max": [0.5, 0.5, 0.18]}]},
                                                   "legs": [{"thigh": "thigh_L", "shin": "shin_L", "foot": "foot_L"}, {"thigh": "thigh_R", "shin": "shin_R", "foot": "foot_R"}]}},
    "anim.procedural_clips": {"setup": [CH], "args": {"character": "$c", "which": ["walk", "jump"], "fps": 20}},
    "anim.validate_clip": {"setup": [CH, CLIPS], "args": {"clip": "$clips.1", "skeleton": "$c.skeleton"}},
    "anim.sample_clip": {"setup": [CH, CLIPS], "args": {"clip": "$clips.1", "time_s": 0.6, "previous_time_s": 0.2, "skeleton": "$c.skeleton", "in_place": True}},
    "anim.blend_poses": {"setup": [CH], "args": {"skeleton": "$c.skeleton", "poses": [{}, {"spine": {"r": [0.0872, 0, 0, 0.9962]}}], "weights": [0.5, 0.5],
                                                 "layers": [{"pose": {"upperarm_L": {"r": [0, 0.5, 0, 0.866]}}, "weight": 1.0, "mask": "upper_body"}]}},
    "anim.animator_simulate": {"setup": [CH, {"id": "all", "op": "anim.procedural_clips", "args": {"character": "$c", "fps": 20}}],
                               "args": {"skeleton": "$c.skeleton", "clips": "$all", "graph": FX.LOCOMOTION_GRAPH, "timeline": FX.LOCOMOTION_TIMELINE[:200], "dt": 1 / 60}},
    "anim.retarget": {"setup": [CH, {"id": "b", "op": "character.build_skeleton", "args": {"spec": FX.CHAR_SHORT}}, CLIPS],
                      "args": {"source": "$c.skeleton", "target": "$b.skeleton", "clip": "$clips.1", "fps": 20}},
    "character.controller_simulate": {"args": {"inputs": [{"move": [0, 1]}] * 60 + [{"move": [0, 1], "jump": True}] + [{"move": [1, 0], "sprint": True}] * 60, "terrain": FX.ARENA, "sample_every": 30}},
    "camera.orbit_follow": {"args": {"targets": [[0, -10, 0]] * 20, "terrain": FX.ARENA, "initial": {"yaw": 3.14159, "pitch_deg": 10}}},
    "gameplay.target_select": {"args": {"origin": [0, 0, 0], "yaw": 0.0, "terrain": FX.ARENA, "candidates": [{"id": "a", "position": [0.5, -4, 0]}, {"id": "b", "position": [-2, -6, 0]},
                                                                                                          {"id": "c", "position": [0, 6, 0]}]}},
    "gameplay.interaction_query": {"args": {"origin": [0, 0, 0], "yaw": 0.0, "interactables": [{"id": "door", "position": [0.2, -1.0, 1.0], "radius": 1.5, "prompt": "open"},
                                                                                              {"id": "chest", "position": [0, 1.0, 0.3], "radius": 1.5}]}},
    "gameplay.npc_follow_path": {"args": {"path": [[0, 0], [1, 1], [2, 1], [3, 2], [4, 2]], "cell_m": 1.0}},
    "combat.hit_query": {"setup": [CH], "args": {"attacker": {"skeleton": "$c.skeleton", "position": [0, 0, 0], "yaw": 0.0},
                                                 "defenders": [{"id": "dummy", "skeleton": "$c.skeleton", "position": [0.0, -0.9, 0.0], "yaw": 3.14159, "hurtboxes": [{"joint": "chest", "radius": 0.2}]}],
                                                 "attack": {"hitboxes": [{"joint": "hand_R", "radius": 0.08}], "window": [0.1, 0.3], "damage": 10},
                                                 "frames": [{"t": 0.0, "attacker_pose": {}}, {"t": 0.2, "attacker_pose": {"upperarm_R": {"r": [0.0, 0.0, -0.7071068, 0.7071068]}}}]}},
    "character.to_gltf": {"setup": [CH, {"id": "w", "op": "anim.procedural_clips", "args": {"character": "$c", "which": ["walk"], "fps": 15}}],
                          "args": {"character": "$c", "clips": "$w"}},
    "validate.mesh": {"setup": [G3, S], "args": {"mesh": "$s", "threshold_deg": 8.0, "check_self_intersections": True}},
    "validate.sections": {"setup": [G3, S], "args": {"mesh": "$s", "normal": [1, 0, 0], "offsets": [0.25, 0.5], "step": 0.02}},
}


def attach(registry: dict) -> None:
    for name, ex in EXAMPLES.items():
        if name in registry:
            registry[name].examples = [{"op": name, **ex}]


def run_example(name: str) -> dict:
    ex = EXAMPLES[name]
    rec = {"recipe": f"example_{name}", "steps": list(ex.get("setup", [])) + [{"id": "result", "op": name, "args": ex["args"]}],
           "outputs": {"result": "$result"}}
    ctx = {k: DEMO_SHAPES[k] for k in ex.get("context", [])}
    return run_recipe(rec, None, ctx)
