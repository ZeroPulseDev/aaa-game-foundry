"""glTF 2.0 interchange: PBR material export, skeleton / skin export (joint hierarchy, inverse bind matrices,
JOINTS_0 / WEIGHTS_0 on a diagnostic bone-box mesh or a supplied mesh, basic animation channels) and a structural
validator.

Scope: deterministic, dependency-free glTF JSON with an embedded base64 buffer. Rest poses use identity joint
rotations (bone direction is carried by child offsets). Not included: images / texture baking, morph targets,
mesh compression, sparse accessors, KHR_texture_transform, production character meshes. The validator checks
structure and the features this exporter writes; it is not a replacement for the Khronos glTF-Validator.
"""
from __future__ import annotations

import base64
import json
import math
import struct
from pathlib import Path

from ..modeling.registry import OpError, op
from .character import validate_skeleton_dict
from .materials import validate_material

FLOAT, USHORT, UBYTE, UINT = 5126, 5123, 5121, 5125
NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}
CSIZE = {5120: 1, 5121: 1, 5122: 2, 5123: 2, 5125: 4, 5126: 4}
ARRAY_BUFFER, ELEMENT_ARRAY_BUFFER = 34962, 34963
KNOWN_EXT = {"KHR_materials_clearcoat", "KHR_materials_emissive_strength", "KHR_materials_specular"}


# --------------------------------------------------------------------------------------------- materials
def material_to_gltf(m, textures, images, ext_used):
    v = validate_material(m)
    if not v["valid"]:
        raise OpError("E_MATERIAL", f"material {m.get('name')!r} invalid: {v['errors'][0]['message']}", v["errors"][0]["hint"])
    n = v["normalized"]

    def tex(path):
        if path not in images:
            images[path] = len(images)
            textures.append({"source": images[path], "sampler": 0})
        return next(i for i, t in enumerate(textures) if t["source"] == images[path])
    T = n["textures"]
    pbr = {"baseColorFactor": [round(c, 6) for c in n["base_color"]] + [round(float(n["opacity"]), 6)],
           "metallicFactor": float(n["metallic"]), "roughnessFactor": float(n["roughness"])}
    if "base_color" in T:
        pbr["baseColorTexture"] = {"index": tex(T["base_color"])}
    out = {"name": n["name"], "pbrMetallicRoughness": pbr, "alphaMode": n["alpha_mode"].upper(), "doubleSided": False}
    if "orm" in T:  # ORM packing matches glTF: occlusion R, roughness G, metallic B
        pbr["metallicRoughnessTexture"] = {"index": tex(T["orm"])}
        out["occlusionTexture"] = {"index": tex(T["orm"])}
    if "normal" in T:
        out["normalTexture"] = {"index": tex(T["normal"]), "scale": float(n["normal_strength"])}
    if n["alpha_mode"] == "mask":
        out["alphaCutoff"] = float(n["alpha_cutoff"])
    es = float(n["emissive_strength"])
    if es > 0 and any(c > 0 for c in n["emissive"]):
        out["emissiveFactor"] = [round(c, 6) for c in n["emissive"]]
        if "emissive" in T:
            out["emissiveTexture"] = {"index": tex(T["emissive"])}
        if es != 1.0:
            out.setdefault("extensions", {})["KHR_materials_emissive_strength"] = {"emissiveStrength": es}
            ext_used.add("KHR_materials_emissive_strength")
    if float(n["clearcoat"]) > 0:
        out.setdefault("extensions", {})["KHR_materials_clearcoat"] = {"clearcoatFactor": float(n["clearcoat"]),
                                                                        "clearcoatRoughnessFactor": float(n["clearcoat_roughness"])}
        ext_used.add("KHR_materials_clearcoat")
    sp = float(n["specular"])
    if abs(sp - 0.5) > 1e-9:  # Foundry specular 0.5 == glTF F0 0.04 (specularFactor 1)
        e = {"specularFactor": min(sp / 0.5, 1.0)}
        if sp > 0.5:
            e["specularColorFactor"] = [sp / 0.5] * 3
        out.setdefault("extensions", {})["KHR_materials_specular"] = e
        ext_used.add("KHR_materials_specular")
    return out, v["warnings"]


