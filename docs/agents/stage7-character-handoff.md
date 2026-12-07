# Stage 7 · Character geometry, deformation and motion

Stage 7 preserves all 229 operations, 133 capability entries and 75 versioned schemas from the Stage 6 checkpoint. The inventory now has 245 operations, 140 entries and 80 schemas. The skill audit identifies 18 executable production skills, including the new organic character skill. [Inventory](capability_inventory.md) · [Operation contracts](../modeling_ops.md) · [Schema index](../../foundry/schemas/departments/index.json)

Sectional Operator exercises two original engineering prototypes at 1.78 m and 1.91 m using one recipe. The second has different shoulder, arm, hip and head proportions. The reference receipt records authored synthetic front and side observations, with surveyed scale and unseen anatomy unresolved. The supplied visual boards were quality guidance. [Fixture input](../../examples/stage7-character/sectional.json) · [CPU comparison](../../benchmarks/v2/stage7-character-preview.png) · [Machine-readable evidence](../../benchmarks/v2/stage7-character-checkpoint.json)

| Operations | What executes |
| --- | --- |
| `stage7.reference`, `stage7.route` | Reconcile attributed views and visibility. Compute lengths from visible pixel endpoints. Require independently surveyed orthographic calibration for measurements in metres. Evaluate procedural, licensed and reconstruction routes per region and surface rights and dependency gaps. |
| `stage7.body`, `stage7.surface` | Build a single stitched sectional mesh across shoulders, arms, hips and legs with controlled asymmetry. Subdivide a closed authored cage with optional landmark edge paths, local displacements, fixed vertices and bounded volume adjustment. |
| `stage7.weights`, `stage7.transfer`, `stage7.deform` | Bind using distance envelopes, mesh-edge diffusion, side masks, pins and barriers. Transfer by closest-triangle barycentric interpolation with a maximum distance. Compare linear and dual-quaternion skinning and measure compression, stretch, volume, collapsed faces, opposing normals, joint constraints and sampled crossings. |
| `stage7.face`, `stage7.garment`, `stage7.materials` | Apply authored facial deltas and a weighted jaw hinge, inspect landmark gaps, and derive eye placement from canthi and authored depth. Fit an authored garment or extracted region shell, transfer skin, and calculate pose clearance and socket transforms. Validate authored skin, eye, hair, fabric, leather and equipment PBR values and physical texture periods. |
| `stage7.motion`, `stage7.secondary`, `stage7.gameplay` | Import an embedded glTF skeletal clip, retarget between proportion sets, trim, transfer root translation and timing cues, qualify loop endpoints, solve authored planted contacts and measure residuals. Sample a bounded single-axis spring response. Dispatch an authored cue through the Stage 6 interaction path. |
| `stage7.asset`, `stage7.inspect` | Export validated glTF with named skin and garment material slots and optional manifest-backed PBR bindings. Check exported LBS independently. Report six-pillar evidence, explicit repair flags and pending artistic review. |
| `stage7.native_character` | Preflight selected official Unreal and Unity character routes by editor version and package availability. Evidence maturity remains L1. [Unreal IK Rig](https://dev.epicgames.com/documentation/en-us/unreal-engine/ik-rig-animation-retargeting-in-unreal-engine) · [Unity Skinned Mesh Renderer](https://docs.unity3d.com/6000.0/Documentation/Manual/class-SkinnedMeshRenderer.html) |

## Measured results

Both bodies were watertight with 3,302 vertices and 6,600 triangles. Each glTF with the fitted vest contained 3,654 vertices, 7,240 triangles, 22 joints, two material slots and one clip. Skin weights were normalized with up to four influences. The independent glTF evaluator agreed with Python to within 0.19 µm. Python and Node LBS agreed exactly on the sampled bent pose for all 3,302 body vertices. The fitted vest had zero penetrating vertices in the rest and three sampled bent poses on both rigs, using a vertex-to-surface estimate.

The fifth-percentile edge length in the combined bend improved from 82.27% to 89.82% of rest length. Nonadjacent crossings in that bend fell from 35 to 31. The shoulder/elbow/wrist pose increased from 28 to 30 crossings, so local adjustment is still required. The hip/knee pose dropped from 36 to 32. Offline dual-quaternion measurements and the glTF linear-skinning export are independently recorded.

The authored service step was exported to glTF, imported, trimmed and retargeted to the taller rig. Maximum foot-anchor error in the seven sampled planted-hold frames fell from 32.07 mm to 1.30 mm. Whole-window drift stayed at 79.88 mm across 11 samples and the largest measured angular rate step was 417.87°/s. Root travel was 0.150482 m with zero reported retarget-to-output error, and two authored events survived trimming. The `press` event drove a real Stage 6 input interaction and completed `authorize`; stopping before the event left the objective incomplete. The test clip is an authored engineering fixture. Locomotion quality remains under review.

The CPU comparison shows the rest shapes and the same bent pose with two deformation methods. Its untextured export used base color, roughness and metalness. A separate targeted test embeds and validates a tangent-space normal texture via the shared material manifest. UV chart layout, tangent verification, renderer-specific skin scattering, eye and hair shading, physically lit appearance and material fidelity remain open. The Stage 6 Tideway Union result of 2,583 UV discontinuities across 13,188 same-material edges is unchanged. Intentional UV seams still need to be separated from unwanted texture discontinuities. [Stage 6 material audit](stage6-gameplay-handoff.md)

## Evidence and limits

- The guarded Blender 5.3.0 import opened the exact variant glTF and saved an editable project with one armature, two meshes and one action. One launch passed with 3.03 GiB available on the host. FBX and BVH interchange are adapter paths awaiting their own fixtures.
- The CLI, recipe runner, local MCP dispatch, planner, skill audit, inventory and schema synchronization were checked. The production planner leaves the reference-only character routes open for production review, including explicit driver avatars and motion in racing briefs. External MCP client acceptance is still open.
- Production likeness, realistic anatomy, facial reconstruction, standardized face control mappings, deformation correctives for interchange, full triangle garment clearance and multiple-layer cloth behavior need dedicated evidence. Contact measurements cover one authored movement and authored contact timings. Native IK, motion matching, full locomotion transition sets, cloth/hair dynamics and ragdoll remain open.
- Unreal and Unity character integration remain L1. Previous deferred gates remain open for both native editors, Service Bay and Checkpoint Hall trusted-input browsers, the full registered Tier 1 suite, native C++ conformance, external MCP, artistic acceptance and Kestrel GT V3. The Stage 7 checkpoint ran targeted Tier 1 and Tier 2 tests. Game-engine renders and live-input captures were outside the completed checks.
- Resource measurements, file digests, exact test counts and acceptance statuses are recorded in the [checkpoint receipt](../../benchmarks/v2/stage7-character-checkpoint.json).

## Reproduce

```powershell
$env:PYTHONPATH = '.'
python -m foundry ops --query stage7.
python -m foundry op stage7.reference
python -m foundry recipe run foundry/production/recipes/character_organic.json
python -m foundry.benchmarks.stage7_character
python skills/organic-character-production/scripts/run.py --job examples/stage7-character/sectional.json
python -m pytest -q tests/test_stage7_character.py tests/test_stage7_integration.py
python -m foundry run-op stage7.native_character --args '{"spec":{"engine":"unreal","features":["skeletal","retarget"],"editor_version":"5.8.1","packages":["IKRig"]}}'
```

The benchmark writes the two embedded glTFs, four-view PNG and `report.json` under `workspace/stage7-character/`. Node comparison runs automatically when Node is present. For an independently authorized Blender import, use a reviewed local executable and a fresh output. The wrapper checks resource availability and will preserve an existing editable project.

```powershell
python -m foundry.benchmarks.stage7_character --blender 'C:/path/to/blender.exe'
```

The recommended next stage is a bounded character-in-game check with a rights-cleared authored mesh and motion clip. Refine shoulder deformation and contact easing, capture the transitions and layered garment behavior under fixed game-renderer lighting, and verify one trusted-input interaction. Use the existing isolation gates for native editors. [Native prerequisites](native-stage2-handoff.md) · [Canonical handoff](handoff.json)
