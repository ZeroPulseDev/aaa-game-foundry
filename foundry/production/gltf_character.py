"""glTF 2.0 character export: joint hierarchy with rest rotations and translations (z-up -> glTF y-up), inverse bind
matrices, skinned mesh (POSITION, NORMAL, TEXCOORD_0, JOINTS_0, WEIGHTS_0), material assignment with an embedded
(data URI) or referenced PNG base-colour texture, and animation samplers / channels converted from Foundry clips.

Evidence levels are kept separate:
  * structural export validation   -> gltf.validate_doc (accessors, hierarchy, IBM x global = I, weights, images);
  * deformation from exported data -> gltf_skinning_reference: an independent evaluator that reads only the glTF
    (node TRS + animation samplers + IBMs + JOINTS/WEIGHTS) and compares skinned vertices with rig.lbs;
  * visual runtime playback        -> the three.js character fixture (browser; may be deferred on memory).
"""
from __future__ import annotations

import base64
import json
import struct
import zlib
from pathlib import Path

from ..modeling.registry import OpError, op
from .animation import fill_pose, sample_clip, validate_clip
from .gltf import ARRAY_BUFFER, ELEMENT_ARRAY_BUFFER, FLOAT, UBYTE, UINT, USHORT, _Buf, _mat_trs, _mul, _read, material_to_gltf, validate_doc
from .rig import Rig, lbs, tinv, tmatrix


def conv_v(p):
    return [float(p[0]), float(p[2]), -float(p[1])]


def conv_q(q):
    return [float(q[0]), float(q[2]), -float(q[1]), float(q[3])]


def png_rgba(w, h, pixel):
    """Minimal PNG encoder (RGBA8, filter 0). pixel(x, y) -> (r, g, b, a)."""
    raw = bytearray()
    for y in range(h):
        raw.append(0)
        for x in range(w):
            raw += bytes(pixel(x, y))

    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b"")


