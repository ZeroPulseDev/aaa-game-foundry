# Phase 2B.2.1 — Automotive Surface Mastery (Kestrel GT V2)

Status: **refinement checkpoint, pending owner review.** The V2 exterior is not claimed to be
visually accepted. Interior, final materials and gameplay were out of scope and were not
touched. V1 (commit `83ce406`, spec `references/phase2b/zp_kestrel_gt/design_spec.json`)
is kept unchanged as the baseline. This run rebuilt it with identical component, face and
vertex counts (82 / 279,074 / 289,034).

Every number below comes from `benchmarks/v2/phase2b21/phase2b21_summary.json`, written by
`python -m foundry phase2b21`. No realism score is computed. Visual judgement belongs to the owner.

## Build instructions

```
pip install -r requirements-v2.txt         # local, no paid APIs
python -m foundry phase2b21                # ~21 min; Blender 5.3 at the default path or --blender PATH
python -m foundry phase2b21 --no-blender   # geometry, validation and drawings only
python -m pytest -q                        # all tests
```

The run writes the following to `benchmarks/v2/phase2b21/`:

- `phase2b21_summary.json` (checks, measurements, timings);
- `vehicle_validation_v1.json` and `vehicle_validation_v2.json` (full per-panel continuity, seams, stance cases, intersection pairs);
- `export_validation.json`;
- `assets/zp_kestrel_gt_v2_exterior.{glb,fbx}`;
- `drawings/`, `renders/` and `comparisons/`.

The Blender working files go to `workspace/` (gitignored).

## What changed

### 1. Reference analysis

See `docs/phase2b21_reference_analysis.md`. The five new owner images stay in the gitignored
private folder. Only their SHA-256 prefixes and generic lessons are published: no names, no
traced geometry, no measurements. Private side-by-side sheets were written locally
(`comparison_published: false` for all five).

### 2. Surface engineering library (`foundry/automotive/surfacing/`)

| Module | Capability | Validation contract |
| --- | --- | --- |
| `patches` | Bezier/Coons patches, multipatch G1 enforcement | rejects bad corners; G1 measured |
| `fields` | `Bump`, `Ridge`, `Crease` (lip + scallop) sculpt features along a smoothed normal | crease angle must be 2–60°; locality and sign tested |
| `loft` | adaptive loft (stations only where needed) | tolerance-driven refinement tested |
| `edges` | rolled edges and return flanges | contract test |
| `openings` | `recessed_opening`: entry roll, drafted walls, floor, exact layers at depth | depth / draft / layer exactness tested |
| `refine` | curvature-weighted edge sampling, local refinement, feature-aligned grids | rejects crossing rows; refinement stays local |
| `continuity` | G0/G1/G2 boundary grading; sharp-edge classifier separating declared creases from unintended discontinuities | flags *declared but smooth* lines and undeclared sharp edges |
| `examples` | parametric door, fender (two configurations), hood | parameter sweeps, determinism |

**Generalisation.** The library builds four distinct panel configurations with zero defect
candidates and zero needles:

- door with a character line and handle pocket;
- left fender with a fuel door;
- right fender without one (asymmetric topology);
- hood with twin creases and two recessed vents.

Measured crease angles match their closed-form declarations (door 34.59° measured vs 34.65°
declared; hood 25.74° vs 25.82°). The vehicle's main region uses the same pieces: the side
character line, the end-region corner lines and the openings.

Global density was not raised to hide problems. V2 has 303,916 faces against V1's 279,074
(+8.9%), almost all of it modelled fascia depth (housings, ducts, blades, tips).

### 3. Kestrel GT V2 design (`references/phase2b/zp_kestrel_gt_v2/design_spec.json`)

V2 is an original revision of the Kestrel spec. Every V2 behaviour is an opt-in key, so the V1
spec rebuilds unchanged.

- **Side and greenhouse sculpture:**
  - side character line, rising from behind the front wheel to the rear haunch, modelled as a feature-aligned mesh line (measured 30.0° vs 30.2° declared);
  - concave rear-door scoop, rear-haunch and front-fender volumes, hood power bulge;
  - tapered rear greenhouse and a ducktail deck kick;
  - belt crease that fades out toward the ends.
