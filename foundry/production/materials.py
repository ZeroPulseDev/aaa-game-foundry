"""Material Foundry: PBR material definitions (metallic-roughness), validation and engine export.

A material definition is engine-neutral JSON:

    {"name": "car_paint_red", "base_color": [0.55, 0.04, 0.03] (linear) or "#8c0a08" (sRGB hex),
     "metallic": 0.0, "roughness": 0.35, "specular": 0.5, "emissive": [0, 0, 0], "emissive_strength": 0,
     "opacity": 1.0, "alpha_mode": "opaque|mask|blend", "normal_strength": 1.0, "clearcoat": 0.0,
     "clearcoat_roughness": 0.03, "textures": {"base_color": "...png", "orm": "...png", "normal": "...png"},
     "texel_density_px_per_m": 1024, "category": "paint"}

Validation is physically based: non-metal albedo should stay inside about sRGB 30..240 (charcoal to fresh
snow), metals need a bright reflectance (sRGB >= ~150 luminance), metallic is binary in practice
(values strictly between 0.1 and 0.9 are flagged), ORM textures are channel-packed R=AO, G=roughness,
B=metallic. Findings are errors (the material is invalid) or warnings (plausible but unusual), each with a
repair hint, so an agent can fix and re-run deterministically.
"""
from __future__ import annotations

import re

from ..modeling.registry import OpError, op

ALPHA_MODES = ("opaque", "mask", "blend")
TEXTURE_SLOTS = {"base_color": "sRGB", "orm": "linear (R=AO, G=roughness, B=metallic)", "normal": "linear tangent-space (OpenGL +Y)",
                 "emissive": "sRGB", "opacity": "linear", "height": "linear"}
SCHEMA = {
    "required": ["name", "base_color", "metallic", "roughness"],
    "fields": {"name": "string [A-Za-z0-9_]+", "base_color": "linear RGB [0,1]^3 or sRGB hex", "metallic": "[0,1]", "roughness": "[0,1]",
               "specular": "[0,1] (F0 0.08 x specular for dielectrics), default 0.5", "emissive": "linear RGB", "emissive_strength": ">= 0 (nits scale, engine-mapped)",
               "opacity": "[0,1]", "alpha_mode": list(ALPHA_MODES), "alpha_cutoff": "[0,1] (mask)", "normal_strength": "[0,4]",
               "clearcoat": "[0,1]", "clearcoat_roughness": "[0,1]", "textures": TEXTURE_SLOTS, "texel_density_px_per_m": "> 0", "category": "string"},
}


def srgb_to_linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def linear_to_srgb(c: float) -> float:
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def parse_color(c) -> list:
    if isinstance(c, str):
        m = re.fullmatch(r"#?([0-9a-fA-F]{6})", c.strip())
        if not m:
            raise OpError("E_PARAM", f"colour {c!r} is not #rrggbb", "use a 6-digit sRGB hex or a linear [r, g, b] list")
        h = m.group(1)
        return [round(srgb_to_linear(int(h[i:i + 2], 16) / 255), 6) for i in (0, 2, 4)]
    if not (isinstance(c, (list, tuple)) and len(c) == 3 and all(isinstance(x, (int, float)) for x in c)):
        raise OpError("E_PARAM", f"colour {c!r} is not [r, g, b]", "use a linear [r, g, b] list in [0, 1]")
    return [float(x) for x in c]


def _lum(rgb):
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def normalize(m: dict) -> dict:
    """Fill defaults and convert colours to linear; raises E_PARAM on missing required fields."""
    if not isinstance(m, dict):
        raise OpError("E_PARAM", "material must be an object", "pass a material definition dict")
    miss = [k for k in SCHEMA["required"] if k not in m]
    if miss:
        raise OpError("E_SCHEMA", f"material missing {miss}", "add the required fields: " + ", ".join(SCHEMA["required"]))
    unknown = sorted(set(m) - set(SCHEMA["fields"]))
    if unknown:
        raise OpError("E_SCHEMA", f"unknown material field(s) {unknown}", "valid fields: " + ", ".join(sorted(SCHEMA["fields"])))
    out = {"specular": 0.5, "emissive": [0.0, 0.0, 0.0], "emissive_strength": 0.0, "opacity": 1.0, "alpha_mode": "opaque", "alpha_cutoff": 0.5,
           "normal_strength": 1.0, "clearcoat": 0.0, "clearcoat_roughness": 0.03, "textures": {}, "category": "generic"}
    out.update(m)
    out["base_color"] = parse_color(m["base_color"])
    out["emissive"] = parse_color(out["emissive"])
    return out


