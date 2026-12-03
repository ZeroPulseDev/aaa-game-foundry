# Phase 2A.1 Report: Geometry Remediation

Branch `v2-dev`. Status: **remediation checkpoint, stopped for owner review.** Phase 2B (the production sports coupe) has not started. Visual realism is not scored here; that decision is the owner's.

## 1. Summary

- **Root cause of the 56 export slivers found.** All of them came from the exact-boolean wheel wells, none from the loft, the end caps or the exporter. The boolean split each well-liner face (about 270 mm deep and 9 mm wide) with a new vertex 0.15–0.5 mm from one corner. The resulting 5- and 6-sided polygons were not slivers themselves, so the in-Blender checks passed, but every triangulation of them produces a needle triangle. The re-imported GLB carries the same 56.
- **Fixed in the geometry, not the thresholds.** Wheel arches are now built into the cage topology:
  - lip and support loops on concentric arcs, with the surrounding grid relaxed harmonically;
  - a rolled lip (12 mm fillet) into a cylindrical liner, closed by a structured inner cap;
  - an underbody notch under each well.

  The boolean is gone from the body. Exported GLB and FBX each re-validate with **0 degenerate faces** on every mesh, and the Phase 2A gate now passes.
- **Front cap topology fixed.** The 104-spoke triangle fan is replaced by a domed structured quad patch, so the whole body is quads (maximum vertex valence 6).
- **New diagnostics:** zebra stripes (reflection lines, per pixel), a curvature map, curvature-continuity statistics, and a sliver tracer that compares Blender, triangulated and re-imported geometry.
- **Retopology implemented, not yet accepted.**
  - QuadriFlow retopology with projection, UVs and millimetre deviation works.
  - On the FP01 body its output still has self-intersections and needle faces at the well floor corners, so `retopology-and-uv-engineer` is not declared fully implemented.
  - LODs decimated straight from the validated shell pass at 25 % and 10 % but fail at 50 %.
- **Not done:** the external reference test. No licence-clear side/top/front set was found; the best candidate needs your decision (section 7).
- **Still a body shell, not a car.** There is no greenhouse, panels, lights, wheels or interior, and the nose and tail still read as flat pads. A smooth shell does not count as a vehicle; Phase 2B is where that work happens.

### Acceptance against the Phase 2A.1 requirements

| Requirement | Result |
| --- | --- |
| All existing 35 tests pass | yes: 46 of 46 pass (35 existing, 1 privacy test, 10 new Phase 2A.1 tests) |
| Regression tests reproducing the export slivers | yes: the legacy boolean path is rebuilt and its needles traced to the well seams |
| Zero unresolved slivers under the existing threshold | yes: 0 in GLB and 0 in FBX; the threshold is unchanged |
| No new degenerate faces, invalid normals or intersections | yes: 0 / 0 / 0 on cage, skin, shell and assembly |
| Reference fidelity and dimensions preserved | IoU 0.986 / 0.996 / 0.979; length −0.3 mm, roof −0.6 mm, width −9.8 mm (same shrink as Phase 2A) |
| GLB and FBX round trips validated separately | yes: both re-imported and validated independently |
| Neutral renders, wireframes, curvature diagnostics, before/after | yes: section 5 |
| Actual retopology before declaring the skill complete | implemented; fails acceptance on FP01, so not declared complete |
| Independently sourced reference test | **not done**: needs your decision (section 7) |

## 2. Root cause of the export slivers

Tool: `foundry/geometry/sliver_diagnostics.py`. Evidence: `benchmarks/v2/phase2a1/sliver_root_cause_phase2a.json` (the published Phase 2A asset) and `sliver_check_phase2a1.json` (the new asset).

| Stage | Phase 2A (boolean wells) | Phase 2A.1 (arches in topology) |
| --- | ---: | ---: |
| 1. Evaluated polygons in Blender | 0 needles | 0 |
| 2. Export triangulation | 56, all at wheel-well boolean seams | 0 |
| 3. Re-imported GLB | 56, identical | 0 |
| Source polygons of the needles | 38 pentagons, 17 hexagons, 1 quad, all well-liner faces | — |

A regression test (`test_legacy_boolean_wells_reproduce_export_slivers`) rebuilds the old boolean path and asserts the defect: the shell passes in Blender, the GLB has needles, and all of them trace to the wheel-well seams. A second test asserts the new path exports GLB and FBX with zero.

## 3. What changed in the geometry

`foundry/geometry/body.py` replaces "loft, then cut".

