# Phase 2A.2 + Phase 2B.1/2B.2 Report: Reference Ingestion and the Kestrel GT Exterior

Branch `v2-dev`. Status: **stopped at the exterior geometry review checkpoint.** 2B.3–2B.8 (wheels/mechanical detail beyond the exterior read, lighting/glass materials, interior, materials/retopology/LOD, Three.js viewer, second vehicle) have not started. No realism score is computed anywhere. Final visual acceptance belongs to the owner.

Property labels used below and in the JSON evidence:

| Label | Meaning |
| --- | --- |
| **measured** | computed by the run from the generated geometry or images |
| **inferred** | derived by a stated rule from measured values (for example crease versus defect classification) |
| **manually reviewed** | a judgement recorded with its basis; not a measurement |
| **design input** | a value chosen in the design spec |

## 1. Summary

- **Phase 2A.2 (reference ingestion) is complete.** All 12 requirements pass in `benchmarks/v2/phase2a2/phase2a2_summary.json`:
  - SVG and raster line-drawing ingestion, with outer contour extraction and internal line filtering.
  - View identification, and first- and third-angle projection handling.
  - Scale calibration with explicit units.
  - Missing-view detection, and confidence and uncertainty reporting.
  - Manual landmark correction, provenance, licence and hashes.
  - All three modes: complete orthographic, partial orthographic and perspective concept.
- **Correction to the Phase 2A.1 report.** The CC0 Cobra blueprint does contain a side view. It ingests as `complete_orthographic` (side, top, front, rear), with cross-view consistency within 1.6 %. No physical scale is claimed for it, because the sheet gives none.
- **The ZeroPulse Kestrel GT is an original two-seat coupe.**
  - It is defined by one design spec, `references/phase2b/zp_kestrel_gt/design_spec.json`.
  - It has dimensioned orthographic and perspective design views, drawn from the spec before any mesh existed.
  - Its panelized exterior has 82 components and 279,074 faces.
  - Mesh quality: 0 needles, 0 degenerate faces, exact mirror symmetry.
  - The GLB and FBX exports each re-validate separately with 0 needle and 0 zero-area triangles.
- **Continuity is measured, with intended creases told apart from defects.**
  - The main body region has **0 defect candidates**. Every sharp edge lies on a designed crease: rocker, belt, greenhouse base or roof rail.
  - The nose and tail regions still have 25 and 48 defect candidates, concentrated at two panel corners. These are open and listed in section 6.
- **Substantial step from Phase 2A.1 (manually reviewed).**
  - 2A.1 was a single lofted shell with flat end pads.
  - 2B has a greenhouse, glass, shut lines, lamps, grille and intakes, wheels and brakes, mirrors and aero.
  - It is still clearly short of the owner's visual targets (section 7). The decision is the owner's.

### Acceptance against the authorization

| Requirement | Result |
| --- | --- |
| Existing 46 tests still pass, plus regression tests | yes: 69 of 69 pass (46 existing, 12 Phase 2A.2, 11 Phase 2B) |
| 2A.2 scope: ingestion, contours, views, projection, scale, missing views, confidence, landmarks, provenance, three modes | yes: all 12 requirements pass (measured) |
| Never fabricate a missing view; no physical accuracy without a scale | yes: the projection sheet is reported partial (top missing); the Cobra blueprint reports no physical dimensions |
| CC BY-SA fixture: attribution kept separately, not called independent | yes: `references/phase2a2/fixtures/ATTRIBUTION.md`, PROVENANCE `derived_from: cobra_blueprint` |
| 2B.1 design spec and front, rear, side, top and perspective design views before the exterior | yes: `benchmarks/v2/phase2b/design_views/` (design input) |
| 2B.2 separate components; no slab nose or tail | yes: 14 body-panel parts per side or centre, glass, trim, bumpers with apertures; Gordon nose and tail |
| Continuity validated; intended creases told apart from defects | yes (measured and inferred); remaining defects listed, not hidden |
| Neutral-light front, rear, side, top and perspective renders, wireframes, reference comparisons | yes: `benchmarks/v2/phase2b/renders/`, `comparisons/`; private target comparisons shown to the owner, not published |
| One coherent original design; dimensions not mixed from reference vehicles | yes: no reference dimension was used; owner images are quality targets only |
| No texture, lighting or post-processing used to hide geometry | yes: clay and zebra passes are emission/flat; studio lights only; no post-processing |
| Stop at the exterior checkpoint | yes |

## 2. Phase 2A.2: reference ingestion

