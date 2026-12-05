"""Character construction: proportion specs -> humanoid skeleton with landmarks, joint constraints, equipment sockets,
collision representations and dimensions; a labelled prototype mannequin mesh with smooth skin weights; modular
component / equipment assembly.

The mannequin is an engineering fixture (tapered tubes per bone) for testing rigs, skinning, animation and runtimes.
It is NOT a production character model and makes no claim of anatomical or photoreal quality.

Conventions: z up, metres, right-handed, character faces -Y with its left side on +X, rest frames world aligned
(rest_rotation identity). Proportions are fractions of total height.
"""
from __future__ import annotations

import math

from ..modeling.registry import OpError, op
from .rig import Rig, socket_world, tmatrix, vadd, vcross, vdot, vlen, vnorm, vscale, vsub

DEFAULT_PROPORTIONS = {
    "hip_height": 0.53,     # floor -> hip joints
    "head": 0.13,           # chin -> crown
    "neck": 0.05,
    "shoulder_width": 0.23,  # between shoulder joints
    "hip_width": 0.11,      # between hip joints
    "upper_arm": 0.17, "forearm": 0.15, "hand": 0.10,
    "thigh": 0.245, "shin": 0.245, "foot": 0.15,
}
RANGES = {"hip_height": (0.40, 0.62), "head": (0.09, 0.22), "neck": (0.02, 0.09), "shoulder_width": (0.14, 0.34), "hip_width": (0.06, 0.18),
          "upper_arm": (0.12, 0.23), "forearm": (0.10, 0.20), "hand": (0.06, 0.13), "thigh": (0.18, 0.31), "shin": (0.18, 0.31), "foot": (0.10, 0.20)}
SIDES = {"_L": ("_L", "_R"), ".L": (".L", ".R"), "Left": ("Left", "Right")}
SIDED = ("clavicle", "upperarm", "forearm", "hand", "thigh", "shin", "foot", "toe")
# tube radii (fractions of height) at head / tail; torso parts are elliptical (x radius scaled by 1.35)
RADII = {"hips": (0.085, 0.08), "spine": (0.08, 0.085), "chest": (0.09, 0.075), "neck": (0.03, 0.03), "head": (0.055, 0.055),
         "upperarm": (0.032, 0.027), "forearm": (0.026, 0.02), "hand": (0.022, 0.016), "thigh": (0.05, 0.035), "shin": (0.034, 0.025),
         "foot": (0.026, 0.02), "toe": (0.02, 0.015)}
TORSO = {"hips", "spine", "chest"}


def _names(prefix, side_style):
    if side_style not in SIDES:
        raise OpError("E_PARAM", f"side_style {side_style!r}", f"use one of {sorted(SIDES)}")
    L, R = SIDES[side_style]
    return lambda base, s=None: prefix + base + ({"L": L, "R": R}[s] if s else "")


def spec_with_defaults(spec):
    spec = dict(spec or {})
    H = float(spec.get("height_m", 1.8))
    P = dict(DEFAULT_PROPORTIONS, **(spec.get("proportions") or {}))
    errors = []
    if not 0.3 <= H <= 4.0:
        errors.append({"code": "E_PROPORTION", "message": f"height_m {H} outside 0.3..4.0", "hint": "use metres (a human is ~1.5-2.0)"})
    for k, (lo, hi) in RANGES.items():
        if not lo <= float(P[k]) <= hi:
            errors.append({"code": "E_PROPORTION", "message": f"proportion {k}={P[k]} outside {lo}..{hi} (fraction of height)", "hint": "use a humanoid proportion"})
    unknown = sorted(set(P) - set(DEFAULT_PROPORTIONS))
    if unknown:
        errors.append({"code": "E_PROPORTION", "message": f"unknown proportions {unknown}", "hint": f"use {sorted(DEFAULT_PROPORTIONS)}"})
    ankle = P["hip_height"] - P["thigh"] - P["shin"]
    if ankle < 0.02:
        errors.append({"code": "E_PROPORTION", "message": f"thigh + shin ({P['thigh'] + P['shin']:.3f}) leave ankle height {ankle:.3f} < 0.02", "hint": "shorten the leg bones or raise hip_height"})
    shoulder = 1.0 - P["head"] - P["neck"] - 0.01
    if shoulder - P["hip_height"] < 0.2:
        errors.append({"code": "E_PROPORTION", "message": f"torso length {shoulder - P['hip_height']:.3f} < 0.2 of height", "hint": "lower hip_height or shorten head / neck"})
    rest = spec.get("rest_pose", "T")
    if rest not in ("T", "A"):
        errors.append({"code": "E_PARAM", "message": f"rest_pose {rest!r}", "hint": "use 'T' or 'A'"})
    build = float(spec.get("build", 1.0))
    if not 0.6 <= build <= 1.8:
        errors.append({"code": "E_PROPORTION", "message": f"build {build} outside 0.6..1.8", "hint": "1.0 = average girth"})
    return {"height_m": H, "proportions": P, "rest_pose": rest, "a_pose_deg": float(spec.get("a_pose_deg", 45.0)), "build": build,
            "prefix": spec.get("prefix", ""), "side_style": spec.get("side_style", "_L"), "name": spec.get("name", "character")}, errors


