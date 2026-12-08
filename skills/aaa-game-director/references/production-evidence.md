# Production Director V2.1 evidence

Use the existing quality contract and inspector for production and frontier requests. Draft the brief from the user's short prompt and reference. Author assets directly in Blender, Unreal, Unity or another suitable tool and bring back evidence of the actual work. Only claim a machine-checked stage from a passing inspector receipt.

## Scope and receipt order

1. Compile `intel.quality_contract` with `director.version: "2.1"`. Every subject has requirements, a visual `role` and a `scale` of `component`, `asset`, `family` or `scene`. Use `includes` for lower-scale dependencies. Give each unused scale a reason in `excluded_scales`. An assembled segment or asset proves its own requirements. A wheel, rig or storefront review cannot replace a car, gameplay or street review.
2. For each non-exempt subject, include a materials requirement with a `material_graph` check. Give scoped `material_exemption` reasons where a subject has no applicable surface check. For visual requirements use `director.components[].features` keyed by requirement ID, with `true` for required features and `false` for explicitly flexible scope. Attributed and artistic requirements default to required. In the review record each feature as `present` or `omitted` with an observation. Optional omissions require an impact statement. Required omissions block readiness.
3. Run `intel.inspect` with `director.stage: "plan"` using only briefs and the compiled contract. Save the full inspection receipt before representative work starts. Later stages carry the receipt in `director.plan`. The inspector verifies its content digest, stage, scope and issuance time. Record actual UTC `started_at` and `finished_at` for each produced revision and `captured_at` and `reviewed_at` for frames and reviews. Use `Z` timestamps with fractional seconds when events are close together.
4. At `stage: "replicate"`, name the repeated `component`. Give it `representative: {revision, review}` and a distinct `family_review` if its contract names `family`. Set `family` to a family-scale subject whose `includes` lists the repeated subject. For supporting repeats that do not merit a contrasting family, record a `family_exemption` with the reference reason. The family review repeats the revision and review fields, declares `subject`, and carries `variants` with unique IDs, revisions, independent diagnostic captures in `view`, and `differences` tied to substantive silhouette, structure, layout, use or behavior. Inspect at least two different samples and an assembled segment. For buildings, compare setback, roof, openings, material boundaries, use, service connections and near/midground occlusion as applicable. Color, title or random scaling alone is insufficient. Preserve modular reuse and efficient instancing for appropriate repeats. Save the full replication receipt in `director.clearances[subject]` for delivery.
5. For delivery provide each current artifact's `revision: {source, started_at, finished_at, outputs, final_render}`. `source` and optional `outputs` are root-relative file pointers with SHA-256. `final_render` matches the exact `path` and `sha256` of the intended view. Send final reviews separately per subject. Bind `artifact_sha256` to the current inspection's value for the subject. For a new revision, recompute the inspection hash and re-review the affected scopes. A changed child changes its enclosing artifact hash. The inspector opens declared files and verifies their bytes. It rejects clearance issued after replication began and captures made before the reviewed revision finished.
6. Each review has `review_id`, `verdict`, `artifact_sha256`, `reviewed_at`, `views`, feature observations when applicable, and a material observation unless exempt. Use `neutral_detail` and `intended_detail`, and `profile` and `construction` for hero work. Use independent frames across scales. Scene reviews add `practical_detail`. The neutral, practical and intended shots share renderer, `camera`, `pose_sha256`, `focal_length_mm` and `exposure_ev`. Observe reflections, visible structure and atmospheric separation before attributing any effect. Declare `lookdev: true` for other subjects that need the same comparison.
7. Save each PNG under its own SHA-256 filename under the evidence root. Copy the rendered bytes to this content-addressed path without overwriting a different file. Keep prior rejected and superseded views, with their capture metadata and a reason, in `review.superseded_views`. The inspector checks files still exist with matching bytes. Keep original receipts and record the deficiency, intervention, affected dependents and outcome within the existing bounded repair workflow.
8. Declare `runtime_mode: "route"` where completion of an authored route matters, or `"interaction"` for a scoped native interaction. For a route, declare ordered IDs in `runtime.params.route` on the existing runtime requirement. Native evidence includes the current native `build` file pointer from `revision.source` or `revision.outputs`, `executed_at`, `verification: "authored-route"`, `completed: true` and the same ordered `checkpoints`. Preserve the input, observed outcome and exact build. A movement smoke test, offline collision probe or editor assembly receipt cannot fulfill a playable route gate.