def validate_material(m: dict) -> dict:
    n = normalize(m)
    err, warn = [], []

    def e(code, msg, hint):
        err.append({"code": code, "message": msg, "hint": hint})

    def w(code, msg, hint):
        warn.append({"code": code, "message": msg, "hint": hint})
    if not re.fullmatch(r"[A-Za-z0-9_]+", str(n["name"])):
        e("E_NAME", f"name {n['name']!r} has characters engines reject", "use letters, digits and underscores")
    for k in ("metallic", "roughness", "specular", "opacity", "alpha_cutoff", "clearcoat", "clearcoat_roughness"):
        if not 0.0 <= float(n[k]) <= 1.0:
            e("E_RANGE", f"{k} = {n[k]} outside [0, 1]", f"clamp {k} into [0, 1]")
    if not 0.0 <= float(n["normal_strength"]) <= 4.0:
        e("E_RANGE", f"normal_strength = {n['normal_strength']} outside [0, 4]", "use 0..4 (1 = authored strength)")
    if float(n["emissive_strength"]) < 0:
        e("E_RANGE", "emissive_strength < 0", "use >= 0")
    if any(not 0.0 <= c <= 1.0 for c in n["base_color"]):
        e("E_RANGE", f"base_color {n['base_color']} outside [0, 1] linear", "store linear values in [0, 1] (or an sRGB hex)")
    if n["alpha_mode"] not in ALPHA_MODES:
        e("E_ENUM", f"alpha_mode {n['alpha_mode']!r}", f"use one of {ALPHA_MODES}")
    if n["alpha_mode"] == "opaque" and float(n["opacity"]) < 1.0:
        e("E_ALPHA", "opacity < 1 with alpha_mode opaque", "set alpha_mode to 'blend' or 'mask', or opacity to 1")
    srgb_lum = linear_to_srgb(max(0.0, min(1.0, _lum(n["base_color"])))) * 255
    met = float(n["metallic"])
    if 0.1 < met < 0.9:
        w("W_METALLIC_GREY", f"metallic {met} is neither metal nor dielectric", "use 0 or 1; blend with a mask texture for mixed surfaces")
    if met >= 0.9 and srgb_lum < 150:
        w("W_METAL_DARK", f"metal reflectance luminance {srgb_lum:.0f} (sRGB) is below ~150", "raw metals reflect 50-100 %: raise base_color")
    if met <= 0.1 and srgb_lum < 30:
        w("W_ALBEDO_DARK", f"dielectric albedo luminance {srgb_lum:.0f} (sRGB) below 30", "darkest natural materials are ~30 sRGB (charcoal)")
    if met <= 0.1 and srgb_lum > 240:
        w("W_ALBEDO_BRIGHT", f"dielectric albedo luminance {srgb_lum:.0f} (sRGB) above 240", "fresh snow is ~240 sRGB; lower base_color")
    if float(n["roughness"]) < 0.02:
        w("W_ROUGHNESS_ZERO", "roughness below 0.02 causes specular aliasing", "use >= 0.02 (or rely on clearcoat for gloss)")
    for slot, path in n["textures"].items():
        if slot not in TEXTURE_SLOTS:
            e("E_TEXTURE_SLOT", f"unknown texture slot {slot!r}", f"use one of {sorted(TEXTURE_SLOTS)}")
        elif not isinstance(path, str) or not path:
            e("E_TEXTURE_PATH", f"texture {slot} has no path", "give a relative file path")
    if "texel_density_px_per_m" in n and float(n["texel_density_px_per_m"]) <= 0:
        e("E_RANGE", "texel_density_px_per_m <= 0", "use a positive density (e.g. 1024 px/m for hero props)")
    return {"name": n["name"], "valid": not err, "errors": err, "warnings": warn, "normalized": n}


@op("material.validate", "M", "Validate a PBR metallic-roughness material definition: schema, value ranges, physically plausible albedo / metal reflectance, alpha mode consistency, texture slots; returns the normalized (linear, defaults filled) definition.",
    params={"material": {"type": "object", "doc": "material definition (see foundry/production/materials.py SCHEMA)"}},
    returns={"type": "object", "doc": "{name, valid, errors: [{code, message, hint}], warnings: [...], normalized}"},
    validation=["errors make valid false; warnings never do"],
    failure_modes=[{"code": "E_SCHEMA", "when": "required field missing or unknown field", "hint": "see SCHEMA in foundry/production/materials.py"}])
def material_validate(material):
    return validate_material(material)


@op("material.library_validate", "M", "Validate a list of materials: every entry, unique names, and a per-library summary (counts of errors / warnings).",
    params={"materials": {"type": "list", "min_items": 1}},
    returns={"type": "object", "doc": "{valid, count, invalid: [names], duplicate_names, results: [...]}"},
    failure_modes=[{"code": "E_SCHEMA", "when": "an entry lacks required fields", "hint": "fix the entry named in the message"}])
