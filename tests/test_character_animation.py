"""Tier 1: character and animation engineering contracts (Batch 3) - construction, skinning deformation, constraints,
IK, clips, animator, retargeting across two differently proportioned humanoids, controller, camera, targeting, combat
interface, glTF character export, schemas, planner and the executable character skills. Small numerical fixtures."""
from __future__ import annotations

import base64
import copy
import json
import math
import subprocess
import sys
from pathlib import Path

import pytest

from foundry.agent import discovery as D
from foundry.agent.planner import plan
from foundry.modeling.registry import OpError, call
from foundry.production import animation as A
from foundry.production import character_skills as K
from foundry.production import characters as CH
from foundry.production import fixtures as FX
from foundry.production import gltf, gltf_character as GC, ik, locomotion as L, retarget as RT, schemas as S
from foundry.production.rig import Rig, lbs, qaxis, qmul, qrot, skin_transforms, tapply, vlen, vnorm, vsub

ROOT = Path(__file__).resolve().parents[1]
TALL = CH.build({})
SHORT = CH.build(FX.CHAR_SHORT)
RIG = Rig(TALL["skeleton"])
CLIPS = A.procedural_clips(TALL, fps=30)
CLIP = {c["name"]: c for c in CLIPS}


def _deg(a, b):
    return math.degrees(math.acos(max(-1.0, min(1.0, sum(x * y for x, y in zip(vnorm(a), vnorm(b)))))))


# ------------------------------------------------------------------------------------------ construction
def test_character_construction_contract_and_proportions():
    sk = TALL["skeleton"]
    assert len(sk["joints"]) == 22 and S.validate("character", TALL)["valid"] and S.validate("character", SHORT)["valid"]
    assert abs(TALL["dimensions"]["height_m"] - 1.8) < 1e-9 and abs(SHORT["dimensions"]["height_m"] - 1.55) < 1e-9
    assert TALL["conventions"]["facing"] == "-y" and TALL["rest_pose"]["name"] == "T" and SHORT["rest_pose"]["name"] == "A"
    r = Rig(sk)
    G = r.fk({})
    assert max(vlen(vsub(G[i][1], r.head[i])) for i in range(len(r.names))) < 1e-12  # rest FK reproduces the rest heads
    assert max(abs(x) for x in r.fk({})[r.index["head"]][1][:2]) < 1e-12  # symmetric spine
    sr = Rig(SHORT["skeleton"])  # A pose: arms hang ~40 degrees below horizontal; joint names use the prefix / side style
    up = sr.index["mixamorig:upperarmLeft"]
    d = vnorm(vsub(sr.tail[up], sr.head[up]))
    assert abs(math.degrees(math.asin(-d[2])) - 40.0) < 1e-6
    with pytest.raises(OpError) as e:
        CH.build({"height_m": 9.0})
    assert e.value.code == "E_PROPORTION"
    ok = call("character.assemble", character=TALL, components=FX.EQUIPMENT)
    assert ok["valid"]
    bad = call("character.assemble", character=TALL, components=FX.EQUIPMENT[2:3] + [{"id": "x", "slot": "main_hand", "kind": "rigid", "socket": "nope"}])
    assert {e["code"] for e in bad["errors"]} >= {"E_REQUIRES", "E_SOCKET"}


# --------------------------------------------------------------------------------------------- skinning
def test_linear_blend_skinning_deforms_vertices_exactly():
    mesh = CH.build_mesh(TALL, sides=8, rings=3)
    rest, _, _ = lbs(RIG, mesh, {})
    assert max(vlen(vsub(a, b)) for a, b in zip(rest, mesh["positions"])) < 1e-12  # rest pose = bind pose
    pose = {"forearm_L": {"r": qaxis([0.0, 0.0, -1.0], math.pi / 2)}}
    P, _, G = lbs(RIG, mesh, pose)
    S_ = skin_transforms(RIG, G)
    fa = RIG.index["forearm_L"]
    rigid = [i for i, (j, w) in enumerate(zip(mesh["joints"], mesh["weights"])) if dict(zip(j, w)).get(fa, 0.0) > 1 - 1e-12]
    assert rigid  # a vertex bound only to the forearm moves with exactly the forearm skinning transform
    for i in rigid[:5]:
        assert vlen(vsub(P[i], tapply(S_[fa], mesh["positions"][i]))) < 1e-12
    wrist = RIG.fk(pose)[RIG.index["hand_L"]][1]
    assert wrist[1] < -0.2  # elbow flexion swings the forearm forward (-Y)
    blended = [i for i, (j, w) in enumerate(zip(mesh["joints"], mesh["weights"])) if 0.2 < dict(zip(j, w)).get(fa, 0.0) < 0.8]  # elbow blend ring
    assert blended and all(vlen(vsub(P[i], mesh["positions"][i])) > 0 for i in blended[:5])
    r = call("rig.skin_mesh", skeleton=TALL["skeleton"], mesh=mesh, pose=pose)
    assert r["max_displacement_m"] > 0.2 and r["moved_vertices"] > 0


