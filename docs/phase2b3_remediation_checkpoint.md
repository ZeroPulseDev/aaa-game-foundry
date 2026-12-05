# Phase 2B.3 — Kestrel GT V3 contract remediation: development checkpoint

Status: **repairs implemented; full evaluation BLOCKED on available memory.** No contract is claimed as passing.
The first evaluation (3/9 contracts) is preserved unchanged in `benchmarks/v2/phase2b3/eval1_baseline/` and remains
the latest measured result. `benchmarks/v2/phase2b3/vehicle_validation_v3.json` was **not** regenerated.

## Why blocked

`python -m foundry.automotive.phase2b3 --no-blender` runs behind `foundry.resources.guard` (needs 3.0 GB + 1.5 GB
reserve). Two attempts were declined (free 2.64 GB after a 10 min wait, 2.3 GB after a 30 min wait). The guard was not
bypassed and no other process was touched.

## What changed

Design spec (`references/phase2b3/kestrel_gt_v3/make_v3_spec.py`, revisions recorded in the spec with what / why):

| rev | change | measured effect (isolated, pre-build) |
|---|---|---|
| 5-8 | (earlier in this phase) C1-continuous cabin bulge, drawn fascia pockets, seated lamp / glazing assembly, swept-envelope wheel package and liners | see the spec revision list |
| 9 | hood contour ridges run out before the cowl (x 0.70-0.90 m) | cabin belt seat 2.25 mm -> 0.279 mm (cabin network alone; limit 0.5 mm) |
| 10 | shared boundaries: fascias continue the side-skin tangent across side seams and turn into the hood / deck tangent plane at the shut line; side-section bump end exponents >= 3 | analytic seam angles: hood~fascia 83 -> 1.6 deg, deck~fascia 90 -> 1.3, fascia~side 16 -> 0.06, hood~side 3.4 -> 0.27 |
| 11 | mirror stalk lowered 11 mm; new clearance contract side_glass~mirror_stalk >= 3 mm | removes the 1.5 mm stalk / glass overlap by construction |

Builder / validator:
- `foundry/automotive/kestrel_v3.py`: denser cabin ring controls (`construction.fit`), mirror stalk offset from the spec.
- `foundry/automotive/phase2b3.py`: shut-line flush is the **section flush** (`interface.seam_metrics`); the original
  step-along-normal value is reported beside it as `flush_normal_m`. Thresholds unchanged.
- `foundry/modeling/phase2b24.py`: optional `construction.fit` control counts (2B.2.4 defaults unchanged).

Measurement correction (owner rule: reproduce before correcting): `tests/test_seam_metrics.py` builds coplanar,
stepped, 40 / 90 deg crease and tangent-cylinder seams independently of any vehicle. The original measure reads
`inset x sin(theta)` on an exact crease (3.55 mm at 90 deg) — the value seen on the first evaluation's nose and belt
seams; the section flush reads 0 for exact seams and the true step otherwise, and equals the original on tangent seams.

## Reusable capabilities added (model-agnostic ops, registry contracts + examples + tests)

| op | purpose |
|---|---|
| `radial.revolve` | revolve with pole collapse (no degenerate faces), refuses self-crossing profiles |
| `radial.sweep` | rotation-minimising sweep, closed paths, bend-radius refusal, caps |
| `interface.seat_loop` | seat an insert rim inside a real aperture at a stated depth / clearance (lenses, glass) |
| `interface.span_aperture` | members spanning a duct wall to wall with declared embed (slats, louvres) |
| `interface.clearance` | two-way vertex-to-surface clearance + crossings |
| `interface.seam_metrics` | shut-line gap / section flush / normal angle on tangent and crease seams |
| `package.wheel_envelope` / `envelope_clearance` / `arch_requirement` | swept tyre envelope (steer about a kingpin x bump / rebound), clearance per state, required arch radius |
| `nurbs.trimmed_openings` `draw_direction` | drawn pockets (rigid translation of the footprint; cannot fold on tight skins) |

Contracts: `foundry/modeling/contracts.json`, `docs/modeling_ops.md` (72 ops). Tests: `tests/test_v3_ops.py`,
`tests/test_seam_metrics.py`, `tests/test_trim_conform.py::test_drawn_pocket_*`, `tests/test_modeling_core.py` (examples).

## Verification done at this checkpoint (targeted only)

`tests/test_phase2b3.py`, `tests/test_seam_metrics.py`, `tests/test_v3_ops.py`, `tests/test_trim_conform.py`,
contract / example tests in `tests/test_modeling_core.py`. Full regression suite: **not run** (backlog
`P2B3_FULL_REGRESSION_PENDING`).

## Unresolved requirements (preserved; see `docs/regression_backlog.md`, area phase2b3)

All of V3_C1, C2, C3, C4, C8, C9 remain **unverified failures** until evaluated; belt-seam gap spread has no targeted
fix; mechanical steering evidence is incomplete (envelope only); Blender evidence and GLB/FBX re-import validation
not produced. Validation thresholds are unchanged.

## Resume (any compatible coding agent)

From the repository root, branch `v2-dev`, Python 3.14, `PYTHONPATH=.`:

1. Check memory: `python -c "import psutil;print(psutil.virtual_memory().available/2**30)"` (need >= 4.5 GB).
2. Targeted tests:
   `python -m pytest -q tests/test_phase2b3.py tests/test_seam_metrics.py tests/test_v3_ops.py tests/test_trim_conform.py`
3. Regenerate the spec only if the generator changed: `python references/phase2b3/kestrel_gt_v3/make_v3_spec.py`
   (`tests/test_phase2b3.py::test_v3_spec_is_reproducible` checks it).
4. Full build + evaluation (about 5 min, guarded):
   `python -m foundry.automotive.phase2b3 --no-blender --wait 1800`
   -> writes `benchmarks/v2/phase2b3/vehicle_validation_v3.json` (failed list printed at the end).
5. Compare against the preserved first evaluation (`benchmarks/v2/phase2b3/eval1_baseline/vehicle_validation_v3.json`),
   contract by contract (`checks[i].measured` / `pass`).
6. Fix residual failures at their source; record spec changes as new revisions (what / why); do not change thresholds.
7. When all nine pass: `python -m foundry.automotive.phase2b3` (Blender evidence + exports), GLB/FBX re-import
   check, full regression suite once, update the backlog, commit locally; do not push or touch `main`.