Code:
- `foundry/reference/svg_raster.py`: an SVG flattener (paths, transforms, `use`, masks and text; DTD entities are refused) and a rasteriser.
- `foundry/reference/line_drawing.py`: the ingestion pipeline.
- `foundry/reference/phase2a2.py`: the evidence runner.

**Pipeline:**
1. Otsu threshold and polarity, plus a continuous-tone test: paper spread, mid-tone fraction and ink erosion survival.
2. Sheet-frame removal.
3. View segmentation: coarse dilation, connected components, then XY-cut.
4. Silhouette by closing and outside flood fill. The adaptive closing radius is reported as contour uncertainty.
5. Internal-line split.
6. View classification by aspect ratio, mirror symmetry and wheel circles.
7. Front/rear identity, from either:
   - paired lamp circles, or
   - **new in this phase:** projection angle plus nose direction. Third angle puts the front view beside the nose; first angle puts the rear view there.
8. Scale from a manual reference length, with pick uncertainty.
9. **New in this phase:** measurement between stroke centrelines. The stroke width is estimated per view and removed from extents.

**Results (measured):**

| Fixture | Licence | Mode | Views | Scale |
| --- | --- | --- | --- | --- |
| Cobra blueprint (CC0) | CC0 / PD-OpenClipart | complete_orthographic | side, top, front, rear | none in source: dimensions in drawing units only |
| Projection sheet (CC BY-SA 4.0, derived from the blueprint) | CC BY-SA 4.0 | partial_orthographic | top **missing** (reported, not fabricated) | none |
| Kestrel GT design sheet (PNG), round trip | MIT, project output | complete_orthographic | all four | 8 checks pass, max error 5.6 mm |
| Kestrel GT design sheet (SVG), round trip | MIT, project output | complete_orthographic | all four | 8 checks pass, max error 10.1 mm; wheelbase 2650.5 mm vs 2650 |
| Owner raster blueprint `ref_02` (private) | not licence-clear | complete_orthographic | all four | annotated dimensions imply scales 11.3 % apart: front/rear width checks fail honestly |
| Owner renders `ref_01`, `ref_03`, `ref_04` (private) | not licence-clear | perspective_concept | none extracted | none |

**Projection handling.** On the projection sheet, the rows labelled "1" and "3" resolve to first and third angle. Both rows independently deduce the same nose direction (right).

**Two ingestion bugs found and fixed by the round trip:**
1. Manual picks on SVG sources were not converted from SVG units to raster pixels. This would have inflated SVG dimensions about 3.4×.
2. Raster extents included the outline stroke width.

## 3. Phase 2B.1: design specification and views

`references/phase2b/zp_kestrel_gt/design_spec.json` (design input; validated by `DesignSpec.validate`).

**Package:**

| Property | Value |
| --- | --- |
| Length | 4.48 m |
| Body width | 1.96 m |
| Height | 1.235 m |
| Wheelbase | 2.65 m |
| Overhangs | 0.96 m front / 0.87 m rear |
| Tracks | 1.665 m front / 1.645 m rear |
| Ground clearance | 0.115 m |
| Tyres | 265/35 R20 front, 295/30 R21 rear |
| Arch clearance | 48 / 50 mm |

**Longitudinal curves:** top profile (hood, roof, deck), belt/shoulder line with crease sharpness, widest line, sill and rocker crease, rocker bottom, greenhouse base, roof rail, crown exponents.

**Greenhouse and pillars:**
- Cowl, windshield base, header, roof rear and backlight base.
- B-pillar.
- Rear DLO (side-window) curve.

**Panels:**
- 3.5 mm gap and 1.8 mm edge radius.
- Door cuts.
- Front and rear seams, given as an arch angle and a top position.
- Decklid line and fuel door.

**Front:** centre profile, plan sweep, splitter, grille, intakes, blade headlamps with L-shaped DRL.

**Rear:** centre profile, full-width split tail-light bar, plate recess, diffuser with strakes, quad exhaust.

**Other:** mirrors and aero.

**Design views** (`benchmarks/v2/phase2b/design_views/`):
- `design_views_orthographic.svg` / `.png`: side, top, front and rear at 1:20, third angle, dimensioned in mm.
- `design_views_perspective.png`: the design-curve network.
- `design_views_truth.json`: the drawn extents used by the round trip.

## 4. Phase 2B.2: panelized exterior

**Code:** `foundry/automotive/`, made of:
- `spec.py`: the section field S(x, t).
- `layout.py`: the patch-layout mesher.
- `coupe.py`: the body regions.
- `assemble.py`: panels and parts.
- `parts.py`: wheels, apertures and inserts.
- `validate.py`, `blender_build.py`, `blender_validate.py`, `views.py`.
- `phase2b.py`: the runner.