def test_skin_weight_validation_and_normalisation():
    bad = {"positions": [[0.5, 0, 1.45], [0.1, 0, 0.7], [0, 0, 1.0], [0.1, 0, 0.5]], "joints": [[8, 9, 9], [15, 99], [3, 4, 5, 6, 7], [15, 16]],
           "weights": [[0.6, 0.3, 0.3], [0.5, 0.5], [0.2, 0.2, 0.2, 0.2, 0.2], [-1.0, 0.5]]}
    v = call("rig.skin_weights_validate", skeleton=TALL["skeleton"], mesh=bad)
    assert not v["valid"] and {"E_DUPLICATE_INFLUENCE", "E_JOINT_INDEX", "E_NEGATIVE_WEIGHT", "E_TOO_MANY_INFLUENCES", "E_UNNORMALIZED"} <= {e["code"] for e in v["errors"]}
    n = call("rig.normalize_weights", skeleton=TALL["skeleton"], mesh=bad)
    fixed = dict(bad, joints=n["joints"], weights=n["weights"])
    assert call("rig.skin_weights_validate", skeleton=TALL["skeleton"], mesh=fixed)["valid"]
    assert all(abs(sum(w) - 1.0) < 1e-9 and len(w) <= 4 for w in n["weights"])
    good = CH.build_mesh(TALL, sides=6, rings=2)
    assert call("rig.skin_weights_validate", skeleton=TALL["skeleton"], mesh=good)["valid"]


def test_joint_constraints_clamp_and_report():
    over = {"shin_L": {"r": qaxis([1, 0, 0], -math.radians(60))}, "forearm_L": {"r": qaxis([1, 0, 0], math.radians(45))}}
    r = call("rig.apply_constraints", skeleton=TALL["skeleton"], pose=over)
    assert {"shin_L", "forearm_L"} <= set(r["violations"])
    G = Rig(TALL["skeleton"]).fk(r["pose"])
    knee = vnorm(vsub(G[RIG.index["foot_L"]][1], G[RIG.index["shin_L"]][1]))
    assert abs(knee[1]) < math.sin(math.radians(5.0)) + 1e-9  # clamped to the -5 deg hyper-extension limit
    fine = {"shin_L": {"r": qaxis([1, 0, 0], math.radians(60))}}
    r2 = call("rig.apply_constraints", skeleton=TALL["skeleton"], pose=fine)
    assert "shin_L" not in r2["violations"]
    assert max(abs(a - b) for a, b in zip(r2["pose"]["shin_L"]["r"], fine["shin_L"]["r"])) < 1e-9


# --------------------------------------------------------------------------------------------------- IK
def test_two_bone_ik_reachability_lengths_and_determinism():
    a, b, c = [0, 0, 1], [0.3, 0, 1], [0.6, 0, 1]
    r = call("ik.two_bone", root=a, mid=b, end=c, target=[0.3, -0.3, 0.8], pole=[0.3, 0.5, 1.0])
    assert r["reachable"] and vlen(vsub(r["end"], [0.3, -0.3, 0.8])) < 1e-12
    assert abs(vlen(vsub(r["mid"], a)) - 0.3) < 1e-12 and abs(vlen(vsub(r["end"], r["mid"])) - 0.3) < 1e-12
    assert r["mid"][1] > -0.15  # bends towards the pole side
    far = call("ik.two_bone", root=a, mid=b, end=c, target=[2.0, 0, 1])
    assert not far["reachable"] and abs(vlen(vsub(far["end"], a)) - 0.6) < 1e-6
    assert r == call("ik.two_bone", root=a, mid=b, end=c, target=[0.3, -0.3, 0.8], pole=[0.3, 0.5, 1.0])