## Material graph evidence

Read connected material slots using native APIs. In Blender, the bundled `scripts/inspect_blender_material.py` observes evaluated faces, actual Principled sockets, image links, color spaces, UV maps, Mapping node scale and tangent decode. From the Python console of the already open, saved scene, load the script with `runpy.run_path` and call `capture(root, regions, out, intent)`. `regions` maps the review IDs to `(object name, material slot index)`. `intent` is keyed by region, with optional `values` (channel-to-reason) and `unused` (texture-node-to-reason) maps. The function writes a fresh JSON file and returns its root-relative pointer. Use tested project-native inspection for unsupported graphs, linked materials or other renderers. Keep provenance and textures within the evidence root or use packed textures.

In `material_graph.params`, declare `regions` and `channels` mapping `base_color`, `roughness`, `metallic` or `normal` to `texture`, `value` or `graph`. Use `texture` when a map is required. `value` requires the observed socket value and reason. `graph` covers supported procedural input; a scalar still needs explicit `value` intent. Optional `native_renderer` requests a specific editor. Attach `artifact.material_graph`, or `artifact.material_graphs[renderer]` when inspecting source and native material mappings separately. A pointer's optional `source` can identify the actual native file in `revision.outputs`.

The JSON snapshot contains `inspector`, `renderer`, `source_sha256`, `regions` (each with assigned material ID, observed face count and available UV maps), and `materials`. Each material has a shader name, supported status, `channels` pointing to observed input nodes, `nodes`, and `unused` texture reasons. Observed nodes are `texture` (coordinates, scale, color space and file pointer or packed digest), `value` (value and intent), `operator`, or `tangent_normal`. Operators and tangent decoders have upstream IDs in `inputs`. Report only active graph paths from the actual output. Validate native slots and instance overrides when applicable. This checks reachability, source linkage and reported assignments. Inspect the actual surface to judge texture detail, reflections and artistic fidelity.

Use the existing inspector command with `--require-production-gate`. Ready delivery returns `owner-review-required`. Keep render or runtime blockers open. Hashes check integrity and declared lineage. Dates, camera metadata and attributed reviews are recorded observations. The checker cannot reconstruct an unrecorded edit, authenticate a self-authored observation, or grade artistic quality.

## Legacy V2 replay

Use the existing quality contract and inspector when the Foundry checkout is available. Native design and authoring can provide the inputs without using Foundry's geometry, planning, MCP or recipe runners. An installed skill without the checkout can still apply the same review stops and record evidence. Claim a machine-checked gate only from its actual receipt.

## Before construction

Create a normal `intel.quality_contract` with authored requirements per applicable pillar and a director section:

```json
{
  "version": 2,
  "components": [
    {"id": "street_bay", "role": "hero", "repeated": true},
    {"id": "market_street", "role": "scene"}
  ],
  "target_renderer": "unreal-5",
  "runtime": "market_walkthrough"
}
```

These IDs refer to the scope of the normal quality contract. Give every declared component at least one requirement. The runtime ID names a requirement with a live `runtime` check such as `runtime-playtest` or `browser-runtime`. For an asset-only deliverable with no agreed runtime, supply `runtime_exemption` with a specific reason in place of `runtime`. A renderer block is reported as a blocker. A component whose material observation is genuinely outside scope may declare `material_exemption` with a reason.

Send the compiled contract and the normal inspector inputs to `intel.inspect`. The optional `spec.director` object has `stage`, `components` and, at replication only, `component`. Each component record includes `brief` with these fields. The example describes one region of a hypothetical original wet service street.