@op("material.to_gltf", "M", "Export validated Foundry PBR materials as glTF 2.0 materials: metallic-roughness factors, base colour / ORM / normal / emissive texture references (ORM packing maps directly to glTF occlusion + metallicRoughness), alpha modes and cutoff, and KHR_materials_clearcoat / emissive_strength / specular extensions where needed.",
    params={"materials": {"type": "list", "min_items": 1}, "path": {"type": "string", "default": None, "doc": "optional .gltf file to write"}},
    returns={"type": "object", "doc": "{gltf, extensions_used, warnings, path?}"},
    failure_modes=[{"code": "E_MATERIAL", "when": "a material fails material.validate", "hint": "fix the reported field"}])
def materials_to_gltf(materials, path=None):
    textures, images, ext, warns, mats = [], {}, set(), [], []
    for m in materials:
        g, w = material_to_gltf(m, textures, images, ext)
        mats.append(g)
        warns += [dict(x, material=g["name"]) for x in w]
    doc = {"asset": {"version": "2.0", "generator": "AAA Game Foundry material.to_gltf"}, "materials": mats}
    if textures:
        doc["textures"] = textures
        doc["images"] = [{"uri": p} for p, _ in sorted(images.items(), key=lambda kv: kv[1])]
        doc["samplers"] = [{"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497}]
    if ext:
        doc["extensionsUsed"] = sorted(ext)
    out = {"gltf": doc, "extensions_used": sorted(ext), "warnings": warns}
    if path:
        Path(path).write_text(json.dumps(doc, indent=1), encoding="utf-8")
        out["path"] = str(path)
    return out


# ------------------------------------------------------------------------------------------------- buffers
class _Buf:
    def __init__(self):
        self.data, self.views, self.accessors = bytearray(), [], []

    def add(self, values, ctype, atype, target=None, minmax=False):
        flat = [x for v in values for x in (v if isinstance(v, (list, tuple)) else [v])]
        fmt = {FLOAT: "f", USHORT: "H", UBYTE: "B", UINT: "I"}[ctype]
        while len(self.data) % 4:
            self.data.append(0)
        off = len(self.data)
        self.data += struct.pack("<" + fmt * len(flat), *flat)
        bv = {"buffer": 0, "byteOffset": off, "byteLength": len(self.data) - off}
        if target:
            bv["target"] = target
        self.views.append(bv)
        acc = {"bufferView": len(self.views) - 1, "componentType": ctype, "count": len(values), "type": atype}
        if minmax:
            k = NCOMP[atype]
            cols = [[(v if isinstance(v, (list, tuple)) else [v])[i] for v in values] for i in range(k)]
            if ctype == FLOAT:  # bounds of the float32-rounded values, as readers see them
                cols = [[struct.unpack("<f", struct.pack("<f", x))[0] for x in c] for c in cols]
            acc["min"], acc["max"] = [min(c) for c in cols], [max(c) for c in cols]
        self.accessors.append(acc)
        return len(self.accessors) - 1


def _conv(p, up):
    return [float(p[0]), float(p[2]), -float(p[1])] if up == "z" else [float(p[0]), float(p[1]), float(p[2])]


def _frame(d):
    L = math.sqrt(sum(c * c for c in d)) or 1.0
    t = [c / L for c in d]
    a = [0.0, 1.0, 0.0] if abs(t[1]) < 0.9 else [1.0, 0.0, 0.0]
    u = [t[1] * a[2] - t[2] * a[1], t[2] * a[0] - t[0] * a[2], t[0] * a[1] - t[1] * a[0]]
    lu = math.sqrt(sum(c * c for c in u))
    u = [c / lu for c in u]
    w = [t[1] * u[2] - t[2] * u[1], t[2] * u[0] - t[0] * u[2], t[0] * u[1] - t[1] * u[0]]
    return u, w, L


def bone_box_mesh(joints_g, parent_idx):
    """Diagnostic skinned mesh: one box per bone; head-end vertices split weight with the parent joint."""
    P, J, W, I = [], [], [], []
    for j, (h, t) in enumerate(joints_g):
        d = [t[k] - h[k] for k in range(3)]
        u, w, L = _frame(d)
        r = max(0.01, 0.12 * L)
        base = len(P)
        for end, c in ((0, h), (1, t)):
            for su, sw in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                P.append([c[k] + (su * u[k] + sw * w[k]) * r for k in range(3)])
                pj = parent_idx[j]
                if end == 0 and pj is not None:
                    J.append([j, pj, 0, 0])
                    W.append([0.5, 0.5, 0.0, 0.0])
                else:
                    J.append([j, 0, 0, 0])
                    W.append([1.0, 0.0, 0.0, 0.0])
        q = [(0, 1, 2), (0, 2, 3), (4, 6, 5), (4, 7, 6), (0, 4, 5), (0, 5, 1), (1, 5, 6), (1, 6, 2), (2, 6, 7), (2, 7, 3), (3, 7, 4), (3, 4, 0)]
        I += [base + i for tri in q for i in tri]
    return {"positions": P, "joints": J, "weights": W, "indices": I}


def _quat_conv(q, up):
    x, y, z, w = (float(c) for c in q)
    if up == "z":
        x, y, z = x, z, -y
    n = math.sqrt(x * x + y * y + z * z + w * w) or 1.0
    return [x / n, y / n, z / n, w / n]


@op("rig.to_gltf_skin", "R", "Export a validated skeleton as a glTF 2.0 skin: joint node hierarchy (local rest translations, z-up converted to glTF y-up), inverse bind matrices, a skinned mesh with JOINTS_0 / WEIGHTS_0 (a diagnostic bone-box mesh unless a mesh is supplied), optional material, and basic animation channels (translation / rotation / scale, LINEAR or STEP).",
    params={"skeleton": {"type": "object"}, "animations": {"type": "list", "default": [], "doc": "[{name, channels: [{joint, path: rotation|translation|scale, times: [...], values: [[...]...], interpolation}]}] (rotation values are quaternions [x, y, z, w] in skeleton space)"},
            "mesh": {"type": "object", "default": None, "doc": "{positions, joints, weights, indices} in skeleton space (default: diagnostic bone boxes)"},
            "material": {"type": "object", "default": None, "doc": "Foundry material for the mesh"}, "path": {"type": "string", "default": None}},
    returns={"type": "object", "doc": "{gltf, joints, vertices, animations, path?}"},
    failure_modes=[{"code": "E_SKELETON", "when": "skeleton fails rig.validate_skeleton", "hint": "fix the reported joint"},
                   {"code": "E_ANIM", "when": "a channel targets an unknown joint, has non-increasing times or mismatched value counts", "hint": "fix the channel"}])
def skin_to_gltf(skeleton, animations=(), mesh=None, material=None, path=None):
    v = validate_skeleton_dict(skeleton)
    if not v["valid"]:
        raise OpError("E_SKELETON", f"skeleton invalid: {v['errors'][0]['message']}", v["errors"][0]["hint"])
    up = skeleton.get("up", "z")
    J = skeleton["joints"]
    idx = {j["name"]: i for i, j in enumerate(J)}
    par = [idx.get(j.get("parent")) if j.get("parent") else None for j in J]
    heads = [_conv(j["head"], up) for j in J]
    tails = [_conv(j["tail"], up) for j in J]
    nodes = []
    for i, j in enumerate(J):
        ph = heads[par[i]] if par[i] is not None else [0.0, 0.0, 0.0]
        nodes.append({"name": j["name"], "translation": [heads[i][k] - ph[k] for k in range(3)]})
    for i, p in enumerate(par):
        if p is not None:
            nodes[p].setdefault("children", []).append(i)
    buf = _Buf()
    ibm = [[1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, -h[0], -h[1], -h[2], 1] for h in heads]  # column-major
    ibm_acc = buf.add(ibm, FLOAT, "MAT4")
    if mesh is None:
        M = bone_box_mesh(list(zip(heads, tails)), par)
    else:
        M = {"positions": [_conv(p, up) for p in mesh["positions"]], "joints": mesh["joints"], "weights": mesh["weights"], "indices": mesh["indices"]}
    jt = UBYTE if len(J) < 256 else USHORT
    prim = {"attributes": {"POSITION": buf.add(M["positions"], FLOAT, "VEC3", ARRAY_BUFFER, True),
                           "JOINTS_0": buf.add(M["joints"], jt, "VEC4", ARRAY_BUFFER),
                           "WEIGHTS_0": buf.add(M["weights"], FLOAT, "VEC4", ARRAY_BUFFER)},
            "indices": buf.add(M["indices"], USHORT if len(M["positions"]) < 65536 else UINT, "SCALAR", ELEMENT_ARRAY_BUFFER), "mode": 4}
    doc = {"asset": {"version": "2.0", "generator": "AAA Game Foundry rig.to_gltf_skin"}, "scene": 0}
    if material:
        textures, images, ext = [], {}, set()
        g, _ = material_to_gltf(material, textures, images, ext)
        doc["materials"] = [g]
        prim["material"] = 0
        if textures:
            doc.update({"textures": textures, "images": [{"uri": p} for p, _ in sorted(images.items(), key=lambda kv: kv[1])],
                        "samplers": [{"magFilter": 9729, "minFilter": 9987}]})
        if ext:
            doc["extensionsUsed"] = sorted(ext)
    root = par.index(None)
    mesh_node = len(nodes)
    nodes.append({"name": skeleton.get("name", "skeleton") + "_mesh", "mesh": 0, "skin": 0})
    doc.update({"nodes": nodes, "meshes": [{"name": skeleton.get("name", "skeleton") + "_mesh", "primitives": [prim]}],
                "skins": [{"name": skeleton.get("name", "skeleton"), "joints": list(range(len(J))), "inverseBindMatrices": ibm_acc, "skeleton": root}],
                "scenes": [{"nodes": [root, mesh_node]}]})
    anims = []
    for an in animations or ():
        samplers, channels = [], []
        for ch in an.get("channels", []):
            if ch["joint"] not in idx:
                raise OpError("E_ANIM", f"channel targets unknown joint {ch['joint']!r}", "use a joint name from the skeleton")
            t = [float(x) for x in ch["times"]]
            if len(t) < 1 or any(b <= a for a, b in zip(t, t[1:])):
                raise OpError("E_ANIM", f"{an.get('name')}/{ch['joint']}: times must strictly increase", "sort keyframe times")
            if len(ch["values"]) != len(t):
                raise OpError("E_ANIM", f"{an.get('name')}/{ch['joint']}: {len(ch['values'])} values for {len(t)} times", "one value per keyframe")
            pth = ch["path"]
            if pth == "rotation":
                vals, typ = [_quat_conv(q, up) for q in ch["values"]], "VEC4"
            elif pth in ("translation", "scale"):
                vals, typ = [(_conv(x, up) if pth == "translation" else [float(x[0]), float(x[2]), float(x[1])] if up == "z" else list(map(float, x))) for x in ch["values"]], "VEC3"
            else:
                raise OpError("E_ANIM", f"unsupported channel path {pth!r}", "use rotation, translation or scale")
            samplers.append({"input": buf.add(t, FLOAT, "SCALAR", None, True), "output": buf.add(vals, FLOAT, typ),
                             "interpolation": ch.get("interpolation", "LINEAR")})
            channels.append({"sampler": len(samplers) - 1, "target": {"node": idx[ch["joint"]], "path": pth}})
        anims.append({"name": an.get("name", f"anim{len(anims)}"), "samplers": samplers, "channels": channels})
    if anims:
        doc["animations"] = anims
    doc["buffers"] = [{"byteLength": len(buf.data), "uri": "data:application/octet-stream;base64," + base64.b64encode(bytes(buf.data)).decode()}]
    doc["bufferViews"], doc["accessors"] = buf.views, buf.accessors
    out = {"gltf": doc, "joints": len(J), "vertices": len(M["positions"]), "animations": len(anims)}
    if path:
        Path(path).write_text(json.dumps(doc, indent=1), encoding="utf-8")
        out["path"] = str(path)
    return out


# ----------------------------------------------------------------------------------------------- validator
def _read(doc, ai, bufs):
    a = doc["accessors"][ai]
    bv = doc["bufferViews"][a["bufferView"]]
    k, cs = NCOMP[a["type"]], CSIZE[a["componentType"]]
    fmt = {5120: "b", 5121: "B", 5122: "h", 5123: "H", 5125: "I", 5126: "f"}[a["componentType"]]
    stride = bv.get("byteStride", k * cs)
    base = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
    data = bufs[bv["buffer"]]
    out = []
    for i in range(a["count"]):
        o = base + i * stride
        out.append(list(struct.unpack_from("<" + fmt * k, data, o)))
    return out


def _mat_trs(n):
    if "matrix" in n:
        return [list(n["matrix"][c * 4:(c + 1) * 4]) for c in range(4)]  # columns
    t = n.get("translation", [0, 0, 0])
    x, y, z, w = n.get("rotation", [0, 0, 0, 1])
    s = n.get("scale", [1, 1, 1])
    R = [[1 - 2 * (y * y + z * z), 2 * (x * y + z * w), 2 * (x * z - y * w)],
         [2 * (x * y - z * w), 1 - 2 * (x * x + z * z), 2 * (y * z + x * w)],
         [2 * (x * z + y * w), 2 * (y * z - x * w), 1 - 2 * (x * x + y * y)]]  # columns
    return [[R[0][0] * s[0], R[0][1] * s[0], R[0][2] * s[0], 0], [R[1][0] * s[1], R[1][1] * s[1], R[1][2] * s[1], 0],
            [R[2][0] * s[2], R[2][1] * s[2], R[2][2] * s[2], 0], [t[0], t[1], t[2], 1]]


def _mul(A, B):  # column-major 4x4: (A B)[c][r] = sum_k A[k][r] B[c][k]
    return [[sum(A[k][r] * B[c][k] for k in range(4)) for r in range(4)] for c in range(4)]


def validate_doc(doc, base_dir=None):
    err, warn = [], []

    def e(code, msg, hint=""):
        err.append({"code": code, "message": msg, "hint": hint})
    if str(doc.get("asset", {}).get("version")) != "2.0":
        e("E_ASSET", "asset.version must be '2.0'", "set asset.version")
    bufs = []
    for i, b in enumerate(doc.get("buffers", [])):
        uri = b.get("uri", "")
        try:
            if uri.startswith("data:"):
                raw = base64.b64decode(uri.split(",", 1)[1])
            elif base_dir is not None:
                raw = (Path(base_dir) / uri).read_bytes()
            else:
                raw = None
        except Exception as x:  # noqa: BLE001
            e("E_BUFFER", f"buffer {i}: cannot read ({x})", "embed the buffer or pass the file path")
            raw = None
        if raw is not None and len(raw) < b.get("byteLength", 0):
            e("E_BUFFER", f"buffer {i}: {len(raw)} bytes < byteLength {b.get('byteLength')}", "fix byteLength")
        bufs.append(raw or b"")
    for i, bv in enumerate(doc.get("bufferViews", [])):
        if bv.get("buffer", -1) >= len(bufs):
            e("E_INDEX", f"bufferView {i}: unknown buffer", "")
        elif bv.get("byteOffset", 0) + bv.get("byteLength", 0) > len(bufs[bv["buffer"]]):
            e("E_RANGE", f"bufferView {i} exceeds its buffer", "fix byteOffset / byteLength")
    for i, a in enumerate(doc.get("accessors", [])):
        if a.get("type") not in NCOMP or a.get("componentType") not in CSIZE:
            e("E_ACCESSOR", f"accessor {i}: bad type / componentType", "")
            continue
        bv = doc.get("bufferViews", [])[a.get("bufferView", 0)] if a.get("bufferView", 0) < len(doc.get("bufferViews", [])) else None
        if bv is None:
            e("E_INDEX", f"accessor {i}: unknown bufferView", "")
            continue
        need = a.get("byteOffset", 0) + (a["count"] - 1) * bv.get("byteStride", NCOMP[a["type"]] * CSIZE[a["componentType"]]) + NCOMP[a["type"]] * CSIZE[a["componentType"]]
        if need > bv.get("byteLength", 0):
            e("E_RANGE", f"accessor {i}: needs {need} bytes, bufferView has {bv.get('byteLength')}", "fix count or byteLength")
        if (bv.get("byteOffset", 0) + a.get("byteOffset", 0)) % CSIZE[a["componentType"]]:
            e("E_ALIGN", f"accessor {i}: misaligned", "align offsets to the component size")
    if err:
        return {"valid": False, "errors": err, "warnings": warn, "stats": {}}
    N = doc.get("nodes", [])
    parent = {}
    for i, n in enumerate(N):
        for c in n.get("children", []):
            if c >= len(N):
                e("E_INDEX", f"node {i}: child {c} missing", "")
            elif c in parent:
                e("E_HIERARCHY", f"node {c} has two parents", "a node may have one parent")
            else:
                parent[c] = i
    for i in range(len(N)):
        seen, c = set(), i
        while c in parent:
            if c in seen:
                e("E_HIERARCHY", f"cycle through node {c}", "")
                break
            seen.add(c)
            c = parent[c]
    for s in doc.get("scenes", []):
        for r in s.get("nodes", []):
            if r in parent:
                e("E_HIERARCHY", f"scene root {r} has a parent", "list only root nodes in scenes")
    for mi, m in enumerate(doc.get("meshes", [])):
        for pi, pr in enumerate(m.get("primitives", [])):
            at = pr.get("attributes", {})
            if "POSITION" in at:
                a = doc["accessors"][at["POSITION"]]
                if a["type"] != "VEC3" or a["componentType"] != FLOAT or "min" not in a or "max" not in a:
                    e("E_POSITION", f"mesh {mi}/{pi}: POSITION must be float VEC3 with min / max", "add min / max bounds")
                nv = a["count"]
            else:
                e("E_POSITION", f"mesh {mi}/{pi}: no POSITION", "")
                nv = 0
            for k, ai in at.items():
                if doc["accessors"][ai]["count"] != nv:
                    e("E_COUNT", f"mesh {mi}/{pi}: {k} count differs from POSITION", "")
            if "indices" in pr:
                ix = [v[0] for v in _read(doc, pr["indices"], bufs)]
                if ix and max(ix) >= nv:
                    e("E_INDEX", f"mesh {mi}/{pi}: index {max(ix)} >= vertex count {nv}", "")
                if pr.get("mode", 4) == 4 and len(ix) % 3:
                    e("E_TRIANGLES", f"mesh {mi}/{pi}: index count not a multiple of 3", "")
            if "material" in pr and pr["material"] >= len(doc.get("materials", [])):
                e("E_INDEX", f"mesh {mi}/{pi}: material missing", "")
            if "WEIGHTS_0" in at:
                W = _read(doc, at["WEIGHTS_0"], bufs)
                bad = sum(1 for w in W if abs(sum(w) - 1.0) > 2e-3 or min(w) < 0)
                if bad:
                    e("E_WEIGHTS", f"mesh {mi}/{pi}: {bad} vertices with weights not summing to 1", "normalise WEIGHTS_0")
            if ("JOINTS_0" in at) != ("WEIGHTS_0" in at):
                e("E_SKIN_ATTR", f"mesh {mi}/{pi}: JOINTS_0 and WEIGHTS_0 must come together", "")
    joints_total = 0
    for si, sk in enumerate(doc.get("skins", [])):
        js = sk.get("joints", [])
        joints_total += len(js)
        if any(j >= len(N) for j in js):
            e("E_INDEX", f"skin {si}: joint node missing", "")
            continue
        users = [n for n in N if n.get("skin") == si]
        for n in users:
            pr = doc["meshes"][n["mesh"]]["primitives"] if "mesh" in n else []
            for p in pr:
                if "JOINTS_0" in p["attributes"]:
                    Jv = _read(doc, p["attributes"]["JOINTS_0"], bufs)
                    Wv = _read(doc, p["attributes"]["WEIGHTS_0"], bufs)
                    if any(j >= len(js) and w > 0 for jj, ww in zip(Jv, Wv) for j, w in zip(jj, ww)):
                        e("E_JOINT_INDEX", f"skin {si}: JOINTS_0 references joint >= {len(js)}", "")
        if "inverseBindMatrices" in sk:
            a = doc["accessors"][sk["inverseBindMatrices"]]
            if a["type"] != "MAT4" or a["count"] != len(js):
                e("E_IBM", f"skin {si}: inverseBindMatrices must be MAT4 x {len(js)}", "")
            else:
                IB = _read(doc, sk["inverseBindMatrices"], bufs)

                def glob(i):
                    M = _mat_trs(N[i])
                    while i in parent:
                        i = parent[i]
                        M = _mul(_mat_trs(N[i]), M)
                    return M
                worst = 0.0
                for j, ib in zip(js, IB):
                    P = _mul(glob(j), [ib[c * 4:(c + 1) * 4] for c in range(4)])
                    worst = max(worst, max(abs(P[c][r] - (1.0 if c == r else 0.0)) for c in range(4) for r in range(4)))
                if worst > 1e-4:
                    e("E_BIND_POSE", f"skin {si}: inverse bind matrices do not invert the joint rest pose (max error {worst:.2e})", "recompute IBMs from global joint transforms")
    chans = 0
    for ai, an in enumerate(doc.get("animations", [])):
        for ch in an.get("channels", []):
            chans += 1
            if ch["target"].get("node", -1) >= len(N) or ch["sampler"] >= len(an.get("samplers", [])):
                e("E_INDEX", f"animation {ai}: channel target / sampler missing", "")
                continue
            sm = an["samplers"][ch["sampler"]]
            ia, oa = doc["accessors"][sm["input"]], doc["accessors"][sm["output"]]
            if "min" not in ia or "max" not in ia:
                e("E_ANIM", f"animation {ai}: sampler input needs min / max", "")
            t = [v[0] for v in _read(doc, sm["input"], bufs)]
            if any(b <= a for a, b in zip(t, t[1:])):
                e("E_ANIM", f"animation {ai}: input times not strictly increasing", "")
            want = {"rotation": "VEC4", "translation": "VEC3", "scale": "VEC3", "weights": "SCALAR"}.get(ch["target"]["path"])
            if oa["type"] != want:
                e("E_ANIM", f"animation {ai}: {ch['target']['path']} output must be {want}", "")
            mult = 3 if sm.get("interpolation") == "CUBICSPLINE" else 1
            if ch["target"]["path"] != "weights" and oa["count"] != ia["count"] * mult:
                e("E_ANIM", f"animation {ai}: output count {oa['count']} != input count {ia['count']}", "")
            if sm.get("interpolation", "LINEAR") not in ("LINEAR", "STEP", "CUBICSPLINE"):
                e("E_ANIM", f"animation {ai}: bad interpolation", "")
    used = set(doc.get("extensionsUsed", []))
    tex_n, img_n = len(doc.get("textures", [])), len(doc.get("images", []))
    for mi, m in enumerate(doc.get("materials", [])):
        pbr = m.get("pbrMetallicRoughness", {})
        bc = pbr.get("baseColorFactor", [1, 1, 1, 1])
        if len(bc) != 4 or any(not 0 <= c <= 1 for c in bc):
            e("E_MATERIAL", f"material {mi}: baseColorFactor must be 4 values in [0, 1]", "")
        for k in ("metallicFactor", "roughnessFactor"):
            if not 0 <= pbr.get(k, 1) <= 1:
                e("E_MATERIAL", f"material {mi}: {k} outside [0, 1]", "")
        if any(not 0 <= c <= 1 for c in m.get("emissiveFactor", [0, 0, 0])):
            e("E_MATERIAL", f"material {mi}: emissiveFactor outside [0, 1]", "use KHR_materials_emissive_strength for HDR emission")
        am = m.get("alphaMode", "OPAQUE")
        if am not in ("OPAQUE", "MASK", "BLEND"):
            e("E_MATERIAL", f"material {mi}: alphaMode {am!r}", "")
        if "alphaCutoff" in m and am != "MASK":
            e("E_MATERIAL", f"material {mi}: alphaCutoff without MASK", "remove alphaCutoff or use MASK")
        refs = [pbr.get("baseColorTexture"), pbr.get("metallicRoughnessTexture"), m.get("normalTexture"), m.get("occlusionTexture"), m.get("emissiveTexture")]
        for r in refs:
            if r is not None and r.get("index", -1) >= tex_n:
                e("E_INDEX", f"material {mi}: texture index missing", "")
        for x in m.get("extensions", {}):
            if x not in used:
                e("E_EXTENSION", f"material {mi}: {x} not listed in extensionsUsed", "add it to extensionsUsed")
            if x not in KNOWN_EXT:
                warn.append({"code": "W_EXTENSION", "message": f"{x} not checked by this validator", "hint": ""})
    for ti, t in enumerate(doc.get("textures", [])):
        if t.get("source", -1) >= img_n:
            e("E_INDEX", f"texture {ti}: image missing", "")
    images_checked = 0
    for ii, im in enumerate(doc.get("images", [])):  # embedded images must decode; referenced files are checked when present
        uri = im.get("uri")
        data = None
        if uri is None:
            if "bufferView" not in im or "mimeType" not in im:
                e("E_IMAGE", f"image {ii}: needs a uri or bufferView + mimeType", "")
            continue
        if uri.startswith("data:"):
            try:
                data = base64.b64decode(uri.split(",", 1)[1])
            except Exception:
                e("E_IMAGE", f"image {ii}: data URI does not decode", "re-encode the image as base64")
                continue
        elif base_dir is not None:
            fp = Path(base_dir) / uri
            if fp.is_file():
                data = fp.read_bytes()
            else:
                warn.append({"code": "W_IMAGE_MISSING", "message": f"image {ii}: referenced file {uri!r} not found next to the glTF", "hint": "ship the texture with the asset"})
        if data is not None:
            images_checked += 1
            if not (data[:8] == b"\x89PNG\r\n\x1a\n" or data[:3] == b"\xff\xd8\xff"):
                e("E_IMAGE", f"image {ii}: not a PNG or JPEG", "glTF core supports image/png and image/jpeg")
    stats = {"nodes": len(N), "meshes": len(doc.get("meshes", [])), "skins": len(doc.get("skins", [])), "joints": joints_total,
             "animations": len(doc.get("animations", [])), "channels": chans, "materials": len(doc.get("materials", [])),
             "accessors": len(doc.get("accessors", [])), "buffer_bytes": sum(len(b) for b in bufs), "images": len(doc.get("images", [])), "images_checked": images_checked}
    return {"valid": not err, "errors": err, "warnings": warn, "stats": stats}


@op("gltf.validate", "X", "Structural glTF 2.0 validation for the features Foundry exports: asset version, buffers / views / accessors in range and aligned, node hierarchy (single parent, no cycles, scene roots), mesh attributes and indices, normalised WEIGHTS_0 and in-range JOINTS_0, inverse bind matrices that invert the joint rest pose, animation sampler / channel consistency, PBR factor ranges, alpha modes and declared extensions.",
    params={"gltf": {"type": "object", "default": None, "doc": "glTF JSON document"}, "path": {"type": "string", "default": None, "doc": "or a .gltf file"}},
    returns={"type": "object", "doc": "{valid, errors, warnings, stats: {nodes, meshes, skins, joints, animations, channels, materials, accessors, buffer_bytes}}"},
    failure_modes=[{"code": "E_PARAM", "when": "neither gltf nor path given", "hint": "pass the document or a file path"}])
def gltf_validate(gltf=None, path=None):
    if gltf is None and not path:
        raise OpError("E_PARAM", "pass gltf or path", "pass the document or a file path")
    if gltf is None:
        p = Path(path)
        return validate_doc(json.loads(p.read_text(encoding="utf-8")), p.parent)
    return validate_doc(gltf)
