---
name: reference-fidelity-qa-gate
description: Compare live game-engine runtime frames and interactive frame sequences against structured reference_spec.json targets, reject fake/video gameplay, render 2x2 discrepancy heatmaps, and emit targeted remediation directives.
metadata:
  version: "2.0.0"
---

# Reference Fidelity QA Gate (V2)

Captures and evaluates actual engine frames against `reference_spec.json` thresholds, generating `2x2` discrepancy contact sheets and structured `remediation_plan[]` directives.

## Execution Contract

- **Entrypoint**: `python skills/reference-fidelity-qa-gate/scripts/run_reference_qa.py --reference references/urban_action/reference_spec.json --screenshot <engine.png> --out-sheet <cmp.png>`
- **Hard Rule**: Never substitute prerecorded `<video>` playback or synchronous step-loop teleportation for real-time interactive gameplay.

## Rejection Criteria

1. Any `<video>` DOM spoof or static frozen frame sequence during dispatched player inputs.
2. Reference fidelity score `< 80.0` or failure on any critical check (`interactive_authenticity`, `chromatic_sky_balance`, `hero_subject_and_animation`).
