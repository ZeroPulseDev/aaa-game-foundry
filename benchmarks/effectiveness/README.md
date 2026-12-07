# Paired production effectiveness benchmark

**Status:** prepared. Both production arms and blind review are pending. The supplied drawings are benchmark inputs. They depict original design intent and have no associated game output. They use the repository license.

## Frozen tasks

| Task | Identical user-facing input | Native result |
|---|---|---|
| Estuary Workshop Entry | [Prompt](inputs/estuary-entry.txt) and [reference image](inputs/estuary-entry.png) | One authored architectural bay with a controlled first-person approach, a functional sliding entry and traversable threshold |
| Pivot Inspection Lamp | [Prompt](inputs/pivot-lamp.txt) and [reference image](inputs/pivot-lamp.png) | A separate non-weapon hero prop with editable source, native material assignments and a working on/off interaction that alters actual light |

The [manifest](manifest.json) pins the exact inputs. Send the prompt bytes and attached image bytes to both arms. Provide the common acceptance criteria below identically to both arms as a shared runner brief. Neither arm can see the other arm's output, reasoning, repairs or review packet before both are sealed.

## Controlled execution

1. Run each task twice with one compatible vision-capable model and one pinned model identity, provider build, client version, reasoning configuration, context policy and seed if supported. Start each run as a fresh session. Record unsupported controls explicitly. Use one controlled order for the first pair and reverse it for the second. Report these two paired cases as a pilot with no general uplift claim.
2. Give both arms the same host, driver, exact tools, clean engine template, renderer settings, licensed asset snapshot, optional pre-approved network access, time budget and generic project tools. For the pilot use original content, the supplied drawings, and the same clean engine template. If a common asset folder is added before launch, freeze its bytes and rights for both arms. No spending and no private project material.
3. The treatment workspace receives this repository at the audit checkpoint with its canonical operating contract, professional workflows, skills, CLI and optional local MCP. Pin discovered copies to the treatment snapshot and record their hashes. The control has the same shell, same native tools and common brief, with Foundry instructions, skills, imports, paths and MCP absent. Disable host-global Foundry registrations in the control's isolated profile. Audit accessible discovery paths before launch. Never edit the user's global configuration for isolation.
4. Use four isolated project roots, separate GPU-heavy jobs in time, and identical clean copies of an engine template. Use copied shader caches from a common prewarmed snapshot or separate equally cold caches. Time shared setup separately. Recheck CPU, system RAM, VRAM, workspace disk and the existing resource guard before each costly phase. Capture blockage and stop the affected pair if either arm cannot run under equivalent conditions. No replacing Unreal with CPU previews or switching to a smaller brief in one arm.
5. Lock reference-derived dimensions and camera transforms before production. Keep the same render size, exposure and neutral and intended lighting conditions across both arms. A reviewer can choose the shared crop when both projects use the same metric coordinates. Keep camera paths and input checks available as shared instructions. Use default playable game settings from the common template or pin explicit overrides for both. Preserve editor-versus-packaged scope in every capture and performance log.
6. Each run has **120 elapsed minutes**, including at most two repair passes. Record external waits separately. End both runs at the same ceiling. Expose the same model settings, context and generation budget to both arms where supported. Count observed token usage and tool calls separately and leave unavailable values null. A run that cannot produce all required evidence is incomplete. Preserve its artifacts and timed blockers.
7. Blind-review pairs which have comparable required captures. A different person assigns random labels and removes treatment information. Reviewers independently record per-criterion preference, tie or insufficient evidence with evidence IDs and specific defects. Reveal arm identities after judgments are fixed. Report paired wins, losses, ties and missing evidence alongside time, usage and outcome changes. Do not synthesize a global realism score.

## Common acceptance checks

