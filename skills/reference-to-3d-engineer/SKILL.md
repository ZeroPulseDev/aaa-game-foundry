---
name: reference-to-3d-engineer
description: Ingest calibrated orthographic reference sheets, extract profiles and wheel arches, loft a symmetric subdivision-ready cage, cut and validate the outer shell, and emit silhouette overlays and renders.
metadata:
  version: "2.0.0-phase2a"
---

# Reference-to-3D Engineer (Phase 2A)

Turn orthographic reference sheets into validated, subdivision-ready geometry. No overlapping primitives: bodies are lofted from calibrated cross-sections.

## Execution contract

1. Put `side.png`, `top.png`, `front.png` and a sidecar JSON per view in one folder (`foundry/schemas/reference_view.schema.json`). Silhouettes are dark on white; side and front views carry a grey ground line spanning the sheet. Each sidecar gives one known dimension (`length_m` for side and top, `width_m` for front).
2. Run `python skills/reference-to-3d-engineer/scripts/build_from_references.py --refs <sheets> --work <workspace dir> --evidence <evidence dir>`.
3. Read `fp01_pipeline_summary.json`: `all_validators_passed` (in-Blender asset) and `phase2a_gate_passed` (also requires the exported GLB and FBX to re-validate). Exit code 0 only when the gate passes.

## What it does

- Calibration (`foundry/geometry/calibration.py`): scale from known dimensions, sub-pixel silhouette edges, side envelopes, plan half-width, front width profile, wheel-arch circle fits, cross-view consistency, metric masks.
- Loft (`foundry/geometry/loft.py`): one half-section per station with fixed point counts per segment, so the rocker and top character lines are continuous edge loops; mirrored about Y = 0; rounded ends; non-overlapping UVs.
- Body (`foundry/geometry/body.py`, Phase 2A.1): wheel arches built into the cage. Stations sit where each arch meets the underbody; the lip loop and support loops are warped onto concentric arcs and the surrounding grid is relaxed harmonically; a rolled lip (12 mm fillet) runs into a cylindrical liner closed by a structured inner cap; the underbody is notched under each well; nose and tail are domed structured patches. All quads, symmetric, closed.
- Blender stage (`foundry/geometry/blender_stage.py`): Catmull-Clark skin, BVH self-intersection and component-intersection checks, .blend/GLB/FBX export, GLB hierarchy round-trip, Workbench renders. `--wells boolean` keeps the Phase 2A exact-boolean path only so its sliver defect can be reproduced.
- Diagnostics: `foundry/geometry/surface_diagnostics.py` (zebra and curvature), `foundry/geometry/sliver_diagnostics.py` (traces exported needle triangles to their origin).

## Dependencies

Python 3.10+ with NumPy and Pillow (`requirements-v2.txt`); Blender 4.2+ (verified on 5.3). No network access and no paid services.

## Rejection criteria

See `contract.json`. Missing data (for example no self-intersection result) is `unverified` and fails.

## Limits (Phase 2A)

Single-surface loft: no separate greenhouse, glass, panel gaps or lights yet (Phase 2B). Arches need at least two grid loops between the lip and the shoulder line; a fender thinner than that is rejected with an error.
