# Regression and Remediation Backlog

Open items carried across phases. Generated from the skill audit, the Phase 1 baseline report and the Phase 2A evidence; the machine-readable copy is `benchmarks/v2/regression_backlog.json`. Nothing here is resolved yet.

## Phase 1: V1 baseline failures

| ID | Severity | Summary | Evidence |
| --- | --- | --- | --- |
| `V1_UE5_COLOUR_CAST` | critical | The preserved UE5 capture is flooded blue and surfaces read as untextured. Root cause not yet diagnosed (material binding, sky light and exposure are all candidates). | benchmarks/rainy-alley-showcase/ue5_dusk_alley.png blue dominance B/RG=2.37 vs reference limit <=1.45 |
| `V1_WEBGL_CONSOLE_ERRORS` | minor | 3 console errors during load and play. | Failed to load resource: the server responded with a status of 404 (Not Found) @ http://127.0.0.1:32602/favicon.ico |
| `V1_NO_SKINNED_CHARACTER` | critical | The runtime scene has no skinned mesh, so there is no visible character, locomotion or IK as in showcase_urban_action.gif. The game is first-person only. | scene_probe: 142 meshes, 0 skinned |
| `V1_NO_VEHICLE_ASSET` | critical | No vehicle mesh or wheels exist in the runtime scene; arcade_vehicle mode moves an invisible camera. Nothing in the pipeline produces a car comparable to showcase_street_racer.gif. | scene_probe: vehicle-named nodes 0, wheel-named nodes 0 |
| `V1_NO_RUNTIME_PARALLAX_SHADER` | major | Parallax interiors are baked to a flat emission texture on export, and neither runtime builder assigns a parallax shader, so windows show no interior depth in WebGL or UE5. | blender_factory.py:231 bakes EMIT; no 'parallax' reference in webgl_scaffold.py or ue5_headless_import.py |
| `V1_HARDCODED_CORRIDOR_SUPPORT_HEIGHT` | major | Ground height is hard-coded for one straight corridor (sidewalk where /z/ > 2.32), so curbs, ramps and any other street layout are wrong. | webgl_physics_controller.js:124-126 getSupportY() returns Math.abs(z) > 2.32 ? 0.15 : 0.0 |
| `V1_VEHICLE_CAMERA_IGNORES_HEADING` | major | In arcade_vehicle mode the heading only moves the body; the camera never follows it, so steering does not turn the view. | vehicleHeading is referenced only at webgl_physics_controller.js:57, 483 and 487 |
| `V1_UE5_PLAYTEST_IS_COLLISION_SWEEP` | major | The UE5 'playtest' sweeps a capsule between checkpoints and captures a still; no gameplay runs and no gameplay video is produced. | ue5_headless_import.py:548-568 walk_route() uses capsule_trace_single_for_objects |

## V1 skills: contract remediation

| ID | Severity | Summary | Evidence |
| --- | --- | --- | --- |
| `SKILL-aaa-game-director` | minor | aaa-game-director is executable contract incomplete; missing: execution_contract, dependency_requirements, executable_implementation, input_output_schemas, examples, rejection_criteria, automated_tests | python -m foundry audit-skills |
| `SKILL-aaa-vfx-foundry` | minor | aaa-vfx-foundry is executable contract incomplete; missing: execution_contract, dependency_requirements, executable_implementation, input_output_schemas, examples, rejection_criteria, automated_tests | python -m foundry audit-skills |
| `SKILL-cinematic-atmosphere-and-fx` | major | cinematic-atmosphere-and-fx is documentation only; missing: execution_contract, dependency_requirements, executable_implementation, input_output_schemas, examples, rejection_criteria, automated_tests | python -m foundry audit-skills |
| `SKILL-gameplay-physics-and-audio` | minor | gameplay-physics-and-audio is executable contract incomplete; missing: execution_contract, dependency_requirements, executable_implementation, input_output_schemas, examples, rejection_criteria, automated_tests | python -m foundry audit-skills |
| `SKILL-parallax-interior-baker` | minor | parallax-interior-baker is executable contract incomplete; missing: execution_contract, dependency_requirements, executable_implementation, input_output_schemas, examples, rejection_criteria, automated_tests | python -m foundry audit-skills |
| `SKILL-photoreal-kitbash-director` | major | photoreal-kitbash-director is documentation only; missing: execution_contract, dependency_requirements, executable_implementation, input_output_schemas, examples, rejection_criteria, automated_tests | python -m foundry audit-skills |
| `SKILL-trim-sheet-and-orm-baker` | minor | trim-sheet-and-orm-baker is executable contract incomplete; missing: execution_contract, dependency_requirements, executable_implementation, input_output_schemas, examples, rejection_criteria, automated_tests | python -m foundry audit-skills |
| `SKILL-urban-connector-and-dress` | minor | urban-connector-and-dress is executable contract incomplete; missing: execution_contract, dependency_requirements, executable_implementation, input_output_schemas, examples, rejection_criteria, automated_tests | python -m foundry audit-skills |
| `SKILL-world-ground-and-road-architect` | minor | world-ground-and-road-architect is executable contract incomplete; missing: execution_contract, dependency_requirements, executable_implementation, input_output_schemas, examples, rejection_criteria, automated_tests | python -m foundry audit-skills |

## Phase 2A: open defects and gaps

| ID | Severity | Summary | Evidence |
| --- | --- | --- | --- |
| `P2A_GLB_FBX_NEEDLE_TRIANGLES` | major | Exported FP01 body shell keeps 56 needle triangles (of 80,740) after triangulation, in both GLB and FBX; phase2a_gate_passed is false. In-Blender polygon source passes. | benchmarks/v2/phase2a/assets/export_glb_validation.json |
| `P2A_ARCH_LIP_BEVEL` | minor | Bevelling the wheel-arch boolean cut on the lofted skin produced needle faces, stepped lips or self-intersections in all variants tried; lips ship as crisp edges. | docs/phase2a_report.md |
| `P2A_END_CAP_PADS` | minor | Nose and tail are closed by shrinking end rings and a triangle-fan cap; they read as flat pads in the front and rear renders. | benchmarks/v2/phase2a/renders/fp01_front.png |
| `P2A_SINGLE_SURFACE_BODY` | major | The body is one lofted surface: no separate greenhouse, glass, panel gaps, lights or character creases yet. | benchmarks/v2/phase2a/renders/fp01_persp_front_left.png |
| `P2A_MICRO_FACES` | minor | Boolean cuts leave sub-millimetre faces (reported as micro_faces_edge_lt_0_5mm in the shell validation). | benchmarks/v2/phase2a/fp01_validation.json |
| `P2A_SYNTHETIC_REFERENCES` | minor | The FP01 reference sheets are drawn from a design intent written for this test, not from an outside blueprint; calibration has not yet been exercised on scanned or photographed drawings. | references/phase2a/coupe_fp01/ |
| `P2A_TOP_VIEW_MIRROR` | minor | The top-view convention is a mirror image (+Y up with the nose left). Harmless for symmetric bodies; asymmetric assets would need the true orientation. | foundry/geometry/silhouette.py |
| `P2A_SKILLS_NOT_STARTED` | major | automotive-surface-engineer, organic-mesh-engineer and pbr-material-master are not started and are not counted. | python -m foundry audit-skills |