def test_limb_ik_respects_knee_hinge_and_reports_unreachable():
    hip = RIG.fk({})[RIG.index["thigh_R"]][1]
    tgt = [hip[0], hip[1] - 0.25, hip[2] - 0.6]
    r = call("ik.limb", skeleton=TALL["skeleton"], upper="thigh_R", mid="shin_R", end="foot_R", target=tgt, pole=[hip[0], -1.0, 0.5])
    assert r["reached"] and r["error_m"] < 1e-6 and not r["constraint_violations"]
    G = RIG.fk(r["pose"])
    k, f = G[RIG.index["shin_R"]][1], G[RIG.index["foot_R"]][1]
    assert k[1] < min(hip[1], f[1])  # knee bends forward
    far = call("ik.limb", skeleton=TALL["skeleton"], upper="thigh_R", mid="shin_R", end="foot_R", target=[hip[0], 0.0, hip[2] - 3.0])
    assert not far["reachable"] and not far["reached"] and far["error_m"] > 1.0
    with pytest.raises(OpError) as e:
        call("ik.limb", skeleton=TALL["skeleton"], upper="thigh_R", mid="foot_R", end="toe_R", target=tgt)
    assert e.value.code == "E_CHAIN"


def test_fabrik_and_foot_placement_on_terrain():
    r = call("ik.fabrik", points=[[0, 0, 0], [0, 0, 1], [0, 0, 2], [0, 0, 3]], target=[1.5, 0, 2])
    assert r["reachable"] and r["converged"] and r["error_m"] < 1e-5
    P = r["positions"]
    assert all(abs(vlen(vsub(P[i + 1], P[i])) - 1.0) < 1e-9 for i in range(3))
    u = call("ik.fabrik", points=[[0, 0, 0], [0, 0, 1]], target=[0, 0, 5])
    assert not u["reachable"]
    step = {"base": {"type": "plane", "z": 0.0}, "boxes": [{"id": "step", "min": [0.0, -0.5, 0.0], "max": [0.5, 0.5, 0.18]}]}
    legs = [{"thigh": "thigh_L", "shin": "shin_L", "foot": "foot_L"}, {"thigh": "thigh_R", "shin": "shin_R", "foot": "foot_R"}]
    fp = call("ik.foot_placement", skeleton=TALL["skeleton"], terrain=step, legs=legs)
    assert fp["all_reached"]
    G = RIG.fk(fp["pose"])
    sole = RIG.head[RIG.index["foot_L"]][2]
    assert abs(G[RIG.index["foot_L"]][1][2] - (0.18 + sole)) < 1e-6 and abs(G[RIG.index["foot_R"]][1][2] - sole) < 1e-6
    slope = call("ik.foot_placement", skeleton=TALL["skeleton"], terrain={"base": {"type": "plane", "z": 0.0, "slope": [0.0, 0.2]}}, legs=legs)
    assert slope["all_reached"] and all(abs(f["tilt_deg"] - math.degrees(math.atan(0.2))) < 1e-6 for f in slope["feet"])


# ------------------------------------------------------------------------------------------------ clips
def test_clip_validation_sampling_events_and_root_motion():
    for c in CLIPS:
        assert A.validate_clip(c, RIG)["valid"] and S.validate("animation_clip", c)["valid"]
    bad = copy.deepcopy(CLIP["walk"])
    bad["duration_s"] = -1
    bad["tracks"]["nope"] = {"r": {"times": [0.0], "values": [[0, 0, 0, 1]]}}
    bad["tracks"]["spine"]["r"]["times"] = list(reversed(bad["tracks"]["spine"]["r"]["times"]))
    assert {"E_DURATION", "E_JOINT", "E_KEYS"} <= {e["code"] for e in A.validate_clip(bad, RIG)["errors"]}
    w = CLIP["walk"]
    D_ = w["duration_s"]
    a, b = A.sample_clip(w, 0.37), A.sample_clip(w, 0.37 + 2 * D_)
    assert max(abs(x - y) for n in a for x, y in zip(a[n]["r"], b[n]["r"])) < 1e-9  # loop wrap
    assert A.events_between(w, 0.2, D_ + 0.3) == ["footstep_L", "footstep_R", "footstep_L"]
    j = CLIP["jump"]
    assert A.events_between(j, 0.0, 10.0) == ["takeoff", "land"] and A.clip_time(j, 5.0) == j["duration_s"]
    d, yaw = A.root_motion(w, 0.0, D_)
    assert abs(d[1] + 1.4 * D_) < 1e-6 and abs(d[0]) < 1e-9 and abs(yaw) < 1e-9  # walks forward (-Y) at 1.4 m/s
    d2, _ = A.root_motion(w, 0.3, 0.3 + 3 * D_)
    assert abs(d2[1] - 3 * d[1]) < 1e-6
    _, ty = A.root_motion(CLIP["turn_left"], 0.0, CLIP["turn_left"]["duration_s"])
    assert abs(ty - math.pi / 2) < 1e-6