| Element | Implementation |
| --- | --- |
| Stations | Placed exactly where each liner cylinder meets the underbody, plus curvature-driven (adaptive) density elsewhere |
| Arch loops | Nested U-shaped grid paths around each arch: the lip loop and up to two support loops are placed on concentric arcs (radius = arch + 12 mm, +8 mm, +22 mm). Every vertex in a box around the arch is then relaxed harmonically in the side plane and re-projected onto the body surface |
| Rolled lip | Liner rows follow each lip vertex's angle. The first rows follow a 12 mm fillet from the side surface into the cylinder and are tagged as body panel; deeper rows are the liner |
| Well | Cylindrical liner down to 0.30 m depth, closed by a structured inner cap (Coons patch). The liner's end columns are the underbody grid vertices, so the well is open at the bottom where the tyre sits |
| Underbody | Notched under each well; the underbody loops are graded toward the rocker to match the lip fillet |
| End caps | Domed structured patches (Coons) instead of a triangle fan; stations stop short by the dome height so length is preserved |
| Short fenders | At least one blend loop is always kept. If fewer than two loops fit between the lip and the shoulder line, the builder raises an error instead of producing a crease |

**Design intent revised (recorded in the file).** The arch builder showed only about 3 cm of fender above the front wheel opening, which isn't a believable proportion. The front fender line was raised from 0.80 m to 0.855 m at the axle, and the reference sheets were regenerated.

Bugs found and fixed along the way:
- the side-surface lookup ignored the panel above the widest point, which caused 85° creases;
- liner rows twisted against the lip, causing 16 self-intersections;
- the domed caps made the body 29.7 mm too long;
- the rolled lip was tagged as liner, making the side opening 12 mm too large;
- relative paths resolved outside the repository after opening a `.blend`;
- Blender wrote the absolute `.blend` path, including the Windows username, into every rendered PNG. This was caught in the pre-push scan before Phase 2A was published, and rendering now disables all stamp metadata.

## 4. Results

Hardware: AMD Ryzen 5 5600X, RTX 3070 Ti, Blender 5.3.0, Windows 11. Evidence: `benchmarks/v2/phase2a1/`.

### 4.1 Validation

| Component | Faces | Quads / tris / n-gons | Key measurements | Result |
| --- | ---: | --- | --- | --- |
| Body cage | 14,320 | 14,320 / 0 / 0 | outer-skin dihedral p99 38.7° (limit 40°), fairness 1.63° / 1.09°, UV overlap 0, symmetric | pass |
| Body shell (Catmull-Clark ×1) | 57,280 | 57,280 / 0 / 0 | dihedral p99 17.3° (limit 20°), 0 self-intersections, 0 micro faces, UV overlap 0 | pass |
| Brake disc, hat | 8,180, 1,794 | — | unchanged from Phase 2A | pass |
| Assembly | — | — | 0 overlapping face pairs, GLB hierarchy round-trip exact | pass |
| **Exported GLB** | 114,560 shell triangles | — | 0 degenerate faces on shell, disc and hat | **pass** |
| **Exported FBX** | 114,560 shell triangles | — | 0 degenerate faces on shell, disc and hat | **pass** |

### 4.2 Fidelity and dimensions

| Measurement | Phase 2A | Phase 2A.1 |
| --- | --- | --- |
| Silhouette IoU side / top / front | 0.989 / 0.995 / 0.979 (original sheets) | 0.986 / 0.996 / 0.979 (revised sheets) |
| Length (reference 4.480 m) | 4.4798 m | 4.4797 m (−0.3 mm) |
| Roof height (reference 1.2684 m) | 1.2683 m | 1.2678 m (−0.6 mm) |
| Width (reference 1.980 m) | 1.9708 m | 1.9702 m (−9.8 mm; subdivision shrink, same as Phase 2A) |

### 4.3 Surface quality (`surface_diagnostics.py`, outer skin only)

| Measurement | Phase 2A | Phase 2A.1 |
| --- | ---: | ---: |
| Max curvature (1/m) | 7,353 | 47 |
| Curvature jump near arches, p99 (1/m) | 343 | 15.7 |
| Curvature jump near arches, max (1/m) | 7,350 | 24.4 |
| Shell faces / micro faces | 39,370 / 150 | 57,280 / 0 |
| Exported triangles | 80,740 | 114,560 (+42 %) |

The zebra stripes now continue unbroken over the arch lip into the well, where before they snapped at the cut. The curvature map shows the lip as one smooth band, where before it was a row of spikes. Mild stripe waviness remains on the side panel above each arch, in the relaxed zone.

### 4.4 Adaptive density (full Blender build per variant)

| Variant | Cage faces | Exported triangles | IoU side / top / front | Cage p99 | Result |
| --- | ---: | ---: | --- | ---: | --- |
| Cosine, 96 stations (Phase 2A layout) | 15,596 | 124,768 | 0.986 / 0.996 / 0.979 | 38.2° | pass |
| **Adaptive, 84 stations (default)** | 14,320 | 114,560 | 0.986 / 0.996 / 0.979 | 38.7° | pass |
| Adaptive, 64 | 12,000 | 96,000 | 0.986 / 0.995 / 0.979 | 39.8° | fail: fairness unmeasurable (too few stations outside arch zones) |
| Adaptive, 52 | 10,724 | 85,792 | 0.986 / 0.995 / 0.978 | 41.9° | fail: continuity and fairness |

Adaptive placement saves 8 % against the old layout with identical fidelity. Going lower fails surface checks long before the silhouette changes, so silhouette IoU alone would be a misleading guide to density. The triangle count is higher than Phase 2A because the wells and caps are now real quad topology instead of boolean n-gons and fans.

