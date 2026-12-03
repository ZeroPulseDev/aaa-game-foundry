# Regression and Remediation Backlog

Open and resolved items carried across phases. Machine-readable copy: `benchmarks/v2/regression_backlog.json`.

## Phase 1: V1 baseline failures

| ID | Status | Severity | Summary | Evidence |
| --- | --- | --- | --- | --- |
| `V1_UE5_COLOUR_CAST` | open | critical | The preserved UE5 capture is flooded blue and surfaces read as untextured. Root cause not yet diagnosed (material binding, sky light and exposure are all candidates). | benchmarks/rainy-alley-showcase/ue5_dusk_alley.png blue dominance B/RG=2.37 vs reference limit <=1.45 |
| `V1_WEBGL_CONSOLE_ERRORS` | open | minor | 3 console errors during load and play. | Failed to load resource: the server responded with a status of 404 (Not Found) @ http://127.0.0.1:32602/favicon.ico |
| `V1_NO_SKINNED_CHARACTER` | open | critical | The runtime scene has no skinned mesh, so there is no visible character, locomotion or IK as in showcase_urban_action.gif. The game is first-person only. | scene_probe: 142 meshes, 0 skinned |
| `V1_NO_VEHICLE_ASSET` | open | critical | No vehicle mesh or wheels exist in the runtime scene; arcade_vehicle mode moves an invisible camera. Nothing in the pipeline produces a car comparable to showcase_street_racer.gif. | scene_probe: vehicle-named nodes 0, wheel-named nodes 0 |
| `V1_NO_RUNTIME_PARALLAX_SHADER` | open | major | Parallax interiors are baked to a flat emission texture on export, and neither runtime builder assigns a parallax shader, so windows show no interior depth in WebGL or UE5. | blender_factory.py:231 bakes EMIT; no 'parallax' reference in webgl_scaffold.py or ue5_headless_import.py |
| `V1_HARDCODED_CORRIDOR_SUPPORT_HEIGHT` | open | major | Ground height is hard-coded for one straight corridor (sidewalk where /z/ > 2.32), so curbs, ramps and any other street layout are wrong. | webgl_physics_controller.js:124-126 getSupportY() returns Math.abs(z) > 2.32 ? 0.15 : 0.0 |
| `V1_VEHICLE_CAMERA_IGNORES_HEADING` | open | major | In arcade_vehicle mode the heading only moves the body; the camera never follows it, so steering does not turn the view. | vehicleHeading is referenced only at webgl_physics_controller.js:57, 483 and 487 |
| `V1_UE5_PLAYTEST_IS_COLLISION_SWEEP` | open | major | The UE5 'playtest' sweeps a capsule between checkpoints and captures a still; no gameplay runs and no gameplay video is produced. | ue5_headless_import.py:548-568 walk_route() uses capsule_trace_single_for_objects |

## V1 skills: contract remediation

| ID | Status | Severity | Summary | Evidence |
| --- | --- | --- | --- | --- |
| `SKILL-aaa-game-director` | open | minor | aaa-game-director is executable contract incomplete; missing: execution_contract, dependency_requirements, executable_implementation, input_output_schemas, examples, rejection_criteria, automated_tests | python -m foundry audit-skills |
| `SKILL-aaa-vfx-foundry` | open | minor | aaa-vfx-foundry is executable contract incomplete; missing: execution_contract, dependency_requirements, executable_implementation, input_output_schemas, examples, rejection_criteria, automated_tests | python -m foundry audit-skills |
| `SKILL-cinematic-atmosphere-and-fx` | open | major | cinematic-atmosphere-and-fx is documentation only; missing: execution_contract, dependency_requirements, executable_implementation, input_output_schemas, examples, rejection_criteria, automated_tests | python -m foundry audit-skills |
| `SKILL-gameplay-physics-and-audio` | open | minor | gameplay-physics-and-audio is executable contract incomplete; missing: execution_contract, dependency_requirements, executable_implementation, input_output_schemas, examples, rejection_criteria, automated_tests | python -m foundry audit-skills |
| `SKILL-parallax-interior-baker` | open | minor | parallax-interior-baker is executable contract incomplete; missing: execution_contract, dependency_requirements, executable_implementation, input_output_schemas, examples, rejection_criteria, automated_tests | python -m foundry audit-skills |
| `SKILL-photoreal-kitbash-director` | open | major | photoreal-kitbash-director is documentation only; missing: execution_contract, dependency_requirements, executable_implementation, input_output_schemas, examples, rejection_criteria, automated_tests | python -m foundry audit-skills |
| `SKILL-trim-sheet-and-orm-baker` | open | minor | trim-sheet-and-orm-baker is executable contract incomplete; missing: execution_contract, dependency_requirements, executable_implementation, input_output_schemas, examples, rejection_criteria, automated_tests | python -m foundry audit-skills |
| `SKILL-urban-connector-and-dress` | open | minor | urban-connector-and-dress is executable contract incomplete; missing: execution_contract, dependency_requirements, executable_implementation, input_output_schemas, examples, rejection_criteria, automated_tests | python -m foundry audit-skills |
| `SKILL-world-ground-and-road-architect` | open | minor | world-ground-and-road-architect is executable contract incomplete; missing: execution_contract, dependency_requirements, executable_implementation, input_output_schemas, examples, rejection_criteria, automated_tests | python -m foundry audit-skills |

## Phase 2A: defects and gaps