def test_pose_blending_layers_and_masks():
    walk, run = (A.fill_pose(RIG, A.sample_clip(CLIP[n], 0.3)) for n in ("walk", "run"))
    assert A.blend_poses([walk, run], [1.0, 0.0]) == A.blend_poses([walk, run], [2.0, 0.0])
    half = A.blend_poses([walk, run], [0.5, 0.5])
    assert all(abs(math.sqrt(sum(c * c for c in half[n]["r"])) - 1.0) < 1e-12 for n in half)
    with pytest.raises(OpError):
        A.blend_poses([walk, run], [0.0, 0.0])
    upper = A.mask_joints(RIG, "upper_body")
    assert "chest" in upper and "hand_L" in upper and "thigh_L" not in upper and A.mask_joints(RIG, "lower_body") == set(RIG.names) - upper
    lay = A.apply_layer(walk, run, 1.0, upper)
    assert all(lay[n] == walk[n] for n in RIG.names if n not in upper) and all(lay[n]["r"] == run[n]["r"] for n in upper)
    zero = A.apply_layer(walk, A.additive_delta(run, run), 1.0, None, "additive")
    assert max(abs(x - y) for n in walk for x, y in zip(zero[n]["r"], walk[n]["r"])) < 1e-12


def test_animator_transitions_interrupts_events_and_root_motion():
    g = copy.deepcopy(FX.LOCOMOTION_GRAPH)
    r = A.run_animator(RIG, CLIPS, g, FX.LOCOMOTION_TIMELINE, 1 / 60)
    states = [t["state"] for t in r["trace"]]
    assert {"locomotion", "turn_left", "jump", "fall"} <= set(states) and r["final_state"] == "locomotion"
    first_jump = states.index("jump")
    assert "enter:jump" in r["trace"][first_jump]["events"]
    assert any("footstep_L" in t["events"] for t in r["trace"][:150])
    assert r["root_motion"]["position"][1] < -2.0  # walk + run root motion accumulated forward
    assert abs(r["root_motion"]["yaw"] - math.pi / 2) < math.radians(2)  # one 90 deg turn (blend-in costs ~1 deg)
    assert r == A.run_animator(RIG, CLIPS, g, FX.LOCOMOTION_TIMELINE, 1 / 60)  # deterministic
    # interruption rules: during the 0.1 s locomotion -> turn_left blend, jump (interrupt any) fires; with 'none' it waits
    tl = [{"speed": 0.0}] * 10 + [{"turn": 1.0}] + [{"turn": 0.0, "jump": True}] + [{}] * 10
    an = A.Animator(RIG, CLIPS, g)
    seq = [an.step(u, 1 / 60)["state"] for u in tl[:12]]
    assert seq[10] == "turn_left" and seq[11] == "jump" and an.prev is not None and an.prev["pose"] is not None  # interrupted: snapshot source
    g2 = copy.deepcopy(g)
    g2["transitions"][1]["interrupt"] = "none"
    an2 = A.Animator(RIG, CLIPS, g2)
    seq2 = [an2.step(u, 1 / 60)["state"] for u in tl]
    assert seq2[11] == "turn_left" and "jump" in seq2[12:]  # waits for the blend to finish
    g3 = copy.deepcopy(g)
    g3["transitions"][0]["when"].append(["nope", "eq", 1])
    with pytest.raises(OpError) as e:
        A.Animator(RIG, CLIPS, g3)
    assert e.value.code == "E_GRAPH"
    assert S.validate("animation_graph", g)["valid"]