def prototype_texture(size=64):
    """Labelled prototype base-colour texture: neutral grey with a 8x8 grid and a darker band per UV row (no art)."""
    def px(x, y):
        g = 150
        if x % (size // 8) == 0 or y % (size // 8) == 0:
            g = 90
        band = 20 if (y * 8 // size) % 2 else 0
        return (g - band, g - band + 10, g - band + 25, 255)
    return png_rgba(size, size, px)


def png_info(data):
    if data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        return None
    w, h = struct.unpack(">II", data[16:24])
    return {"width": w, "height": h}


def export_character(character, mesh, clips=(), material=None, texture="embedded", path=None, *, groups=None):
    rig = Rig(character["skeleton"])
    J = rig.names
    nodes = []
    for i, n in enumerate(J):
        q, t = rig.rest_local[i]
        node = {"name": n, "translation": conv_v(t)}
        if abs(q[3] - 1.0) > 1e-12:
            node["rotation"] = conv_q(q)
        nodes.append(node)
    for i, p in enumerate(rig.parent):
        if p >= 0:
            nodes[p].setdefault("children", []).append(i)
    buf = _Buf()
    ibm = [tmatrix(tinv((conv_q(rig.rest_global[i][0]), conv_v(rig.rest_global[i][1])))) for i in range(len(J))]
    ibm_acc = buf.add(ibm, FLOAT, "MAT4")
    P = [conv_v(p) for p in mesh["positions"]]
    attrs = {"POSITION": buf.add(P, FLOAT, "VEC3", ARRAY_BUFFER, True)}
    if mesh.get("normals"):
        attrs["NORMAL"] = buf.add([conv_v(n) for n in mesh["normals"]], FLOAT, "VEC3", ARRAY_BUFFER)
    if mesh.get("uvs"):
        attrs["TEXCOORD_0"] = buf.add([[u, 1.0 - v] for u, v in mesh["uvs"]], FLOAT, "VEC2", ARRAY_BUFFER)
    attrs["JOINTS_0"] = buf.add(mesh["joints"], UBYTE if len(J) < 256 else USHORT, "VEC4", ARRAY_BUFFER)
    attrs["WEIGHTS_0"] = buf.add(mesh["weights"], FLOAT, "VEC4", ARRAY_BUFFER)
    prim = {"attributes": attrs, "indices": buf.add(mesh["indices"], USHORT if len(P) < 65536 else UINT, "SCALAR", ELEMENT_ARRAY_BUFFER), "mode": 4}
    doc = {"asset": {"version": "2.0", "generator": "AAA Game Foundry character.to_gltf",
                     "extras": {"label": mesh.get("label", "PROTOTYPE character fixture"), "conventions": "exported from z-up (facing -Y) to glTF y-up (facing +Z)"}},
           "scene": 0}
    mat = dict(material or {"name": "prototype_mannequin", "base_color": [1.0, 1.0, 1.0], "metallic": 0.0, "roughness": 0.7})
    textures, images, ext = [], {}, set()
    g, _ = material_to_gltf({k: v for k, v in mat.items() if k != "textures"}, textures, images, ext)
    tex_files = []
    if texture in ("embedded", "referenced"):
        png = prototype_texture()
        if texture == "embedded":
            img = {"uri": "data:image/png;base64," + base64.b64encode(png).decode(), "mimeType": "image/png", "name": "prototype_basecolor"}
        else:
            if not path:
                raise OpError("E_PARAM", "texture='referenced' needs a path to write the PNG next to", "pass path or use texture='embedded'")
            fn = Path(path).with_name(Path(path).stem + "_basecolor.png")
            fn.write_bytes(png)
            tex_files.append(str(fn))
            img = {"uri": fn.name, "name": "prototype_basecolor"}
        doc["images"] = [img]
        doc["samplers"] = [{"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497}]
        doc["textures"] = [{"source": 0, "sampler": 0}]
        g.setdefault("pbrMetallicRoughness", {})["baseColorTexture"] = {"index": 0, "texCoord": 0}
    elif texture not in (None, "none"):
        raise OpError("E_PARAM", f"texture {texture!r}", "use embedded, referenced or none")
    doc["materials"] = [g]
    prim["material"] = 0
    primitives = [prim]
    if groups:
        if texture not in (None, "none"):
            raise OpError("E_PARAM", "named character groups require explicit material maps", "use texture='none'")
        primitives = []
        doc["materials"] = []
        for indices, mat in groups:
            item, _ = material_to_gltf(mat, textures, images, ext)
            primitives.append({"attributes":attrs,"indices":buf.add(indices,USHORT if len(P)<65536 else UINT,
                "SCALAR",ELEMENT_ARRAY_BUFFER),"mode":4,"material":len(doc["materials"])})
            doc["materials"].append(item)
    if ext:
        doc["extensionsUsed"] = sorted(ext)
    mesh_node = len(nodes)
    nodes.append({"name": character.get("name", "character") + "_mesh", "mesh": 0, "skin": 0})
    doc.update({"nodes": nodes, "meshes": [{"name": character.get("name", "character") + "_mesh", "primitives": primitives}],
                "skins": [{"name": character.get("name", "character"), "joints": list(range(len(J))), "inverseBindMatrices": ibm_acc, "skeleton": rig.root}],
                "scenes": [{"nodes": [rig.root, mesh_node]}]})
    anims = []
    for clip in clips or ():
        v = validate_clip(clip, rig)
        if not v["valid"]:
            e = v["errors"][0]
            raise OpError("E_ANIM", f"clip {clip.get('name')}: {e['message']}", e["hint"])
        samplers, channels = [], []
        for jn, tr in sorted(clip["tracks"].items(), key=lambda kv: rig.index[kv[0]]):
            for ch, path_name in (("r", "rotation"), ("t", "translation")):
                if ch not in tr:
                    continue
                vals = [conv_q(q) for q in tr[ch]["values"]] if ch == "r" else [conv_v(x) for x in tr[ch]["values"]]
                samplers.append({"input": buf.add([float(x) for x in tr[ch]["times"]], FLOAT, "SCALAR", None, True), "output": buf.add(vals, FLOAT, "VEC4" if ch == "r" else "VEC3"),
                                 "interpolation": tr[ch].get("interpolation", "LINEAR")})
                channels.append({"sampler": len(samplers) - 1, "target": {"node": rig.index[jn], "path": path_name}})
        anims.append({"name": clip["name"], "samplers": samplers, "channels": channels,
                      "extras": {"loop": bool(clip.get("loop")), "events": clip.get("events", []), "root_motion": bool(clip.get("root_motion"))}})
    if anims:
        doc["animations"] = anims
    doc["buffers"] = [{"byteLength": len(buf.data), "uri": "data:application/octet-stream;base64," + base64.b64encode(bytes(buf.data)).decode()}]
    doc["bufferViews"], doc["accessors"] = buf.views, buf.accessors
    out = {"gltf": doc, "joints": len(J), "vertices": len(P), "triangles": len(mesh["indices"]) // 3, "animations": [a["name"] for a in anims],
           "texture": texture, "texture_files": tex_files}
    if path:
        Path(path).write_text(json.dumps(doc), encoding="utf-8")
        out["path"] = str(path)
    return out


# ------------------------------------------------------------------------------- independent glTF evaluator
def _sample_gltf(doc, bufs, sampler, t):
    T = [x[0] for x in _read(doc, sampler["input"], bufs)]
    V = _read(doc, sampler["output"], bufs)
    if t <= T[0]:
        return V[0]
    if t >= T[-1]:
        return V[-1]
    lo = max(i for i in range(len(T)) if T[i] <= t)
    f = (t - T[lo]) / (T[lo + 1] - T[lo])
    a, b = V[lo], V[lo + 1]
    if sampler.get("interpolation") == "STEP":
        return a
    if len(a) == 4:  # slerp
        import math
        d = sum(x * y for x, y in zip(a, b))
        if d < 0:
            b, d = [-x for x in b], -d
        if d > 0.9995:
            q = [x + (y - x) * f for x, y in zip(a, b)]
        else:
            th = math.acos(d)
            s = math.sin(th)
            q = [x * math.sin((1 - f) * th) / s + y * math.sin(f * th) / s for x, y in zip(a, b)]
        n = math.sqrt(sum(x * x for x in q))
        return [x / n for x in q]
    return [x + (y - x) * f for x, y in zip(a, b)]


def gltf_skinning_reference(doc, anim=None, t=0.0):
    """Skin the exported mesh from glTF data alone (TRS hierarchy, animation sampling, IBMs, JOINTS/WEIGHTS)."""
    bufs = [base64.b64decode(b["uri"].split(",", 1)[1]) for b in doc["buffers"]]
    nodes = [dict(n) for n in doc["nodes"]]
    if anim is not None:
        A = doc["animations"][anim]
        for ch in A["channels"]:
            nodes[ch["target"]["node"]][ch["target"]["path"]] = _sample_gltf(doc, bufs, A["samplers"][ch["sampler"]], t)
    parent = {}
    for i, n in enumerate(nodes):
        for c in n.get("children", []):
            parent[c] = i
    glob = {}

    def G(i):
        if i not in glob:
            m = _mat_trs(nodes[i])
            glob[i] = m if i not in parent else _mul(G(parent[i]), m)
        return glob[i]
    skin = doc["skins"][0]
    ibm = _read(doc, skin["inverseBindMatrices"], bufs)
    S = [_mul(G(j), [ib[c * 4:(c + 1) * 4] for c in range(4)]) for j, ib in zip(skin["joints"], ibm)]
    prim = doc["meshes"][0]["primitives"][0]
    P = _read(doc, prim["attributes"]["POSITION"], bufs)
    JJ = _read(doc, prim["attributes"]["JOINTS_0"], bufs)
    WW = _read(doc, prim["attributes"]["WEIGHTS_0"], bufs)
    out = []
    for p, js, ws in zip(P, JJ, WW):
        acc = [0.0, 0.0, 0.0]
        for j, w in zip(js, ws):
            if w == 0:
                continue
            M = S[j]
            for r in range(3):
                acc[r] += w * (M[0][r] * p[0] + M[1][r] * p[1] + M[2][r] * p[2] + M[3][r])
        out.append(acc)
    return out


def deformation_check(character, mesh, clips, doc, times_per_clip=3):
    rig = Rig(character["skeleton"])
    rep = []
    for ai, clip in enumerate(clips):
        D = float(clip["duration_s"])
        for k in range(times_per_clip):
            t = D * (k + 0.5) / times_per_clip
            ref, _, _ = lbs(rig, mesh, fill_pose(rig, sample_clip(clip, t, rig)))
            got = gltf_skinning_reference(doc, ai, t)
            err = max(max(abs(a - b) for a, b in zip(conv_v(r), g)) for r, g in zip(ref, got))
            disp = max(max(abs(a - b) for a, b in zip(conv_v(r), conv_v(p0))) for r, p0 in zip(ref, mesh["positions"]))
            rep.append({"clip": clip["name"], "t": round(t, 6), "max_error_m": err, "max_displacement_m": disp})
    return {"samples": rep, "max_error_m": max((r["max_error_m"] for r in rep), default=0.0),
            "note": "error between rig.lbs (Python reference) and skinning evaluated from the exported glTF data only (float32 storage)"}


@op("character.to_gltf", "X", "Export a character fixture as glTF 2.0: joint hierarchy with rest transforms, inverse bind matrices, skinned mesh (POSITION / NORMAL / TEXCOORD_0 / JOINTS_0 / WEIGHTS_0), material with an embedded or referenced PNG base-colour texture, and animation samplers / channels from Foundry clips; validates the structure and checks deformation by re-skinning from the exported data alone.",
    params={"character": {"type": "object"}, "mesh": {"type": "object", "default": None, "doc": "default: character.build_mesh"}, "clips": {"type": "list", "default": []},
            "material": {"type": "object", "default": None}, "texture": {"type": "string", "enum": ["embedded", "referenced", "none"], "default": "embedded"},
            "path": {"type": "string", "default": None}, "check_deformation": {"type": "boolean", "default": True}},
    returns={"type": "object", "doc": "{gltf, joints, vertices, triangles, animations, validation: {valid, errors, stats}, deformation_check: {max_error_m, samples}, path?}"},
    validation=["gltf.validate passes", "deformation from exported data matches rig.lbs within 1e-5 m (float32)"],
    failure_modes=[{"code": "E_ANIM", "when": "a clip fails anim.validate_clip", "hint": "fix the clip"},
                   {"code": "E_PARAM", "when": "referenced texture without a path", "hint": "pass path or embed"}])
def character_to_gltf(character, mesh=None, clips=(), material=None, texture="embedded", path=None, check_deformation=True):
    from .characters import build_mesh
    m = mesh or build_mesh(character)
    out = export_character(character, m, clips, material, texture, path)
    v = validate_doc(out["gltf"], str(Path(path).parent) if path else None)
    out["validation"] = {"valid": v["valid"], "errors": v["errors"], "stats": v["stats"]}
    if check_deformation and clips:
        out["deformation_check"] = deformation_check(character, m, clips, out["gltf"])
    return out