| ID | Status | Severity | Summary | Evidence |
| --- | --- | --- | --- | --- |
| `P2A_GLB_FBX_NEEDLE_TRIANGLES` | resolved | major | Exported FP01 body shell keeps 56 needle triangles (of 80,740) after triangulation, in both GLB and FBX; phase2a_gate_passed is false. In-Blender polygon source passes. **Resolution:** Root cause: exact-boolean well cutters split liner faces next to their corners; every triangulation of those polygons gave a needle (evidence: benchmarks/v2/phase2a1/sliver_root_cause_phase2a.json). Wells are now built into the topology; exported GLB and FBX re-validate with 0 degenerate faces (benchmarks/v2/phase2a1/sliver_check_phase2a1.json). | benchmarks/v2/phase2a/assets/export_glb_validation.json |
| `P2A_ARCH_LIP_BEVEL` | resolved | minor | Bevelling the wheel-arch boolean cut on the lofted skin produced needle faces, stepped lips or self-intersections in all variants tried; lips ship as crisp edges. **Resolution:** Replaced by a rolled lip (12 mm fillet) with lip and support loops on concentric arcs; zebra stripes continue over the lip (benchmarks/v2/phase2a1/comparisons/zebra_arch_before_after.png). | docs/phase2a_report.md |
| `P2A_END_CAP_PADS` | partly_resolved | minor | Nose and tail are closed by shrinking end rings and a triangle-fan cap; they read as flat pads in the front and rear renders. **Resolution:** The 104-spoke triangle fan is replaced by a structured, domed quad patch (max vertex valence 6). The nose and tail still read as flat pads in renders; a designed nose and tail are Phase 2B work. | benchmarks/v2/phase2a/renders/fp01_front.png |
| `P2A_SINGLE_SURFACE_BODY` | open | major | The body is one lofted surface: no separate greenhouse, glass, panel gaps, lights or character creases yet. | benchmarks/v2/phase2a/renders/fp01_persp_front_left.png |
| `P2A_MICRO_FACES` | resolved_for_shell | minor | Boolean cuts leave sub-millimetre faces (reported as micro_faces_edge_lt_0_5mm in the shell validation). **Resolution:** Body shell now has 0 sub-millimetre faces. The brake disc keeps 0.4 mm bevel segments by design. | benchmarks/v2/phase2a/fp01_validation.json |
| `P2A_SYNTHETIC_REFERENCES` | open | minor | The FP01 reference sheets are drawn from a design intent written for this test, not from an outside blueprint; calibration has not yet been exercised on scanned or photographed drawings. | references/phase2a/coupe_fp01/ |
| `P2A_TOP_VIEW_MIRROR` | open | minor | The top-view convention is a mirror image (+Y up with the nose left). Harmless for symmetric bodies; asymmetric assets would need the true orientation. | foundry/geometry/silhouette.py |
| `P2A_SKILLS_NOT_STARTED` | open | major | automotive-surface-engineer, organic-mesh-engineer and pbr-material-master are not started and are not counted. | python -m foundry audit-skills |

## Phase 2A.1: new findings

| ID | Status | Severity | Summary | Evidence |
| --- | --- | --- | --- | --- |
| `P2A1_RETOPO_SELF_INTERSECTION` | open | major | QuadriFlow retopology of the FP01 shell (target 20k: 19,339 quads, mean deviation 0.47 mm) fails degenerate-face and self-intersection checks at the front well floor corners; the retopology skill is not accepted for this asset. | benchmarks/v2/phase2a1/retopology_report.json |
| `P2A1_LOD_DEGENERATE` | open | major | LODs decimated from the validated shell keep the silhouette and pass at 25 % (28,640 tris) and 10 % (11,456 tris), but the 50 % LOD fails the degenerate-face check; LODs from the retopology fail self-intersection at 50 % and 25 %. | benchmarks/v2/phase2a1/retopology_report.json |
| `P2A1_QUADRIFLOW_REJECTS_LEGACY` | open | minor | QuadriFlow's manifold/orientation precheck rejects the legacy Phase 2A boolean shell although Foundry validators and Blender manifold flags pass it; root cause not identified. The legacy mesh is superseded. | workspace run log |
| `P2A1_EXTERNAL_REFERENCE_NOT_TESTED` | open | major | Reference ingestion has not been tested on independently sourced drawings. The best licence-clear candidate found (CC0 Shelby Cobra blueprint, Wikimedia Commons) has top, front and rear views but no side view, and is a line drawing (needs outline filling). Awaiting owner decision before any download. | docs/phase2a1_report.md |
| `P2A1_FAIRNESS_COVERAGE` | open | minor | Fairness is measured on 28 of 92 stations; arch zones and end rounding are excluded because they are deliberately warped. | benchmarks/v2/phase2a1/fp01_validation.json |
| `P2A1_RELAXATION_WAVINESS` | open | minor | Zebra stripes show mild waviness on the side panel above each arch, where the grid is harmonically relaxed. | benchmarks/v2/phase2a1/comparisons/zebra_arch_before_after.png |
| `P2A1_CAGE_CONTINUITY_MARGIN` | open | minor | Cage outer-skin dihedral p99 is close to the 40 deg limit; the remaining sharp edges are at the nose and tail end rounding. 64 or fewer adaptive stations exceed it. | benchmarks/v2/phase2a1/density_study.json |
| `P2A1_DESIGN_INTENT_REVISED` | open | minor | The FP01 design intent was revised: the front fender line rose from 0.80 m to 0.855 m at the axle, because the arch builder showed only ~3 cm of fender above the front wheel opening. Reference sheets were regenerated. | references/phase2a/coupe_fp01/design_intent.json |