# ------------------------------------------------------------------------------------------- retargeting
def test_retarget_between_two_humanoids_of_different_proportions():
    r = call("anim.retarget", source=TALL["skeleton"], target=SHORT["skeleton"], clip=CLIP["walk"], fps=30)
    assert not r["unmapped_target"] and len(r["mapping"]) == 22
    clip = r["clip"]
    assert A.validate_clip(clip, Rig(SHORT["skeleton"]))["valid"] and clip["root_motion"]
    times = clip["tracks"]["mixamorig:upperarmLeft"]["r"]["times"]
    for t in (times[0], times[7], times[19]):
        sp = A.fill_pose(RIG, A.sample_clip(CLIP["walk"], t))
        dp = A.fill_pose(Rig(SHORT["skeleton"]), A.sample_clip(clip, t))
        assert K._bone_dir_error_deg(TALL["skeleton"], SHORT["skeleton"], r["mapping"], sp, dp) < 1e-4
    # root motion and hip translation scale with hip height
    k = SHORT["dimensions"]["hip_height_m"] / TALL["dimensions"]["hip_height_m"]
    d_src, _ = A.root_motion(CLIP["walk"], 0.0, CLIP["walk"]["duration_s"])
    d_dst, _ = A.root_motion(clip, 0.0, clip["duration_s"])
    assert abs(d_dst[1] - k * d_src[1]) < 1e-9
    # identical rest poses map rest to rest; y-up input is converted
    same = call("anim.retarget", source=TALL["skeleton"], target=TALL["skeleton"], pose={})
    assert all(max(abs(a - b) for a, b in zip(same["pose"][n]["r"], RIG.rest_local[i][0])) < 1e-9 for i, n in enumerate(RIG.names))
    yup = copy.deepcopy(TALL["skeleton"])
    yup["up"] = "y"
    for j in yup["joints"]:
        j["head"], j["tail"] = [j["head"][0], j["head"][2], -j["head"][1]], [j["tail"][0], j["tail"][2], -j["tail"][1]]
        j.pop("constraint", None)
    assert not call("anim.retarget", source=yup, target=SHORT["skeleton"], pose={})["unmapped_target"]


def test_retarget_structured_errors():
    swap = {n: n.replace("_L", "_X").replace("_R", "_L").replace("_X", "_R") for n in RIG.names}
    with pytest.raises(OpError) as e:
        call("anim.retarget", source=TALL["skeleton"], target=TALL["skeleton"], pose={}, mapping=swap)
    assert e.value.code == "E_MAPPING_SIDE"
    lefty = dict(TALL["skeleton"], handedness="left")
    with pytest.raises(OpError) as e:
        call("anim.retarget", source=lefty, target=SHORT["skeleton"], pose={})
    assert e.value.code == "E_COORDINATES"
    stub = {"name": "stub", "joints": [{"name": "root", "parent": None, "head": [0, 0, 0], "tail": [0, 0, 0.1]},
                                       {"name": "hips", "parent": "root", "head": [0, 0, 0.9], "tail": [0, 0, 1.0]}]}
    with pytest.raises(OpError) as e:
        call("anim.retarget", source=TALL["skeleton"], target=stub, pose={})
    assert e.value.code == "E_MAPPING_INCOMPLETE"
    assert call("anim.retarget", source=TALL["skeleton"], target=stub, pose={}, allow_missing=True)["pose"]
    with pytest.raises(OpError) as e:
        call("anim.retarget", source=TALL["skeleton"], target=SHORT["skeleton"])
    assert e.value.code == "E_PARAM"


# --------------------------------------------------------------------------------- controller and camera
def _sim(inputs, terrain=FX.ARENA, **kw):
    return L.simulate_controller(kw.pop("params", None), inputs, terrain, 1 / 60, **kw)


def test_controller_speeds_jump_apex_and_determinism():
    r = _sim([{"move": [0, 1]}] * 120 + [{"move": [0, 1], "sprint": True}] * 120)
    assert abs(r["samples"][119]["vel"][1] + 3.5) < 1e-9 and abs(r["samples"][150]["vel"][1] + 6.0) < 1e-9
    assert abs(r["state"]["yaw"]) < 1e-12  # forward = -Y = yaw 0
    side = _sim([{"move": [1, 0]}] * 60)
    assert abs(side["state"]["yaw"] + math.pi / 2) < 1e-9 and side["state"]["pos"][0] < 0  # camera yaw 0: right = -X
    cam = _sim([{"move": [0, 1], "camera_yaw": math.pi / 2}] * 60)
    assert cam["state"]["pos"][0] > 0.5 and abs(cam["state"]["pos"][1]) < 1e-9  # camera-relative forward
    j = _sim([{"jump": True}] + [{}] * 90, terrain={"base": {"type": "plane", "z": 0.0}})
    apex = max(s["pos"][2] for s in j["samples"])
    assert abs(apex - 1.1) < 2e-3 and [e["event"] for e in j["events"]] == ["jump", "land"]
    assert j["checksum"] == _sim([{"jump": True}] + [{}] * 90, terrain={"base": {"type": "plane", "z": 0.0}})["checksum"]
    held = _sim([{"jump": True}] * 120, terrain={"base": {"type": "plane", "z": 0.0}})
    assert [e["event"] for e in held["events"]].count("jump") == 1  # holding jump does not bunny-hop
    with pytest.raises(OpError):
        _sim([{}], params={"radius": 2.0})


