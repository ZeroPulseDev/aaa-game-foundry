---
name: reference-fidelity-qa-gate
description: Compare live game-engine runtime frames and interactive frame sequences against structured reference_spec.json targets, reject fake/video gameplay, render 2x2 discrepancy heatmaps, and emit targeted remediation directives.
metadata:
  version: "2.1.0"
---

# Reference Fidelity QA Gate (V2)

For vehicle revisions, use the [vehicle revision workflow](../photoreal-kitbash-director/references/vehicle-revision.md) to establish fixed-camera clay pairs. Record residuals by view and landmark. Keep offline clay evidence separate from the runtime gate below.

Captures and evaluates actual engine frames against `reference_spec.json` thresholds, generating `2x2` discrepancy contact sheets and structured `remediation_plan[]` directives.

## Execution Contract

- **Entrypoint**: `python skills/reference-fidelity-qa-gate/scripts/run_reference_qa.py --reference references/urban_action/reference_spec.json --screenshot <engine.png> --out-sheet <cmp.png>`
- **Hard Rule**: Never substitute prerecorded `<video>` playback or synchronous step-loop teleportation for real-time interactive gameplay.

## Frozen urban-action benchmark rejection criteria

1. Any `<video>` DOM spoof or static frozen frame sequence during dispatched player inputs.
2. Reference fidelity score `< 80.0` or failure on any critical check (`interactive_authenticity`, `chromatic_sky_balance`, `hero_subject_and_animation`).

## Stage 3 evidence and repair

Use `intel.quality_contract` for a new project. Give each applicable fidelity pillar authored requirements, measurable tolerances where useful, functional evidence and artistic review criteria. The score above belongs to the original benchmark. Stage 3 keeps every requirement and its three evidence channels visible.

Use `intel.inspect` to run existing validators and attach content-addressed evidence. A reviewer records the artistic verdict. Use `intel.repair` to revise only the failed component, invalidate dependent caches and carry the bounded ledger forward. The [Stage 3 checkpoint](../../docs/agents/reference-intelligence-stage3.md) includes a runnable repair that leaves live browser evidence pending.

For production authoring, use the [Production Director V2 evidence stops](../aaa-game-director/references/production-evidence.md) for component coverage, review before replication, and final delivery. Open actual views and record a named visual review and the localized repair. Pixel or palette checks support a specific diagnostic and do not establish geometry, material craft or artistic approval.
