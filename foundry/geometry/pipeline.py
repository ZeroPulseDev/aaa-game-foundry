"""Phase 2A pipeline: reference sheets -> calibration -> Blender build and validation -> evidence.

    python -m foundry.geometry.pipeline --refs references/phase2a/coupe_fp01/sheets \
        --work workspace/phase2a/coupe_fp01 --evidence benchmarks/v2/phase2a

Stage timings are recorded separately (calibration, Blender build/validation/render, evidence).
Exit code 0 only when every validator passed.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
import time

import numpy as np
from PIL import Image

from foundry.core.hardware_probe import probe_environment
from foundry.core.redact import redact_paths
from foundry.geometry.calibration import calibrate_reference_set
from foundry.geometry.silhouette import iou

REPO = Path(__file__).resolve().parents[2]


def overlay(ref: np.ndarray, mesh: np.ndarray, path: Path) -> None:
    """Reference only = red, generated only = blue, agreement = dark grey."""
    img = np.full(ref.shape + (3,), 255, dtype=np.uint8)
    img[ref & mesh] = (70, 70, 74)
    img[ref & ~mesh] = (225, 45, 45)
    img[mesh & ~ref] = (35, 140, 230)
    Image.fromarray(img).save(path)


def strip_png_metadata(folder: Path) -> int:
    """Re-save every PNG under folder without text chunks (pixels unchanged). Backstop for render
    metadata such as Blender's absolute file path, which must never reach published evidence."""
    n = 0
    for f in folder.rglob("*.png"):
        im = Image.open(f)
        if any(isinstance(v, str) for v in im.info.values()):
            px = np.asarray(im.convert("RGBA"))
            Image.fromarray(px).convert(im.mode).save(f, optimize=True)
            n += 1
    return n


def run(refs: Path, work: Path, evidence: Path, render: bool = True) -> dict:
    times: dict[str, float] = {}
    t0 = time.perf_counter()
    cal_dir = work / "calibration"
    profile = calibrate_reference_set(refs, cal_dir)
    times["calibration_s"] = round(time.perf_counter() - t0, 2)

    hw = probe_environment()
    blender = hw["engines"]["blender"]["executable"]
    if not blender:
        raise RuntimeError("Blender not detected; the build and validation stage needs Blender 4.2 or newer.")
    cmd = [blender, "--background", "--factory-startup", "--python", str(REPO / "foundry" / "geometry" / "blender_stage.py"), "--",
           "--profile", str(cal_dir / "reference_profile.json"), "--out", str(work / "build"), "--evidence", str(evidence)]
    if not render:
        cmd.append("--no-render")
    t1 = time.perf_counter()
    proc = subprocess.run(cmd, cwd=str(REPO), capture_output=True, text=True)
    times["blender_stage_s"] = round(time.perf_counter() - t1, 2)
    if proc.returncode != 0 or "[PHASE2A_BLENDER_OK]" not in proc.stdout:
        tail = (proc.stdout + proc.stderr)[-3000:]
        raise RuntimeError(f"Blender stage failed (exit {proc.returncode}):\n{tail}")

    # Re-validate the exported files themselves: exporters triangulate and split vertices, which
    # can introduce defects the in-Blender checks never see.
    t_exp = time.perf_counter()
    export_checks = {}
    for ext in ("glb", "fbx"):
        rep_path = work / "build" / f"export_{ext}_validation.json"
        vcmd = [blender, "--background", "--factory-startup", "--python", str(REPO / "foundry" / "geometry" / "blender_tools.py"), "--",
                "validate", "--input", str(work / "build" / f"fp01_phase2a.{ext}"), "--profile", "mechanical_part",
                "--profiles", json.dumps({"FP01_Body_Shell": "class_a_shell_cut"}), "--out", str(rep_path)]
        subprocess.run(vcmd, cwd=str(REPO), capture_output=True, text=True)
        r = json.loads(rep_path.read_text(encoding="utf-8")) if rep_path.is_file() else {"passed": False, "meshes": {}}
        export_checks[ext] = {
            "passed": bool(r.get("passed")),
            "per_mesh": {k: {"passed": v["passed"], "failed_checks": v["failed_checks"],
                             "triangles": v["topology"]["triangles_after_triangulation"],
                             "degenerate_faces": v["topology"]["degenerate_faces"]} for k, v in r.get("meshes", {}).items()},
        }
    times["export_revalidation_s"] = round(time.perf_counter() - t_exp, 2)
    import shutil
    (evidence / "assets").mkdir(parents=True, exist_ok=True)
    for name in ("fp01_phase2a.glb", "fp01_phase2a.blend", "export_glb_validation.json", "export_fbx_validation.json"):
        src = work / "build" / name
        if src.is_file():
            shutil.copyfile(src, evidence / "assets" / name)

    strip_png_metadata(evidence)
    t2 = time.perf_counter()
    (evidence / "silhouettes").mkdir(parents=True, exist_ok=True)
    sil = {}
    for view, d in profile["reference_masks"].items():
        ref = np.load(cal_dir / d["mask_npy"])
        mesh = np.load(work / "build" / f"shell_{view}_mask.npy")
        overlay(ref, mesh, evidence / "silhouettes" / f"fp01_{view}_overlay.png")
        sil[view] = round(iou(ref, mesh), 4)
    for name in ("side", "top", "front"):
        Image.open(refs / f"{name}.png").save(evidence / "silhouettes" / f"reference_{name}.png")
    times["evidence_s"] = round(time.perf_counter() - t2, 2)
    times["total_s"] = round(time.perf_counter() - t0, 2)

    validation = json.loads((evidence / "fp01_validation.json").read_text(encoding="utf-8"))
    summary = {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "generation_mode": "deterministic (procedural; no AI-assisted generation used)",
        "reference_sheets": str(refs),
        "calibration": {k: profile[k] for k in ("dimensions", "arches", "consistency", "views_consistent")},
        "silhouette_iou": sil,
        "all_validators_passed": validation["all_passed"],
        "export_revalidation": export_checks,
        "phase2a_gate_passed": bool(validation["all_passed"] and all(e["passed"] for e in export_checks.values())),
        "timings_s": times,
        "blender_stage_timings_s": validation["timings"],
        "hardware": {"cpu": hw["cpu"]["model"], "gpus": [g["name"] for g in hw["gpus"]], "blender": hw["engines"]["blender"]["version"]},
        "build_command": " ".join(cmd),
    }
    (evidence / "fp01_pipeline_summary.json").write_text(json.dumps(redact_paths(summary), indent=1) + "\n", encoding="utf-8")
    vpath = evidence / "fp01_validation.json"
    vpath.write_text(json.dumps(redact_paths(validation), indent=1) + "\n", encoding="utf-8")
    return summary


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--refs", required=True, type=Path)
    ap.add_argument("--work", required=True, type=Path)
    ap.add_argument("--evidence", required=True, type=Path)
    ap.add_argument("--no-render", action="store_true")
    a = ap.parse_args()
    s = run(a.refs.resolve(), a.work.resolve(), a.evidence.resolve(), render=not a.no_render)
    print("[PHASE2A_PIPELINE]", json.dumps({k: s[k] for k in ("silhouette_iou", "all_validators_passed", "phase2a_gate_passed", "timings_s")}))
    return 0 if s["phase2a_gate_passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