def library_validate(materials):
    res = [validate_material(m) for m in materials]
    names = [r["name"] for r in res]
    dup = sorted({x for x in names if names.count(x) > 1})
    return {"valid": all(r["valid"] for r in res) and not dup, "count": len(res), "invalid": [r["name"] for r in res if not r["valid"]],
            "duplicate_names": dup, "warnings": sum(len(r["warnings"]) for r in res),
            "results": [{k: r[k] for k in ("name", "valid", "errors", "warnings")} for r in res]}


@op("material.to_threejs", "M", "Export a validated material as Three.js MeshPhysicalMaterial constructor parameters (JSON); texture paths become map / normalMap / aoMap+roughnessMap+metalnessMap (ORM).",
    params={"material": {"type": "object"}},
    returns={"type": "object", "doc": "{type: 'MeshPhysicalMaterial', params: {...}, textures: {threejs_slot: {path, colorSpace, channel?}}}"},
    failure_modes=[{"code": "E_INVALID", "when": "the material fails material.validate", "hint": "fix the reported errors first"}])
def to_threejs(material):
    r = validate_material(material)
    if not r["valid"]:
        raise OpError("E_INVALID", f"material {r['name']} invalid: {[x['code'] for x in r['errors']]}", "fix the reported errors first (material.validate)")
    n = r["normalized"]
    hexc = "#" + "".join(f"{round(linear_to_srgb(c) * 255):02x}" for c in n["base_color"])
    p = {"name": n["name"], "color": hexc, "metalness": n["metallic"], "roughness": n["roughness"], "specularIntensity": n["specular"] * 2,
         "emissive": "#" + "".join(f"{round(linear_to_srgb(min(c, 1.0)) * 255):02x}" for c in n["emissive"]), "emissiveIntensity": n["emissive_strength"],
         "transparent": n["alpha_mode"] == "blend", "opacity": n["opacity"], "alphaTest": n["alpha_cutoff"] if n["alpha_mode"] == "mask" else 0,
         "clearcoat": n["clearcoat"], "clearcoatRoughness": n["clearcoat_roughness"], "normalScale": [n["normal_strength"], n["normal_strength"]]}
    tex = {}
    t = n["textures"]
    if "base_color" in t:
        tex["map"] = {"path": t["base_color"], "colorSpace": "srgb"}
    if "normal" in t:
        tex["normalMap"] = {"path": t["normal"], "colorSpace": "linear"}
    if "orm" in t:
        for slot, ch in (("aoMap", "r"), ("roughnessMap", "g"), ("metalnessMap", "b")):
            tex[slot] = {"path": t["orm"], "colorSpace": "linear", "channel": ch}
    if "emissive" in t:
        tex["emissiveMap"] = {"path": t["emissive"], "colorSpace": "srgb"}
    return {"type": "MeshPhysicalMaterial", "params": p, "textures": tex}


@op("material.to_unreal", "M", "Export a validated material as an Unreal Engine material-instance parameter set (scalar / vector / texture parameters for a metallic-roughness master material with packed ORM).",
    params={"material": {"type": "object"}, "parent": {"type": "string", "default": "/Game/Foundry/Materials/M_FoundryMaster"}},
    returns={"type": "object", "doc": "{asset_name, parent, scalar, vector, texture, blend_mode}"},
    failure_modes=[{"code": "E_INVALID", "when": "the material fails material.validate", "hint": "fix the reported errors first"}])
def to_unreal(material, parent="/Game/Foundry/Materials/M_FoundryMaster"):
    r = validate_material(material)
    if not r["valid"]:
        raise OpError("E_INVALID", f"material {r['name']} invalid: {[x['code'] for x in r['errors']]}", "fix the reported errors first (material.validate)")
    n = r["normalized"]
    blend = {"opaque": "BLEND_Opaque", "mask": "BLEND_Masked", "blend": "BLEND_Translucent"}[n["alpha_mode"]]
    return {"asset_name": "MI_" + n["name"], "parent": parent, "blend_mode": blend,
            "scalar": {"Metallic": n["metallic"], "Roughness": n["roughness"], "Specular": n["specular"], "Opacity": n["opacity"],
                       "OpacityMaskClip": n["alpha_cutoff"], "NormalStrength": n["normal_strength"], "EmissiveStrength": n["emissive_strength"],
                       "ClearCoat": n["clearcoat"], "ClearCoatRoughness": n["clearcoat_roughness"]},
            "vector": {"BaseColor": n["base_color"] + [1.0], "Emissive": n["emissive"] + [1.0]},
            "texture": {{"base_color": "BaseColorTex", "orm": "ORMTex", "normal": "NormalTex", "emissive": "EmissiveTex",
                         "opacity": "OpacityTex", "height": "HeightTex"}[k]: v for k, v in n["textures"].items()}}
