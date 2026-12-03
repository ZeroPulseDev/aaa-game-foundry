---
name: multi-engine-benchmark-harness
description: Hardware-probed reproducible benchmark runner and A/B evaluator (with vs without Foundry) publishing live screenshots, unedited gameplay video, telemetry, SHA-256 artifacts, weighted scores, and independent review gates.
metadata:
  version: "2.0.0"
---

# Multi-Engine Benchmark Harness (V2)

Executes and scores AAA Game Foundry V2 benchmarks (preserving the V1 Rainy-Alley baseline and introducing six V2 benchmarks) with mandatory independent visual review and paired `with_foundry` vs `without_foundry` comparisons.

## Execution Contract

- **Entrypoints**:
  - `python skills/multi-engine-benchmark-harness/scripts/run_benchmark.py list`
  - `python skills/multi-engine-benchmark-harness/scripts/run_benchmark.py reproduce-v1`
  - `python skills/multi-engine-benchmark-harness/scripts/run_benchmark.py compare-ab --with-foundry <a.json> --without-foundry <b.json>`
- **Quality Bar**: `>= 85/100` weighted overall (`25%` realism, `20%` reference fidelity, `20%` gameplay, `15%` geometry/topology, `10%` performance, `10%` reproducibility) and `>= 80/100` individually in realism, reference fidelity, and gameplay, with a verified distinct independent reviewer.

## Rejection Criteria

1. Automatic failure on broken builds, fake gameplay, invalid critical assets, or unreproducible artifacts.
2. Self-certified visual scores lacking a distinct `independent_review.reviewer_id`.
