"""Versioned JSON schemas for department data (single source of truth) and a dependency-free validator.

Conventions
  * ``$id`` = ``aaa-foundry/<name>/<major>``; ``x-foundry-version`` = ``<major>.<minor>.<patch>``.
  * Additive, optional fields bump minor; any change that rejects previously valid data bumps major and adds a
    ``x-migrations`` entry ``{"<old major>": {to, add, rename, remove}}`` (the save-data migration format of
    gameplay.save_roundtrip). Data may carry ``"schema": "aaa-foundry/<name>/<major>"``; a different major is
    reported as E_SCHEMA_VERSION with the migration hint.
  * The JSON files in foundry/schemas/departments/ are generated from SCHEMAS (``python -m foundry schemas --write``)
    and consumed unchanged by the JavaScript runtime and referenced by the C++ contract headers; a Tier-1 test keeps
    them in sync.
Validator subset (identical in runtime/threejs/foundry-runtime.mjs): type, enum, const, properties, required,
additionalProperties, items, minItems, maxItems, minimum, maximum, exclusiveMinimum, minLength, pattern, $ref
(#/$defs/...), anyOf, oneOf.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from ..modeling.registry import OpError, op
from .pbr import COLORS as PBR_COLORS, SCALARS as PBR_SCALARS, SLOTS as PBR_SLOTS
from .graphics import BUDGET_KEYS
from .native_assets import PILLARS, REFERENCE_KINDS
from .reference_compiler import CLASSES, METHODS, OBSERVATIONS, SHAPES
from .creative_intelligence import DIRECTION, ENGINES, GENRES, PLATFORMS, SLICE_FIELDS
from .intelligence_common import PROFILES
from .reference_intelligence import CATEGORIES, CLAIMS, PROJECTIONS
from .manufactured_geometry import PARTS
from .fidelity_geometry import KINDS as FIDELITY_KINDS
from .fidelity_material import CHANNELS as FIDELITY_CHANNELS, MATERIAL_KINDS, LAYER_KINDS
from .functional_assets import OBJECT_TYPES

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_DIR = ROOT / "foundry" / "schemas" / "departments"

NUM = {"type": "number"}
VEC3 = {"type": "array", "items": NUM, "minItems": 3, "maxItems": 3}
VEC2 = {"type": "array", "items": NUM, "minItems": 2, "maxItems": 2}
RANGE = {"type": "array", "items": NUM, "minItems": 2, "maxItems": 2}
UNIT = {"type": "number", "minimum": 0, "maximum": 1}
ID = {"type": "string", "minLength": 1}
COLOR = {"anyOf": [{"type": "string", "pattern": "^#[0-9a-fA-F]{6}$"}, {"type": "array", "items": UNIT, "minItems": 3, "maxItems": 3}]}
CELL = {"type": "array", "items": {"type": "integer", "minimum": 0}, "minItems": 2, "maxItems": 2}


def _s(name, desc, body, version="1.0.0", defs=None):
    d = {"$schema": "https://json-schema.org/draft/2020-12/schema", "$id": f"aaa-foundry/{name}/{version.split('.')[0]}", "title": name,
         "description": desc, "x-foundry-version": version, "x-migrations": {}}
    d.update(body)
    if defs:
        d["$defs"] = defs
    return d


def _obj(props, req=(), extra=False):
    return {"type": "object", "properties": props, "required": list(req), "additionalProperties": extra}


ROAD_EDGE = _obj({"id": ID, "a": ID, "b": ID, "points": {"type": "array", "items": VEC3}, "speed_kph": {"type": "number", "exclusiveMinimum": 0, "maximum": 400},
                  "lanes": {"type": "integer", "minimum": 0, "maximum": 8}, "lanes_forward": {"type": "integer", "minimum": 0, "maximum": 8},
                  "lanes_reverse": {"type": "integer", "minimum": 0, "maximum": 8}, "direction": {"enum": ["both", "forward", "reverse"]}}, ["id", "a", "b"])
ROAD_NETWORK = _obj({"schema": {"type": "string"}, "nodes": {"type": "object", "additionalProperties": VEC3}, "edges": {"type": "array", "items": ROAD_EDGE}},
                    ["nodes", "edges"])
SEGMENT = _obj({"duration_s": {"type": "number", "exclusiveMinimum": 0}, "throttle": UNIT, "brake": UNIT, "steer": {"type": "number", "minimum": -1, "maximum": 1},
                "mu": {"type": "number", "minimum": 0.05, "maximum": 2}}, ["duration_s"])
VEHICLE_PARAMS = _obj({k: {"type": "number", "exclusiveMinimum": 0} for k in (
    "mass_kg", "wheelbase_m", "cg_to_front_m", "yaw_inertia_kgm2", "max_steer_deg", "steer_rate_deg_s", "cornering_stiffness_front", "cornering_stiffness_rear",
    "cda_m2", "air_density", "wheel_radius_m", "max_torque_nm", "max_power_kw", "final_drive", "shift_rpm", "max_brake_decel_g")} | {
    "mu": {"type": "number", "minimum": 0.05, "maximum": 2}, "rolling_resistance": {"type": "number", "minimum": 0, "maximum": 0.1},
    "steer_speed_reduction": {"type": "number", "minimum": 0}, "drivetrain_efficiency": {"type": "number", "exclusiveMinimum": 0, "maximum": 1},
    "gear_ratios": {"type": "array", "items": {"type": "number", "exclusiveMinimum": 0}, "minItems": 1}, "drive": {"enum": ["rwd", "fwd", "awd"]},
    "awd_front_share": UNIT, "brake_bias_front": UNIT, "kinematic_blend_mps": RANGE,
    "traction_control": {"type": "number", "exclusiveMinimum": 0, "maximum": 1}, "abs_fraction": {"type": "number", "exclusiveMinimum": 0, "maximum": 1},
    "steer_grip_assist": {"type": "number", "minimum": 0, "maximum": 1.5}})
VEHICLE_STATE = _obj({"x": NUM, "y": NUM, "yaw": NUM, "vx": {"type": "number", "minimum": 0}, "vy": NUM, "yaw_rate": NUM, "steer": NUM,
                      "gear": {"type": "integer", "minimum": 1}, "t": {"type": "number", "minimum": 0}, "odometer": {"type": "number", "minimum": 0}},
                     ["x", "y", "yaw", "vx", "vy", "yaw_rate", "steer", "gear", "t", "odometer"])
VEHICLE_INPUT = _obj({"throttle": UNIT, "brake": UNIT, "steer": {"type": "number", "minimum": -1, "maximum": 1}, "handbrake": {"type": "boolean"}},
                     ["throttle", "brake", "steer"])
QUAT = {"type": "array", "items": NUM, "minItems": 4, "maxItems": 4}
CONSTRAINT = {"oneOf": [_obj({"type": {"const": "hinge"}, "axis": VEC3, "min_deg": NUM, "max_deg": NUM}, ["type", "axis"]),
                        _obj({"type": {"const": "ball"}, "swing_deg": {"type": "number", "minimum": 0, "maximum": 180},
                              "twist_deg": {"type": "number", "minimum": 0, "maximum": 180}, "twist_axis": VEC3}, ["type"])]}
SKELETON = _obj({"name": {"type": "string"}, "up": {"enum": ["z", "y"]}, "handedness": {"enum": ["right"]}, "facing": {"type": "string"},
                 "joint_orientation": {"type": "string"},
                 "joints": {"type": "array", "minItems": 1, "items": _obj({"name": ID, "parent": {"type": ["string", "null"]}, "head": VEC3, "tail": VEC3,
                                                                           "rest_rotation": QUAT, "constraint": CONSTRAINT}, ["name", "head", "tail"])}},
                ["joints"])
TRACK = _obj({"times": {"type": "array", "items": {"type": "number", "minimum": 0}, "minItems": 1}, "values": {"type": "array", "minItems": 1},
              "interpolation": {"enum": ["LINEAR", "STEP"]}}, ["times", "values"])
CLIP = _obj({"name": ID, "duration_s": {"type": "number", "exclusiveMinimum": 0}, "loop": {"type": "boolean"}, "root_motion": {"type": "boolean"},
             "root_joint": {"type": "string"}, "label": {"type": "string"}, "retargeted_from": {"type": "string"},
             "events": {"type": "array", "items": _obj({"t": {"type": "number", "minimum": 0}, "name": ID}, ["t", "name"])},
             "tracks": {"type": "object", "additionalProperties": _obj({"r": TRACK, "t": TRACK})}}, ["name", "duration_s", "tracks"])
TERRAIN = _obj({"base": _obj({"type": {"enum": ["plane", "heightfield"]}, "z": NUM, "slope": VEC2, "heights": {"type": "array"}, "cell_m": {"type": "number", "exclusiveMinimum": 0},
                              "origin": VEC2}, ["type"]),
                "boxes": {"type": "array", "items": _obj({"id": {"type": "string"}, "min": VEC3, "max": VEC3}, ["min", "max"])}})
CONTROLLER_PARAMS = _obj({**{k: {"type": "number", "exclusiveMinimum": 0} for k in ("radius", "height", "walk_speed", "run_speed", "sprint_speed", "accel", "decel", "gravity")},
                          **{k: {"type": "number", "minimum": 0} for k in ("air_accel", "turn_rate_deg", "jump_height", "coyote_s", "step_height", "snap_down")},
                          "slope_limit_deg": {"type": "number", "minimum": 0, "maximum": 90}, "strafe": {"type": "boolean"}})
SEG = _obj({"name": {"type": "string"}, "joint": ID, "a": VEC3, "b": VEC3, "radius": {"type": "number", "exclusiveMinimum": 0}}, ["joint", "a", "b", "radius"])
WIDGET = _obj({"id": ID, "anchor": {"enum": ["top_left", "top", "top_right", "left", "center", "right", "bottom_left", "bottom", "bottom_right"]},
               "size": VEC2, "offset": VEC2, "relative": {"type": "boolean"}, "layer": {"type": "integer"}, "min_px": VEC2,
               "bind": {"type": "string", "doc": "data-binding path, e.g. vehicle.speed_kph"}, "format": {"type": "string"}}, ["id", "anchor", "size"])

def _list(item, minimum=0, maximum=None):
    return {"type": "array", "items": item, "minItems": minimum, **({"maxItems": maximum} if maximum is not None else {})}


def _map(item):
    return {"type": "object", "additionalProperties": item}


def _required(props, extra=False):
    return _obj(props, props, extra)


WORLD_GRID = _required({"schema": {"const": "aaa-foundry/terrain-grid/1"}, "type": {"const": "heightfield"},
                        "origin": VEC2, "cell_m": {"type": "number", "minimum": 0.001},
                        "heights": _list(_list(NUM, 2, 257), 2, 257)})
WORLD_U32 = {"type": "integer", "minimum": 0, "maximum": 4294967295}
WORLD_REV = {"type": "string", "pattern": "^[0-9a-f]{64}$"}
WORLD_MESH = _obj({"vertices": _list(VEC3, 3), "triangles": _list(_list({"type": "integer", "minimum": 0}, 3, 3), 1),
                   "uv": _list(VEC2), "normals": _list(VEC3)}, ["vertices", "triangles"])
WORLD_TERRAIN = _required({"schema": {"const": "aaa-foundry/terrain-chunks/1"}, "origin": VEC2,
                           "cell_m": {"type": "number", "minimum": 0.001}, "chunk_size_m": {"type": "number", "minimum": .002},
                           "chunks": _map(_required({"grid": CELL, "bounds": _list(VEC2, 2, 2),
                                                     "collision": WORLD_GRID, "lods": _list(WORLD_MESH, 1, 8)}))})
WORLD_SPEC = _obj({"id": ID, "quality": {"const": "prototype"}, "seed": WORLD_U32, "terrain": {"type": "object"},
                   "grid": {"type": "object"}, "roads": {"type": "object"}, "districts": {"type": "object"},
                   "biomes": _list({"type": "object"}, 1, 32), "climate": {"type": "object"}, "erosion": {"type": "object"},
                   "scatter_rules": _list({"type": "object"}, 0, 32), "max_buildings": {"type": "integer", "minimum": 0, "maximum": 16},
                   "max_instances": {"type": "integer", "minimum": 0, "maximum": 200},
                   "chunk_cells": {"type": "integer", "minimum": 2, "maximum": 48}}, ["id", "quality"])
WORLD_SPEC["oneOf"] = [{"required": ["grid"]}, {"required": ["roads"]}]
WORLD_MANIFEST = _required({"schema": {"const": "aaa-foundry/world-manifest/1"}, "id": ID, "seed": WORLD_U32,
                            "coordinates": {"const": "metric-z-up-xy"}, "revision": WORLD_REV,
                            "terrain": WORLD_TERRAIN, "ground": TERRAIN, "roads": {"type": "object"},
                            "friction": _required({"road": NUM, "ground": NUM}),
                            "assets": _map(_obj({"id": ID, "lod_triangles": _list({"type": "integer", "minimum": 0}, 1, 8),
                                                  "textures": _list({"type": "object"})}, ["id", "lod_triangles", "textures"], True)),
                            "entities": _map(_required({"id": ID, "asset": ID, "position": VEC3, "bounds": _list(VEC3, 2, 2),
                                                        "owner": ID, "references": _list(ID)}, True)),
                            "chunks": _map(_required({"grid": CELL, "bounds": _list(VEC2, 2, 2), "owned": _list(ID),
                                                      "overlap": _list(ID), "assets": _list(ID)}))})
WORLD_STATE = _required({"schema": {"const": "aaa-foundry/world-state/1"}, "revision": WORLD_REV,
                         "tick": {"type": "integer", "minimum": 0, "maximum": 2**53-1},
                         "active": _list(ID, 0, 1024), "modifications": _map({"type": "object"})})

def _int(minimum, maximum):
    return {"type":"integer","minimum":minimum,"maximum":maximum}


PBR_SURFACE = _required({"schema":{"const":"aaa-foundry/pbr-surface/1"},"id":ID,
                         **{k:{"type":"number","minimum":lo,"maximum":hi} for k,(_,lo,hi) in PBR_SCALARS.items()},
                         **{k:_list(UNIT,3,3) for k in PBR_COLORS},
                         "normal_orientation":{"enum":["opengl","directx"]},"textures":_obj({k:ID for k in PBR_SLOTS})})
TEX_RASTER = _required({"schema":{"const":"aaa-foundry/texture-raster/1"},"width":_int(1,256),"height":_int(1,256),
                        "channels":_int(1,4),"encoding":{"enum":["linear","srgb","data"]},"data":_list(UNIT,1,262144)})
TEX_ENTRY = _required({"uri":{"type":"string","pattern":"^data:image/png;base64,"}, "width":_int(1,256),"height":_int(1,256),
                       "encoding":{"enum":["linear","srgb","data"]},"levels":_int(1,9),"sha256":WORLD_REV,
                       "estimated_decoded_bytes":_int(0,2**32),"provenance":_obj({"source":ID,"license":ID},["source","license"],True)})
LIGHT_SHADOWS = _required({"enabled":{"type":"boolean"},"resolution":_int(64,4096),"bias":NUM,"normal_bias_m":NUM,"cascades":_int(1,4)})
LIGHT_NODE = _obj({"id":ID,"type":{"enum":["ambient","directional","point","spot"]},"color":_list(UNIT,3,3),
                   "intensity":NUM,"temperature_k":NUM,"position":VEC3,"direction":VEC3,"range_m":NUM,"angle_deg":NUM,
                   "penumbra":UNIT,"shadow":LIGHT_SHADOWS},["id","type","color","intensity","temperature_k","shadow"])
LIGHTING = _required({"schema":{"const":"aaa-foundry/lighting/1"},"lights":_list(LIGHT_NODE,0,64),
                      "environment":_obj({"intensity":NUM,"texture":ID},["intensity"]),
                      "probes":_list(_required({"id":ID,"asset":ID,"position":VEC3,"radius_m":NUM,"priority":_int(-100,100)}),0,64),
                      "exposure_ev":NUM,"shadow_distance_m":NUM,"limitations":_list(ID)})
WEATHER = _required({"schema":{"const":"aaa-foundry/weather-state/1"},"hour":{"type":"number","minimum":0,"maximum":24},
                     **{k:UNIT for k in ("rain","cloud","wetness","daylight")},
                     **{k:VEC3 for k in ("wind_mps","sun_direction","sky_linear","fog_linear")},
                     "visibility_m":NUM,"environment_intensity":NUM})
GRAPHICS_QUALITY = _required({"schema":{"const":"aaa-foundry/graphics-quality/1"},
                              "profile":{"enum":["low","medium","high","ultra","custom"]},
                              "budgets":_required({k:_int(0,10**12) for k in BUDGET_KEYS}),
                              "violations":_list(_required({"field":{"enum":list(BUDGET_KEYS)},"observed":_int(0,10**13),"limit":_int(0,10**12)})),
                              "observations":_required({"supplied_counts":_obj({k:_int(0,10**13) for k in BUDGET_KEYS}),
                                                        "texture_bytes_are_estimated":{"const":True},"frame_sample_count":_int(0,240),
                                                        "frame_p90_ms":{"type":["number","null"]}}),
                              "adaptive":{"enum":["hold","reduce"]}})


NATIVE_ERROR = _required({"code":ID,"message":ID,"hint":ID})
NATIVE_ENGINE = {"enum":["unity","unreal","threejs","native-cpp"]}
NATIVE_JOB = _required({"engine":{"enum":["unity","unreal"]},"project":ID})
NATIVE_PROVENANCE = _obj({"source":ID,"rights":{"enum":["approved","reference_only","restricted","unknown"]},"license":ID},["source","rights"])
NATIVE_REFERENCE = _obj({"id":ID,"kind":{"enum":list(REFERENCE_KINDS)},"observation":ID,"pillars":_list({"enum":list(PILLARS)}),
                         "provenance":NATIVE_PROVENANCE,"uncertainty":ID,"dimensions":_list(_required({"feature":ID,
                             "metres":{"type":"number","exclusiveMinimum":0},"basis":{"enum":["measured","manufacturer_drawing","user_dimensioned"]},
                             "evidence":ID}))},["id","kind","observation","pillars","provenance","dimensions"])
NATIVE_SHA={"type":"string","pattern":"^[a-f0-9]{64}$"}
NATIVE_TARGET={"enum":["unreal","unity"]}
NATIVE_POSE=_obj({"position":VEC3,"rotation":_list(NUM,4,4),"scale":_list({"type":"number","exclusiveMinimum":0},3,3)})
NATIVE_PACKAGE_COMPONENT=_obj({"id":ID,"mesh":ID,"parent":{"type":["string","null"]},"transform":NATIVE_POSE,
                                "pivot_m":VEC3,"collision":{"enum":["none","box","convex"]},
                                "lod_meshes":_list(ID),"sockets":_map(NATIVE_POSE)},["id","mesh"])
NATIVE_PACKAGE_MESH=_obj({"id":ID,"vertices":_list(VEC3,3,20000),"triangles":_list(_list(_int(0,19999),3,3),1,20000),
                           "triangle_slots":_list(_int(0,63)),"material_slots":_list(ID,1,64),"uv_channels":_list(_list(VEC2),0,8),
                           "files":_list(ID),"dimensions_m":VEC3,"open_edges":_int(0,60000)},["id","vertices","triangles","material_slots"])
NATIVE_PACKAGE_INPUT=_obj({"id":ID,"coordinates":{"const":"foundry"},"unit_scale_m":{"const":1},"provenance":NATIVE_PROVENANCE,
    "components":_list(NATIVE_PACKAGE_COMPONENT,1,64),"meshes":_list(NATIVE_PACKAGE_MESH,1,32),"materials":_list({"type":"object"},1,64),
    "textures":_list(_required({"id":ID,"space":{"enum":["srgb","data"]},"path":ID,"sha256":NATIVE_SHA,"provenance":NATIVE_PROVENANCE}),0,64),
    "editable_sources":_list(ID),"reference_ids":_list(ID),"skeleton":{"type":["string","null"]},"animation_clips":_list(ID),
    "interaction":{"anyOf":[{"type":"null"},_required({"kind":{"const":"toggle_translation"},"component":ID,"delta_m":VEC3})]},
    "limitations":_list(ID),"evidence":{"type":"object"}},["id","provenance","components","meshes","materials"])
NATIVE_OBSERVATION=_obj({"kind":{"enum":list(OBSERVATIONS)},"statement":ID,"reference":ID,"value":NUM},["kind","statement","reference"])
NATIVE_CONSTRAINTS=_obj({"engine":{"enum":["unity","unreal","threejs"]},"available_methods":_list({"enum":list(METHODS)}),
                         "allow_local_reconstruction":{"type":"boolean"}})
NATIVE_CHECK=_required({"requirement":ID,"status":ID})


SCHEMAS = {
    "reference-asset-input":_s("reference-asset-input","Attributed, model-supplied observations and permitted construction methods.",_obj({
        "id":ID,"category":{"enum":list(CLASSES)},"brief":_obj({"prompt":ID,"brief_kind":{"enum":["warm","cold"]},
            "pillars":_map(ID),"references":_list(_obj({"id":ID,"kind":{"enum":list(REFERENCE_KINDS)},"observation":ID,"pillars":_list(ID),
            "provenance":NATIVE_PROVENANCE,"uncertainty":ID,"dimensions":NATIVE_REFERENCE["properties"]["dimensions"]},
            ["id","kind","observation","provenance"]))},["prompt"]),
        "constraints":NATIVE_CONSTRAINTS,"components":_list(_obj({"id":ID,"parent":{"type":["string","null"]},"shape":{"enum":list(SHAPES)},
            "source_asset":NATIVE_PROVENANCE,"observations":_list(NATIVE_OBSERVATION,1,96)},["id","shape","observations"]),1,64)},
        ["id","category","brief","components"])),
    "reference-asset":_s("reference-asset","Normalized brief, component requirements, uncertainties and production routing.",_required({
        "schema":{"const":"aaa-foundry/reference-asset/1"},"id":ID,"category":{"enum":list(CLASSES)},"target":{"enum":["unity","unreal","threejs"]},
        "brief":{"type":"object"},"components":_list(_required({"id":ID,"parent":{"type":["string","null"]},"requirements":_list({"type":"object"}),
            "unresolved":_list({"type":"object"}),"authoring":_required({"method":ID,"dependency":ID,"reason":ID,
            "status":{"enum":["blocked","planned"]},"blockers":_list(ID)}),"native_finalization":{"type":["object","null"]}}),1,64),
        "limitations":_list(ID)})),
    "native-package":_s("native-package","Validated source geometry, provenance, component data and portable references.",_required({
        "schema":{"const":"aaa-foundry/native-package/1"},"id":ID,"package":NATIVE_PACKAGE_INPUT,"metrics":_map(_required({
            "triangles":_int(1,20000),"uv_channels":_int(0,8),"material_slots":_int(1,64),"dimensions_m":VEC3,"open_edges":_int(0,60000)})),
        "native_acceptance":{"const":"pending"}})),
    "native-material":_s("native-material","Engine parameter names, linear colors and explicit unsupported material features.",_required({
        "schema":{"const":"aaa-foundry/native-material/1"},"engine":NATIVE_TARGET,"id":ID,"profile":{"enum":["opaque","urp","hdrp"]},
        "parameters":_map({"anyOf":[NUM,VEC3]}),"textures":_list(_obj({"role":ID,"parameter":ID,"id":ID,"space":{"enum":["srgb","data"]},
        "channels":_map(ID)},["role","parameter","id","space"])),"uv_scale":VEC2,"unsupported":_list(ID),"binding_status":ID})),
    "native-quality":_s("native-quality","Independent per-pillar technical, visual and functional requirements.",_required({
        "schema":{"const":"aaa-foundry/native-quality/1"},"asset":ID,"geometry_measurement":ID,
        "pillars":_required({p:_obj({"applicable":{"type":"boolean"},"technical":NATIVE_CHECK,"visual":NATIVE_CHECK,
                                  "functional":NATIVE_CHECK},["applicable"]) for p in PILLARS}),
        "issues":_list(_required({"pillar":{"enum":list(PILLARS)},"code":ID,"component":ID})),"production_acceptance":ID})),
    "native-maturity":_s("native-maturity","Cumulative evidence level supplementing capability state and test tier.",_required({
        "schema":{"const":"aaa-foundry/native-maturity/1"},"subject":ID,"level":{"enum":[f"L{i}" for i in range(8)]},
        "label":ID,"evidence":_list(ID,0,7),"blockers":_list(ID,0,1)})),
    "native-stage2-request":_s("native-stage2-request","Preview or prepare a generated project outside existing native projects.",_obj({
        "engine":NATIVE_TARGET,"preview":{"type":"boolean"},"package":NATIVE_PACKAGE_INPUT,"profile":{"enum":["urp","hdrp"]},"asset_root":ID},["engine"])),
    "native-stage2-preparation":_s("native-stage2-preparation","Scoped preparation receipt and pinned dependencies.",_obj({
        "schema":{"const":"aaa-foundry/native-prepare/1"},"engine":NATIVE_TARGET,"status":{"enum":["preview","prepared"]},
        "job":ID,"required_dependencies":{"type":"object"},"files":_list(ID),"editor_executed":{"const":False},"bytes":_int(0,2**40)},
        ["schema","engine","status","required_dependencies","files"])),
    "native-editor-payload":_s("native-editor-payload","Backend-specific static mesh and material data with explicit units.",_obj({
        "schema":{"const":"aaa-foundry/native-editor-payload/1"},"engine":NATIVE_TARGET,"id":ID,"units":{"enum":["metres","centimetres"]},
        "materials":_list({"type":"object"}),"meshes":_list({"type":"object"},1),"components":_list({"type":"object"},1),
        "textures":_list({"type":"object"}),"interaction":{"type":["object","null"]}},
        ["schema","engine","id","units","materials","meshes","components","textures","interaction"])),
    "native-compatibility":_s("native-compatibility","Engine provider, capability maturity and specialist track inventory.",_required({
        "schema":{"const":"aaa-foundry/native-compatibility/1"},"providers":_map(_obj({"role":ID,"status":ID,"platforms":_list(ID),
             "formats":_list(ID),"techniques":_list(ID)},["role","status","platforms","formats","techniques"],True)),
        "specialist_tracks":_map(_map(_list(ID,1)))})),
    "native-inspection-job":_s("native-inspection-job","Read-only inspection job for an explicitly selected project.",NATIVE_JOB),
    "native-project":_s("native-project","Observed Unity or Unreal project metadata, separate from a runtime receipt.",_required({
        "schema":{"const":"aaa-foundry/native-project/1"},"engine":{"enum":["unity","unreal"]},"version":{"type":["string","null"]},
        "packages":_map({"type":["string","null"]}),"plugins":_list(ID),"disabled_plugins":_list(ID),
        "observed":{"const":"project-metadata-only"},"editor_association":{"type":["string","null"]}})),
    "native-environment":_s("native-environment","Passive dependency and hardware observations.",_obj({
        "schema":{"const":"aaa-foundry/native-environment/1"},"tools":_map({"type":"boolean"}),"versions":_map(_list(ID)),
        "hardware":_obj({"os":ID,"cpu_threads":{"type":["integer","null"]},"free_memory_gb":{"type":["number","null"]},
                        "total_memory_gb":{"type":["number","null"]},"graphics_adapters":_list(ID),"gpu_features":{"type":["array","null"],"items":ID},
                        "vram_gb":{"type":["number","null"]}}),"project":{"type":"object"}},["schema","tools","versions","hardware"])),
    "native-route":_s("native-route","Engine route qualification and per-candidate blockers.",_required({
        "schema":{"const":"aaa-foundry/native-route/1"},"target":{"enum":["desktop","web","mobile","xr","console"]},
        "quality":{"enum":["prototype","production"]},"genre":ID,"requested_engine":{"enum":["auto",*NATIVE_ENGINE['enum']]},
        "selected_engine":NATIVE_ENGINE,"ready":{"type":"boolean"},"candidates":_list(_required({"engine":NATIVE_ENGINE,
           "version":{"type":["string","null"]},"fit":_int(0,128),"preference":_int(0,10),"provider_status":ID,
           "ready":{"type":"boolean"},"blockers":_list(NATIVE_ERROR)}),1,4),
        "production_tools":_list(_required({"provider":ID,"state":ID,"use":ID}),1)})),
    "reference-production":_s("reference-production","Normalized cold or warm brief with separate measurement and appearance evidence.",_required({
        "schema":{"const":"aaa-foundry/reference-production/1"},"prompt":ID,"brief_kind":{"enum":["cold","warm"]},
        "pillars":_required({p:_obj({"state":{"enum":["specified","unspecified"]},"intent":ID},["state"]) for p in PILLARS}),
        "references":_list(NATIVE_REFERENCE,0,48)})),
    "native-asset":_s("native-asset","Approved provenance and explicit engine import conventions for a shared asset.",_required({
        "schema":{"const":"aaa-foundry/native-asset/1"},"asset":ID,"source":NATIVE_PROVENANCE,"coordinates":ID,"channels":_list(ID),
        "targets":_map(_required({"engine":ID,"format":ID,"basis":_list(VEC3,3,3),"length_scale":{"type":"number","exclusiveMinimum":0},
            "reverse_winding":{"type":"boolean"},"sidecar_channels":_list(ID),"payload_channels":_list(ID),"basis_scope":ID,
            "payload_coordinates":ID,"import_conversion_owner":ID,"import_status":{"const":"unverified"},"required_checks":_list(ID,1)}))})),
    "pbr-surface":_s("pbr-surface","Normalized linear-light metallic/roughness surface and texture assignments.",PBR_SURFACE),
    "texture-raster":_s("texture-raster","Row-major normalized samples, top row first, with explicit color encoding.",TEX_RASTER),
    "texture-manifest":_s("texture-manifest","Embedded texture bytes, color space, provenance, and memory estimates.",_obj({
        "schema":{"const":"aaa-foundry/texture-manifest/1"},"textures":_map(TEX_ENTRY),"estimated_decoded_bytes":_int(0,2**40),
        "compression_tools":_map({"type":"boolean"})},["schema","textures","estimated_decoded_bytes"])),
    "lighting":_s("lighting","Metric Z-up lights, shadow budgets and supplied local reflection probes.",LIGHTING),
    "weather-state":_s("weather-state","Approximate sky, atmosphere and surface wetness state.",WEATHER),
    "graphics-quality":_s("graphics-quality","Graphics budgets and separate observed counters and frame samples.",GRAPHICS_QUALITY),
    "asset-streaming":_s("asset-streaming","Bounds for the cancellable chunk asset scheduler.",_required({
        "schema":{"const":"aaa-foundry/asset-streaming/1"},"concurrency":_int(1,16),"retries":_int(0,4),"cache_entries":_int(0,64)})),
    "terrain-grid": _s("terrain-grid", "Metric heightfield samples indexed by row Y and column X.", WORLD_GRID),
    "terrain-chunks": _s("terrain-chunks", "Terrain LOD geometry and collision with common world and border coordinates.", WORLD_TERRAIN),
    "world-spec": _s("world-spec", "Parameterized deterministic Foundry prototype world with a grid or authored street layout.", WORLD_SPEC),
    "world-manifest": _s("world-manifest", "Shared metric world, collision, asset dependencies and chunk entity ownership.", WORLD_MANIFEST),
    "world-state": _s("world-state", "Revision-bound chunk residency and persistent entity modification snapshot.", WORLD_STATE),
    "material": _s("material", "Foundry PBR metallic-roughness material (material.validate).", _obj({
        "name": {"type": "string", "pattern": "^[A-Za-z0-9_]+$"}, "base_color": COLOR, "metallic": UNIT, "roughness": UNIT, "specular": UNIT, "emissive": COLOR,
        "emissive_strength": {"type": "number", "minimum": 0}, "opacity": UNIT, "alpha_mode": {"enum": ["opaque", "mask", "blend"]}, "alpha_cutoff": UNIT,
        "normal_strength": {"type": "number", "minimum": 0, "maximum": 4}, "clearcoat": UNIT, "clearcoat_roughness": UNIT,
        "textures": _obj({k: ID for k in ("base_color", "orm", "normal", "emissive", "opacity", "height")}),
        "texel_density_px_per_m": {"type": "number", "exclusiveMinimum": 0}, "category": {"type": "string"}}, ["name", "base_color", "metallic", "roughness"])),
    "skeleton": _s("skeleton", "Joint hierarchy in metres, rest pose; optional world rest rotations and joint constraints (rig.validate_skeleton, character.build_skeleton).",
                   SKELETON, version="1.1.0"),
    "character": _s("character", "Character construction output (character.build_skeleton): skeleton with constraints, landmarks, sockets, collision capsule and hurtboxes, dimensions, rest pose, conventions.",
                    _obj({"schema": {"const": "aaa-foundry/character/1"}, "name": {"type": "string"}, "spec": {"type": "object"}, "skeleton": SKELETON,
                          "landmarks": {"type": "object", "additionalProperties": VEC3},
                          "sockets": {"type": "array", "items": _obj({"name": ID, "joint": ID, "offset": VEC3, "rotation": QUAT}, ["name", "joint"])},
                          "collision": _obj({"capsule": _obj({"radius": {"type": "number", "exclusiveMinimum": 0}, "height": {"type": "number", "exclusiveMinimum": 0}, "center": VEC3}, ["radius", "height"]),
                                             "hurtboxes": {"type": "array", "items": SEG}}),
                          "dimensions": {"type": "object", "additionalProperties": {"type": "number", "exclusiveMinimum": 0}},
                          "rest_pose": _obj({"name": {"enum": ["T", "A"]}, "arm_angle_deg": NUM}, ["name"]), "conventions": {"type": "object"}},
                         ["schema", "skeleton"])),
    "animation_clip": _s("animation_clip", "Animation clip: per-joint local rotation [x, y, z, w] / translation tracks, loop / one-shot, root motion, events (anim.validate_clip, anim.sample_clip).", CLIP),
    "animation_graph": _s("animation_graph", "Animation graph for the runtime animator (anim.animator_simulate): blend-space or clip states, prioritised transitions with exit times and interruption rules, triggers, masked override / additive layers.",
                          _obj({"initial": ID, "parameters": {"type": "object"}, "triggers": {"type": "array", "items": ID}, "extract_root_motion": {"type": "boolean"},
                                "states": {"type": "object", "additionalProperties": _obj({"clip": ID, "speed": {"type": "number", "exclusiveMinimum": 0},
                                                                                           "blend_space": _obj({"parameter": ID, "points": {"type": "array", "minItems": 1, "items": {"type": "array", "minItems": 2, "maxItems": 2}}}, ["parameter", "points"])})},
                                "transitions": {"type": "array", "items": _obj({"from": ID, "to": ID, "blend_s": {"type": "number", "minimum": 0}, "priority": {"type": "integer"},
                                                                               "min_time_s": {"type": "number", "minimum": 0}, "exit_time": UNIT,
                                                                               "interrupt": {"enum": ["none", "higher_priority", "any"]},
                                                                               "when": {"type": "array", "items": {"type": "array", "minItems": 3, "maxItems": 3}}}, ["from", "to"])},
                                "layers": {"type": "array", "items": _obj({"clip": ID, "mask": {"anyOf": [{"enum": ["full", "upper_body", "lower_body"]}, {"type": "array", "items": ID}]},
                                                                          "weight": UNIT, "weight_parameter": {"type": "string"}, "mode": {"enum": ["override", "additive"]}}, ["clip"])}},
                               ["initial", "states", "transitions"])),
    "character_controller": _s("character_controller", "Deterministic character-controller scenario (character.controller_simulate): capsule parameters, per-tick inputs (camera-relative move), terrain (plane / heightfield + boxes), fixed dt.",
                               _obj({"params": CONTROLLER_PARAMS, "terrain": TERRAIN, "dt": {"type": "number", "exclusiveMinimum": 0, "maximum": 0.1}, "state": {"type": "object"},
                                     "sample_every": {"type": "integer", "minimum": 0},
                                     "inputs": {"type": "array", "items": _obj({"move": VEC2, "sprint": {"type": "boolean"}, "walk": {"type": "boolean"}, "jump": {"type": "boolean"},
                                                                                "camera_yaw": NUM})}}, ["inputs"]),
                               defs={"params": CONTROLLER_PARAMS, "terrain": TERRAIN}),
    "state_machine": _s("state_machine", "Animation / behaviour state machine (anim.state_machine_validate).", _obj({
        "initial": ID, "parameters": {"type": "object"}, "states": {"type": "object", "additionalProperties": _obj({"clip": {"type": "string"}, "loop": {"type": "boolean"}})},
        "transitions": {"type": "array", "items": _obj({"from": ID, "to": ID, "blend_s": {"type": "number", "minimum": 0}, "priority": {"type": "integer"},
                                                       "min_time_s": {"type": "number", "minimum": 0},
                                                       "when": {"type": "array", "items": {"type": "array", "minItems": 3, "maxItems": 3}}}, ["from", "to"])}},
        ["initial", "states", "transitions"])),
    "blend_space": _s("blend_space", "1-D blend space points (anim.blend_space).", _obj({
        "parameter": {"type": "string"}, "points": {"type": "array", "minItems": 1, "items": {"type": "array", "minItems": 2, "maxItems": 2}}}, ["points"])),
    "heightfield": _s("heightfield", "Heightfield generation request (world.heightfield).", _obj({
        "size_m": {"type": "number", "minimum": 1}, "resolution": {"type": "integer", "minimum": 2, "maximum": 2049}, "seed": {"type": "integer"},
        "octaves": {"type": "integer", "minimum": 1, "maximum": 10}, "base_cells": {"type": "integer", "minimum": 1}, "height_m": {"type": "number", "minimum": 0},
        "persistence": {"type": "number", "minimum": 0.05, "maximum": 0.95}}, ["size_m", "resolution"])),
    "biomes": _s("biomes", "Biome rule set (world.biome_validate).", _obj({
        "biomes": {"type": "array", "minItems": 1, "items": _obj({"name": ID, "altitude_m": RANGE, "slope_deg": RANGE, "moisture": RANGE, "priority": {"type": "integer"},
                                                                 "materials": {"type": "array"}, "scatter": {"type": "array"}}, ["name", "altitude_m", "slope_deg", "moisture"])},
        "domain": _obj({"altitude_m": RANGE, "slope_deg": RANGE, "moisture": RANGE}, ["altitude_m", "slope_deg", "moisture"])}, ["biomes"])),
    "road_network": _s("road_network", "Road graph with optional one-way directions and per-direction lanes (world.road_network_validate, nav.road_route, nav.lane_graph).",
                       ROAD_NETWORK),
    "world_chunks": _s("world_chunks", "Chunk streaming request (world.chunk_stream_set).", _obj({
        "position": VEC3, "chunk_size_m": {"type": "number", "minimum": 1}, "lod_radii_m": {"type": "array", "minItems": 1, "items": {"type": "number", "exclusiveMinimum": 0}},
        "world_bounds_m": {"type": "array", "items": VEC2, "minItems": 2, "maxItems": 2}, "resident": {"type": "array", "items": {"type": "string", "pattern": "^-?[0-9]+_-?[0-9]+$"}}},
        ["position", "chunk_size_m", "lod_radii_m"])),
    "navigation": _s("navigation", "Grid navigation request (nav.grid_path) and result.", _obj({
        "grid": {"type": "array", "minItems": 1, "items": {"anyOf": [{"type": "string", "minLength": 1}, {"type": "array", "items": {"type": ["number", "null"]}}]}},
        "start": CELL, "goal": CELL, "diagonal": {"type": "boolean"}, "legend": {"type": "object", "additionalProperties": {"type": ["number", "null"]}}},
        ["grid", "start", "goal"]), defs={
        "result": _obj({"path": {"type": "array", "minItems": 1, "items": CELL}, "cost": {"type": "number", "minimum": 0}, "length": {"type": "number", "minimum": 0},
                        "expanded": {"type": "integer", "minimum": 1}}, ["path", "cost", "length", "expanded"]),
        "route": _obj({"nodes": {"type": "array", "items": ID, "minItems": 1}, "edges": {"type": "array", "items": _obj({"id": ID, "dir": {"enum": ["f", "r"]}}, ["id", "dir"])},
                       "length_m": {"type": "number", "minimum": 0}, "time_s": {"type": "number", "minimum": 0}, "cost": NUM, "polyline": {"type": "array", "items": VEC3}},
                      ["nodes", "edges", "length_m", "time_s"]),
        "error": _obj({"code": {"enum": ["E_UNREACHABLE", "E_BLOCKED_ENDPOINT", "E_BOUNDS", "E_NODE", "E_SCHEMA"]}, "message": {"type": "string"}, "hint": {"type": "string"}},
                      ["code", "message", "hint"])}),
    "traffic": _s("traffic", "Traffic scenario (traffic.simulate).", _obj({
        "network": {"$ref": "#/$defs/road_network"}, "signals": {"type": "object", "additionalProperties": _obj({
            "phases": {"type": "array", "minItems": 1, "items": _obj({"green": {"type": "array", "items": ID}, "duration_s": {"type": "number", "exclusiveMinimum": 0}}, ["green", "duration_s"])},
            "yellow_s": {"type": "number", "minimum": 0}, "offset_s": {"type": "number"}}, ["phases"])},
        "spawns": {"type": "array", "items": _obj({"node": ID, "rate_per_min": {"type": "number", "minimum": 0}}, ["node", "rate_per_min"])},
        "initial_vehicles": {"type": "array", "items": _obj({"origin": ID, "destination": ID, "lane_index": {"type": "integer", "minimum": 0}, "s": {"type": "number", "minimum": 0},
                                                            "v": {"type": "number", "minimum": 0}, "factor": {"type": "number", "exclusiveMinimum": 0}}, ["origin", "destination"])},
        "steps": {"type": "integer", "minimum": 0}, "dt": {"type": "number", "exclusiveMinimum": 0, "maximum": 0.5}, "seed": {"type": "integer"},
        "driver": _obj({k: {"type": "number", "exclusiveMinimum": 0} for k in ("a", "b", "T", "s0", "length", "b_max")}),
        "max_vehicles": {"type": "integer", "minimum": 1}}, ["network"]), defs={"road_network": ROAD_NETWORK}),
    "vehicle": _s("vehicle", "Vehicle-dynamics scenario (vehicle.simulate): parameters, input schedule, optional initial state.", _obj({
        "params": {"$ref": "#/$defs/params"}, "segments": {"type": "array", "minItems": 1, "items": {"$ref": "#/$defs/segment"}},
        "dt": {"type": "number", "exclusiveMinimum": 0, "maximum": 0.05}, "state": {"$ref": "#/$defs/state"}}, ["segments"]),
        defs={"params": VEHICLE_PARAMS, "state": VEHICLE_STATE, "input": VEHICLE_INPUT, "segment": SEGMENT,
              "state_blob": _obj({"schema": {"const": "aaa-foundry/vehicle-state/1"}, "state": {"$ref": "#/$defs/state"}}, ["schema", "state"])}),
    "entities": _s("entities", "Entity-component simulation input (gameplay.ecs_simulate).", _obj({
        "entities": {"type": "array", "items": {"type": "object", "additionalProperties": {"type": "object"}}},
        "systems": {"type": "array", "items": {"enum": ["integrate_velocity", "linear_drag", "lifetime"]}},
        "steps": {"type": "integer", "minimum": 0}, "dt": {"type": "number", "exclusiveMinimum": 0, "maximum": 1}}, ["entities", "systems", "steps"])),
    "mission_graph": _s("mission_graph", "Mission / progression graph (gameplay.mission_graph_validate).", _obj({
        "missions": {"type": "array", "minItems": 1, "items": _obj({"id": ID, "requires": {"type": "array", "items": ID}, "unlocks": {"type": "array", "items": ID},
                                                                   "rewards": {"type": "object"}}, ["id"])},
        "items": {"type": "array", "items": ID}, "start": {"type": "array", "items": ID}}, ["missions"])),
    "input_map": _s("input_map", "Input actions and per-context bindings (gameplay.input_map_validate, gameplay.input_resolve).", _obj({
        "actions": {"type": "object", "additionalProperties": _obj({"type": {"enum": ["button", "axis"]}}, ["type"])},
        "contexts": {"type": "object", "additionalProperties": {"type": "array", "items": _obj({
            "action": ID, "device": {"enum": ["keyboard", "mouse", "gamepad", "touch"]}, "key": ID, "scale": NUM, "deadzone": UNIT}, ["action", "device", "key"])}}},
        ["actions", "contexts"])),
    "save_state": _s("save_state", "Versioned save blob (gameplay.save_roundtrip).", _obj({
        "version": {"type": "integer", "minimum": 1}, "state": {"type": "object"}}, ["version", "state"])),
    "hud_layout": _s("hud_layout", "HUD widgets with anchors and data bindings (ui.hud_layout_validate, runtime HUD binding).", _obj({
        "widgets": {"type": "array", "minItems": 1, "items": WIDGET}}, ["widgets"])),
}


# ------------------------------------------------------------------------------------------------ validator
def _type_ok(v, t):
    if t == "null":
        return v is None
    if t == "boolean":
        return isinstance(v, bool)
    if t == "integer":
        return isinstance(v, int) and not isinstance(v, bool) or (isinstance(v, float) and v.is_integer())
    if t == "number":
        return isinstance(v, (int, float)) and not isinstance(v, bool)
    if t == "string":
        return isinstance(v, str)
    if t == "array":
        return isinstance(v, list)
    if t == "object":
        return isinstance(v, dict)
    return False


def _resolve(root, ref):
    if not ref.startswith("#/"):
        raise OpError("E_SCHEMA_REF", f"unsupported $ref {ref!r}", "use local refs (#/$defs/...)")
    node = root
    for part in ref[2:].split("/"):
        node = node[part]
    return node


def validate_against(sch, v, root=None, path="", errs=None):
    root = root if root is not None else sch
    errs = [] if errs is None else errs

    def e(code, msg):
        errs.append({"path": path or "/", "code": code, "message": msg})
    if "$ref" in sch:
        return validate_against(_resolve(root, sch["$ref"]), v, root, path, errs)
    if "anyOf" in sch or "oneOf" in sch:
        alts = sch.get("anyOf") or sch.get("oneOf")
        ok = [a for a in alts if not validate_against(a, v, root, path, [])]
        if not ok or ("oneOf" in sch and len(ok) != 1):
            e("E_SCHEMA_ALT", f"matches {len(ok)} of {len(alts)} alternatives")
        return errs
    if "type" in sch:
        ts = sch["type"] if isinstance(sch["type"], list) else [sch["type"]]
        if not any(_type_ok(v, t) for t in ts):
            e("E_SCHEMA_TYPE", f"expected {'/'.join(ts)}, got {type(v).__name__}")
            return errs
    if "const" in sch and v != sch["const"]:
        e("E_SCHEMA_CONST", f"must equal {sch['const']!r}")
    if "enum" in sch and v not in sch["enum"]:
        e("E_SCHEMA_ENUM", f"{v!r} not in {sch['enum']}")
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        if "minimum" in sch and v < sch["minimum"]:
            e("E_SCHEMA_RANGE", f"{v} < minimum {sch['minimum']}")
        if "maximum" in sch and v > sch["maximum"]:
            e("E_SCHEMA_RANGE", f"{v} > maximum {sch['maximum']}")
        if "exclusiveMinimum" in sch and v <= sch["exclusiveMinimum"]:
            e("E_SCHEMA_RANGE", f"{v} <= exclusiveMinimum {sch['exclusiveMinimum']}")
    if isinstance(v, str):
        if "minLength" in sch and len(v) < sch["minLength"]:
            e("E_SCHEMA_LENGTH", f"shorter than {sch['minLength']}")
        if "pattern" in sch and not re.search(sch["pattern"], v):
            e("E_SCHEMA_PATTERN", f"{v!r} does not match {sch['pattern']}")
    if isinstance(v, list):
        if "minItems" in sch and len(v) < sch["minItems"]:
            e("E_SCHEMA_ITEMS", f"{len(v)} items < minItems {sch['minItems']}")
        if "maxItems" in sch and len(v) > sch["maxItems"]:
            e("E_SCHEMA_ITEMS", f"{len(v)} items > maxItems {sch['maxItems']}")
        if "items" in sch:
            for i, x in enumerate(v):
                validate_against(sch["items"], x, root, f"{path}/{i}", errs)
    if isinstance(v, dict):
        for k in sch.get("required", []):
            if k not in v:
                errs.append({"path": f"{path}/{k}", "code": "E_SCHEMA_REQUIRED", "message": f"missing required field {k!r}"})
        props = sch.get("properties", {})
        ap = sch.get("additionalProperties", True)
        for k, x in v.items():
            if k in props:
                validate_against(props[k], x, root, f"{path}/{k}", errs)
            elif ap is False:
                errs.append({"path": f"{path}/{k}", "code": "E_SCHEMA_UNKNOWN", "message": f"unknown field {k!r}"})
            elif isinstance(ap, dict):
                validate_against(ap, x, root, f"{path}/{k}", errs)
    return errs


INTEL_OBJECT = {"type":"object"}
INTEL_CHANNELS=("technical","functional","artistic")
INTEL_SIGNATURE = {"sha256":NATIVE_SHA,"id":ID}
INTEL_NULL_SHA = {"anyOf":[NATIVE_SHA,{"type":"null"}]}
INTEL_STATUS={"enum":["pass","fail","pending","not-applicable"]}
INTEL_REQUIREMENT = _required({"id":ID,"component":ID,"statement":ID,"references":_list(ID),"checks":_list(_required({
    "kind":ID,"params":INTEL_OBJECT,"channel":{"enum":["technical","functional"]}})),"artistic":_list(ID),"evidence":_list({"enum":list(INTEL_CHANNELS)},1),
    "unsupported":_list(ID),"uncertainties":_list(ID)},True)
INTEL_DECISION = _obj({"value":{"anyOf":[ID,_list(ID)]},"status":{"enum":["proposal","approved"]},"basis":ID,
                       "authority":{"const":"owner"},"decision":ID,"supersedes":ID},["value","status","basis"])
INTEL_SOURCE=_obj({"id":ID,"category":{"enum":list(CATEGORIES)},"purpose":{"enum":list(REFERENCE_KINDS)},
                   "medium":{"enum":["synthetic","document","image","sequence","footage"]},"priority":_int(0,100),
                   "provenance":NATIVE_PROVENANCE,"source_sha256":NATIVE_SHA,"views":_list(INTEL_OBJECT,0,12)},
                  ["id","category","purpose","medium","priority","provenance","views"])
INTEL_OBS=_obj({"component":ID,"feature":ID,"kind":{"enum":list(CLAIMS)},"unit":{"enum":["text","ratio","metres","seconds","count"]},
                "value":{"anyOf":[ID,NUM,{"type":"null"}]},"basis":ID,"confidence":UNIT,"statement":ID,"reference":ID,"priority":_int(0,100),
                "view":ID,"evidence":ID,"authority":{"const":"owner"},"decision":ID,"axis":{"enum":["x","y","z"]}},
               ["component","feature","kind","confidence","statement"])
INTEL_VIEW=_obj({"id":ID,"projection":{"enum":list(PROJECTIONS)},"orientation":ID,"size_px":_list(_int(1,32768),2,2),
                 "mask":_list(ID,1,128),"alignment_group":ID,"landmarks":_list(INTEL_OBJECT,0,64),
                 "anchors":_list(INTEL_OBJECT,0,8),"boundaries":_list(INTEL_OBJECT,0,64),"measurements":_list(INTEL_OBJECT,0,32),
                 "time_s":{"type":"number","minimum":0,"maximum":86400}},
                ["id","projection","orientation","size_px"])
INTEL_SLICE=_obj({"level_grid":_list({"anyOf":[ID,{"type":"array"}]},1,128),"spawn":CELL,"objective_cell":CELL,
                  "objective":ID,"on_success":ID,"on_reset":ID,"audio_feedback":ID,"input_map":INTEL_OBJECT,
                  "required_devices":_list(ID,1,4),"missions":INTEL_OBJECT,"hud_widgets":_list(INTEL_OBJECT,1,48),
                  "initial_state":INTEL_OBJECT},SLICE_FIELDS)


def _intel_schema(name,description,body,optional=None):
    fields = {"schema":{"const":f"aaa-foundry/{name}/1"},**body}
    return _s(name,description,_obj({**fields,**(optional or {})}, list(fields)))


SCHEMAS.update({
    "reference-intelligence-input":_s("reference-intelligence-input","Attributed semantic observations and bounded registered views.",_obj({
        "id":ID,"references":_list(_obj({**INTEL_SOURCE["properties"],"sha256":NATIVE_SHA,"views":_list(INTEL_VIEW,0,12),
                                        "observations":_list(INTEL_OBS,0,128)},["id","category","purpose","provenance"]),0,24),
        "resolutions":_map(INTEL_OBJECT),"absolute_tolerances":_map({"type":"number","minimum":0})},["id"])),
    "reference-reconciliation":_intel_schema("reference-reconciliation","Reference claims, conflicts and deterministic pixel-space measurements.",{
        **INTEL_SIGNATURE,"references":_list(INTEL_SOURCE),"claims":_list(INTEL_OBS),"resolutions":_list(INTEL_OBJECT),
        "conflicts":_list(INTEL_OBJECT),"correspondences":_list(INTEL_OBJECT),"silhouette_comparisons":_list(INTEL_OBJECT),
        "temporal_landmarks":_list(INTEL_OBJECT),"limits":_list(ID)}),
    "creative-direction":_intel_schema("creative-direction","Persistent versioned decisions with explicit owner approval.",{
        **INTEL_SIGNATURE,"revision":_int(1,1_000_000),"decisions":_required({p:INTEL_DECISION for p in DIRECTION})}),
    "game-brief-input":_s("game-brief-input","A cold or warm reference-led production request.",_obj({
        "id":ID,"prompt":ID,"kind":{"enum":["cold","warm"]},"scope":{"enum":["game","vehicle","architecture","character"]},
        "profile":{"enum":list(PROFILES)},"creative":INTEL_OBJECT,"reference":INTEL_OBJECT,"components":_list(INTEL_OBJECT,0,64),
        "environment":INTEL_OBJECT,"assumptions":_list(INTEL_OBJECT,0,32),"requirements":_obj({
            "engine":{"enum":list(ENGINES)},"platform":{"enum":list(PLATFORMS)},"genre":{"enum":list(GENRES)},
            "gameplay_loop":_list(ID,0,16),"mandatory_capabilities":_list(ID,0,32),"features":_list(ID,0,32),"budget":INTEL_OBJECT,
            "playable_slice":INTEL_SLICE})},
        ["id","prompt"])),
    "compiled-brief":_intel_schema("compiled-brief","Production graph, authoring candidates, assumptions and unresolved gates.",{
        **INTEL_SIGNATURE,"kind":{"enum":["cold","warm"]},"scope":ID,"genre":{"type":["string","null"]},"profile":{"enum":list(PROFILES)},
        "engine":{"enum":list(ENGINES)},"platform":{"enum":list(PLATFORMS)},"graph":INTEL_OBJECT,"components":_list(INTEL_OBJECT),
        "creative":INTEL_OBJECT,"reference_sha256":INTEL_NULL_SHA,"assumptions":_list(INTEL_OBJECT),"gameplay_loop":_list(ID),
        "playable_slice":{"anyOf":[{"type":"null"},_required({"spec":INTEL_SLICE,"offline_checks":INTEL_OBJECT,"runtime":{"const":"pending"}})]},
        "blockers":_list(INTEL_OBJECT),"missing_capabilities":_list(INTEL_OBJECT),"gates":_required({p:_list(ID,3,3) for p in PILLARS}),
        "can_start_full_production":{"type":"boolean"},"evidence_scope":ID}),
    "quality-contract":_intel_schema("quality-contract","Independent technical, functional and artistic quality requirements for six fidelity pillars.",{
        **INTEL_SIGNATURE,"profile":{"enum":list(PROFILES)},"reference_sha256":INTEL_NULL_SHA,"creative_sha256":INTEL_NULL_SHA,
        "pillars":_required({p:_required({"applicable":{"type":"boolean"},"requirements":_list(INTEL_REQUIREMENT)}) for p in PILLARS})},
        {"director":INTEL_OBJECT}),
    "quality-inspection":_intel_schema("quality-inspection","Observed deficiencies and independent evidence-channel verdicts.",{
        **INTEL_SIGNATURE,"contract_sha256":NATIVE_SHA,"artifact_sha256":_map(NATIVE_SHA),"findings":_list(INTEL_OBJECT),
        "deficiencies":_list(INTEL_OBJECT),**{c:INTEL_STATUS for c in INTEL_CHANNELS},"acceptance":ID},
        {"director_gate":INTEL_OBJECT}),
    "repair-ledger":_intel_schema("repair-ledger","Bounded repair history bound to one contract and current inspection.",{
        "sha256":NATIVE_SHA,"contract_sha256":NATIVE_SHA,"limit":_int(0,8),"current_inspection_sha256":NATIVE_SHA,
        "history":_list(_required({"attempt":_int(1,8),"component":ID,"requirement":ID,"operation":ID,"before_sha256":NATIVE_SHA,
                                   "after_sha256":NATIVE_SHA,"verdict":{"enum":["repaired","unresolved","regressed"]}}),0,8)}),
    "repair-result":_s("repair-result","Component-scoped transaction, cache invalidation and its revalidation result.",_obj({
        "schema":{"const":"aaa-foundry/repair-result/1"},"sha256":NATIVE_SHA,
        "status":{"enum":["ready-for-review","manual-or-blocked","budget-exhausted","planned","repaired","unresolved","regressed"]},
        "target":{"type":["string","null"]},"inspection":INTEL_OBJECT,"ledger":INTEL_OBJECT,"kept":_list(ID),"affected":_list(ID),
        "invalidated_cache":_list(ID),"attempts_left":_int(0,8),"cache":_map(NATIVE_SHA),
        "action":_required({"requirement":ID,"failed_check":ID,"operation":ID,"reason":ID,"revalidate":ID}),
        "still_unresolved":_list(INTEL_OBJECT),"evidence":INTEL_OBJECT},
        ["schema","sha256","status","target","inspection","ledger","kept","invalidated_cache","cache"])),
    "production-memory":_intel_schema("production-memory","Project-local checkpoint containing continuity identifiers, approved direction and content hashes.",{
        **INTEL_SIGNATURE,"revision":_int(1,1_000_001),"data":_required({
            "references":_list(_required({"id":ID,"sha256":NATIVE_SHA,"rights":ID})),"creative":{"type":["object","null"]},
            "components":_list(INTEL_OBJECT),"rejections":_list(INTEL_OBJECT),"quality":_list(INTEL_OBJECT),
            "repairs":_list(INTEL_OBJECT),"blockers":_list(INTEL_OBJECT)})}),
})


ENGINEERING_OBJECT={"type":"object"}
STRICT_TRAVEL=_obj({"kind":{"const":"toggle_translation"},"component":ID,"delta_m":VEC3},["kind","component","delta_m"])
PART_REQUEST=_obj({"id":ID,"kind":{"enum":list(PARTS)},"size_m":VEC3,"bevel_m":NUM,"corner_m":NUM,
                   "opening_m":VEC2,"opening":{"enum":["recess","through"]},"recess_m":NUM,"steps":_int(2,32),
                   "min_tread_m":NUM,"max_riser_m":NUM,"radius_m":NUM,"head_m":NUM,"length_m":NUM,
                   "path_m":_list(VEC3,2,64),"regions":_obj({"surface":ID,"edge":ID,"reveal":ID},["surface"]),
                   "texture_repeat_m":NUM},["id","kind","regions"])
DETAIL_REQUEST=_obj({"id":ID,"tier":{"enum":["primary","secondary","tertiary","microdetail","runtime"]},
                    "component":ID,"feature":ID,"size_m":{"type":"number","exclusiveMinimum":0},
                    "view_distance_m":{"type":"number","exclusiveMinimum":0},"min_projected_px":NUM,
                    "required":{"type":"boolean"}},["id","tier","component","feature","size_m","view_distance_m"])
SCHEMAS.update({
    "manufactured-part-request":_s("manufactured-part-request","Authored metric manufacturing geometry and material regions.",PART_REQUEST),
    "asset-execution-request":_s("asset-execution-request","Stage 3 component references, bounded detail and manufacturing parameters.",_obj({
        "brief":ENGINEERING_OBJECT,"reference":ENGINEERING_OBJECT,"provenance":NATIVE_PROVENANCE,
        "parts":_list(_obj({"id":ID,"geometry":_obj({**PART_REQUEST["properties"]},["kind","regions"]),
                 "parent":ID,"depends_on":_list(ID),"size_from":_map(ID),"transform":NATIVE_POSE,
                 "pivot_m":VEC3,"collision":{"enum":["none","box","convex"]},"sockets":_map(NATIVE_POSE)},["id","geometry"]),0,32),
        "features":_list(DETAIL_REQUEST,0,96),"materials":_list(ENGINEERING_OBJECT,0,16),"interaction":STRICT_TRAVEL,
        "interaction_clearance":_list(ID,0,32),"max_triangles":_int(1,20000),"viewport_px":_int(128,2160),"vertical_fov_deg":NUM,
        "cache":_map(ENGINEERING_OBJECT)},["brief","reference","provenance","parts","materials"])),
    "constructed-asset":_intel_schema("constructed-asset","Offline geometry, material bindings, detail gates, and component cache receipts.",{
        "id":ID,"sha256":NATIVE_SHA,"status":{"enum":["constructed-offline","needs-repair"]},"package":{"type":["object","null"]},
        "material_manifest":ENGINEERING_OBJECT,"execution":_list(ENGINEERING_OBJECT),"features":_list(ENGINEERING_OBJECT),
        "texture_repeat_m":_map(NUM),"interaction":ENGINEERING_OBJECT,"native_status":{"const":"pending"},
        "material_limitations":_map(_list(ID)),"cache":_map(ENGINEERING_OBJECT),"stats":ENGINEERING_OBJECT}),
    "asset-delivery":_s("asset-delivery","Validated glTF statistics and content-addressed relative output receipts.",_obj({
        "schema":{"const":"aaa-foundry/asset-delivery/1"},"sha256":NATIVE_SHA,"id":ID,
        "status":{"enum":["validated-preview","written"]},"stats":ENGINEERING_OBJECT,"native":ENGINEERING_OBJECT,
        "visual_scope":ID,"path":ID,"files":_map(NATIVE_SHA)},["schema","sha256","id","status","stats","native","visual_scope"])),
    "first-person-reference-job":_s("first-person-reference-job","Bounded numeric player input and authored grid for deterministic reference playback.",_obj({
        "layout":_obj({"level_grid":_list(ID,1,64),"spawn":CELL,"objective_cell":CELL},["level_grid","spawn","objective_cell"],True),
        "dt":{"type":"number","minimum":1/240,"maximum":1/30},"timeline":_list(_obj({
        "frames":_int(1,600),"forward":NUM,"strafe":NUM,"look_x":NUM,"look_y":NUM,"interact":{"type":"boolean"},"reset":{"type":"boolean"}}),0,64)},
        ["layout"])),
})


FIDELITY_PART=_obj({
    "id":ID,"kind":{"enum":list(FIDELITY_KINDS)},"regions":_map(ID),"size_m":_list(NUM,2,3),
    "roll_m":NUM,"corner_rolls_m":_list(NUM,4,4),"corner_radii_m":_list(NUM,4,4),"segments":_int(2,96),
    "opening_m":VEC2,"offset_m":VEC2,"opening":{"enum":["through","recess"]},
    "lip_m":NUM,"recess_m":NUM,"opening_radius_m":NUM,"bore_m":NUM,"head_m":NUM,"neck_ratio":NUM,
    "shank_ratio":NUM,"pitch_m":NUM,"thread_height_m":NUM,"texture_repeat_m":NUM,
    "positions":_list(VEC3,8,512),"quads":_list(_list(_int(0,511),4,4),1,512),"landmarks":_map(_int(0,511)),
    "face_regions":_list(ID,1,512),"creases":_list(_list(NUM,3,3),0,256),"fixed_vertices":_list(_int(0,511),0,64),
    "levels":_int(1,3)},["kind","regions"])
FIDELITY_TRACE=_obj({"kind":{"enum":["reference","owner","functional"]},"reference":ID,"feature":ID,"component":ID,
                     "basis":ID,"authority":{"const":"owner"},"decision":ID,"interface":ID},["kind"])
FIDELITY_LAYER=_obj({"id":ID,"kind":{"enum":list(LAYER_KINDS)},"basis":ID,"mask":ENGINEERING_OBJECT,
                     "color":{"type":["array","string"]},"strength":NUM,"roughness":NUM,"metallic":NUM,
                     "height_m":NUM,"occlusion":NUM,"darken":NUM},["id","kind","basis","mask"])
SCHEMAS.update({
    "fidelity-part-request":_s("fidelity-part-request","Analytic manufacturing stock or supplied subdivision cage.",FIDELITY_PART),
    "fidelity-detail-requirement":_s("fidelity-detail-requirement","Component detail and evidence trace for multiscale production.",_obj({
        **DETAIL_REQUEST["properties"],"trace":FIDELITY_TRACE,"role":{"enum":["silhouette","structural","interaction","surface"]}},
        ["id","tier","component","feature","size_m","trace"])),
    "fidelity-surface-job":_s("fidelity-surface-job","Reference-linked authored material region and ordered offline surface layers.",_obj({
        "region":_obj({"id":ID,"trace":_required({"reference":ID,"feature":ID,"component":ID}),
             "category":{"enum":list(MATERIAL_KINDS)},"finish":ID,
             "physical_repeat_m":NUM,"pbr":ENGINEERING_OBJECT,"confidence":NUM,"wear":ID,"patterns":_list(ID),
             "uncertainties":_list(ID),"required_channels":_list({"enum":list(FIDELITY_CHANNELS)},0,3)},
             ["id","trace","category","finish","physical_repeat_m","pbr"]),
        "size":_int(8,128),"layers":_list(FIDELITY_LAYER,0,12)},["region"])),
    "asset-fidelity-profile":_intel_schema("asset-fidelity-profile","Viewing distances, profile budgets, material and runtime review gates.",{
        "sha256":NATIVE_SHA,"profile":{"enum":["engineering","background","standard","hero","frontier"]},
        "viewing":ENGINEERING_OBJECT,"layers":_list(ID,2,5),"geometry":ENGINEERING_OBJECT,"materials":ENGINEERING_OBJECT,
        "runtime":ENGINEERING_OBJECT,"review":ENGINEERING_OBJECT}),
    "asset-fidelity-plan":_intel_schema("asset-fidelity-plan","Routed detail plan with integrity references to the source brief, parameters and calibration.",{
        "sha256":NATIVE_SHA,"id":ID,"profile":ENGINEERING_OBJECT,"requirements":_list(ENGINEERING_OBJECT,0,96),
        "components":_list(ENGINEERING_OBJECT,0,32),"blockers":_list(ID),"brief_sha256":NATIVE_SHA,
        "reference_sha256":NATIVE_SHA,"parts_sha256":NATIVE_SHA,"scope":ID}),
    "asset-fidelity-build":_intel_schema("asset-fidelity-build","Offline assembly and physical region-map receipts.",{
        "sha256":NATIVE_SHA,"id":ID,"profile":ENGINEERING_OBJECT,"plan_sha256":NATIVE_SHA,"regions":_map(ENGINEERING_OBJECT),
        "asset":{"type":["object","null"]},"status":{"enum":["blocked","needs-repair","constructed-offline"]},"blockers":_list(ID)}),
    "asset-fidelity-inspection":_intel_schema("asset-fidelity-inspection","Separate measured fidelity and pending artistic review.",{
        "sha256":NATIVE_SHA,"id":ID,"status":{"enum":["blocked","technical-review-ready"]},
        "asset_sha256":{"type":["string","null"]},"geometry":_list(ENGINEERING_OBJECT),"materials":ENGINEERING_OBJECT,
        "runtime":_list(ENGINEERING_OBJECT),"measurements":_list(ENGINEERING_OBJECT),"pillars":ENGINEERING_OBJECT,
        "artistic":ENGINEERING_OBJECT,"issues":_list(ID)}),
})


GAMEPLAY_BOX=_required({"min":VEC3,"max":VEC3})
GAMEPLAY_OBJECT=_obj({"id":ID,"kind":{"enum":list(OBJECT_TYPES)},"position":VEC3,"focus":VEC3,
    "range":NUM,"mass_kg":NUM,"friction":NUM,"collider":GAMEPLAY_BOX,"sensor":GAMEPLAY_BOX,
    "motion":_required({"delta_m":VEC3,"speed_mps":NUM}),"drives":ID,"remote_only":{"type":"boolean"},
    "once":{"type":"boolean"},"consume":{"type":"boolean"},"item":ID,"requires_item":ID,"requires_mission":ID,
    "mission":ID,"audio":ID,"animation":ID,"event":ID,"durability":_int(1,10000),"interaction_damage":_int(1,10000)},
    ["id","kind","position"])
SCHEMAS.update({
    "gameplay-scene":_s("gameplay-scene","Versioned gameplay world source with physical and functional asset bindings.",_obj({
        "schema":{"const":"aaa-foundry/gameplay-scene/1"},"id":ID,"revision":_int(1,10000),"grid":_list(ID,3,32),"spawn":VEC3,
        "camera_yaw":NUM,"base":ENGINEERING_OBJECT,"fixtures":_list(_required({"id":ID,**GAMEPLAY_BOX['properties']}),0,64),
        "objects":_list(GAMEPLAY_OBJECT,1,48),"input_map":ENGINEERING_OBJECT,"hud":_list(ENGINEERING_OBJECT,0,16),
        "slots":_list(ID,0,8),"items":_map(_obj({"stack":_int(1,99),"slot":ID},["stack"])),
        "missions":_list(_obj({"id":ID,"label":ID,"requires":_list(ID,0,16),"reward":ID,
            "checkpoint":{"type":"boolean"}},["id","label"]),1,16),
        "npc":_obj({"patrol":_list(VEC2,2,12),"speed":NUM,"sight":NUM,"hearing":NUM,
                   "period_ticks":_int(60,3600),"rest_ticks":_int(0,3599)},["patrol"]),
        "budget":_obj({"colliders":_int(1,200)},["colliders"])},
        ["schema","id","grid","spawn","objects","missions","input_map"])),
    "compiled-gameplay-scene":_intel_schema("compiled-gameplay-scene","Normalized scene and collision/navigation data for shared runtime.",{
        "sha256":NATIVE_SHA,"scene":ENGINEERING_OBJECT,"scope":ID}),
    "gameplay-checkpoint":_s("gameplay-checkpoint","Portable scene revision and deterministic checkpoint state.",_required({
        "schema":{"const":"aaa-foundry/gameplay-checkpoint/1"},"scene":ID,"revision":_int(1,10000),
        "state":_required({"tick":_int(0,20_000_000),"player":ENGINEERING_OBJECT,"crouch":{"type":"boolean"},
            "camera":ENGINEERING_OBJECT,"view":{"enum":["first","third"]},"held":ENGINEERING_OBJECT,
            "inventory":_map(_int(0,99)),"equipment":_map(ID),"completed":_list(ID,0,16),
            "checkpoint":{"type":["string","null"]},"objects":_map(ENGINEERING_OBJECT),"npc":{"type":["object","null"]}})})),
    "functional-asset":_intel_schema("functional-asset","Audited visual component, sockets and separate gameplay behavior.",{
        "sha256":NATIVE_SHA,"id":ID,"visual":ENGINEERING_OBJECT,"physics":ENGINEERING_OBJECT,
        "behavior":ENGINEERING_OBJECT,"events":_map(ID),"persistence":{"enum":["checkpoint","transient"]},
        "budget":ENGINEERING_OBJECT}),
    "gameplay-inspection":_intel_schema("gameplay-inspection","Executable gameplay quality gate with separate experiential evidence.",{
        "sha256":NATIVE_SHA,"status":{"enum":["repair-required","technical-review-ready"]},
        "checks":_map({"type":"boolean"}),"missing":_list(ID),"runtime":ID,"experience":ID}),
})


CHARACTER_OBSERVATION=_obj({
    "reference":ID,"view":{"type":["string","null"]},"category":ID,
    "basis":{"enum":["image_measurement","model_observation","design_assumption","unknown"]},
    "visibility":{"enum":["visible","partial","occluded"]},"feature":ID,"description":ID,
    "confidence":{"type":"number","minimum":0,"maximum":1},
    "length_px":{"type":"number","minimum":0},"length_m":{"type":"number","minimum":0},
    "assumed_length_m":{"type":"number","minimum":0},"calibration_source":ID,
},["reference","view","category","basis","visibility","feature","description","confidence"])

SCHEMAS.update({
    "organic-cage":_s("organic-cage","Authored or parameterized closed organic polygon cage.",_obj({
        "positions":_list(VEC3,4,4096),"faces":_list(_list(_int(0,4095),3,8),4,4096),
        "face_regions":_list(ID,4,4096),"landmark_paths":_map(_list(_int(0,4095),2,128)),
    },["positions","faces"])),
    "character-reference":_intel_schema("character-reference","Character observations reconciled with view and rights metadata.",{
        **INTEL_SIGNATURE,"observations":_list(CHARACTER_OBSERVATION,0,128),
        "multiview":ENGINEERING_OBJECT,"uncertainties":_list(ID,0,80),"scope":ID,
    }),
    "character-inspection":_intel_schema("character-inspection","Character quality evidence separated from artistic acceptance.",{
        "sha256":NATIVE_SHA,"status":{"enum":["repair-required","technical-review-ready"]},
        "pillars":_map({"enum":["missing","review","verified"]}),"six_pillar_summary":_map(ID),
        "blocking":_list(ID),"artistic_acceptance":{"const":"pending"},"scope":ID,
    }),
    "character-stage7-job":_s("character-stage7-job","Two ordered character builds and their shared material definitions.",_required({
        "character":ENGINEERING_OBJECT,"companion":ENGINEERING_OBJECT,
        "materials":_required({"regions":_list(ENGINEERING_OBJECT,2,16)}),
    })),
    "character-motion-report":_s("character-motion-report","Retargeted clip, contact evidence and separate provenance.",_required({
        "clip":ENGINEERING_OBJECT,"baseline_root_delta_m":VEC3,"contacts":_list(ENGINEERING_OBJECT,0,12),
        "metrics":ENGINEERING_OBJECT,"origin":{"enum":["procedural","authored","reconstructed"]},"scope":ID,
    })),
})


def get_schema(name):
    base, _, frag = name.partition("#")
    if base not in SCHEMAS:
        raise OpError("E_SCHEMA_NAME", f"unknown schema {base!r}", "use one of " + ", ".join(sorted(SCHEMAS)))
    root = SCHEMAS[base]
    return root, (_resolve(root, "#" + frag) if frag else root)


def validate(name, data):
    root, sch = get_schema(name)
    errs = []
    tag = data.get("schema") if isinstance(data, dict) else None
    if isinstance(tag, str) and tag.startswith("aaa-foundry/" + name.partition("#")[0] + "/") and tag != root["$id"]:
        errs.append({"path": "/schema", "code": "E_SCHEMA_VERSION", "message": f"data is {tag}, schema is {root['$id']}"})
    errs = validate_against(sch, data, root, "", errs)
    hints = {"E_SCHEMA_REQUIRED": "add the field", "E_SCHEMA_UNKNOWN": "remove or rename the field (see the schema's properties)",
             "E_SCHEMA_TYPE": "change the value type", "E_SCHEMA_RANGE": "bring the value into range", "E_SCHEMA_ENUM": "use an allowed value",
             "E_SCHEMA_VERSION": "migrate the data with the schema's x-migrations entry"}
    for x in errs:
        x["hint"] = hints.get(x["code"], "see the schema")
    return {"schema": root["$id"], "version": root["x-foundry-version"], "valid": not errs, "errors": errs[:50], "error_count": len(errs)}


def write_files(out_dir=SCHEMA_DIR):
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for name, s in sorted(SCHEMAS.items()):
        p = out_dir / f"{name}.schema.json"
        p.write_text(json.dumps(s, indent=1, sort_keys=False) + "\n", encoding="utf-8")
        written.append(p.name)
    (out_dir / "index.json").write_text(json.dumps({n: {"id": s["$id"], "version": s["x-foundry-version"], "file": f"{n}.schema.json"}
                                                    for n, s in sorted(SCHEMAS.items())}, indent=1) + "\n", encoding="utf-8")
    return written


def files_in_sync(out_dir=SCHEMA_DIR):
    stale = []
    for name, s in SCHEMAS.items():
        p = out_dir / f"{name}.schema.json"
        if not p.is_file() or json.loads(p.read_text(encoding="utf-8")) != json.loads(json.dumps(s)):
            stale.append(name)
    return stale


@op("schema.validate", "X", "Validate department data against a versioned Foundry JSON schema (material, skeleton, character, animation_clip, animation_graph, character_controller, state_machine, blend_space, heightfield, biomes, road_network, world_chunks, navigation, traffic, vehicle, entities, mission_graph, input_map, save_state, hud_layout; '#/$defs/<name>' selects a sub-schema) with path-addressed errors, repair hints and major-version checks.",
    params={"name": {"type": "string", "doc": "schema name, optionally with #/$defs/<def>"}, "data": {"type": "any"}},
    returns={"type": "object", "doc": "{schema, version, valid, errors: [{path, code, message, hint}], error_count}"},
    failure_modes=[{"code": "E_SCHEMA_NAME", "when": "unknown schema", "hint": "use schema.catalog"}])
def schema_validate(name, data):
    return validate(name, data)


@op("schema.catalog", "X", "List the versioned department schemas with ids, versions, defs and the generated file paths (and whether the files are in sync with the source definitions).",
    params={}, returns={"type": "object", "doc": "{schemas: {name: {id, version, defs, file}}, stale_files}"})
def schema_catalog():
    return {"schemas": {n: {"id": s["$id"], "version": s["x-foundry-version"], "defs": sorted(s.get("$defs", {})),
                            "file": f"foundry/schemas/departments/{n}.schema.json"} for n, s in sorted(SCHEMAS.items())},
            "stale_files": files_in_sync()}