### 4.5 Retopology and LODs (`retopology-and-uv-engineer`)

| Output | Faces / triangles | Deviation mean / p95 / max | Silhouette top / front | Validation |
| --- | --- | --- | --- | --- |
| QuadriFlow retopology (target 20,000) | 19,339 quads | 0.47 / 2.2 / 19.3 mm | — | fail: degenerate faces, self-intersections at the well floor corners |
| LODs from the retopology (50 / 25 / 10 %) | 19,338 / 9,668 / 3,866 tris | p95 0.11 / 0.32 / 0.99 mm | — | first two fail self-intersection; 10 % passes |
| LOD from the shell, 50 % | 57,280 tris | p95 0.03 mm | 0.996 / 0.979 | fail: degenerate faces |
| LOD from the shell, 25 % | 28,640 tris | p95 0.13 mm | 0.996 / 0.979 | pass |
| LOD from the shell, 10 % | 11,456 tris | p95 0.39 mm | 0.996 / 0.979 | pass |

QuadriFlow refuses the legacy Phase 2A boolean shell: its precheck reports a manifold or orientation problem that Foundry's validators and Blender's manifold flags do not see. The cause was not identified. The tool reports the refusal and exits 1 instead of returning the unchanged mesh, and a test checks that behaviour.

### 4.6 Timings

| Stage | Seconds |
| --- | ---: |
| Calibration | 0.6 |
| Blender build, validation, renders and export | 147 (validation 114) |
| Export re-validation, GLB and FBX | 91 |
| Total | 242 |

## 5. Evidence images

All under `benchmarks/v2/phase2a1/`:

- **Before/after:** `comparisons/zebra_arch_before_after.png`, `zebra_persp_before_after.png`, `curvature_arch_before_after.png`, `arch_wireframe_before_after.png`, `arch_closeup_before_after.png`, `nose_topology_before_after.png`, `persp_before_after.png`
- **Neutral renders:** `renders/fp01_side.png`, `fp01_front.png`, `fp01_rear.png`, `fp01_top.png`, `fp01_persp_front_left.png`, `fp01_persp_rear_right.png`
- **Topology:** `renders/fp01_cage_wire_persp.png`, `fp01_cage_wire_side.png`, `fp01_nose_cage_wire.png`, `fp01_front_well_wire.png`
- **Diagnostics:** `diagnostics/zebra_{before,after}_{persp,side,arch}.png`, `curvature_{before,after}_{persp,side,arch}.png`, `curvature_{before,after}.json`
- **Data:** `fp01_validation.json`, `fp01_pipeline_summary.json`, `density_study.json`, `retopology_report.json`, `sliver_root_cause_phase2a.json`, `sliver_check_phase2a1.json`, `assets/` (`.blend`, `.glb`, export validation reports)

The Phase 2A evidence in `benchmarks/v2/phase2a/` is unchanged, including its failed export result.

## 6. Unresolved limitations

1. Retopology output fails validation on FP01 (well floor corners); collapse-decimated LODs fail at 50 %.
2. External reference ingestion is untested (section 7).
3. The body is a single lofted surface; the nose and tail read as flat pads, with a visible line where the cap meets the end rounding.
4. Mild zebra waviness above each arch, in the relaxed zone.
5. Fairness is measured on 28 of 92 stations, because the arch zones are excluded; there the zebra and curvature diagnostics are the check.
6. Cage continuity is close to its limit (38.7° against 40°), driven by the nose and tail.
7. The exported triangle count is 42 % higher than Phase 2A.
8. QuadriFlow rejects the legacy boolean shell for an unidentified reason.

All are in [`docs/regression_backlog.md`](regression_backlog.md) with the Phase 1 and V1 items, including the unexplained UE5 colour cast.

## 7. Decision needed: external reference set

The best licence-clear candidate is the [Shelby Cobra blueprint on Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Shelby_cobra_blueprint_i_01.svg) by Igor Križanovskij, a CC0 public-domain dedication from the Open Clip Art Library, 94 KB SVG.

It has top, front and rear orthographic views but **no side view**, and it is a line drawing, not a filled silhouette. Using it would need two pipeline additions: closing and filling line-drawing outlines, and a two-view calibration mode. Nothing has been downloaded. Options:

- approve this file for a partial (top and front) test, plus the line-drawing work;
- supply a side/top/front set you hold the rights to;
- defer to Phase 2B.

## 8. Next (on approval): Phase 2B

1. The external reference test, per the decision above.
2. `automotive-surface-engineer`: patch-based body panels, including:
   - greenhouse with A- and B-pillars and side windows;
   - sculpted fenders and hood contours;
   - bumpers;
   - panel gaps;
   - a designed nose and tail, replacing the pads.
3. Wheels and running gear: separate components with independent pivots and a steering hierarchy.
4. Detailed headlights, tail lights and cockpit.
5. First `pbr-material-master` slice.
6. Owner visual review before the asset is accepted.