- **Pillar foot:** the A-pillar foot leaves the cowl tangentially (`rail.tangent_foot`).
- **Front fascia (`fascia.py`):**
  - headlamps recessed 110 mm with the lens set back 17 mm and DRL tubes and projector bowls behind it;
  - central grille 110 mm deep with bezel walls, back mesh, 7 slats and 2 struts;
  - side intakes 100 mm deep with mesh and 3 blades;
  - cheek volumes and a separate front lip panel.
- **Rear fascia:**
  - full-width tail lamps recessed 85 mm with the lens set back 16 mm and light guides behind it;
  - a lower valance on a declared crease;
  - plate recess 20 mm deep;
  - exhaust apertures 120 mm deep with tips inset 20 mm;
  - diffuser between the tyres.

Every depth listed is measured from the generated mesh (`recess_depths`). None is a flat
overlay, decal or emissive strip.

**Drawings** (`drawings/`):

- front, rear, side and top orthographic drawings showing design shut lines, glazing, opening outlines and declared feature lines, with dimensions measured from the mesh;
- patch-layout control-cage views (129 patches, 309 edges per half).

### 4. Stance and fitment (`stance.py`, measured)

| Item | V1 | V2 | Rule |
| --- | --- | --- | --- |
| Minimum tyre clearance over all cases | 0.0 mm (liners intersect the tyres even at rest) | 11.8 mm | ≥ 8 mm |
| Cases checked | — | front ±33° and 0° × {rest, 45 mm bump}; rear {rest, 55 mm bump} | — |
| Fender coverage at 60/90/120° (front) | −30.8 / −28.9 / −17.3 mm | +15.6 / +34.2 / +19.8 mm | ≥ 0 |
| Fender coverage at 60/90/120° (rear) | +2.8 / +18.0 / +11.6 mm | +16.8 / +27.2 / +9.2 mm | ≥ 0 |
| Lowest body/aero point | 93.4 mm (skirt blade) | 115.0 mm | ≥ spec 115 mm |
| Body width vs spec | +20.2 mm | +0.2 mm | ±3 mm |
| Track front / rear (spec = measured) | 1,665 / 1,645 mm | 1,615 / 1,630 mm | delta 0.0 mm |

Spec changes, all checked dimensionally:

- **Package:**
  - tracks 1.665 / 1.645 m (V1) → 1.615 / 1.630 m, which tuck the tyres under the arch lips;
  - width spec 1.98 m with a declared 15 mm sculpt allowance;
  - wheel size and ride height unchanged.
- **Liners and arches:**
  - the wheel-arch liners are sized from the swept steer/bump envelope per direction;
  - the arch flange is 12 mm.
- **Skirt:** the side-skirt blade is compressed so it stays above the stated ground clearance.

Simplification, stated plainly: steering rotates about a vertical axis through the wheel centre
(no kingpin offset or caster).

### 5. Technical fixes

| Item | V1 | V2 |
| --- | --- | --- |
| Windshield / A-pillar seam kink (pillar / cowl seam) | 10.7–10.9° normal jump; 2 windshield defect edges | < 3° (not listed above the 3° report floor); 0 windshield defects. Cause: the roof-rail landmark was C0 at the pillar foot; clamped spline end slopes make it C1 (also at the backlight base) |
| Door / pillar seam | 13.7° | 5.1° |
| Bumper and lamp-opening corner defects | front_bumper 25, rear_bumper 48, headlamp 27 | 0 / 4 / 0 (corner lines declared as mesh lines; seams moved off degenerate corners) |
| Surface defect candidates, all panels | 107 | **5** (check fails: target 0) |
| Mirror-plane crease | 14.67° | 0.85° |
| Width deviation | +20.2 mm | +0.2 mm |
| Unintended component intersections | 54 pairs (including tyre/liner, tyre/cabin, hood/bumper flanges) | **21 pairs** (check fails: target 0); all tyre, wheel, diffuser and cabin contacts removed |
| GLB / FBX re-import needles / zero-area | — | 0 / 0 and 0 / 0 |

How the intersections were reduced:

- **Bisector flanges:** return flanges on both sides of a seam now run along the seam bisector (`panels.flange_bisector`), so convex seams no longer make neighbouring flanges cross. Hood/bumper went from 312 to 0 hits, fender/bumper from 96 to 0, pillars/roof from 108 to 0. A regression test covers this.
- **Wheel clearance:** the diffuser, cabin placeholder and liners are clipped to the wheel envelopes.