def build(spec):
    s, errors = spec_with_defaults(spec)
    if errors:
        e = errors[0]
        raise OpError(e["code"], e["message"] + (f" (+{len(errors) - 1} more)" if len(errors) > 1 else ""), e["hint"])
    H, P, b = s["height_m"], s["proportions"], s["build"]
    N = _names(s["prefix"], s["side_style"])
    hip_z = P["hip_height"] * H
    ankle_z = hip_z - (P["thigh"] + P["shin"]) * H
    crown = H
    chin = H - P["head"] * H
    shoulder_z = chin - P["neck"] * H - 0.01 * H
    spine_z = hip_z + 0.06 * H
    chest_z = hip_z + 0.6 * (shoulder_z - hip_z)
    a = math.radians(s["a_pose_deg"]) if s["rest_pose"] == "A" else 0.0
    J, C, LM = [], {}, {}

    def j(base, side, parent, head, tail, constraint=None):
        n = N(base, side)
        J.append({"name": n, "parent": N(*parent) if parent else None, "head": [round(c, 12) for c in head], "tail": [round(c, 12) for c in tail]})
        if constraint:
            J[-1]["constraint"] = constraint
        return n
    j("root", None, None, [0, 0, 0], [0, 0, 0.1 * H])
    j("hips", None, ("root",), [0, 0, hip_z], [0, 0, spine_z], {"type": "ball", "swing_deg": 60, "twist_deg": 60})
    j("spine", None, ("hips",), [0, 0, spine_z], [0, 0, chest_z], {"type": "ball", "swing_deg": 35, "twist_deg": 35})
    j("chest", None, ("spine",), [0, 0, chest_z], [0, 0, shoulder_z + 0.01 * H], {"type": "ball", "swing_deg": 30, "twist_deg": 30})
    j("neck", None, ("chest",), [0, 0, shoulder_z + 0.01 * H], [0, 0, chin], {"type": "ball", "swing_deg": 45, "twist_deg": 60})
    j("head", None, ("neck",), [0, 0, chin], [0, 0, crown], {"type": "ball", "swing_deg": 40, "twist_deg": 70})
    for side, sx in (("L", 1.0), ("R", -1.0)):
        sh = [sx * P["shoulder_width"] * H / 2, 0.0, shoulder_z]
        d = [sx * math.cos(a), 0.0, -math.sin(a)]
        el = vadd(sh, vscale(d, P["upper_arm"] * H))
        wr = vadd(el, vscale(d, P["forearm"] * H))
        tip = vadd(wr, vscale(d, P["hand"] * H))
        flex = vnorm(vcross(d, [0.0, -1.0, 0.0]))  # elbow flexion brings the forearm forward (-Y)
        j("clavicle", side, ("chest",), [sx * 0.02 * H, 0.0, shoulder_z], sh, {"type": "ball", "swing_deg": 20, "twist_deg": 10})
        j("upperarm", side, ("clavicle", side), sh, el, {"type": "ball", "swing_deg": 110, "twist_deg": 90})
        j("forearm", side, ("upperarm", side), el, wr, {"type": "hinge", "axis": flex, "min_deg": 0, "max_deg": 150})
        j("hand", side, ("forearm", side), wr, tip, {"type": "ball", "swing_deg": 70, "twist_deg": 15})
        hx = sx * P["hip_width"] * H / 2
        hp, kn, an = [hx, 0.0, hip_z], [hx, 0.0, hip_z - P["thigh"] * H], [hx, 0.0, ankle_z]
        ball = [hx, -0.72 * P["foot"] * H, 0.02 * H]
        toe = [hx, -0.97 * P["foot"] * H, 0.015 * H]
        j("thigh", side, ("hips",), hp, kn, {"type": "ball", "swing_deg": 110, "twist_deg": 45})
        j("shin", side, ("thigh", side), kn, an, {"type": "hinge", "axis": [1.0, 0.0, 0.0], "min_deg": -5, "max_deg": 150})
        j("foot", side, ("shin", side), an, ball, {"type": "ball", "swing_deg": 45, "twist_deg": 20})
        j("toe", side, ("foot", side), ball, toe, {"type": "hinge", "axis": [1.0, 0.0, 0.0], "min_deg": -50, "max_deg": 40})
        LM.update({N("shoulder", side): sh, N("elbow", side): el, N("wrist", side): wr, N("fingertip", side): tip, N("hip", side): hp, N("knee", side): kn,
                   N("ankle", side): an, N("ball", side): ball, N("toe_tip", side): toe, N("heel", side): [hx, 0.25 * P["foot"] * H, 0.0]})
    LM.update({"crown": [0, 0, crown], "chin": [0, 0, chin], "eye_level": [0, -0.05 * H, chin + 0.45 * P["head"] * H], "neck_base": [0, 0, shoulder_z],
               "pelvis": [0, 0, hip_z]})
    skeleton = {"name": s["name"], "up": "z", "handedness": "right", "joint_orientation": "world_aligned", "facing": "-y", "joints": J}
    sock = [{"name": N("grip", "R"), "joint": N("hand", "R"), "offset": vadd(vscale([-1.0, 0, 0], 0.35 * P["hand"] * H * math.cos(a)), [0, 0, -0.012 * H])},
            {"name": N("grip", "L"), "joint": N("hand", "L"), "offset": vadd(vscale([1.0, 0, 0], 0.35 * P["hand"] * H * math.cos(a)), [0, 0, -0.012 * H])},
            {"name": "back", "joint": N("chest"), "offset": [0, 0.11 * H * b, 0.02 * H]},
            {"name": N("holster", "L"), "joint": N("hips"), "offset": [0.1 * H * b, 0, -0.04 * H]},
            {"name": N("holster", "R"), "joint": N("hips"), "offset": [-0.1 * H * b, 0, -0.04 * H]},
            {"name": "head_top", "joint": N("head"), "offset": [0, 0, P["head"] * H]}]
    r_cap = 0.17 * H * b * 0.5 + 0.08 * H * 0.5
    hurt = []
    for base, rad in (("hips", 0.1), ("spine", 0.1), ("chest", 0.11), ("head", 0.065), ("upperarm", 0.035), ("forearm", 0.03), ("thigh", 0.055), ("shin", 0.04), ("foot", 0.03)):
        for side in (("L", "R") if base in SIDED else (None,)):
            jj = next(x for x in J if x["name"] == N(base, side))
            hurt.append({"name": jj["name"], "joint": jj["name"], "a": jj["head"], "b": jj["tail"], "radius": round(rad * H * b, 6)})
    tipL, tipR = LM[N("fingertip", "L")], LM[N("fingertip", "R")]
    return {"schema": "aaa-foundry/character/1", "name": s["name"], "spec": s, "skeleton": skeleton, "landmarks": LM, "sockets": sock,
            "collision": {"capsule": {"radius": round(r_cap, 6), "height": H, "center": [0, 0, H / 2]}, "hurtboxes": hurt},
            "dimensions": {"height_m": H, "arm_span_m": vlen(vsub(tipL, tipR)), "hip_height_m": hip_z, "shoulder_width_m": P["shoulder_width"] * H,
                           "eye_height_m": LM["eye_level"][2], "leg_length_m": hip_z, "foot_length_m": P["foot"] * H},
            "rest_pose": {"name": s["rest_pose"], **({"arm_angle_deg": s["a_pose_deg"]} if s["rest_pose"] == "A" else {})},
            "conventions": {"up": "z", "facing": "-y", "left": "+x", "units": "m", "rest_frames": "world_aligned"}}


