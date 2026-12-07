# Production Director V2 evidence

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
