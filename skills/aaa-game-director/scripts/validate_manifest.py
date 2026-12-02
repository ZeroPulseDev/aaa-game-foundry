"""Validate the bundled manifest contract with Python's standard library."""

import argparse
import json
import math
from pathlib import Path
import re
import sys


SCHEMA = Path(__file__).resolve().parents[1] / "references" / "manifest-schema.json"
CATEGORY_CAPS = {"prop": 12000, "modular_tile": 24000,
                 "hero_vehicle": 90000, "hero_character": 120000}
RESERVED_NAMES = {"con", "prn", "aux", "nul"} | {
    f"{prefix}{index}" for prefix in ("com", "lpt") for index in range(1, 10)
}


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key {key!r}")
        result[key] = value
    return result


def invalid_constant(value):
    raise ValueError(f"{value} is outside the JSON number format")


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"),
                      object_pairs_hook=unique_object, parse_constant=invalid_constant)


def schema_errors(value, rule, schema, path="$"):
    """Apply the keywords used by manifest-schema.json, including local references."""
    if "$ref" in rule:
        referenced = schema
        for key in rule["$ref"][2:].split("/"):
            referenced = referenced[key]
        yield from schema_errors(value, referenced, schema, path)
    types = {
        "object": lambda item: isinstance(item, dict),
        "array": lambda item: isinstance(item, list),
        "string": lambda item: isinstance(item, str),
        "number": lambda item: type(item) is int or (type(item) is float and math.isfinite(item)),
        "integer": lambda item: type(item) is int or (
            type(item) is float and math.isfinite(item) and item.is_integer()
        ),
    }
    expected = rule.get("type")
    if expected is not None and not types[expected](value):
        yield f"{path}: expected {expected}"
        return
    if "enum" in rule and value not in rule["enum"]:
        yield f"{path}: expected one of {rule['enum']}"
    if isinstance(value, dict):
        for key in rule.get("required", ()):
            if key not in value:
                yield f"{path}.{key}: required"
        properties = rule.get("properties", {})
        for key, item in value.items():
            if key in properties:
                yield from schema_errors(item, properties[key], schema, f"{path}.{key}")
            elif rule.get("additionalProperties") is False:
                yield f"{path}.{key}: unknown field"
    if isinstance(value, list):
        if not rule.get("minItems", 0) <= len(value) <= rule.get("maxItems", len(value)):
            yield f"{path}: expected {rule.get('minItems', 0)}–{rule.get('maxItems', len(value))} items"
        if rule.get("uniqueItems") and len({json.dumps(item, sort_keys=True) for item in value}) != len(value):
            yield f"{path}: expected unique items"
        if "items" in rule:
            for index, item in enumerate(value):
                yield from schema_errors(item, rule["items"], schema, f"{path}[{index}]")
    if isinstance(value, str):
        if not rule.get("minLength", 0) <= len(value) <= rule.get("maxLength", len(value)):
            yield f"{path}: string length outside permitted bounds"
        if "pattern" in rule and re.fullmatch(rule["pattern"], value) is None:
            yield f"{path}: expected pattern {rule['pattern']}"
    if type(value) in (int, float):
        if "minimum" in rule and value < rule["minimum"]:
            yield f"{path}: minimum is {rule['minimum']}"
        if "maximum" in rule and value > rule["maximum"]:
            yield f"{path}: maximum is {rule['maximum']}"


def load_manifest(path, check_generators=False):
    data = read_json(path)
    schema = read_json(SCHEMA)
    errors = list(schema_errors(data, schema, schema))
    if errors:
        raise ValueError("\n".join(errors))

    workspace = Path(path).resolve().parent
    known = set()
    if data["project_name"] in RESERVED_NAMES:
        errors.append("$.project_name: use a portable project name")
    for index, asset in enumerate(data["assets"]):
        asset_id = asset["id"]
        prefix = f"$.assets[{index}]"
        if asset_id in known or asset_id in RESERVED_NAMES:
            errors.append(f"{prefix}.id: use a unique, portable asset ID, got {asset_id!r}")
        known.add(asset_id)
        cap = CATEGORY_CAPS[asset["category"]]
        if asset["poly_budget"] > cap:
            errors.append(f"{prefix}.poly_budget: {asset['category']} permits at most {cap} triangles")
        asset["poly_budget"] = int(asset["poly_budget"])
        if check_generators:
            generator = (workspace / asset["generator_script"]).resolve()
            if not generator.is_relative_to(workspace) or not generator.is_file():
                errors.append(f"{prefix}.generator_script: expected a file inside {workspace}")
    for index, placement in enumerate(data["placements"]):
        if placement["asset_id"] not in known:
            errors.append(f"$.placements[{index}].asset_id: unknown asset {placement['asset_id']!r}")
    colors = data["art_direction"]["color_palette"]
    if len(set(map(str.lower, colors))) != len(colors):
        errors.append("$.art_direction.color_palette: expected visually distinct hex values")
    loop = data["gameplay_loop"]
    if len(loop["summary"].strip()) < 12:
        errors.append("$.gameplay_loop.summary: describe the interaction in at least 12 characters")
    labels = set()
    for index, stage in enumerate(loop["checkpoints"]):
        label = stage["label"].strip().casefold()
        if not label or label in labels:
            errors.append(f"$.gameplay_loop.checkpoints[{index}].label: expected a unique nonblank label")
        labels.add(label)
    vfx_emitters = data.get("vfx_emitters", [])
    if vfx_emitters:
        vfx_types = {emitter["type"] for emitter in vfx_emitters}
        if len(vfx_types) > 4:
            errors.append("$.vfx_emitters: at most 4 simultaneous environmental emitter types per block")
    if errors:
        raise ValueError("\n".join(errors))
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", nargs="?", type=Path, default=Path("workspace/scene_manifest.json"))
    parser.add_argument("--check-generators", action="store_true")
    args = parser.parse_args()
    try:
        data = load_manifest(args.manifest, args.check_generators)
    except (OSError, ValueError, RecursionError) as error:
        parser.exit(1, f"[MANIFEST_ERROR] {error}\n")
    summary = {"project": data["project_name"], "target": data["target_engine"],
               "assets": len(data["assets"]), "placements": len(data["placements"])}
    print("[MANIFEST_OK]", json.dumps(summary, sort_keys=True), flush=True)


if __name__ == "__main__":
    sys.exit(main())