def test_controller_walls_steps_and_slopes():
    wall = _sim([{"move": [0, 1], "sprint": True}] * 300)
    assert abs(wall["state"]["pos"][1] - (-12.0 + 0.35)) < 1e-9 and any(e["event"] == "wall" for e in wall["events"])
    steps = L.simulate_controller(None, [{"move": [-1, 0]}] * 200, FX.ARENA, 1 / 60, state=L.new_state([1.5, -4.5, 0.0]))
    assert abs(max(x["pos"][2] for x in steps["samples"]) - 0.5) < 1e-9 and sum(e["event"] == "step_up" for e in steps["events"]) == 2
    assert steps["state"]["pos"][2] == 0.0 and steps["state"]["grounded"]  # walked over both steps and down the far side
    crate = L.simulate_controller(None, [{"move": [1, 0]}] * 200, FX.ARENA, 1 / 60, state=L.new_state([-1.5, -4.25, 0.0]))
    assert crate["state"]["pos"][2] == 0.0 and crate["state"]["pos"][0] > -3.5 + 0.35 - 1e-9  # 1.2 m crate blocks
    steep = {"base": {"type": "plane", "z": 0.0, "slope": [0.0, -1.5]}}  # 56 deg rising towards -Y
    s = _sim([{"move": [0, 1]}] * 120, terrain=steep)
    assert any(e["event"] == "slope_blocked" for e in s["events"]) and s["state"]["pos"][1] > -0.05
    gentle = _sim([{"move": [0, 1]}] * 120, terrain={"base": {"type": "plane", "z": 0.0, "slope": [0.0, -0.3]}})
    assert gentle["state"]["pos"][1] < -3.0 and gentle["state"]["grounded"]


def test_orbit_camera_obstruction_and_recovery():
    r = call("camera.orbit_follow", targets=[[0, -10, 0]] * 30 + [[0, 0, 0]] * 60, terrain=FX.ARENA, initial={"yaw": math.pi, "pitch_deg": 10})
    f = r["frames"]
    assert f[0]["obstructed"] and f[0]["hit"] == "wall_n" and f[0]["distance"] < 2.0
    assert not f[-1]["obstructed"] and abs(f[-1]["distance"] - 4.0) < 1e-9
    d = [x["distance"] for x in f[30:]]
    assert all(b >= a - 1e-12 for a, b in zip(d, d[1:])) and max(b - a for a, b in zip(d, d[1:])) <= 4.0 / 60 + 1e-9  # smooth recovery
    low = call("camera.orbit_follow", targets=[[0, 0, 0]] * 5, initial={"yaw": 0.0, "pitch_deg": -55})
    assert all(x["position"][2] >= 0.1 - 1e-9 for x in low["frames"])  # never below the ground


def test_targeting_interaction_and_npc_following():
    c = [{"id": "near", "position": [0.5, -4, 0]}, {"id": "far", "position": [-2, -9, 0]}, {"id": "behind", "position": [0.6, 5, 0]},
         {"id": "hidden", "position": [-0.5, 7.0, 0]}]
    r = call("gameplay.target_select", origin=[0, 0, 0], yaw=0.0, candidates=c, terrain=FX.ARENA)
    assert r["selected"] == "near" and [x["id"] for x in r["candidates"]] == ["near", "far"]
    assert call("gameplay.target_select", origin=[0, 0, 0], yaw=0.0, candidates=c, terrain=FX.ARENA, current="near", cycle=1)["selected"] == "far"
    back = call("gameplay.target_select", origin=[0, 0, 0], yaw=math.pi, candidates=c, terrain=FX.ARENA)
    assert back["selected"] == "behind" and "hidden" not in [x["id"] for x in back["candidates"]]  # pillar blocks line of sight
    it = call("gameplay.interaction_query", origin=[0, 0, 0], yaw=0.0, interactables=[{"id": "door", "position": [0.2, -1.0, 1.0], "prompt": "open"},
                                                                                       {"id": "back", "position": [0.0, 1.0, 0.5]}])
    assert it["available"]["id"] == "door" and [x["id"] for x in it["in_range"]] == ["door"]
    npc = call("gameplay.npc_follow_path", path=[[0, 0], [1, 1], [2, 1], [3, 2], [4, 2]], cell_m=1.0)
    assert npc["reached"] and math.hypot(npc["final"][0] - 4.5, npc["final"][1] - 2.5) < 0.3