# ---------------------------------------------------------------------------------------------------- mesh
def build_mesh(character, sides=10, rings=5):
    sk = character["skeleton"]
    rig = Rig(sk)
    H = character["spec"]["height_m"]
    b = character["spec"]["build"]
    pre, ss = character["spec"]["prefix"], character["spec"]["side_style"]
    L, R = SIDES[ss]
    base_of = {}
    for n in rig.names:
        x = n[len(pre):]
        for suf in (L, R):
            if x.endswith(suf):
                x = x[: -len(suf)]
                break
        base_of[n] = x
    P, Nn, UV, JJ, WW, I, parts = [], [], [], [], [], [], {}
    for i, n in enumerate(rig.names):
        base = base_of[n]
        if base not in RADII:
            continue
        h, t = rig.head[i], rig.tail[i]
        d = vnorm(vsub(t, h))
        ref = [1.0, 0.0, 0.0] if abs(d[0]) < 0.9 else [0.0, 1.0, 0.0]
        u = vnorm(vsub(ref, vscale(d, vdot(ref, d))))
        w = vcross(d, u)
        r0, r1 = RADII[base]
        ex = 1.35 if base in TORSO else 1.0
        nr = rings + 2 if base == "head" else rings
        p = rig.parent[i]
        blend_parent = p if p >= 0 and p != rig.root else None
        kids = rig.children[i]
        blend_child = kids[0] if len(kids) == 1 else None
        start = len(P)
        for ri in range(nr):
            f = ri / (nr - 1)
            c = vadd(h, vscale(vsub(t, h), f))
            if base == "head":
                rad = r0 * H * b * (0.35 + 0.65 * math.sin(math.pi * (0.08 + 0.84 * f)))
            else:
                rad = (r0 + (r1 - r0) * f) * H * b
            infl = [(i, 1.0)]
            if f < 0.25 and blend_parent is not None:
                wb = 0.5 + 0.5 * f / 0.25
                infl = [(i, wb), (blend_parent, 1.0 - wb)]
            elif f > 0.75 and blend_child is not None:
                wb = 0.5 + 0.5 * (1.0 - f) / 0.25
                infl = [(i, wb), (blend_child, 1.0 - wb)]
            for si in range(sides):
                ang = 2.0 * math.pi * si / sides
                ca, sa = math.cos(ang), math.sin(ang)
                radial = vadd(vscale(u, ca * ex), vscale(w, sa))
                P.append(vadd(c, vscale(radial, rad)))
                Nn.append(vnorm(vadd(vscale(u, ca / ex), vscale(w, sa))))
                UV.append([si / sides, f])
                js = [x for x, _ in infl] + [0] * (4 - len(infl))
                ws = [y for _, y in infl] + [0.0] * (4 - len(infl))
                JJ.append(js)
                WW.append(ws)
        for ri in range(nr - 1):
            for si in range(sides):
                a0 = start + ri * sides + si
                a1 = start + ri * sides + (si + 1) % sides
                b0, b1 = a0 + sides, a1 + sides
                I += [a0, a1, b1, a0, b1, b0]
        for end, ring0, nd in ((0, start, vscale(d, -1.0)), (1, start + (nr - 1) * sides, d)):  # caps
            cv = len(P)
            P.append(h if end == 0 else t)
            Nn.append(nd)
            UV.append([0.5, float(end)])
            JJ.append(list(JJ[ring0]))
            WW.append(list(WW[ring0]))
            for si in range(sides):
                a0, a1 = ring0 + si, ring0 + (si + 1) % sides
                I += ([cv, a1, a0] if end == 0 else [cv, a0, a1])
        parts[n] = [start, len(P)]
    return {"positions": P, "normals": Nn, "uvs": UV, "joints": JJ, "weights": WW, "indices": I, "parts": parts,
            "label": "PROTOTYPE mannequin - engineering fixture, not a production character model"}


