"""Deterministic GIF/animation frame extractor and quantitative visual property analyzer.

Separates strictly *measured* pixel/temporal properties from *inferred* engine production
requirements for reference-to-game targets.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _rgb_to_hex(rgb: tuple[float, float, float]) -> str:
    r, g, b = (max(0, min(255, int(round(c)))) for c in rgb)
    return f"#{r:02X}{g:02X}{b:02X}"


def extract_gif_telemetry(gif_path: Path, out_dir: Path, sample_count: int = 6) -> dict[str, Any]:
    """Extract representative PNG frames, 3x2 contact sheet, and quantitative visual metrics."""
    from PIL import Image, ImageDraw
    import numpy as np

    gif_path = gif_path.resolve()
    out_dir = out_dir.resolve()
    frames_dir = out_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)

    im = Image.open(gif_path)
    n_frames = getattr(im, "n_frames", 1)
    width, height = im.size
    durations_ms: list[int] = []
    frames_rgb: list[np.ndarray] = []

    for idx in range(n_frames):
        im.seek(idx)
        durations_ms.append(int(im.info.get("duration", 100) or 100))
        frames_rgb.append(np.asarray(im.convert("RGB"), dtype=np.float32))

    total_ms = sum(durations_ms)
    fps = round(1000.0 * n_frames / max(1, total_ms), 2)
    frame_deltas = [0.0] + [
        float(np.mean(np.abs(frames_rgb[i] - frames_rgb[i - 1])))
        for i in range(1, n_frames)
    ]
    max_motion_idx = int(np.argmax(frame_deltas)) if n_frames > 1 else 0

    even_indices = [
        int(round(k * (n_frames - 1) / max(1, sample_count - 1)))
        for k in range(sample_count)
    ]
    selected_indices = sorted(set(even_indices + [max_motion_idx]))

    arr = np.stack(frames_rgb, axis=0) / 255.0  # (T, H, W, 3)
    lum = 0.2126 * arr[..., 0] + 0.7152 * arr[..., 1] + 0.0722 * arr[..., 2]

    extracted_records: list[dict[str, Any]] = []
    for idx in selected_indices:
        rel_frame_path = f"frames/frame_{idx:03d}.png"
        Image.fromarray(frames_rgb[idx].astype(np.uint8)).save(out_dir / rel_frame_path)
        role = "sequence_start" if idx == 0 else (
            "sequence_end" if idx == n_frames - 1 else (
                "peak_optical_motion" if idx == max_motion_idx else "uniform_interval_sample"
            )
        )
        extracted_records.append({
            "frame_index": idx,
            "timestamp_s": round(sum(durations_ms[:idx]) / 1000.0, 3),
            "role": role,
            "path": rel_frame_path,
            "luminance_mean": round(float(np.mean(lum[idx])), 4),
            "motion_delta_prev": round(frame_deltas[idx], 3),
        })

    # Render 3x2 contact sheet from the 6 uniform interval frames
    cols = 3
    rows = max(1, (len(even_indices) + cols - 1) // cols)
    tile_w, tile_h = max(160, width // 2), max(90, height // 2)
    sheet = Image.new("RGB", (tile_w * cols, tile_h * rows), (10, 14, 20))
    for k, idx in enumerate(even_indices[: cols * rows]):
        tile = Image.fromarray(frames_rgb[idx].astype(np.uint8)).resize(
            (tile_w, tile_h), Image.Resampling.LANCZOS
        )
        draw = ImageDraw.Draw(tile)
        t_sec = sum(durations_ms[:idx]) / 1000.0
        draw.rectangle([6, 6, 178, 26], fill=(10, 14, 20))
        draw.text((11, 9), f"f={idx:03d} ({t_sec:.2f}s)", fill=(255, 218, 138))
        sheet.paste(tile, ((k % cols) * tile_w, (k // cols) * tile_h))
    contact_rel = f"{gif_path.stem}_contact_sheet.png"
    sheet.save(out_dir / contact_rel)

    # Spatial gradients & wet-reflection vertical streak anisotropy
    gx = np.abs(np.diff(lum, axis=2))  # horizontal gradient (vertical edges/streaks)
    gy = np.abs(np.diff(lum, axis=1))  # vertical gradient (horizontal edges)
    edge_mag = 0.5 * (gx[:, :-1, :] + gy[:, :, :-1])

    y_upper = int(height * 0.33)
    y_lower = int(height * 0.62)
    lower_gx = float(np.mean(gx[:, y_lower:, :]))
    lower_gy = float(np.mean(gy[:, y_lower:, :]))
    reflection_anisotropy = round(lower_gx / max(1e-6, lower_gy), 4)

    # Motion split: lower half (character legs / car + road stream) vs upper half
    arr_255 = arr * 255.0
    if n_frames > 1:
        temporal_diff = np.abs(np.diff(arr_255, axis=0))
        upper_motion = float(np.mean(temporal_diff[:, : height // 2, :, :]))
        lower_motion = float(np.mean(temporal_diff[:, height // 2 :, :, :]))
    else:
        upper_motion = lower_motion = 0.0

    # Quantized palette extraction on middle representative frame via PIL MEDIANCUT
    mid_im = Image.fromarray(frames_rgb[n_frames // 2].astype(np.uint8))
    quant = mid_im.quantize(colors=6, method=Image.Quantize.MEDIANCUT).convert("RGB")
    q_arr = np.asarray(quant, dtype=np.uint8).reshape(-1, 3)
    uniq, counts = np.unique(q_arr, axis=0, return_counts=True)
    order = np.argsort(-counts)
    dominant_swatches = [
        {
            "hex": _rgb_to_hex(tuple(float(x) for x in uniq[idx])),
            "pixel_fraction": round(float(counts[idx]) / float(q_arr.shape[0]), 4),
        }
        for idx in order[:6]
    ]

    r_mean = float(np.mean(arr[..., 0]))
    g_mean = float(np.mean(arr[..., 1]))
    b_mean = float(np.mean(arr[..., 2]))
    blue_dominance_ratio = round(b_mean / max(1e-5, 0.5 * (r_mean + g_mean)), 4)

    # Neon pixel ratios (saturated cyan & magenta highlights)
    cyan_mask = (arr[..., 2] > 0.55) & (arr[..., 1] > 0.55) & (arr[..., 0] < 0.42)
    magenta_mask = (arr[..., 0] > 0.58) & (arr[..., 2] > 0.52) & (arr[..., 1] < 0.45)
    warm_amber_mask = (arr[..., 0] > 0.68) & (arr[..., 1] > 0.35) & (arr[..., 2] < 0.32)

    p05 = float(np.percentile(lum, 5))
    p95 = float(np.percentile(lum, 95))

    return {
        "source_sha256": sha256_file(gif_path),
        "extracted_frames": extracted_records,
        "contact_sheet": contact_rel,
        "media_telemetry": {
            "width_px": width,
            "height_px": height,
            "aspect_ratio": round(width / height, 4),
            "frame_count": n_frames,
            "total_duration_ms": total_ms,
            "mean_frame_duration_ms": round(total_ms / max(1, n_frames), 2),
            "effective_fps": fps,
            "mean_frame_delta_rgb_0_255": round(float(np.mean(frame_deltas[1:])) if n_frames > 1 else 0.0, 3),
            "max_frame_delta_rgb_0_255": round(float(max(frame_deltas)), 3),
            "upper_half_motion_rgb_0_255": round(upper_motion, 3),
            "lower_half_motion_rgb_0_255": round(lower_motion, 3),
        },
        "luminance_and_contrast": {
            "luminance_mean": round(float(np.mean(lum)), 4),
            "luminance_std": round(float(np.std(lum)), 4),
            "luminance_p05": round(p05, 4),
            "luminance_p25": round(float(np.percentile(lum, 25)), 4),
            "luminance_p50": round(float(np.percentile(lum, 50)), 4),
            "luminance_p75": round(float(np.percentile(lum, 75)), 4),
            "luminance_p95": round(p95, 4),
            "luminance_p99": round(float(np.percentile(lum, 99)), 4),
            "contrast_ratio_p95_over_p05": round(p95 / max(0.01, p05), 3),
            "specular_highlight_fraction_gt_085": round(float(np.mean(lum > 0.85)), 5),
            "deep_shadow_fraction_lt_008": round(float(np.mean(lum < 0.08)), 5),
            "upper_third_sky_canopy_lum_mean": round(float(np.mean(lum[:, :y_upper, :])), 4),
            "lower_third_road_lum_mean": round(float(np.mean(lum[:, y_lower:, :])), 4),
            "lower_third_road_lum_std": round(float(np.std(lum[:, y_lower:, :])), 4),
        },
        "color_and_chromaticity": {
            "channel_means_rgb": [round(r_mean, 4), round(g_mean, 4), round(b_mean, 4)],
            "blue_dominance_ratio": blue_dominance_ratio,
            "cyan_neon_pixel_fraction": round(float(np.mean(cyan_mask)), 5),
            "magenta_neon_pixel_fraction": round(float(np.mean(magenta_mask)), 5),
            "warm_amber_pixel_fraction": round(float(np.mean(warm_amber_mask)), 5),
            "dominant_swatches": dominant_swatches,
        },
        "spatial_frequency_and_reflections": {
            "overall_edge_density_gt_008": round(float(np.mean(edge_mag > 0.08)), 5),
            "upper_third_edge_density": round(float(np.mean(edge_mag[:, :y_upper, :] > 0.08)), 5),
            "mid_band_facade_edge_density": round(float(np.mean(edge_mag[:, y_upper:y_lower, :] > 0.08)), 5),
            "lower_third_road_edge_density": round(float(np.mean(edge_mag[:, y_lower:, :] > 0.08)), 5),
            "lower_third_vertical_streak_anisotropy": reflection_anisotropy,
        },
    }


COMPUTED_DOMAINS = (
    "media_telemetry",
    "luminance_and_contrast",
    "color_and_chromaticity",
    "spatial_frequency_and_reflections",
)


def _annotate_provenance(spec: dict[str, Any]) -> None:
    """Label every property group with how it was obtained.

    `computed` groups come from this script's pixel analysis of the GIF and are reproducible.
    `manual_observation` groups were written by an agent looking at the extracted frames: they
    describe what is visible but are not measurements. Inferred production requirements are
    design targets derived from both, not observations.
    """
    measured = spec["measured_visual_properties"]
    spec["provenance"] = {
        "computed_by": "foundry/reference/gif_extractor.py",
        "measured_visual_properties": {
            key: ("computed" if key in COMPUTED_DOMAINS else "manual_observation") for key in measured
        },
        "manual_observation_author": "Phase 1 auditing agent, from the extracted frames; not independently verified",
        "inferred_production_requirements": "design_target_inferred_from_reference",
        "qa_thresholds": "derived_from_computed_metrics_with_tolerance",
    }


def build_urban_action_spec(repo_root: Path) -> dict[str, Any]:
    gif_path = repo_root / "assets" / "showcase_urban_action.gif"
    out_dir = repo_root / "references" / "urban_action"
    telemetry = extract_gif_telemetry(gif_path, out_dir)

    spec = {
        "spec_id": "showcase_urban_action_v2",
        "schema_version": "2.0.0",
        "source_asset": "assets/showcase_urban_action.gif",
        "source_sha256": telemetry["source_sha256"],
        "target_benchmark_id": "bm03_urban_action",
        "extracted_frames": telemetry["extracted_frames"],
        "contact_sheet": telemetry["contact_sheet"],
        "measured_visual_properties": {
            "media_telemetry": telemetry["media_telemetry"],
            "luminance_and_contrast": telemetry["luminance_and_contrast"],
            "color_and_chromaticity": telemetry["color_and_chromaticity"],
            "spatial_frequency_and_reflections": telemetry["spatial_frequency_and_reflections"],
            "composition": {
                "framing": "Third-person over-the-shoulder corridor framing with strong 1-point linear perspective.",
                "vanishing_point_normalized": [0.46, 0.45],
                "protagonist_bbox_normalized": [0.25, 0.37, 0.49, 0.99],
                "protagonist_screen_occupancy_fraction": 0.148,
                "sky_opening_width_fraction": 0.14
            },
            "geometry": {
                "visible_building_heights_floors": [4, 6],
                "facade_elements_observed": [
                    "iron_fire_escape_stairs_and_landings",
                    "window_mounted_hvac_units",
                    "corrugated_rollup_metal_shutter",
                    "recessed_concrete_lintel_portals",
                    "storefront_awnings_and_mullion_windows",
                    "slotted_cast_iron_steam_grate",
                    "raised_granite_curbs_and_sidewalk_slabs",
                    "sagging_multi_strand_overhead_utility_wires"
                ],
                "foreground_props_observed": [
                    "tipped_rusty_steel_drum_with_white_stripe",
                    "wooden_slat_crate",
                    "tied_black_and_white_trash_bags",
                    "cardboard_boxes_and_trash_bins",
                    "distant_fire_hydrant_and_utility_poles"
                ]
            },
            "materials": {
                "wet_asphalt": "Dark heterogeneous asphalt with irregular standing-water puddles, patched cracks, and wet micro-roughness transitions.",
                "character_garments": "Dark charcoal hooded tactical jacket with damp shoulder specular sheen, matte woven MOLLE backpack and belt pouches.",
                "masonry_and_concrete": "Weathered dark red-brown brick upper stories over soot-stained poured concrete ground-floor piers and rusted steel shutters."
            },
            "lighting": {
                "time_of_day": "Overcast rainy dusk / twilight (cool diffuse sky dome, not pitch-black midnight).",
                "key_sources": [
                    "diffuse_overcast_skylight_zenith_strip",
                    "warm_tungsten_storefront_interiors",
                    "magenta_and_cyan_vertical_blade_neon_signs",
                    "distant_warm_sodium_streetlights"
                ]
            },
            "reflections": {
                "road_puddle_mirroring": "High-contrast local reflections of pink/magenta, electric-cyan, and warm-amber signage directly aligned below their world-space X positions on wet puddles.",
                "vertical_streak_distortion": "Reflections exhibit vertical elongation and ripple breakup across damp asphalt aggregate."
            },
            "atmosphere": {
                "aerial_perspective": "Cool grey-blue atmospheric haze softening distant multi-block apartments past ~60 m.",
                "steam_plume": "Dense volumetric white-grey steam billowing upward from right-side street grate (x=0.58..0.85, y=0.28..0.90) with turbulent puff advection."
            },
            "camera_behavior": {
                "projection": "Perspective third-person follow camera (~58 deg vertical FOV) offset slightly left of street centerline behind character's right/center shoulder.",
                "motion": "Continuous forward dolly coupled with subtle vertical/lateral stride bob."
            },
            "animation": {
                "character_motion": "Cyclic forward tactical jog (~2.8-3.4 Hz step cadence) with counter-rotating elbow swing, torso lean, hip oscillation, and backpack/pouch secondary motion.",
                "environmental_motion": "Advecting turbulent grate steam plume and shifting puddle specular reflections as viewpoint advances."
            },
            "hud": {
                "top_compass_bar": {
                    "bbox_normalized": [0.39, 0.03, 0.61, 0.07],
                    "elements": ["horizontal_compass_hairline", "waypoint_shield_marker"]
                },
                "bottom_left_status_bars": {
                    "bbox_normalized": [0.025, 0.895, 0.175, 0.95],
                    "elements": ["cyan_primary_health_bar", "warm_cream_secondary_stamina_bar", "micro_status_icons"]
                },
                "total_hud_screen_fraction": 0.018
            },
            "environment_density": {
                "distinct_building_silhouettes_visible": 8,
                "active_neon_sign_clusters": 7,
                "street_clutter_clusters": 6,
                "background_depth_layers": 3
            },
            "observable_gameplay": {
                "core_verb": "Third-person urban tactical traversal through a dense rain-soaked city street toward a compass waypoint."
            }
        },
        "inferred_production_requirements": {
            "composition": {
                "corridor_length_m": [60.0, 120.0],
                "street_carriageway_width_m": [5.5, 7.5],
                "sidewalk_width_m": [2.2, 3.2]
            },
            "geometry": {
                "hero_character_poly_budget": [35000, 75000],
                "modular_facade_kit_variants_min": 4,
                "unique_street_clutter_props_min": 10,
                "real_3d_neon_glyph_signage": True
            },
            "materials": {
                "trim_sheet_and_unique_hybrid": "4K trim/ORM + vertex-color dampness for modular facades, unique 2K/4K PBR + cloth/wet-sheen roughness map for character, multi-layer puddle blend shader for asphalt."
            },
            "lighting": {
                "sky_dome": "Physically calibrated overcast twilight HDRI/sky atmosphere (neutral-cool #7A8A99 zenith, zero oversaturated royal-blue sky).",
                "local_lights": "Shadow-casting warm storefront SpotLights + rect/point neon bounce lights with distance culling."
            },
            "reflections": {
                "webgl_webgpu": "Screen-Space Reflections (SSR) or planar puddle render target blended by puddle roughness mask (static PMREM alone is insufficient).",
                "ue5": "Lumen Reflections with hit-lighting / screen traces enabled on translucent/opaque wet road material."
            },
            "atmosphere": {
                "volumetric_fog": "Exponential height fog with overcast twilight scattering + GPU multi-puff lit steam flipbook/fluid emitter anchored to street grates."
            },
            "camera_behavior": {
                "controller": "Spring-arm third-person camera with capsule whisker collision avoidance, velocity lag, and subtle stride-synced spring bob."
            },
            "animation": {
                "skeleton": "Humanoid skeleton (>=52 deform bones) with Idle, Walk, Jog, Sprint, Jump/Vault animations, root/pelvis stabilization, and 2-bone Foot IK on curbs/props."
            },
            "hud": {
                "design_rule": "Compact diegetic/minimalist HUD occupying <= 4% of viewport area: top compass + objective waypoint, bottom-left health/stamina bars, optional toggleable debug telemetry."
            },
            "environment_density": {
                "dressing_rule": "Continuous multi-block streetscape with cross-street horizon buildings, fire escapes, AC units, roll-up shutters, recessed storefronts with parallax/3D interiors, and physics-enabled props."
            },
            "observable_gameplay": {
                "interactive_systems": [
                    "third_person_wasd_camera_relative_locomotion",
                    "sprint_stamina_consumption_and_regeneration",
                    "vault_or_jump_and_prop_collision_response",
                    "compass_waypoint_navigation_and_interactable_objectives"
                ]
            }
        },
        "qa_thresholds": {
            "luminance_mean_range": [0.12, 0.30],
            "luminance_std_min": 0.10,
            "contrast_p95_p05_min": 6.5,
            "edge_density_min": 0.025,
            "lower_third_reflection_std_min": 0.075,
            "max_blue_channel_dominance_ratio": 1.45,
            "max_hud_screen_fraction": 0.06,
            "min_temporal_frame_delta_on_input": 2.5
        }
    }
    _annotate_provenance(spec)
    (out_dir / "reference_spec.json").write_text(json.dumps(spec, indent=2) + "\n", encoding="utf-8")
    return spec


def build_street_racer_spec(repo_root: Path) -> dict[str, Any]:
    gif_path = repo_root / "assets" / "showcase_street_racer.gif"
    out_dir = repo_root / "references" / "street_racer"
    telemetry = extract_gif_telemetry(gif_path, out_dir)

    spec = {
        "spec_id": "showcase_street_racer_v2",
        "schema_version": "2.0.0",
        "source_asset": "assets/showcase_street_racer.gif",
        "source_sha256": telemetry["source_sha256"],
        "target_benchmark_id": "bm02_street_racing",
        "extracted_frames": telemetry["extracted_frames"],
        "contact_sheet": telemetry["contact_sheet"],
        "measured_visual_properties": {
            "media_telemetry": telemetry["media_telemetry"],
            "luminance_and_contrast": telemetry["luminance_and_contrast"],
            "color_and_chromaticity": telemetry["color_and_chromaticity"],
            "spatial_frequency_and_reflections": telemetry["spatial_frequency_and_reflections"],
            "composition": {
                "framing": "Low-angle arcade chase camera trailing a drifting widebody sports coupe along a multi-lane wet urban avenue beneath an elevated concrete viaduct.",
                "vanishing_point_normalized": [0.56, 0.40],
                "vehicle_bbox_normalized": [0.25, 0.46, 0.61, 0.84],
                "vehicle_screen_occupancy_fraction": 0.118,
                "elevated_overpass_band_normalized": [0.0, 0.08, 1.0, 0.34]
            },
            "geometry": {
                "hero_vehicle_features": [
                    "widebody_coupe_fender_flares_and_class_a_haunches",
                    "sculpted_led_l_bar_taillights_and_center_brake_strip",
                    "trunk_lip_spoiler_and_roof_sharkfin_antenna",
                    "rear_diffuser_with_quad_exhaust_tips_and_red_tow_hook",
                    "multi_spoke_deep_dish_alloy_wheels_and_wide_tires",
                    "flush_tinted_rear_and_quarter_glass"
                ],
                "world_infrastructure_observed": [
                    "four_lane_crowned_roadway_with_lane_markings",
                    "concrete_jersey_barriers_grey_and_red_white",
                    "steel_w_beam_right_guardrail",
                    "elevated_concrete_viaduct_overpass_with_support_piers",
                    "high_rise_commercial_office_towers_10_to_25_floors",
                    "large_vertical_illuminated_led_billboards",
                    "concentric_cyan_amber_holographic_checkpoint_gate",
                    "animated_chevron_turn_indicator_boards"
                ]
            },
            "materials": {
                "car_body_paint": "Dark satin/metallic charcoal-black automotive basecoat with crisp clearcoat reflections of city signage and checkpoint neon.",
                "road_surface": "Rain-slicked multi-lane asphalt with painted white dashed lane lines, double-yellow center divider, specular water film, and darker disturbed tire tracks.",
                "barriers_and_viaduct": "Weathered precast concrete Jersey barriers and overpass girders with damp streaking."
            },
            "lighting": {
                "time_of_day": "Stormy overcast dusk / early evening urban twilight.",
                "key_sources": [
                    "cool_overcast_sky_canopy",
                    "crimson_vehicle_led_taillights_and_orange_exhaust_flames",
                    "cyan_and_amber_holographic_checkpoint_arch",
                    "high_luminance_magenta_and_blue_building_billboards",
                    "warm_viaduct_and_street_pole_luminaires"
                ]
            },
            "reflections": {
                "wet_highway_mirroring": "Sharp elongated reflections of car taillights, twin exhaust flames, barrier sparks, billboards, and the cyan/amber holographic arch across the entire roadway.",
                "car_clearcoat_and_glass": "Curved fresnel reflections of overhead viaduct soffits and neon billboards sliding across the rear windshield, roof, and quarter panels."
            },
            "atmosphere": {
                "depth_haze": "Cool urban rain mist softening distant skyscrapers behind the elevated viaduct.",
                "reactive_vehicle_vfx": [
                    "dense_ballistic_gold_orange_barrier_scrape_sparks_f006_to_f023",
                    "twin_blue_orange_afterburner_exhaust_flames",
                    "turbulent_white_hydroplaning_rear_tire_spray_plumes"
                ]
            },
            "camera_behavior": {
                "projection": "Dynamic chase camera (~68-75 deg FOV) with lateral drift lag, speed push-back, and high-frequency road/collision micro-shake during barrier contact."
            },
            "animation": {
                "vehicle_dynamics": "Counter-steered drift recovery from left-barrier wall-tap into straight-line acceleration toward the center of the checkpoint arch (speed readout rises from 140 to 156 across the clip; the unit is not legible in the GIF, and the still concept frame reads MPH).",
                "secondary_animation": "High-RPM wheel blur, flickering exhaust backfire cones, scrolling chevron boards, and animated tachometer needle + digital speed readout."
            },
            "hud": {
                "top_race_telemetry": {
                    "bbox_normalized": [0.40, 0.03, 0.61, 0.10],
                    "elements": ["lap_counter_1_of_3", "race_position_3_of_12", "split_delta_plus_0_42s_to_0_48s"]
                },
                "bottom_right_tachometer": {
                    "bbox_normalized": [0.76, 0.71, 0.985, 0.965],
                    "elements": [
                        "circular_rpm_dial_with_redline_and_needle",
                        "digital_speed_140_to_156",
                        "gear_indicator_4",
                        "compact_boost_bar"
                    ]
                },
                "total_hud_screen_fraction": 0.046
            },
            "environment_density": {
                "distinct_highrise_towers_visible": 9,
                "elevated_overpass_spans": 2,
                "illuminated_billboards_and_storefronts": 11,
                "trackside_guidance_props": 8
            },
            "observable_gameplay": {
                "core_verb": "High-speed arcade street racing with drift slip control, barrier scrape recovery, gear/RPM progression, lap/position tracking, and checkpoint gate traversal."
            }
        },
        "inferred_production_requirements": {
            "composition": {
                "circuit_length_m": [800.0, 2400.0],
                "carriageway_width_m": [12.0, 16.0],
                "viaduct_clearance_m": [6.5, 9.0]
            },
            "geometry": {
                "hero_vehicle_poly_budget": [45000, 90000],
                "separate_submeshes_required": [
                    "Body_Shell",
                    "Glass_Canopy",
                    "Taillight_Emissive",
                    "Interior_Cockpit_Tub",
                    "Brake_Caliper_FL_FR_RL_RR",
                    "Wheel_FL",
                    "Wheel_FR",
                    "Wheel_RL",
                    "Wheel_RR"
                ],
                "spline_track_and_barriers": "Continuous cubic-Bezier/Catmull-Rom road ribbon with UV-mapped lane markings, procedural Jersey barriers, W-beam guardrails, viaducts, and holographic arches."
            },
            "materials": {
                "automotive_clearcoat": "MeshPhysicalMaterial / UE5 ClearCoat shading model (clearcoat=1.0, clearcoatRoughness=0.03-0.06, metallic flake basecoat, tinted glass transmission/fresnel).",
                "road_shader": "Wet asphalt PBR with lane-paint mask, tire-track roughness trail mask, and planar/SSR reflection lobe."
            },
            "lighting": {
                "dynamic_vehicle_lights": "Projected dual headlights + red brake/taillight point/rect bounce lights + transient orange spark/exhaust point lights illuminating wet asphalt."
            },
            "reflections": {
                "realtime_planar_or_ssr": "Real-time SSR / planar road reflection + dynamic probe/PMREM updates for vehicle clearcoat."
            },
            "atmosphere": {
                "gpu_vehicle_vfx": [
                    "barrier_contact_spark_emitter_with_road_bounce",
                    "wheel_slip_and_speed_driven_hydroplane_spray",
                    "gearshift_and_off_throttle_twin_exhaust_flames"
                ]
            },
            "camera_behavior": {
                "chase_rig": "Velocity-aligned damped spring chase camera with drift slip-angle framing offset, speed FOV warp (68->78 deg), and impact shake."
            },
            "animation": {
                "wheel_and_suspension": "Per-wheel spin (omega = v / r), front steering yaw (-32..+32 deg), vertical suspension compression travel, and chassis pitch/roll load transfer."
            },
            "hud": {
                "racing_hud": "SVG/Canvas circular tachometer + RPM needle, live speed readout (unit configurable), gear indicator, nitrous/boost gauge, Lap X/N, Pos X/N, and live checkpoint split delta."
            },
            "environment_density": {
                "city_circuit_dressing": "Multi-block downtown skyline + elevated concrete rail overpass + emissive billboards + street trees + directional chevron barriers."
            },
            "observable_gameplay": {
                "interactive_systems": [
                    "four_wheel_raycast_suspension_and_brush_tire_drift_physics",
                    "six_speed_gearbox_rpm_torque_curve_and_boost",
                    "barrier_scrape_impulse_without_dead_stop_snagging",
                    "ai_opponent_racers_lap_timing_and_holographic_checkpoint_gates"
                ]
            }
        },
        "qa_thresholds": {
            "luminance_mean_range": [0.16, 0.38],
            "luminance_std_min": 0.12,
            "contrast_p95_p05_min": 6.0,
            "edge_density_min": 0.045,
            "lower_third_reflection_std_min": 0.11,
            "max_blue_channel_dominance_ratio": 1.40,
            "max_hud_screen_fraction": 0.08,
            "min_temporal_frame_delta_on_input": 5.0
        }
    }
    _annotate_provenance(spec)
    (out_dir / "reference_spec.json").write_text(json.dumps(spec, indent=2) + "\n", encoding="utf-8")
    return spec


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=Path("."))
    args = parser.parse_args()
    root = args.repo_root.resolve()
    u_spec = build_urban_action_spec(root)
    r_spec = build_street_racer_spec(root)
    print("[REFERENCE_SPECS_OK]", json.dumps({
        "urban_action": {
            "spec_id": u_spec["spec_id"],
            "frames": len(u_spec["extracted_frames"]),
            "sha256": u_spec["source_sha256"][:16],
        },
        "street_racer": {
            "spec_id": r_spec["spec_id"],
            "frames": len(r_spec["extracted_frames"]),
            "sha256": r_spec["source_sha256"][:16],
        },
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