All of it is generic to the spec, so a second vehicle is a new spec file.

**Main region.** A section field is built from seven landmarks per station (rocker bottom, rocker crease, widest, belt, greenhouse base, rail, centreline):
- Bézier segments, with shortened handles at the designed creases.
- Tabulated, with bicubic interpolation.
- **New:** the interpolation never reaches across a crease landmark. The old stencil overshot next to the roof-rail crease and folded the surface at the windshield-base corner, giving a 179° dihedral.

28 named patches are meshed by Coons interpolation. Edge counts are balanced across opposite sides, and edges are sampled uniformly in arc length.

**Nose and tail.** Each is a Gordon surface: centre profile, side boundary and plan-swept w-curves.
- **New:** the interior blends against a smoothed side boundary, so the arch/seam corner stays on the boundary instead of creasing the whole bumper. Defect candidates fell from 151 to 25 (front) and from 147 to 48 (rear).
- Apertures are cut for the grille, intakes, headlamps, tail lamps and plate.

**Panels.** Each panel is shrunk by half the gap plus the edge radius. Its edge is rolled with a 3-segment quarter-round, and a return flange is added. Flange depth depends on what the edge meets: arch 42 mm, underside 16 mm, panel 9 mm, aperture 14–55 mm.

**Components:**

| Group | Parts |
| --- | --- |
| Body (centre) | hood, roof, decklid, front bumper, rear bumper |
| Body (per side) | front fender, door, sill, quarter, pillars |
| Trim and glass | belt seal, B-pillar trim, cowl; windshield, side glass, backlight |
| Wheels (pivot hierarchy `steer_*` / `susp_*` → `wheel_*`) | tyres with sidewall bulge and tread grooves, split-spoke rims, discs, calipers |
| Lamps | headlamp lens, housing, projectors and DRL; tail-lamp lens, housing and light guides |
| Grille and intakes | grille surround and slats; intake ducts and fins; plate recess and plate |
| Under the car | wheel-well liners, underbody |
| Aero | splitter, side skirts, diffuser and strakes |
| Details | quad exhaust, mirrors, flush door handles |
| Placeholder | an 8-box cabin placeholder (2B.5 not started) |

**Export hygiene (new).** Coincident vertices are welded. Any quad whose worse diagonal would give a needle is split along its better diagonal. This removed 312 zero-area triangles (rim lathe seams) and 2 needles (belt seal) that the first export validation caught. The empties carrying the wheel pivots are now exported too.

## 5. Results

### 5.1 Validation (measured; `benchmarks/v2/phase2b/phase2b_summary.json`, `exterior_validation.json`, `export_validation.json`)

| Check | Result |
| --- | --- |
| Components / faces / vertices | 82 / 279,074 / 289,034 |
| Needles / degenerate polygons (quads checked on both diagonals) | 0 / 0; worst area ratio 0.00136 (threshold 0.001) |
| Mirror symmetry (15 L/R pairs) | max deviation 0.0 m |
| GLB re-import | 82 objects, 557,172 triangles, 0 needles, 0 zero-area, 0 missing; pivots at the wheel centres |
| FBX re-import | 82 objects, 557,172 triangles, 0 needles, 0 zero-area, 0 missing; pivots at the wheel centres |

### 5.2 Continuity

Measured on the unfinished design surfaces. Classification rule (inferred): an edge with dihedral above 8° is an intended crease when both of its vertices lie on a crease landmark.

| Region / panel | Dihedral p99 / max | Sharp edges |
| --- | --- | --- |
| hood, roof, decklid, sill, cowl, pillars | p99 ≤ 5.7° | none above 8° |
| fender / door / quarter | p99 ~7.3° | 182 / 97 / 171, all on belt (T3) or greenhouse-base (T4) creases |
| front bumper | 5.7° / 36.8° | **25 defect candidates** at the K corner (side seam meets the hood shut line) |
| rear bumper | 4.3° / 23.9° | **48 defect candidates** at the Kr corner |
| headlamp / tail-lamp apertures | 10.3° / 30.7°; 2.7° / 12.1° | 27 / 5 defect candidates at aperture corners |
| windshield | 1.3° / 8.6° | 2 at the base corner |

**Seams (G1 across panel boundaries):**
- 11 of 12 shared boundaries are either within 5° or are shut lines placed on a designed crease. Examples: roof/pillar on the rail crease, at 47.6°; door/belt seal on the greenhouse-base crease, at 38°.
- The A-pillar / cowl boundary (10.7°) is a defect candidate.

