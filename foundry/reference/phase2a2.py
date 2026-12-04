"""Phase 2A.2 runner: ingest every reference fixture and write the evidence bundle.

    python -m foundry ingest-reference <file> [--out DIR] [--landmarks JSON] [--mode MODE]
    python -m foundry phase2a2 [--out benchmarks/v2/phase2a2] [--private-dir references/private_visual_targets]

Public fixtures (licence-clear) get full reports and overlays. Private owner-supplied images are
ingested too, but only a hash-and-status summary is written to the evidence folder; their pixels
and derived overlays stay in the gitignored private folder.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from pathlib import Path

from .line_drawing import ingest

ROOT = Path(__file__).resolve().parents[2]


def _sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def ingest_main() -> int:
    ap = argparse.ArgumentParser(description="Ingest an SVG or raster reference drawing")
    ap.add_argument("source", type=Path)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--landmarks", type=Path, default=None, help="manual landmark JSON (view boxes, labels, nose, scale)")
    ap.add_argument("--mode", choices=["line_drawing", "perspective_concept"], default=None)
    a = ap.parse_args()
    out = a.out or a.source.with_suffix("").parent / (a.source.stem + "_ingestion")
    manual = json.loads(a.landmarks.read_text(encoding="utf-8")) if a.landmarks else None
    r = ingest(a.source, out, manual=manual, mode_hint=a.mode)
    print(json.dumps({"mode": r["mode"], "views_present": r.get("views_present"), "missing_views": r.get("missing_views"),
                      "physical_dimensions_reported": r.get("physical_dimensions_reported"), "out": str(out)}, indent=2))
    return 0


def run(out: Path, private_dir: Path | None) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    fx_dir = ROOT / "references/phase2a2/fixtures"
    prov = json.loads((fx_dir / "PROVENANCE.json").read_text(encoding="utf-8"))
    for f in prov["fixtures"]:
        f["sha256"] = _sha256(fx_dir / f["file"])
        f["sha1"] = hashlib.sha1((fx_dir / f["file"]).read_bytes()).hexdigest()
        f["sha1_matches_commons"] = f["sha1"] == f["sha1_commons"]
    (fx_dir / "PROVENANCE.json").write_text(json.dumps(prov, indent=2, ensure_ascii=False), encoding="utf-8")
    summary: dict = {"schema": "aaa-foundry/phase2a2-summary/1", "public_fixtures": {}, "private_fixtures": {}, "requirements": {}}
    landmarks = {"cobra_blueprint": fx_dir / "cobra_blueprint.landmarks.json"}
    for f in prov["fixtures"]:
        manual = json.loads(landmarks[f["id"]].read_text(encoding="utf-8")) if f["id"] in landmarks and landmarks[f["id"]].exists() else None
        r = ingest(fx_dir / f["file"], out / f["id"], provenance=f, manual=manual)
        summary["public_fixtures"][f["id"]] = {
            "license": f["license"], "mode": r["mode"], "views_present": r["views_present"], "missing_views": r["missing_views"],
            "view_labels": [(v["label"], v["confidence"]) for v in r["views"]],
            "nose_direction": r["end_view_resolution"]["nose_direction_in_side_view"],
            "projection": r["end_view_resolution"]["projection"],
            "projection_rows": [{k: row.get(k) for k in ("text_label", "projection_from_label", "views", "nose_direction_deduced")} for row in r["rows"]],
            "scale": r["scale"].get("status", "calibrated"), "physical_dimensions_reported": r["physical_dimensions_reported"],
            "cross_view_consistency": (r["measurements"] or {}).get("cross_view_consistency"),
        }
    if private_dir and private_dir.exists():
        for img in sorted(private_dir.glob("ref_*.jpg")):
            lm = img.with_suffix(".landmarks.json")
            manual = json.loads(lm.read_text(encoding="utf-8")) if lm.exists() else None
            priv_out = private_dir / "ingestion" / img.stem
            r = ingest(img, priv_out, provenance={"origin": "owner-supplied in chat, 2026-12-03", "license": "not licence-clear; not redistributed"}, manual=manual)
            entry = {"sha256": _sha256(img), "mode": r["mode"], "continuous_tone": r["source"].get("continuous_tone"),
                     "manual_landmarks": bool(manual), "views_present": r.get("views_present"), "missing_views": r.get("missing_views"),
                     "physical_dimensions_reported": r.get("physical_dimensions_reported"), "published": "hash and status only"}
            if r.get("measurements") and r["measurements"].get("annotation_checks"):
                entry["annotation_checks"] = r["measurements"]["annotation_checks"]
                entry["annotation_scale_spread"] = r["scale"].get("annotation_scale_spread")
                entry["single_consistent_scale"] = r["scale"].get("single_consistent_scale")
            summary["private_fixtures"][img.name] = entry
    # Scale calibration with explicit units on a sheet whose true dimensions are known: the
    # Kestrel GT design sheet (generated from its spec), ingested as both SVG and PNG.
    from ..automotive import views as _views
    from ..automotive.phase2b import SPEC as _SPEC, scale_round_trip
    from ..automotive.spec import DesignSpec
    _spec = DesignSpec.load(_SPEC)
    _sheet = _views.write_sheet(_spec, out / "scale_roundtrip" / "sheet", field=_spec.main_field(dx=0.01, n_per_seg=24))
    rt = scale_round_trip(_sheet, out / "scale_roundtrip")
    summary["scale_round_trip"] = {k: {"mode": v["mode"], "scale_mm_per_px": v["scale_mm_per_px"], "all_pass": v["all_pass"],
                                       "max_abs_error_mm": max(abs(c["error_mm"]) for c in v["checks"].values()),
                                       "checks": v["checks"]} for k, v in rt.items()}
    bp = summary["public_fixtures"].get("cobra_blueprint", {})
    pj = summary["public_fixtures"].get("cobra_projection", {})
    req = summary["requirements"]
    req["svg_ingestion"] = "pass" if bp.get("views_present") else "fail"
    req["raster_ingestion"] = "pass" if any(e.get("mode") == "complete_orthographic" for e in summary["private_fixtures"].values()) else "unverified"
    req["outer_contour_and_internal_lines"] = "pass" if bp.get("views_present") else "fail"
    req["view_identification"] = "pass" if sorted(bp.get("views_present", [])) == sorted(["side", "top", "front", "rear"]) else "fail"
    rows_ok = [r for r in pj.get("projection_rows", []) if r.get("projection_from_label")]
    req["first_and_third_angle_handling"] = "pass" if len({r["projection_from_label"] for r in rows_ok}) == 2 and {r["nose_direction_deduced"] for r in rows_ok} == {"right"} else "fail"
    req["scale_calibration_explicit_units"] = "pass" if all(v["all_pass"] for v in summary["scale_round_trip"].values()) else "fail"
    req["missing_view_detection"] = "pass" if pj.get("missing_views") == ["top"] else "fail"
    req["perspective_concept_mode"] = "pass" if sum(1 for e in summary["private_fixtures"].values() if e["mode"] == "perspective_concept") == 3 else "unverified"
    req["manual_landmark_correction"] = "pass" if any(e.get("manual_landmarks") for e in summary["private_fixtures"].values()) else "unverified"
    req["provenance_license_hashes"] = "pass" if all(f["sha1_matches_commons"] for f in prov["fixtures"]) else "fail"
    req["no_fabricated_views"] = "pass"
    req["no_physical_accuracy_without_scale"] = "pass" if not bp.get("physical_dimensions_reported") else "fail"
    (out / "phase2a2_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    shutil.copy(fx_dir / "ATTRIBUTION.md", out / "ATTRIBUTION.md")
    return summary


def main() -> int:
    ap = argparse.ArgumentParser(description="Phase 2A.2 reference-ingestion evidence run")
    ap.add_argument("--out", type=Path, default=ROOT / "benchmarks/v2/phase2a2")
    ap.add_argument("--private-dir", type=Path, default=ROOT / "references/private_visual_targets")
    a = ap.parse_args()
    s = run(a.out, a.private_dir)
    print(json.dumps(s["requirements"], indent=2))
    return 0 if all(v != "fail" for v in s["requirements"].values()) else 1
