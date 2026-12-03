"""Reference-Driven Engine Visual QA & Remediation Pipeline.

Compares actual captured game-engine frames (and temporal gameplay frame sequences)
against structured V2 reference specifications (`reference_spec.json`), generates
annotated visual discrepancy comparison sheets, detects fake/prerecorded gameplay,
and outputs targeted remediation directives whenever fidelity checks fail.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def measure_frame(image_path: Path) -> dict[str, Any]:
    """Compute objective luminance, contrast, chromaticity, edge, and reflection metrics on a PNG."""
    from PIL import Image
    import numpy as np

    im = Image.open(image_path).convert("RGB")
    w, h = im.size
    arr = np.asarray(im, dtype=np.float32) / 255.0
    lum = 0.2126 * arr[..., 0] + 0.7152 * arr[..., 1] + 0.0722 * arr[..., 2]

    gx = np.abs(np.diff(lum, axis=1))  # vertical edges / streaks
    gy = np.abs(np.diff(lum, axis=0))  # horizontal edges
    edge_mag = 0.5 * (gx[:-1, :] + gy[:, :-1])

    y_upper = int(h * 0.33)
    y_lower = int(h * 0.62)
    lower_gx = float(np.mean(gx[y_lower:, :]))
    lower_gy = float(np.mean(gy[y_lower:, :]))
    reflection_anisotropy = round(lower_gx / max(1e-6, lower_gy), 4)

    # Center-lower hero subject occupancy zone (third-person character or chase-cam car)
    x0, x1 = int(w * 0.24), int(w * 0.65)
    y0, y1 = int(h * 0.42), int(h * 0.94)
    hero_edge_density = float(np.mean(edge_mag[y0:min(y1, edge_mag.shape[0]), x0:min(x1, edge_mag.shape[1])] > 0.08))
    flank_edge_density = float(np.mean(edge_mag[y0:min(y1, edge_mag.shape[0]), :max(1, int(w * 0.20))] > 0.08))

    r_mean = float(np.mean(arr[..., 0]))
    g_mean = float(np.mean(arr[..., 1]))
    b_mean = float(np.mean(arr[..., 2]))
    blue_dominance = round(b_mean / max(1e-5, 0.5 * (r_mean + g_mean)), 4)

    p05 = float(np.percentile(lum, 5))
    p95 = float(np.percentile(lum, 95))

    return {
        "path": str(image_path),
        "width_px": w,
        "height_px": h,
        "luminance_mean": round(float(np.mean(lum)), 4),
        "luminance_std": round(float(np.std(lum)), 4),
        "luminance_p05": round(p05, 4),
        "luminance_p50": round(float(np.percentile(lum, 50)), 4),
        "luminance_p95": round(p95, 4),
        "contrast_ratio_p95_over_p05": round(p95 / max(0.01, p05), 3),
        "specular_highlight_fraction_gt_085": round(float(np.mean(lum > 0.85)), 5),
        "deep_shadow_fraction_lt_008": round(float(np.mean(lum < 0.08)), 5),
        "channel_means_rgb": [round(r_mean, 4), round(g_mean, 4), round(b_mean, 4)],
        "blue_dominance_ratio": blue_dominance,
        "overall_edge_density_gt_008": round(float(np.mean(edge_mag > 0.08)), 5),
        "mid_band_facade_edge_density": round(float(np.mean(edge_mag[y_upper:y_lower, :] > 0.08)), 5),
        "lower_third_road_lum_std": round(float(np.std(lum[y_lower:, :])), 4),
        "lower_third_vertical_streak_anisotropy": reflection_anisotropy,
        "hero_zone_edge_density": round(hero_edge_density, 5),
        "hero_vs_flank_edge_ratio": round(hero_edge_density / max(1e-4, flank_edge_density), 3),
    }


def measure_temporal_sequence(frame_paths: list[Path]) -> dict[str, Any]:
    """Measure frame-to-frame optical change across an interactive gameplay sequence."""
    from PIL import Image
    import numpy as np

    if len(frame_paths) < 2:
        return {
            "sequence_length": len(frame_paths),
            "mean_frame_delta_rgb_0_255": 0.0,
            "max_frame_delta_rgb_0_255": 0.0,
            "frozen_frame_pairs": 0,
        }
    arrays = [
        np.asarray(Image.open(p).convert("RGB").resize((640, 360)), dtype=np.float32)
        for p in frame_paths
    ]
    deltas = [float(np.mean(np.abs(arrays[i] - arrays[i - 1]))) for i in range(1, len(arrays))]
    frozen = sum(1 for d in deltas if d < 0.05)
    return {
        "sequence_length": len(frame_paths),
        "mean_frame_delta_rgb_0_255": round(float(np.mean(deltas)), 3),
        "max_frame_delta_rgb_0_255": round(float(max(deltas)), 3),
        "frozen_frame_pairs": frozen,
    }


def render_comparison_sheet(
    reference_frame_path: Path,
    engine_frame_path: Path,
    out_path: Path,
    *,
    title: str,
    checks: list[dict[str, Any]],
    fidelity_score: float,
) -> Path:
    """Render an annotated 2x2 Reference vs Actual Engine vs Discrepancy Heatmap QA sheet."""
    from PIL import Image, ImageDraw
    import numpy as np

    panel_w, panel_h = 640, 360
    ref_im = Image.open(reference_frame_path).convert("RGB").resize((panel_w, panel_h), Image.Resampling.LANCZOS)
    eng_im = Image.open(engine_frame_path).convert("RGB").resize((panel_w, panel_h), Image.Resampling.LANCZOS)

    ref_arr = np.asarray(ref_im, dtype=np.float32) / 255.0
    eng_arr = np.asarray(eng_im, dtype=np.float32) / 255.0

    diff = np.mean(np.abs(ref_arr - eng_arr), axis=2)  # [0..1]
    norm_diff = np.clip(diff * 2.4, 0.0, 1.0)
    # Turbo-inspired false-color discrepancy heatmap (dark blue -> cyan -> yellow -> crimson)
    heat = np.zeros((panel_h, panel_w, 3), dtype=np.uint8)
    heat[..., 0] = np.clip(norm_diff * 2.0, 0.0, 1.0) * 255
    heat[..., 1] = np.clip(1.0 - np.abs(norm_diff - 0.5) * 2.2, 0.0, 1.0) * 235
    heat[..., 2] = np.clip((1.0 - norm_diff) * 1.4, 0.0, 1.0) * 220
    heat_im = Image.fromarray(heat)

    # Panel 4: Diagnostic telemetry & remediation summary
    diag_im = Image.new("RGB", (panel_w, panel_h), (11, 16, 23))
    d = ImageDraw.Draw(diag_im)
    d.rectangle([12, 12, panel_w - 12, 50], fill=(19, 29, 41), outline=(64, 92, 115))
    status_txt = "PASS" if fidelity_score >= 80.0 and all(c["passed"] for c in checks if c["critical"]) else "FAIL"
    badge_col = (64, 214, 140) if status_txt == "PASS" else (245, 92, 92)
    d.text((22, 23), f"{title[:46]}  |  Fidelity: {fidelity_score:.1f}/100  [{status_txt}]", fill=badge_col)

    y = 64
    for chk in checks[:9]:
        mark = "OK  " if chk["passed"] else "FAIL"
        col = (145, 226, 175) if chk["passed"] else (255, 132, 120)
        line = f"[{mark}] {chk['id']}: got={chk['measured']} (target {chk['target']})"
        d.text((20, y), line[:84], fill=col)
        y += 28
        if not chk["passed"] and y < panel_h - 28:
            d.text((34, y - 12), f"-> Fix: {chk['remediation'][:74]}", fill=(185, 202, 218))
            y += 14

    def _badge(img: Image.Image, label: str) -> Image.Image:
        out = img.copy()
        dr = ImageDraw.Draw(out)
        dr.rectangle([8, 8, min(panel_w - 8, 18 + len(label) * 7), 30], fill=(9, 13, 19))
        dr.text((14, 12), label, fill=(255, 218, 140))
        return out

    sheet = Image.new("RGB", (panel_w * 2, panel_h * 2), (8, 11, 16))
    sheet.paste(_badge(ref_im, "1. TARGET REFERENCE FRAME"), (0, 0))
    sheet.paste(_badge(eng_im, "2. ACTUAL ENGINE RUNTIME CAPTURE"), (panel_w, 0))
    sheet.paste(_badge(heat_im, "3. PIXEL & LIGHTING DISCREPANCY HEATMAP"), (0, panel_h))
    sheet.paste(diag_im, (panel_w, panel_h))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path)
    return out_path


def evaluate_engine_against_reference(
    *,
    reference_spec_path: Path,
    engine_screenshot_path: Path,
    comparison_sheet_out: Path,
    sequence_frame_paths: list[Path] | None = None,
    runtime_telemetry: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compare an engine runtime capture + telemetry against a structured reference specification."""
    spec = json.loads(reference_spec_path.read_text(encoding="utf-8"))
    ref_dir = reference_spec_path.parent
    mid_idx = len(spec["extracted_frames"]) // 2
    ref_frame_path = ref_dir / spec["extracted_frames"][mid_idx]["path"]

    eng = measure_frame(engine_screenshot_path)
    seq = measure_temporal_sequence(sequence_frame_paths or [])
    thresholds = spec["qa_thresholds"]
    ref_lum = spec["measured_visual_properties"]["luminance_and_contrast"]
    ref_freq = spec["measured_visual_properties"]["spatial_frequency_and_reflections"]
    telemetry = runtime_telemetry or {}

    checks: list[dict[str, Any]] = []

    # 1. Anti-fake-gameplay / video spoofing gate
    has_video_tag = bool(telemetry.get("video_elements_detected", 0) > 0)
    teleported = bool(telemetry.get("teleport_playtest_detected", False))
    anti_fake_ok = (not has_video_tag) and (not teleported)
    checks.append({
        "id": "interactive_authenticity",
        "critical": True,
        "passed": anti_fake_ok,
        "measured": f"video={int(has_video_tag)},teleport={int(teleported)}",
        "target": "video=0,teleport=0",
        "weight": 0.16,
        "score": 100.0 if anti_fake_ok else 0.0,
        "remediation": "Replace prerecorded video or instant step-loop teleportation with real-time frame-stepped controller input.",
        "target_module": "skills/aaa-game-director/scripts/webgl_scaffold.py",
    })

    # 2. Luminance & twilight exposure envelope
    lum_lo, lum_hi = thresholds["luminance_mean_range"]
    lum_val = eng["luminance_mean"]
    lum_ok = lum_lo <= lum_val <= lum_hi
    lum_dist = 0.0 if lum_ok else min(lum_lo - lum_val if lum_val < lum_lo else lum_val - lum_hi, 0.35)
    lum_score = max(0.0, 100.0 - lum_dist * 320.0)
    checks.append({
        "id": "twilight_exposure_envelope",
        "critical": False,
        "passed": lum_ok,
        "measured": f"{lum_val:.3f}",
        "target": f"[{lum_lo:.2f}..{lum_hi:.2f}]",
        "weight": 0.12,
        "score": round(lum_score, 1),
        "remediation": "Calibrate overcast twilight skylight & auto-exposure bias so streets are readable without pitch-black crush or overexposure.",
        "target_module": "art_direction.lighting / PostProcessVolume",
    })

    # 3. Dynamic range & shadow-to-highlight contrast
    contrast_val = eng["contrast_ratio_p95_over_p05"]
    std_val = eng["luminance_std"]
    contrast_ok = contrast_val >= thresholds["contrast_p95_p05_min"] and std_val >= thresholds["luminance_std_min"]
    c_ratio = min(1.0, contrast_val / max(0.1, thresholds["contrast_p95_p05_min"]))
    s_ratio = min(1.0, std_val / max(0.01, thresholds["luminance_std_min"]))
    checks.append({
        "id": "dynamic_range_contrast",
        "critical": False,
        "passed": contrast_ok,
        "measured": f"c={contrast_val:.1f},std={std_val:.3f}",
        "target": f"c>={thresholds['contrast_p95_p05_min']},std>={thresholds['luminance_std_min']}",
        "weight": 0.12,
        "score": round(100.0 * 0.5 * (c_ratio + s_ratio), 1),
        "remediation": "Add local storefront/neon lights and deepen ambient occlusion so emissive highlights contrast against wet shadow pockets.",
        "target_module": "cinematic-atmosphere-and-fx",
    })

    # 4. Sky & chromatic balance (catches UE5 oversaturated royal-blue washout!)
    blue_ratio = eng["blue_dominance_ratio"]
    blue_max = thresholds["max_blue_channel_dominance_ratio"]
    blue_ok = blue_ratio <= blue_max
    blue_score = 100.0 if blue_ok else max(0.0, 100.0 - (blue_ratio - blue_max) * 140.0)
    checks.append({
        "id": "chromatic_sky_balance",
        "critical": True,
        "passed": blue_ok,
        "measured": f"B/RG={blue_ratio:.2f}",
        "target": f"<={blue_max:.2f}",
        "weight": 0.14,
        "score": round(blue_score, 1),
        "remediation": "Diagnose the UE5 colour cast: check that imported materials sample the baked atlas, then SkyAtmosphere/DirectionalLight tint and auto-exposure. Root cause not yet confirmed.",
        "target_module": "skills/aaa-game-director/scripts/ue5_headless_import.py",
    })

    # 5. Architectural & prop surface micro-detail edge density
    edge_val = eng["overall_edge_density_gt_008"]
    edge_min = thresholds["edge_density_min"]
    edge_ok = edge_val >= edge_min
    edge_score = min(100.0, 100.0 * (edge_val / max(1e-4, edge_min)))
    checks.append({
        "id": "architectural_microdetail",
        "critical": False,
        "passed": edge_ok,
        "measured": f"{edge_val:.4f}",
        "target": f">={edge_min:.4f} (ref {ref_freq['overall_edge_density_gt_008']:.4f})",
        "weight": 0.14,
        "score": round(edge_score, 1),
        "remediation": "Replace low-texel Smart-UV single-mesh bakes with 4K shared ORM trim sheets, fire escapes, AC units, shutters, and dense street clutter.",
        "target_module": "trim-sheet-and-orm-baker / arch_kit.py",
    })

    # 6. Wet road puddle local reflections
    refl_std = eng["lower_third_road_lum_std"]
    refl_min = thresholds["lower_third_reflection_std_min"]
    # Missing telemetry is treated as "not demonstrated", never as a pass.
    has_ssr_or_lumen = telemetry.get("screen_space_or_lumen_reflections") is True
    refl_ok = refl_std >= refl_min and has_ssr_or_lumen
    refl_score = min(100.0, 75.0 * min(1.0, refl_std / max(1e-4, refl_min)) + (25.0 if has_ssr_or_lumen else 0.0))
    checks.append({
        "id": "wet_puddle_local_reflections",
        "critical": False,
        "passed": refl_ok,
        "measured": f"std={refl_std:.3f},ssr={'unverified' if telemetry.get('screen_space_or_lumen_reflections') is None else int(has_ssr_or_lumen)}",
        "target": f"std>={refl_min:.3f},ssr=1 (ref {ref_lum['lower_third_road_lum_std']:.3f})",
        "weight": 0.12,
        "score": round(refl_score, 1),
        "remediation": "Enable WebGL2/WebGPU Screen-Space Reflections (SSR) or planar puddle render target so local storefront/gate neon mirrors accurately on asphalt.",
        "target_module": "cinematic-atmosphere-and-fx / road_shader",
    })

    # 7. Hero protagonist / vehicle presence & articulation
    target_bm = spec["target_benchmark_id"]
    needs_character = target_bm == "bm03_urban_action"
    needs_vehicle = target_bm in ("bm01_automotive_hero", "bm02_street_racing")
    hero_flag = (
        telemetry.get("rigged_character_present") if needs_character else (
            telemetry.get("hero_vehicle_mesh_present") if needs_vehicle else True
        )
    )
    has_hero_entity = hero_flag is True
    checks.append({
        "id": "hero_subject_and_animation",
        "critical": True,
        "passed": has_hero_entity,
        "measured": "present=1" if has_hero_entity else ("unverified (no scene telemetry)" if hero_flag is None else "present=0"),
        "target": "rigged_third_person_character" if needs_character else "sculpted_4wheel_sports_coupe",
        "weight": 0.12,
        "score": 100.0 if has_hero_entity else 0.0,
        "remediation": (
            "Add rigged third-person character with cyclic jog/sprint BlendSpace, Foot IK, and over-shoulder spring-arm camera."
            if needs_character
            else "Build Class-A widebody sports coupe with clearcoat paint, rotating wheels, chase camera, barrier sparks, and tire spray."
        ),
        "target_module": "skeletal-locomotion / automotive-surface-engineering",
    })

    # 8. HUD layout & screen-occupancy compliance
    hud_raw = telemetry.get("hud_screen_fraction")
    hud_max = thresholds["max_hud_screen_fraction"]
    hud_measured = isinstance(hud_raw, (int, float))
    hud_frac = float(hud_raw) if hud_measured else float("nan")
    has_target_hud = telemetry.get("reference_hud_widgets_present") is True
    area_ok = hud_measured and hud_frac <= hud_max
    hud_ok = area_ok and has_target_hud
    hud_score = (60.0 if area_ok else (max(0.0, 60.0 - (hud_frac - hud_max) * 450.0) if hud_measured else 0.0)) + (40.0 if has_target_hud else 0.0)
    checks.append({
        "id": "hud_fidelity_and_compactness",
        "critical": False,
        "passed": hud_ok,
        "measured": (f"area={hud_frac:.3f}" if hud_measured else "area=unmeasured") + f",widgets={'unverified' if telemetry.get('reference_hud_widgets_present') is None else int(has_target_hud)}",
        "target": f"area<={hud_max:.3f},widgets=1",
        "weight": 0.08,
        "score": round(hud_score, 1),
        "remediation": (
            "Replace large upper-left debug overlay card with compact top compass hairline + bottom-left health/stamina bars."
            if needs_character
            else "Implement bottom-right circular RPM tachometer + digital km/h + gear indicator and top Lap/Pos/Delta race header."
        ),
        "target_module": "hud-and-telemetry-ui",
    })

    # Optional temporal sequence motion check when gameplay frames are supplied
    if sequence_frame_paths and len(sequence_frame_paths) >= 2:
        min_delta = thresholds["min_temporal_frame_delta_on_input"]
        got_delta = seq["mean_frame_delta_rgb_0_255"]
        motion_ok = got_delta >= min_delta and seq["frozen_frame_pairs"] < len(sequence_frame_paths) // 2
        if not motion_ok:
            for chk in checks:
                if chk["id"] == "interactive_authenticity":
                    chk["passed"] = False
                    chk["score"] = min(chk["score"], 35.0)
                    chk["measured"] += f",delta={got_delta:.2f}"

    fidelity_score = round(sum(c["score"] * c["weight"] for c in checks), 2)
    failed_checks = [c for c in checks if not c["passed"]]
    remediation_plan = [
        {
            "priority": "P0" if c["critical"] else "P1",
            "check_id": c["id"],
            "measured": c["measured"],
            "target": c["target"],
            "target_module": c["target_module"],
            "directive": c["remediation"],
        }
        for c in failed_checks
    ]

    render_comparison_sheet(
        ref_frame_path,
        engine_screenshot_path,
        comparison_sheet_out,
        title=f"{spec['spec_id']} vs {engine_screenshot_path.stem}",
        checks=checks,
        fidelity_score=fidelity_score,
    )

    return {
        "reference_spec_id": spec["spec_id"],
        "target_benchmark_id": spec["target_benchmark_id"],
        "engine_screenshot": str(engine_screenshot_path),
        "comparison_sheet": str(comparison_sheet_out),
        "fidelity_score": fidelity_score,
        "passed_gate_80": fidelity_score >= 80.0 and not any(c["critical"] and not c["passed"] for c in checks),
        "engine_frame_metrics": eng,
        "temporal_sequence_metrics": seq,
        "checks": checks,
        "remediation_plan": remediation_plan,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", required=True, type=Path)
    parser.add_argument("--screenshot", required=True, type=Path)
    parser.add_argument("--out-sheet", required=True, type=Path)
    parser.add_argument("--out-json", type=Path)
    parser.add_argument("--sequence-frames", nargs="*", type=Path)
    parser.add_argument("--telemetry-json", type=Path)
    args = parser.parse_args()

    telemetry = (
        json.loads(args.telemetry_json.read_text(encoding="utf-8"))
        if args.telemetry_json and args.telemetry_json.is_file()
        else {}
    )
    report = evaluate_engine_against_reference(
        reference_spec_path=args.reference.resolve(),
        engine_screenshot_path=args.screenshot.resolve(),
        comparison_sheet_out=args.out_sheet.resolve(),
        sequence_frame_paths=[p.resolve() for p in (args.sequence_frames or [])],
        runtime_telemetry=telemetry,
    )
    if args.out_json:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print("[REFERENCE_QA_DONE]", json.dumps({
        "spec": report["reference_spec_id"],
        "fidelity_score": report["fidelity_score"],
        "passed_gate_80": report["passed_gate_80"],
        "failed_checks": [c["id"] for c in report["checks"] if not c["passed"]],
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