# ------------------------------------------------------------------------------------------------- assembly
def assemble_components(character, components, pose=None):
    rig = Rig(character["skeleton"])
    socks = {s["name"]: s for s in character.get("sockets", [])}
    err, out = [], []
    ids = [c.get("id") for c in components]
    slots = {}
    for c in components:
        if ids.count(c.get("id")) > 1:
            err.append({"code": "E_DUPLICATE", "message": f"component id {c.get('id')!r} used twice", "hint": "give each component a unique id"})
        sl = c.get("slot")
        if sl in slots:
            err.append({"code": "E_SLOT", "message": f"slot {sl!r} taken by {slots[sl]!r} and {c.get('id')!r}", "hint": "one component per slot; swap instead of stacking"})
        slots.setdefault(sl, c.get("id"))
    for c in components:
        kind = c.get("kind", "rigid")
        if kind == "rigid":
            if c.get("socket") not in socks:
                err.append({"code": "E_SOCKET", "message": f"{c.get('id')}: socket {c.get('socket')!r} not on the character", "hint": f"use one of {sorted(socks)}"})
        elif kind == "skinned":
            bad = [j for j in c.get("joints", []) if j not in rig.index]
            if bad or not c.get("joints"):
                err.append({"code": "E_JOINT", "message": f"{c.get('id')}: skinned to unknown joints {bad[:5]}", "hint": "skinned components must use the character's skeleton joints"})
        else:
            err.append({"code": "E_PARAM", "message": f"{c.get('id')}: kind {kind!r}", "hint": "use 'rigid' (socket) or 'skinned' (joints)"})
        for r in c.get("requires", []):
            if r not in ids:
                err.append({"code": "E_REQUIRES", "message": f"{c.get('id')} requires {r!r}, which is not equipped", "hint": "equip the requirement or remove the component"})
        for sl in c.get("conflicts_with", []):
            if sl in slots and slots[sl] != c.get("id"):
                err.append({"code": "E_CONFLICT", "message": f"{c.get('id')} conflicts with slot {sl!r} ({slots[sl]})", "hint": "remove one of the two components"})
    if not err:
        G = rig.fk(pose or {})
        for c in components:
            e = {"id": c["id"], "slot": c.get("slot"), "kind": c.get("kind", "rigid")}
            if e["kind"] == "rigid":
                tw = socket_world(rig, G, socks[c["socket"]])
                e.update(socket=c["socket"], joint=socks[c["socket"]]["joint"], world={"r": tw[0], "t": tw[1]}, matrix=tmatrix(tw))
            else:
                e["joints"] = c["joints"]
            out.append(e)
    return {"valid": not err, "errors": err, "attached": out, "slots": slots}


