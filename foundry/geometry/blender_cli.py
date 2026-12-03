"""System-Python wrappers that locate Blender with the hardware probe and run the Phase 2A tools."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys

from foundry.core.hardware_probe import probe_environment
from foundry.core.schema_validator import SchemaValidationError, assert_valid_schema

REPO = Path(__file__).resolve().parents[2]
TOOLS = REPO / "foundry" / "geometry" / "blender_tools.py"


def _blender() -> str:
    exe = probe_environment()["engines"]["blender"]["executable"]
    if not exe:
        print("[BLENDER_MISSING] Blender 4.2 or newer is required; run `python -m foundry probe`.", file=sys.stderr)
        raise SystemExit(3)
    return exe


def _run(args: list[str]) -> int:
    proc = subprocess.run([_blender(), "--background", "--factory-startup", "--python", str(TOOLS), "--", *args],
                          cwd=str(REPO), capture_output=True, text=True)
    for line in proc.stdout.splitlines():
        if line.startswith("[") and any(tag in line for tag in ("_OK]", "_FAILED]", "_REJECTED]", "_DONE]", "_ERROR]")):
            print(line)
    if proc.returncode not in (0, 1, 2):
        print((proc.stdout + proc.stderr)[-2000:], file=sys.stderr)
    return proc.returncode


def brake_main() -> int:
    ap = argparse.ArgumentParser(description="Build and validate a parametric cross-drilled brake disc and hat.")
    ap.add_argument("--params", type=Path, help="JSON matching foundry/schemas/brake_params.schema.json (defaults if omitted)")
    ap.add_argument("--out", required=True, type=Path)
    a = ap.parse_args()
    if a.params:
        try:
            assert_valid_schema(json.loads(a.params.read_text(encoding="utf-8")), REPO / "foundry" / "schemas" / "brake_params.schema.json")
        except SchemaValidationError as exc:
            print(f"[BRAKE_REJECTED] {exc}")
            return 2
    args = ["brake", "--out", str(a.out.resolve())] + (["--params", str(a.params.resolve())] if a.params else [])
    return _run(args)


def validate_main() -> int:
    ap = argparse.ArgumentParser(description="Validate every mesh in a GLB, FBX or OBJ file with Foundry rule profiles.")
    ap.add_argument("--input", required=True, type=Path)
    ap.add_argument("--profile", required=True)
    ap.add_argument("--profiles", help="JSON map of object name -> profile")
    ap.add_argument("--out", required=True, type=Path)
    a = ap.parse_args()
    args = ["validate", "--input", str(a.input.resolve()), "--profile", a.profile, "--out", str(a.out.resolve())]
    if a.profiles:
        args += ["--profiles", a.profiles]
    return _run(args)


def retopo_main() -> int:
    ap = argparse.ArgumentParser(description="Quad-retopologize one object in a .blend, build LODs, validate and measure deviation.")
    ap.add_argument("--input", required=True, type=Path)
    ap.add_argument("--object", required=True)
    ap.add_argument("--target-faces", required=True, type=int)
    ap.add_argument("--profile", default="class_a_shell_cut")
    ap.add_argument("--lod-ratios", type=float, nargs="*", default=[0.5, 0.25])
    ap.add_argument("--reference-profile", type=Path)
    ap.add_argument("--out", required=True, type=Path)
    a = ap.parse_args()
    args = ["retopo", "--input", str(a.input.resolve()), "--object", a.object, "--target-faces", str(a.target_faces),
            "--profile", a.profile, "--out", str(a.out.resolve()), "--lod-ratios", *[str(r) for r in a.lod_ratios]]
    if a.reference_profile:
        args += ["--reference-profile", str(a.reference_profile.resolve())]
    return _run(args)
