"""Rebuild every V1 rainy-alley asset from its generator and compare with the published V1 numbers.

The V1 benchmark table (README at commit 7401cac) records per-asset triangle counts and factory
wall times. This tool reruns the headless Blender factory for each asset into an isolated
staging folder, never touching V1 outputs, and reports whether geometry reproduces exactly and
how wall time compares.

    python -m foundry.benchmarks.v1_asset_rebuild --out benchmarks/v2/v1_baseline_repro/asset_rebuild.json
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import time
from typing import Any

from foundry.core.hardware_probe import probe_environment
from foundry.core.redact import redact_paths

REPO_ROOT = Path(__file__).resolve().parents[2]
V1_ROOT = REPO_ROOT / "workspace" / "rainy_alley"
BASELINE_PATH = REPO_ROOT / "benchmarks" / "v2" / "v1_baseline_repro" / "v1_published_asset_baseline.json"


def rebuild(staging: Path, only: list[str] | None = None) -> dict[str, Any]:
    hw = probe_environment()
    blender = hw["engines"]["blender"]["executable"]
    if not blender:
        raise RuntimeError("Blender was not detected; run `python -m foundry probe`.")
    baseline = json.loads(BASELINE_PATH.read_text(encoding="utf-8"))
    manifest = json.loads((V1_ROOT / "scene_manifest_webgl.json").read_text(encoding="utf-8"))
    by_id = {a["id"]: a for a in manifest["assets"]}
    factory = REPO_ROOT / "skills" / "aaa-game-director" / "scripts" / "blender_factory.py"

    results: list[dict[str, Any]] = []
    for ref in baseline["assets"]:
        asset_id = ref["id"]
        if only and asset_id not in only:
            continue
        asset = by_id[asset_id]
        out = staging / asset_id / f"{asset_id}.glb"
        out.parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            blender, "--background", "--python-exit-code", "1", "--python", str(factory), "--",
            "--script", str(V1_ROOT / asset["generator_script"]), "--out", str(out),
            "--asset-name", asset_id, "--lods", "3", "--collision", "convex",
            "--tri-budget", str(asset["poly_budget"]),
            "--dimensions", *[str(v) for v in asset["dimensions_m"]],
            "--tex-res", ref["tex_res"],
        ]
        t0 = time.perf_counter()
        proc = subprocess.run(cmd, cwd=str(REPO_ROOT), capture_output=True, text=True)
        wall = round(time.perf_counter() - t0, 2)
        summary = None
        for line in proc.stdout.splitlines():
            if line.startswith("[FACTORY_OK]"):
                summary = json.loads(line.split(" ", 1)[1])
        rec: dict[str, Any] = {
            "id": asset_id,
            "tex_res": ref["tex_res"],
            "exit_code": proc.returncode,
            "process_wall_s": wall,
            "command": " ".join(cmd),
        }
        if summary is None:
            rec["status"] = "failed"
            rec["stderr_tail"] = (proc.stderr or proc.stdout)[-1500:]
        else:
            tris = [summary["triangles"].get(f"LOD{i}") for i in range(3)]
            rec.update({
                "status": "built",
                "triangles_lod0_lod1_lod2": tris,
                "v1_triangles_lod0_lod1_lod2": ref["triangles"],
                "triangles_match_v1": tris == ref["triangles"],
                "dimensions_m": summary["dimensions_m"],
                "factory_seconds": summary["seconds"],
                "v1_factory_seconds": ref["glb_seconds"],
                "collision_triangles": summary["collision_triangles"],
            })
        results.append(rec)
        print(f"[REBUILD] {asset_id}: {rec['status']} {rec.get('triangles_lod0_lod1_lod2')} "
              f"match={rec.get('triangles_match_v1')} {rec.get('factory_seconds')}s", flush=True)

    built = [r for r in results if r["status"] == "built"]
    return {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "baseline_source": baseline["source"],
        "hardware": {"cpu": hw["cpu"]["model"], "gpus": [g["name"] for g in hw["gpus"]],
                     "blender": hw["engines"]["blender"]["version"]},
        "staging_dir": str(staging),
        "assets_attempted": len(results),
        "assets_built": len(built),
        "assets_failed": [r["id"] for r in results if r["status"] != "built"],
        "geometry_reproduced_exactly": [r["id"] for r in built if r["triangles_match_v1"]],
        "geometry_differs": [r["id"] for r in built if not r["triangles_match_v1"]],
        "total_factory_seconds": round(sum(r["factory_seconds"] for r in built), 2),
        "v1_total_factory_seconds_same_assets": round(sum(r["v1_factory_seconds"] for r in built), 2),
        "notes": "PBR textures come from the local .cache/ Poly Haven cache; a clean machine downloads them first.",
        "assets": results,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--staging", type=Path, default=REPO_ROOT / "workspace" / "phase1_v1_repro" / "asset_rebuild")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--only", nargs="*")
    args = parser.parse_args()
    report = rebuild(args.staging.resolve(), args.only)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(redact_paths(report), indent=2) + "\n", encoding="utf-8")
    print("[V1_ASSET_REBUILD_DONE]", json.dumps({k: report[k] for k in (
        "assets_built", "assets_failed", "geometry_reproduced_exactly", "geometry_differs",
        "total_factory_seconds", "v1_total_factory_seconds_same_assets")}))
    return 0 if not report["assets_failed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
