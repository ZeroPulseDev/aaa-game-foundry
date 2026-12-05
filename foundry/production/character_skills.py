"""Executable pipelines behind the Batch-3 character skills (skills/character-engineering, skills/animation-retargeting-ik,
skills/third-person-locomotion). Every step goes through the op registry (foundry.modeling.registry.call), so the skills
use exactly the contracts exposed to the CLI, recipes and MCP. Each pipeline returns a report
(foundry/schemas/character_skill_report.schema.json) whose ``pass`` is the conjunction of its checks; skill scripts
exit 0 on pass, 1 on a failed check and 2 on invalid input (structured OpError).

Quality: the mannequin mesh and procedural clips are PROTOTYPE engineering fixtures; reports carry that label and never
claim production or photoreal characters.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

from foundry.modeling import ops as _ops  # noqa: F401  (registers every op)
from foundry.modeling.registry import OpError, call

from . import fixtures as FX
from .rig import Rig, qrot, vdot, vnorm

LABEL = "PROTOTYPE - engineering demonstration of Foundry character / animation contracts (primitive mannequin, procedural clips)"
TEST_POSE = {"forearm_L": {"r": [0.0, 0.0, -0.5, 0.8660254]}, "shin_R": {"r": [0.5, 0.0, 0.0, 0.8660254]}, "spine": {"r": [0.0871557, 0.0, 0.0, 0.9961947]}}
OVER_POSE = {"shin_L": {"r": [-0.5, 0.0, 0.0, 0.8660254]}, "forearm_L": {"r": [0.3826834, 0.0, 0.0, 0.9238795]}}


def _report(skill, checks, metrics, artifacts=()):
    return {"schema": "aaa-foundry/character-skill-report/1", "skill": skill, "quality": "prototype", "label": LABEL,
            "checks": checks, "metrics": metrics, "artifacts": list(artifacts), "pass": all(c["ok"] for c in checks.values())}


def _chk(ok, value, requirement):
    return {"ok": bool(ok), "value": value, "requirement": requirement}


# ------------------------------------------------------------------------------------- character engineering
def character_engineering(spec=None, equipment=None, out_dir=None, mesh_sides=10, mesh_rings=5):
    """Construct a character from a spec, validate skeleton / weights, demonstrate skinning deformation and constraint
    clamping, attach equipment and export a skinned glTF whose deformation is re-checked from the exported data."""
    spec = spec or {}
    ch = call("character.build_skeleton", spec=spec)
    mesh = call("character.build_mesh", character=ch, sides=mesh_sides, rings=mesh_rings)
    rest = call("rig.rest_matrices", skeleton=ch["skeleton"])
    wv = call("rig.skin_weights_validate", skeleton=ch["skeleton"], mesh=mesh)
    skin_rest = call("rig.skin_mesh", skeleton=ch["skeleton"], mesh=mesh, pose={})
    skin = call("rig.skin_mesh", skeleton=ch["skeleton"], mesh=mesh, pose=TEST_POSE)
    con = call("rig.apply_constraints", skeleton=ch["skeleton"], pose=OVER_POSE)
    eq = call("character.assemble", character=ch, components=equipment if equipment is not None else FX.EQUIPMENT)
    walk = call("anim.procedural_clips", character=ch, which=["walk"], fps=20)
    path = None
    if out_dir:
        Path(out_dir).mkdir(parents=True, exist_ok=True)
        path = str(Path(out_dir) / f"{ch['name']}.gltf")
    g = call("character.to_gltf", character=ch, mesh=mesh, clips=walk, texture="embedded", **({"path": path} if path else {}))
    checks = {
        "skeleton_ibm_residual": _chk(rest["max_ibm_residual"] < 1e-9, rest["max_ibm_residual"], "< 1e-9"),
        "weights_valid": _chk(wv["valid"], [e["code"] for e in wv["errors"]], "no weight errors"),
        "rest_pose_is_identity_skinning": _chk(skin_rest["max_displacement_m"] < 1e-9, skin_rest["max_displacement_m"], "< 1e-9 m"),
        "posed_vertices_deform": _chk(skin["max_displacement_m"] > 0.05 and skin["moved_vertices"] > 0, [skin["max_displacement_m"], skin["moved_vertices"]],
                                      "max displacement > 0.05 m"),
        "constraints_clamp_violations": _chk(set(con["violations"]) >= {"shin_L", "forearm_L"}, sorted(con["violations"]), "over-flexed knee and elbow reported"),
        "equipment_valid": _chk(eq["valid"], [e["code"] for e in eq["errors"]], "no attachment errors"),
        "gltf_valid": _chk(g["validation"]["valid"], [e.get("code") for e in g["validation"]["errors"]], "gltf.validate passes"),
        "gltf_deformation_matches_lbs_m": _chk(g["deformation_check"]["max_error_m"] < 1e-5, g["deformation_check"]["max_error_m"], "< 1e-5 m (float32)"),
    }
    metrics = {"name": ch["name"], "joints": len(ch["skeleton"]["joints"]), "dimensions": ch["dimensions"], "vertices": g["vertices"], "triangles": g["triangles"],
               "sockets": [s["name"] for s in ch["sockets"]], "unused_joints": wv["unused_joints"]}
    return _report("character-engineering", checks, metrics, [p for p in (path,) if p])


# -------------------------------------------------------------------------------- animation, retargeting, IK
def _bone_dir_error_deg(src_sk, dst_sk, mapping, src_pose, dst_pose):
    """Largest angle between corresponding posed bone directions (rotated rest head -> tail) of source and target."""
    S, D = Rig(src_sk), Rig(dst_sk)
    Gs, Gd = S.fk(src_pose), D.fk(dst_pose)
    worst = 0.0
    for s_name, d_name in mapping.items():
        i, j = S.index[s_name], D.index[d_name]
        if S.length[i] < 1e-6 or D.length[j] < 1e-6:
            continue
        a, b = vnorm(qrot(Gs[i][0], S.tail_local[i])), vnorm(qrot(Gd[j][0], D.tail_local[j]))
        worst = max(worst, math.degrees(math.acos(max(-1.0, min(1.0, vdot(a, b))))))
    return worst


def animation_retargeting_ik(source_spec=None, target_spec=None, graph=None, timeline=None, out_dir=None):
    """Procedural clips (validated), runtime animator over a locomotion graph, clip retargeting onto a differently
    proportioned / named / rest-posed skeleton with bone-direction agreement, and IK (limb reach + unreachable report,
    terrain foot placement)."""
    src = call("character.build_skeleton", spec=source_spec or {})
    dst = call("character.build_skeleton", spec=target_spec if target_spec is not None else FX.CHAR_SHORT)
    clips = call("anim.procedural_clips", character=src, fps=30)
    bad = {c["name"]: [e["code"] for e in v["errors"]] for c in clips if not (v := call("anim.validate_clip", clip=c, skeleton=src["skeleton"]))["valid"]}
    an = call("anim.animator_simulate", skeleton=src["skeleton"], clips=clips, graph=graph or FX.LOCOMOTION_GRAPH,
              timeline=timeline or FX.LOCOMOTION_TIMELINE, dt=1 / 60)
    states = sorted({t["state"] for t in an["trace"]})
    events = sorted({e for t in an["trace"] for e in t["events"] if not e.startswith("enter:")})
    walk = next(c for c in clips if c["name"] == "walk")
    rt = call("anim.retarget", source=src["skeleton"], target=dst["skeleton"], clip=walk, fps=30)
    S = Rig(src["skeleton"])
    worst = 0.0
    times = rt["clip"]["tracks"][rt["mapping"]["upperarm_L"]]["r"]["times"]
    for t in (times[0], times[len(times) // 3], times[len(times) // 2], times[-2]):  # retargeted key times
        sp = call("anim.sample_clip", clip=walk, time_s=t, skeleton=src["skeleton"])["pose"]
        dp = call("anim.sample_clip", clip=rt["clip"], time_s=t, skeleton=dst["skeleton"])["pose"]
        worst = max(worst, _bone_dir_error_deg(src["skeleton"], dst["skeleton"], rt["mapping"], sp, dp))
    hand = S.fk({})[S.index["hand_L"]][1]
    reach = call("ik.limb", skeleton=src["skeleton"], upper="upperarm_L", mid="forearm_L", end="hand_L", target=[hand[0] - 0.25, hand[1] - 0.3, hand[2] - 0.2],
                 pole=[hand[0] - 0.1, hand[1] + 0.5, hand[2]])
    far = call("ik.limb", skeleton=src["skeleton"], upper="upperarm_L", mid="forearm_L", end="hand_L", target=[3.0, 0.0, 1.4])
    feet = call("ik.foot_placement", skeleton=src["skeleton"], terrain={"base": {"type": "plane", "z": 0.0}, "boxes": [{"id": "step", "min": [0.0, -0.5, 0.0], "max": [0.5, 0.5, 0.18]}]},
                legs=[{"thigh": "thigh_L", "shin": "shin_L", "foot": "foot_L"}, {"thigh": "thigh_R", "shin": "shin_R", "foot": "foot_R"}])
    arts = []
    if out_dir:
        Path(out_dir).mkdir(parents=True, exist_ok=True)
        p = Path(out_dir) / f"{rt['clip']['name']}_retargeted_{dst['name']}.json"
        p.write_text(json.dumps(rt["clip"]), encoding="utf-8")
        arts.append(str(p))
    checks = {
        "clips_valid": _chk(not bad, bad, "every procedural clip passes anim.validate_clip"),
        "animator_states_visited": _chk({"locomotion", "jump", "turn_left"} <= set(states), states, "locomotion, jump and turn_left reached"),
        "animator_events": _chk({"footstep_L", "footstep_R", "takeoff"} <= set(events), events,
                                "footsteps and takeoff fired (the graph leaves jump for fall before the land event)"),
        "retarget_all_mapped": _chk(not rt["unmapped_target"], rt["unmapped_target"], "every target joint mapped"),
        "retarget_bone_direction_error_deg": _chk(worst < 1e-3, worst, "< 1e-3 deg between source and target bone directions"),
        "ik_reachable_target_reached": _chk(reach["reachable"] and reach["reached"], reach["error_m"], "reached within 1e-6 m"),
        "ik_unreachable_reported": _chk(not far["reachable"] and not far["reached"], [far["reachable"], far["error_m"]], "unreachable target reported, not faked"),
        "foot_placement_reached": _chk(feet["all_reached"], [f["error_m"] for f in feet["feet"]], "both feet on the terrain"),
    }
    metrics = {"source": src["name"], "target": dst["name"], "source_height_m": src["dimensions"]["height_m"], "target_height_m": dst["dimensions"]["height_m"],
               "clips": [c["name"] for c in clips], "animator_final_state": an["final_state"], "root_motion": an["root_motion"],
               "pelvis_drop_m": feet["pelvis_drop_m"], "warnings": [w["code"] for w in rt["warnings"]]}
    return _report("animation-retargeting-ik", checks, metrics, arts)


# ------------------------------------------------------------------------------ locomotion / third person
def third_person_locomotion(terrain=None, out_dir=None):
    """Deterministic controller scenario (run, sprint, jump, walls, steps), orbit-camera obstruction, NPC on a nav path,
    target selection, interaction and the combat hit-query interface."""
    terrain = terrain or FX.ARENA
    inputs = [{"move": [0, 1]}] * 90 + [{"move": [0, 1], "sprint": True}] * 60 + [{"move": [0, 1], "jump": True}] + [{"move": [0, 1]}] * 120 \
        + [{"move": [-1, 0]}] * 150 + [{}] * 30
    ctl = call("character.controller_simulate", inputs=inputs, terrain=terrain, sample_every=10)
    again = call("character.controller_simulate", inputs=inputs, terrain=terrain, sample_every=10)
    ev = sorted({e["event"] for e in ctl["events"]})
    vmax = max(math.hypot(s["vel"][0], s["vel"][1]) for s in ctl["samples"])
    apex = max(s["pos"][2] for s in ctl["samples"])
    cam = call("camera.orbit_follow", targets=[[0.0, -9.0 - 0.03 * k, 0.0] for k in range(60)], terrain=terrain, initial={"yaw": 3.14159, "pitch_deg": 10})
    npc = call("gameplay.npc_follow_path", path=[[2, 21], [3, 20], [5, 20], [8, 18], [10, 16]], cell_m=1.0, origin=[-12.0, -12.0], terrain=terrain)
    tgt = call("gameplay.target_select", origin=[0, 0, 0], yaw=0.0, terrain=terrain,
               candidates=[{"id": "near", "position": [0.5, -4, 0]}, {"id": "far", "position": [-2, -9, 0]}, {"id": "behind", "position": [0, 5, 0]}])
    it = call("gameplay.interaction_query", origin=[0, 0, 0], yaw=0.0, interactables=[{"id": "door", "position": [0.2, -1.0, 1.0], "prompt": "open"}], terrain=terrain)
    ch = call("character.build_skeleton", spec={})
    hit = call("combat.hit_query", attacker={"skeleton": ch["skeleton"], "position": [0, 0, 0], "yaw": 0.0},
               defenders=[{"id": "dummy", "skeleton": ch["skeleton"], "position": [0.0, -0.75, 0.0], "yaw": 3.14159,
                           "hurtboxes": [{"joint": h["joint"], "radius": h["radius"]} for h in ch["collision"]["hurtboxes"]]}],
               attack={"hitboxes": [{"joint": "hand_R", "radius": 0.1}], "window": [0.05, 0.3], "damage": 10},
               frames=[{"t": 0.0, "attacker_pose": {}}, {"t": 0.1, "attacker_pose": {"upperarm_R": {"r": [0.0, 0.0, 0.7071068, 0.7071068]}}},
                       {"t": 0.2, "attacker_pose": {"upperarm_R": {"r": [0.0, 0.0, 0.7071068, 0.7071068]}}}])
    arts = []
    if out_dir:
        Path(out_dir).mkdir(parents=True, exist_ok=True)
        p = Path(out_dir) / "controller_trace.json"
        p.write_text(json.dumps({"samples": ctl["samples"], "events": ctl["events"]}), encoding="utf-8")
        arts.append(str(p))
    checks = {
        "controller_deterministic": _chk(ctl["checksum"] == again["checksum"], ctl["checksum"], "identical checksum on re-run"),
        "controller_sprint_speed": _chk(abs(vmax - 6.0) < 0.05, vmax, "reaches sprint_speed 6 m/s"),
        "controller_jump_apex": _chk(1.0 < apex < 1.2, apex, "apex near jump_height 1.1 m (sampled every 10 ticks)"),
        "controller_events": _chk({"jump", "land", "wall"} <= set(ev), ev, "jump, land and wall events"),
        "camera_obstruction_pull_in": _chk(cam["obstructed_frames"] > 0 and cam["min_distance"] < 4.0, [cam["obstructed_frames"], cam["min_distance"]],
                                           "camera pulls in behind the wall"),
        "npc_reaches_path_end": _chk(npc["reached"], npc["time_s"], "NPC arrives"),
        "target_in_view_selected": _chk(tgt["selected"] == "near", tgt["selected"], "nearest in-view target selected; target behind excluded"),
        "interaction_available": _chk((it["available"] or {}).get("id") == "door", it["available"], "door prompt available"),
        "combat_interface_hit": _chk(len(hit["hits"]) == 1 and hit["hits"][0]["defender"] == "dummy", hit["hits"], "one hit inside the active window (interface only)"),
    }
    metrics = {"final_state": ctl["state"], "events": ctl["events"][:12], "camera": {k: cam[k] for k in ("obstructed_frames", "min_distance")},
               "npc_time_s": npc["time_s"], "combat_note": "hit-query interface only; no damage model or combat system"}
    return _report("third-person-locomotion", checks, metrics, arts)


PIPELINES = {"character-engineering": character_engineering, "animation-retargeting-ik": animation_retargeting_ik,
             "third-person-locomotion": third_person_locomotion}


def cli(skill, argv=None):
    """Shared skill entrypoint: --job <job.json> (optional) --out <dir> --report <file>."""
    import argparse
    ap = argparse.ArgumentParser(prog=f"skills/{skill}")
    ap.add_argument("--job", help="job JSON (see the skill's schemas/job.schema.json); default: built-in fixture job")
    ap.add_argument("--out", help="artifact directory")
    ap.add_argument("--report", help="write the report JSON here (default: stdout only)")
    a = ap.parse_args(argv)
    try:
        job = json.loads(Path(a.job).read_text(encoding="utf-8")) if a.job else {}
        if not isinstance(job, dict):
            raise OpError("E_JOB", "job must be a JSON object", "see schemas/job.schema.json")
        rep = PIPELINES[skill](**job, out_dir=a.out)
    except OpError as e:
        print(json.dumps({"skill": skill, "pass": False, "error": e.as_dict()}))
        return 2
    except TypeError as e:
        print(json.dumps({"skill": skill, "pass": False, "error": {"code": "E_JOB", "message": str(e), "hint": "use only the keys in schemas/job.schema.json"}}))
        return 2
    txt = json.dumps(rep, indent=1, default=str)
    if a.report:
        Path(a.report).write_text(txt, encoding="utf-8")
    print(txt)
    return 0 if rep["pass"] else 1