_CHAR = {"type": "object", "doc": "character from character.build_skeleton"}


@op("character.build_skeleton", "R", "Character construction from a proportion spec: humanoid skeleton (22 joints, world-aligned rest frames, T or A rest pose, joint constraints), standardized landmarks, equipment sockets, collision capsule and per-bone hurtboxes, dimensions and conventions.",
    params={"spec": {"type": "object", "default": {}, "doc": "{height_m, proportions: {hip_height, head, neck, shoulder_width, hip_width, upper_arm, forearm, hand, thigh, shin, foot} (fractions of height), rest_pose: T|A, a_pose_deg, build, prefix, side_style: _L|.L|Left, name}"}},
    returns={"type": "object", "doc": "{schema: aaa-foundry/character/1, skeleton, landmarks, sockets, collision: {capsule, hurtboxes}, dimensions, rest_pose, conventions}"},
    validation=["skeleton passes rig.validate_skeleton with mirrored pairs", "landmarks lie on the joints they name"],
    failure_modes=[{"code": "E_PROPORTION", "when": "a proportion is outside its humanoid range or bones do not fit", "hint": "use the documented ranges"},
                   {"code": "E_PARAM", "when": "rest_pose or side_style unknown", "hint": "rest_pose T|A, side_style _L|.L|Left"}])
def build_skeleton(spec=None):
    return build(spec or {})


@op("character.build_mesh", "R", "Labelled prototype mannequin mesh for a character: tapered (elliptical for the torso) tubes per bone with caps, normals, UVs and smooth two-joint skin weights across every joint (an engineering fixture, not a production model).",
    params={"character": _CHAR, "sides": {"type": "integer", "min": 4, "max": 32, "default": 10}, "rings": {"type": "integer", "min": 3, "max": 16, "default": 5}},
    returns={"type": "object", "doc": "{positions, normals, uvs, joints, weights, indices, parts: {joint: [start, end]}, label}"},
    validation=["weights pass rig.skin_weights_validate"])
def character_mesh(character, sides=10, rings=5):
    return build_mesh(character, sides, rings)


@op("character.assemble", "R", "Modular character assembly: validate interchangeable components / equipment (unique ids and slots, sockets and joints exist, requirements and slot conflicts) and compute rigid attachment transforms at a pose.",
    params={"character": _CHAR, "components": {"type": "list", "doc": "[{id, slot, kind: rigid|skinned, socket? (rigid), joints? (skinned), requires: [ids], conflicts_with: [slots]}]"},
            "pose": {"type": "object", "default": None}},
    returns={"type": "object", "doc": "{valid, errors, attached: [{id, slot, kind, socket, joint, world: {r, t}, matrix}], slots}"},
    failure_modes=[{"code": "E_SLOT", "when": "two components claim one slot", "hint": "swap instead of stacking"},
                   {"code": "E_SOCKET", "when": "a rigid component names an unknown socket", "hint": "use a character socket"}])
def assemble(character, components, pose=None):
    return assemble_components(character, components, pose)
