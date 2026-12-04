# Kestrel GT V3 — runtime integration plan (prepared during Phase 2B.3)

Status: **plan only.** Nothing in this document is implemented yet. Full production starts after the
owner approves the V3 exterior (Phase 2B.3 checkpoint). It covers mechanical assemblies, lighting,
cockpit, PBR, LODs, Blender source, Three.js inspection, driving, collision and capture.

## 1. What the exterior export already provides

`foundry/automotive/blender_build.py --export` writes `exterior.glb` and `exterior.fbx` from the V3
bundle (`workspace/phase2b3/v3.npz`). `blender_validate.py` re-imports both files and checks them.

| Item | Current state | Source |
|---|---|---|
| Units / axes | metres; Foundry +X forward, +Y left, +Z up. The glTF exporter converts to +Y up | `blender_build.py` |
| Hierarchy | `root` → body components; `steer_FL/FR` → `wheel_FL/FR` (spin group); `susp_RL/RR` → `wheel_RL/RR` | component `meta.group` / `group_parent` / `pivot` |
| Pivots | wheel-centre empties at the spec wheel centres | `kestrel_v3.wheels` |
| Materials | named neutral placeholders (`paint`, `glass`, `lens`, `lens_red`, `satin_black`, `rubber`, `dark_alloy`, `brake_disc`, `caliper`, `chrome`, `carbon`) | `blender_build.MATS` |
| Provenance | lane, recipe and evaluator recorded per component in the bundle index | `kestrel_v3.build` |

## 2. Gaps to close before runtime use (tracked, not claimed)

1. **LODs and retopology.** The exterior is a tessellation of B-spline patches and trims, not a
   game-topology mesh. Plan: LOD0 = the validated tessellation, decimated per panel under a curvature
   budget. LOD1/LOD2 come from quadric decimation with locked shut lines and opening rims. Each LOD is
   checked with the same quality / self-intersection gates (P2B_RETOPO, P2B_LOD stay open until measured).
2. **PBR materials.** Car paint (base + clear-coat), glass (transmission), lens (transmission plus
   modelled inner optics; never emissive strips standing in for geometry), tyre (sidewall normal map),
   alloy and brake materials. Texture-free where possible; UVs only where a map needs them.
3. **Lighting assemblies.** The lamp contents are modelled today (projector bowls, light-guide tubes).
   Emission is assigned only to those modelled emitters, and only in the runtime build.
4. **Mechanical assemblies.** Hubs, uprights and a simplified suspension linkage. The steering axis
   must use the spec kingpin (inclination 12°, caster 6.5°, scrub 12 mm). The current stance check
   uses a vertical axis, and that limitation is logged.
5. **Cockpit.** Seats (Lane B), dashboard, wheel and pedals. Not started.

## 3. Three.js inspection and driving

* Load: `GLTFLoader` (with `DRACOLoader` only if the size budget requires it), then
  `scene.add(gltf.scene)`. Look up nodes by name (`wheel_FL`, `steer_FL`, …), never by index.
* Inspection viewer: orbit controls, neutral PMREM environment, per-material toggles, a wireframe
  toggle, and a zebra/matcap toggle for continuity review. Turntable capture at fixed cameras matching
  the Blender views.
* Wheel rotation: rotate each `wheel_*` node about its local lateral axis by `distance / tyre_radius`
  (front radius 0.3468 m, rear 0.3582 m, unloaded, from the spec tyres).
* Steering: rotate `steer_FL/FR` about the kingpin axis (Ackermann split from the steering input),
  clamped to the spec lock of 32°.
* Suspension: vertical travel of the `steer_*` / `susp_*` carriers, limited to the spec bump
  (60 / 65 mm), driven by the raycast vehicle below.
* Vehicle model: raycast vehicle (one ray per wheel from its carrier pivot), reusing the
  `gameplay-physics-and-audio` skill's `arcade_vehicle` controller for input, speed and drift. The
  chassis mass and centre of gravity are design inputs, recorded in the runtime spec.
* Collision: a convex-hull proxy (or a small set of convex pieces) generated from the body panels,
  plus one cylinder per wheel. The render mesh is never used for collision.
* Checkpoints and timing: the skill's checkpoint/timer/replay loop, with checkpoint gates as
  trigger volumes.

## 4. Acceptance tests (runtime phase)

* Every GLB/FBX re-import passes the existing export validation: 0 needles, 0 zero-area
  triangles, no missing components.
* The node names and the pivot hierarchy match the bundle index.
* Wheel spin, steer and bump stay clear of body and liners at full lock and bump. This is the
  `stance.evaluate` envelope check, repeated on the runtime LOD.
* Frame-time budget on the target hardware is measured and recorded, not estimated.
* Gameplay capture uses fixed cameras and neutral lighting. No motion blur, fog or darkness is used
  to hide geometry.