```json
{
  "reference_observation": "Urban alley, right storefront. Shallow canopy and clustered air units flank a dark inset entry.",
  "silhouette": "Deep lower hood, unbroken upper wall and a stepped edge near the junction.",
  "primary_volumes": "Two-storey masonry bay with an inset shop threshold.",
  "secondary_forms": "Recessed window returns, canopy bracket, air units and service conduit.",
  "construction_details": "Resolve head flashing, sill drip, weld seams, equipment mounts and door-track exit.",
  "material_regions": "Painted masonry, anodized frames, glass, cloth canopy and galvanized ducts.",
  "surface_character": "Masonry roughness softens in sheltered areas. Runoff follows canopy drains.",
  "spatial_relationships": "Entry rises above paving beneath the canopy; services avoid the door opening.",
  "viewing_distance": "Player approach 1–5 m; read the bay profile from the opposite sidewalk.",
  "functional_needs": "Clear sidewalk and accessible threshold or closed-door collision as specified.",
  "unknowns": "Rear wall and interior layout are occluded; floor heights are estimated.",
  "method_and_reason": "Model one physical Blender bay and returns, then instance verified parts with native placement."
}
```

Use `stage: "plan"` before major construction. The gate identifies missing fields even if a brief exists in the external project. Record reference media identifiers and hashes privately where available. Reference observations and production interpretations are authored judgments.

## Before replication

- Set `stage: "replicate"` and `component` to the repeated family under review. Include `representative: {source_sha256, review}` in that component record. `source_sha256` identifies the exact source revision or a deterministic asset manifest digest.
- Every review includes `artifact_sha256`, `verdict` (`approved`, `pending` or `rejected`), `review_id`, `material_observation` and `views`. Bind a representative review to its source digest and a final review to `artifact_sha256[component]` in the inspector receipt. The delivered artifact's inspection object should include the hashes of its editable source and export or native package.
- `views` is keyed by `neutral_detail` and `intended_detail`, plus `profile` and `construction` for every hero. A construction view can be a section or wireframe. Each entry supplies an evidence-root-relative PNG `path`, `sha256`, camera ID `camera`, renderer ID `renderer`, and an `observation` tied to the requirement. Use separate views. Open them and record actual observations before recording the attributed verdict.
- Retain the early receipt. Copy only its token for that family into `replication_clearance` in the delivery record. A change in the brief, captured sample or review invalidates the token. Keep the original images and receipt alongside the asset.

## Before delivery

Set `stage: "delivery"` or omit the stage. Declare authored or licensed production representations in the normal per-component artifact records. Supply each component's `final_review`, the representative records and tokens, and corresponding normal technical and gameplay receipts. A final scene's intended capture uses the declared target renderer. Record runtime receipt, exact interaction, input and observed result. Explicitly attach any resource blocker with `resource_blockers` keyed by component ID or `runtime` and retain the underlying preflight or failure log.

Read `director_gate.ready` for each stage. A production or CI runner can fail closed with:

```powershell
python -m foundry run-op intel.inspect --args '@workspace/inspection-args.json' --require-production-gate
```

Exit 2 indicates a missing or blocked Director V2 gate. Normal operation errors use exit 1. For a direct or MCP caller, check `director_gate.ready` explicitly. Only a ready delivery also returns `acceptance: owner-review-required`. `claim: "owner-review-ready"` records an intended delivery claim and yields an unsupported-claim finding when evidence is missing. A ready plan or replication receipt applies only to that stage.

Use `intel.repair` for an existing technical failure inside its component dependency cone. Carry `director` through the call and use `replacement_director_components` alongside replacement artifacts and evidence when captures change. For an artistic defect, record the failed criterion, before capture, smallest repair, affected dependents, fixed-camera after capture, reviewer and attempt count. Preserve unaffected accepted components. Stop at the agreed budget and leave unresolved findings visible.

The checker validates declared coverage, readiness, content hashes, PNG structure, artifact linkage and review attribution. A reviewer judges content, actual viewpoint, craft and fidelity. Retain separate technical, artistic and functional findings plus guarded resource failures. This workflow does not control Blender or prevent someone from manually duplicating geometry outside an admitted workflow.