### 5.3 Package

Measured from the generated mesh, against the design input.

| Property | Measured | Spec | Δ |
| --- | --- | --- | --- |
| Length | 4.4768 m | 4.48 m | −3.2 mm |
| Height | 1.2351 m | 1.235 m | +0.1 mm |
| Wheelbase | 2.650 m | 2.65 m | 0.0 mm |
| Front / rear track | 1.665 / 1.645 m | same | 0.0 mm |
| Front / rear overhang | 0.9562 / 0.8706 m | 0.96 / 0.87 m | −3.8 / +0.6 mm |
| Tyre diameter F / R | 0.6935 / 0.7104 m | same | 0.0 mm |
| Body width | 1.9802 m | 1.96 m | **+20.2 mm** (backlog `P2B_WIDTH_OVERSHOOT`) |

The width overshoot comes from the section field bulging about 12 mm per side past the widest-line landmark at the rear haunch. The design sheet drawn from the same field shows the same width.

### 5.4 Timings (measured, one full run)

| Step | Time |
| --- | --- |
| Design views | 1.7 s |
| Round trip | 5.3 s |
| Exterior build | 8–65 s, depending on machine load |
| Validation | 57–122 s |
| Blender (4 render passes, GLB and FBX export) | 337 s |
| Export validation | 8.4 s |

Everything runs locally: Python, numpy and Pillow, plus Blender 5.3. No cloud services or paid APIs are used.

## 6. Evidence and how to rebuild

```powershell
python -m foundry phase2a2
```

```powershell
python -m foundry phase2b
```

```powershell
python -m pytest tests -q
```

`phase2b` accepts `--blender PATH` or `--no-blender`, and reads `FOUNDRY_BLENDER`. Its build intermediates go to `workspace/phase2b/` (gitignored).

**Published evidence:**

- `benchmarks/v2/phase2a2/`:
  - per-fixture `ingestion_report.json` and `ingestion_overlay.png`;
  - `scale_roundtrip/`;
  - `phase2a2_summary.json`;
  - `ATTRIBUTION.md`.
- `benchmarks/v2/phase2b/design_views/`: the sheet (SVG and PNG), the perspective view, the truth file and both round-trip reports.
- `benchmarks/v2/phase2b/renders/`:
  - `clay_*`: front, rear, side, top, perspective front and perspective rear, under a neutral studio;
  - `paint_*`: the same six views;
  - `wire_*`: side, front, rear, top and perspective front;
  - `zebra_*`: reflection lines.
- `benchmarks/v2/phase2b/comparisons/phase2a1_vs_phase2b_*.png`: six views, Phase 2A.1 (39882d8) against Phase 2B.
- `benchmarks/v2/phase2b/assets/zp_kestrel_gt_exterior.glb` and `.fbx`.

**Open items** (also in `docs/regression_backlog.md`):

| ID | Severity | Item |
| --- | --- | --- |
| `P2B_CONT_END_REGION_CORNERS` | major | nose and tail corner kinks |
| `P2B_CONT_LAMP_APERTURES` | minor | lamp aperture corners |
| `P2B_SEAM_PILLAR_COWL` | minor | A-pillar / cowl seam |
| `P2B_THIN_QUADS_WEDGES` | minor | rows compressed in wedge patches |
| `P2B_WIDTH_OVERSHOOT` | minor | body width +20 mm over spec |
| `P2B_INTERIOR_PLACEHOLDER` | major | cabin is a placeholder |
| `P2B_VISUAL_GAP_TO_TARGETS` | major | short of the owner's visual targets |

## 7. Owner visual targets and honest comparison (manually reviewed)

**How the four owner images are used:**
- They are kept in `references/private_visual_targets/`, which is gitignored and never published.
- They were used only as quality targets: proportion style, surface complexity and topology density.
- No dimension, curve or shape was taken from them.
- The raster blueprint was also used privately to test raster ingestion. Only hashes and status are published.

**Comparison sheets.** Side-by-side sheets (target | Kestrel GT) were generated locally in `references/private_visual_targets/comparisons/` and shown to the owner directly.

**Where the exterior still falls short of the targets** (manually reviewed, not a score):
- The body sides are flat, with little volume change through the doors.
- The body side stands tall above the wheels; the targets have a lower, wider stance.
- There is no sculpted intake or haunch geometry comparable to the clay and studio references.
- Mirrors and handles are simple.
- The cabin is a placeholder.

## 8. Decision needed

Is the exterior a sufficient basis to continue, or should surfacing and stance be iterated first? The owner decides. As instructed, no interior, texture or runtime production starts until the exterior is accepted.