**Export sliver pass** (`panels.export_sliver_pass`, reported in the summary):

- 4 sub-0.5 mm edges collapsed (hood and rear-valance roll strips at the mirror plane);
- 10 zero-width folded faces dropped (fender tip 4, quarter 2, plate recess 2, plate 2).

The folds are a real layout defect at those tips. Dropping them removes the slivers but leaves
sub-millimetre cracks, logged as `P2B21_FOLDED_TIPS`.

## Failed checks (not hidden)

1. **Surface defect candidates: 5 (target 0).**
   - Four edges of 8.4–10.6° sit at the top of the rear seam (rear_bumper near Kr, x ≈ −1.72 to −1.75 m). The rear region's top corner sits on the belt-crease landmark, and the bumper's top strip is the rolled shoulder below it. Extra rows and fading the crease both failed: the fold only moved (2–6 candidates). Corner-compatible blending is needed.
   - One 8.04° edge on the front fender near the cowl (threshold 8°).
2. **Unintended intersections: 21 pairs.** All are flange-to-flange or flange-to-glass contacts at multi-panel corners, inside the body:
   - windshield header corner (pillars/windshield, 75 hits per side);
   - deck corner (decklid/rear_bumper 44, quarter/rear_bumper 5);
   - A-pillar foot, where the belt-trim strip is narrower than a flange (door/trim_belt 36, door/pillars 24, fender/trim_cowl 18, door/trim_cowl 14, pillars/glass_side 20);
   - liner ends (underbody 8, front lip 3, rear valance 3).

   Deliberate mountings are listed with reasons in `intersect.INTENDED_CONTACT` and still reported with counts: lamp internals in housings, mirror arm in door, flush handle in door, skirt root in sill, grille, intake and diffuser blades, exhaust tips, wheel package.

## Tests

118 tests: the 69 pre-existing tests, 32 surfacing-library tests (`tests/test_surfacing_library.py`) and 17 Kestrel V2 tests (`tests/test_kestrel_v2.py`). Full run: 117 passed, 1 failed. The failure was the Phase 2A.1 retopology test (`self_intersections`), during a run that overlapped another CPU-heavy job. It passed in 4 of 4 isolated reruns, and none of the code it exercises changed in this phase. It is logged as intermittent (`P2A1_RETOPO_TEST_INTERMITTENT`), not as fixed.

## Observations (manually reviewed, not measured)

- **Front:** V2 reads as a clear step from V1 in opening depth, lamp architecture, rear-fascia layering and stance. Tyres now sit under the lips.
- **Zebra:** stripes over the nose and cheeks are busy and wavy. The cheek and fender bumps read as lumps more than as flowing volumes. The body sides are still quite plain, and the character line is subtle.
- **Mirrors:** still the boxy V1 pods.
- **Front bumper centre:** shows a short vertical line under the hood edge in the close-up. It is not a declared seam and its cause has not been diagnosed (the mirror-plane crease measures 0.85°).

## Evidence index

All files are under `benchmarks/v2/phase2b21/`.

| Need | Files |
| --- | --- |
| Clay 3/4 front and rear | `renders/v2_clay_persp_front.png`, `renders/v2_clay_persp_rear.png` |
| Orthographic clay views | `renders/v2_clay_{front,rear,side,top}.png` |
| Detailed drawings | `drawings/v2_drawing_{front,rear,side,top}.png` |
| Low-density control cage | `drawings/v2_control_cage_{three_quarter_front,three_quarter_rear,side}.png` |
| Evaluated wireframe | `renders/v2_wire_*.png` |
| Zebra | `renders/v2_zebra_{persp_front,persp_rear,side,top}.png` |
| Close-ups (front fascia, rear fascia, door/fender, front and rear wheel fitment) | `renders/v2_{clay,paint}_close_{front,rear,door,wheel_front,wheel_rear}.png` |
| V1 vs V2, matched cameras and lights | `comparisons/v1_vs_v2_{clay,paint,zebra}_*.png` |
| Preliminary neutral paint | `renders/v2_paint_*.png` |
| Exports | `assets/zp_kestrel_gt_v2_exterior.glb`, `.fbx`; `export_validation.json` |

## Tracked, not claimed

- production retopology;
- LOD chain;
- interior (2B.5);
- final materials and lookdev;
- mirror redesign;
- handle pocket.

See `docs/regression_backlog.md`.