| Dimension | Estuary Workshop Entry | Pivot Inspection Lamp |
|---|---|---|
| Reference fidelity | Recognizable framed entry, repeat of elements under the deep eave, narrow recess, drainage at the approach, intended warm and cool contrast | Recognizable hood, diffuser and weighted base, two readable articulated links, three distinct material families |
| Geometry | From neutral front and three-quarter views, inspect bevels, eave depth, visible joinery, the physical threshold, raised hardware, collision and fit when open | Inspect close silhouette, edge breaks, component hierarchy, hinge locations, surface shading, dimensions and contact with the test bench |
| Materials and composition | Green enamel, timber, mineral wall and worn paving retain distinct physical response. Dampness has localized transitions. Capture matching neutral and intended lighting from the approach and side | Enamel, brushed metal and diffuser respond distinctly under neutral and intended lighting. Capture the same close view with the light on and off |
| Functional completeness | From reset, walk up, press the switch, see the door and collision update, cross the threshold, then reset and verify the closed path blocks entry | From reset, press the switch, verify the scene light and indicator on, press again for off, and reset. Record runtime play and output state changes |
| Technical evidence | Editable sources as applicable, playable native project, provenance, asset bindings, camera and collision observations, unedited captures and state checks | Editable source, independent native project or fixture, source rights, material assignments, unedited captures and state checks |

Record active wall time, total elapsed time, corrective rounds attempted, model/tool use, CPU/GPU frame times when observable, RAM/VRAM peaks, package/project size and authoring time. Runtime capture target is 1920×1080 with an identical graphics profile and a common 30-second repeatable route after warmup. Report median and p95 frame times and build scope when measured. Reviewers may reject cosmetic differences that hide geometry, material or functional defects.

Use metres in the camera instructions and apply the engine's normal metre conversion. The entry threshold is centred at the origin with the approach along negative Y. Camera positions for the matched framing are (0, −4.5, 1.62) and (2.0, −2.8, 1.62), looking at (0, 0, 1.30) with horizontal FOV 72°. Approach the switch, operate the door, cross, and reset. The lamp base is centred at the origin in prop-local coordinates. Capture from (0.90, −1.25, 0.55) looking at (0, 0, 0.29) with horizontal FOV 45°. Preserve these poses for matching lighting and toggle states. Record individually any additional complementary views.

## Activation trace

Keep an append-only, local JSON Lines log for both arms. Each entry carries `run_id`, `task`, `sequence`, `time_utc`, `event`, `component`, `source_id`, optional `source_sha256`, optional `input_sha256` and `output_sha256`, `receipt_id`, `outcome` and a short rationale. Sources and receipts use run-relative or opaque IDs. Separate events for registration, discovery, document/section loaded, route selected, invocation, result, and contribution. Optional tool and resource details can be fields rooted in the invocation receipt. A real source read proves document loading. A process, MCP response or signed tool receipt proves invocation. A contribution needs a decision citing the read section or an output hash consumed by the accepted result. Mark missing events unknown. Use the control log for equivalent native/custom steps to avoid undercounting work.

## Readiness and estimated resources

The current host found Unreal 5.8.1 and Blender 5.3 executables, a 12-thread CPU, an 8 GiB discrete GPU, 15.93 GiB system RAM and 116.72 GiB free on the project volume. The lightweight sample had 5.93 GiB host RAM free, 12.2% CPU load and about 6.94 GiB VRAM unallocated. A cold commandlet preflight admitted at 5.50 GiB including headroom. That threshold covers the existing commandlet estimate. Rendered editor workload and shader peaks need guarded admission and observation separately.

Budget up to **eight active production hours** for the four runs, plus comparable setup and blinded review. Reserve **20 GiB of workspace capacity** as a planning estimate for four small isolated projects, caches and captures. Use one editor or Blender job at a time, modest texture resolution where the target views support it, and a bounded 1080p capture. Actual run times, GPU peaks and download needs are unmeasured. Pin the model, client profile, clean native template, caches and permissions before starting. The audit checkpoint has no comparative quality data.

From the repository root, verify identical inputs before provisioning either workspace.

```powershell
python benchmarks/effectiveness/verify_inputs.py
```
