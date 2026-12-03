---
name: reference-to-game-decomposer
description: Extract representative frames, 3x2 contact sheets, quantitative pixel/motion telemetry, and structured reference_spec.json contracts separating measured visual properties from inferred engine production requirements.
metadata:
  version: "2.0.0"
---

# Reference-to-Game Decomposer (V2)

Deterministic local-first decomposition of target gameplay GIFs/videos into schema-validated `reference_spec.json` contracts for AAA Game Foundry V2.

## Execution Contract

- **Entrypoint**: `python skills/reference-to-game-decomposer/scripts/decompose_reference.py --repo-root .`
- **Output Schema**: `foundry/schemas/reference_spec.schema.json`
- **Hard Rule**: Always separate `measured_visual_properties` (pixel luminance, contrast, chromaticity, Sobel edge density, puddle streak anisotropy, temporal frame deltas, measured HUD bounding boxes) from `inferred_production_requirements` (poly budgets, skeleton bone counts, shader lobes, physics solvers).

## Rejection Criteria

1. Any `reference_spec.json` that conflates inferred engine design choices with measured pixel properties.
2. Missing extracted PNG frames, missing `3x2` contact sheet, or SHA-256 mismatch with source media.