def test_combat_hit_query_interface():
    hurt = [{"joint": h["joint"], "radius": h["radius"]} for h in TALL["collision"]["hurtboxes"]]
    punch = {"upperarm_R": {"r": [0.0, 0.0, 0.7071068, 0.7071068]}}
    kw = dict(attacker={"skeleton": TALL["skeleton"], "position": [0, 0, 0], "yaw": 0.0},
              defenders=[{"id": "d", "skeleton": TALL["skeleton"], "position": [0, -0.75, 0], "yaw": math.pi, "hurtboxes": hurt}])
    frames = [{"t": 0.0, "attacker_pose": punch}, {"t": 0.1, "attacker_pose": punch}, {"t": 0.2, "attacker_pose": punch}]
    r = call("combat.hit_query", attack={"hitboxes": [{"joint": "hand_R", "radius": 0.1}], "window": [0.05, 0.3], "damage": 7}, frames=frames, **kw)
    assert [(h["t"], h["defender"], h["damage"]) for h in r["hits"]] == [(0.1, "d", 7)]  # first active frame only, one hit per defender
    late = call("combat.hit_query", attack={"hitboxes": [{"joint": "hand_R", "radius": 0.1}], "window": [0.25, 0.3]}, frames=frames, **kw)
    assert late["hits"] == []  # outside the timing window
    with pytest.raises(OpError) as e:
        call("combat.hit_query", attack={"hitboxes": [{"joint": "hand_R", "radius": 0.1}], "window": [0.0, 1.0]}, frames=frames,
             attacker=kw["attacker"], defenders=[{"id": "x", "skeleton": TALL["skeleton"]}])
    assert e.value.code == "E_HURTBOX"


# ----------------------------------------------------------------------------------------- glTF export
def test_character_gltf_export_structure_and_deformation(tmp_path):
    mesh = CH.build_mesh(TALL, sides=8, rings=3)
    r = call("character.to_gltf", character=TALL, mesh=mesh, clips=[CLIP["walk"], CLIP["jump"]])
    doc = r["gltf"]
    assert r["validation"]["valid"] and r["deformation_check"]["max_error_m"] < 1e-5
    assert len(doc["skins"][0]["joints"]) == 22 and len(doc["animations"]) == 2 and doc["images"][0]["uri"].startswith("data:image/png;base64,")
    attrs = doc["meshes"][0]["primitives"][0]["attributes"]
    assert {"POSITION", "NORMAL", "TEXCOORD_0", "JOINTS_0", "WEIGHTS_0"} <= set(attrs)
    assert doc["animations"][0]["extras"]["events"] and doc["asset"]["extras"]["label"].lower().startswith("prototype")
    ref = call("character.to_gltf", character=TALL, mesh=mesh, texture="referenced", path=str(tmp_path / "m.gltf"))
    assert ref["validation"]["valid"] and (tmp_path / "m_basecolor.png").is_file()
    assert GC.png_info((tmp_path / "m_basecolor.png").read_bytes())["width"] == 64
    broken = copy.deepcopy(doc)
    broken["images"][0]["uri"] = "data:image/png;base64," + base64.b64encode(b"not a png").decode()
    assert "E_IMAGE" in {e["code"] for e in gltf.validate_doc(broken)["errors"]}


# ------------------------------------------------------------------------------------ registry / planner
def test_new_ops_have_contracts_and_examples():
    new = ["character.build_skeleton", "character.build_mesh", "character.assemble", "rig.rest_matrices", "rig.forward_kinematics", "rig.apply_constraints",
           "rig.skin_weights_validate", "rig.normalize_weights", "rig.skin_mesh", "ik.two_bone", "ik.limb", "ik.fabrik", "ik.foot_placement", "anim.validate_clip",
           "anim.sample_clip", "anim.blend_poses", "anim.animator_simulate", "anim.procedural_clips", "anim.retarget", "character.controller_simulate",
           "camera.orbit_follow", "gameplay.target_select", "gameplay.interaction_query", "gameplay.npc_follow_path", "combat.hit_query", "character.to_gltf"]
    from foundry.modeling.examples import EXAMPLES
    for n in new:
        c = D.op_contract(n)
        assert c.get("summary") and n in EXAMPLES, n
    assert D.op_contract("anim.retarget")["failure_modes"] and len(D.ops()["ops"]) >= 135


def test_planner_character_genres_and_prototype_policy():
    p = plan("third-person action game", "prototype")
    subs = {s["substitute"] for s in p["prototype_substitutions"]}
    assert {"character.prototype_mannequin_mesh", "animation.procedural_engineering_clips"} <= subs
    assert all(s["label"].startswith("PROTOTYPE") for s in p["prototype_substitutions"])
    assert {"character_controller", "third_person_camera", "targeting", "engine_threejs_character"} <= set(p["order"])
    prod = plan("third-person action game", "production")
    miss = {m["capability"] for m in prod["missing"]}
    assert not prod["prototype_substitutions"] and {"character.automatic_skin_weighting", "animation.clip_import", "gameplay.character_controller"} <= miss
    assert "gameplay.combat_system" in {m["capability"] for m in plan("fighting game", "prototype")["missing"]}  # never claimed
    assert "gameplay.first_person_camera" in {m["capability"] for m in plan("first-person survival game", "prototype")["missing"]}
    rpg = plan("open world rpg", "prototype")
    assert {"combat", "character_animation", "third_person_camera"} <= set(rpg["order"])
    assert "engine_unreal_character" in plan("unreal survival game", "prototype")["order"]


def test_new_department_schemas_validate_and_reject():
    assert S.validate("skeleton", TALL["skeleton"])["valid"] and S.validate("skeleton", FX.humanoid())["valid"]
    assert S.validate("character_controller", {"inputs": [{"move": [0, 1]}], "terrain": FX.ARENA})["valid"]
    bad = S.validate("character_controller", {"inputs": [{"move": [0, 1, 2]}], "params": {"radius": -1}})
    assert {e["code"] for e in bad["errors"]} >= {"E_SCHEMA_ITEMS", "E_SCHEMA_RANGE"} or not bad["valid"]
    assert not S.validate("animation_clip", {"name": "x", "duration_s": 0, "tracks": {}})["valid"]
    assert not S.files_in_sync()


# ---------------------------------------------------------------------------------------------- skills
def test_skill_character_engineering_pipeline(tmp_path):
    r = K.character_engineering(out_dir=str(tmp_path))
    assert r["pass"] and r["quality"] == "prototype" and len(r["checks"]) == 8
    assert (tmp_path / "character.gltf").is_file()


def test_skill_animation_retargeting_ik_pipeline():
    r = K.animation_retargeting_ik()
    assert r["pass"], {k: v for k, v in r["checks"].items() if not v["ok"]}
    assert r["checks"]["retarget_bone_direction_error_deg"]["value"] < 1e-3 and not r["checks"]["ik_unreachable_reported"]["value"][0]


def test_skill_third_person_locomotion_pipeline():
    r = K.third_person_locomotion()
    assert r["pass"], {k: v for k, v in r["checks"].items() if not v["ok"]}
    assert r["metrics"]["combat_note"].startswith("hit-query interface only")


def test_skill_scripts_reject_invalid_jobs(tmp_path):
    job = tmp_path / "job.json"
    job.write_text(json.dumps({"spec": {"height_m": 9}}), encoding="utf-8")
    p = subprocess.run([sys.executable, str(ROOT / "skills/character-engineering/scripts/run.py"), "--job", str(job)], capture_output=True, text=True, timeout=120)
    assert p.returncode == 2 and json.loads(p.stdout)["error"]["code"] == "E_PROPORTION"
    assert K.cli("third-person-locomotion", ["--job", str(job)]) == 2  # unknown job key
    for sid in ("character-engineering", "animation-retargeting-ik", "third-person-locomotion"):
        c = json.loads((ROOT / "skills" / sid / "contract.json").read_text(encoding="utf-8"))
        assert c["implementation_mode"] == "executable_production" and (ROOT / c["input_schema"]).is_file() and (ROOT / c["output_schema"]).is_file()
