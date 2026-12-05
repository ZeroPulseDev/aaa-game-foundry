# Foundry Three.js runtime adapter (runtime prototype)

`foundry-runtime.mjs` is a dependency-free ES module that ports the Foundry runtime contracts to JavaScript:
grid A* (`gridPath`), directed road routing (`roadRoute`), route progress, the single-track vehicle model
(`vehicleStep` / `vehicleSimulate`, state serialisation), fixed-time signals and traffic (`TrafficSim`, consuming the
lane graph produced by `nav.lane_graph`), chase camera, input resolution, HUD binding, ECS (`World`), save round trip,
fixed-step scheduling (`FixedStepper`) and a JSON-schema validator for the department schemas.
The Python ops are the reference oracle; the JS port mirrors their operation order.

## Conformance (Python vs JS)

```
python -m foundry conformance --js
```

Requires Node.js >= 18 on PATH; without it the result is `blocked` (never `pass`). Tolerances: exact for grid paths,
routes, inputs, step counts, schema verdicts and traffic counters; 1e-9 for route / progress / traffic / camera / HUD /
ECS values; 1e-6 for vehicle state. ECS snapshots are compared in the 9-decimal canonical form.

## Interactive browser fixture

Labelled **RUNTIME PROTOTYPE**: an engineering fixture for the runtime contracts with simple geometry by design, not an
AAA visual benchmark. Player vehicle (W/S or arrows: throttle / brake; A/D or arrows: steer; R or the button: reset;
gamepad supported), chase camera, the multi-intersection city road network with signals and traffic, HUD bound
through `ui.hud_bind`-compatible bindings, and a skinned glTF exported by `rig.to_gltf_skin`.

```
python -m foundry runtime-fixture          # regenerate fixture/data from validated Python contracts
python -m http.server 8765 --directory runtime/threejs
```

Open `http://localhost:8765/fixture/index.html`. Append `?selftest=1` for the scripted self-test (660 frames at
1/60 s; 13 checks; the page title becomes `SELFTEST:PASS` / `SELFTEST:FAIL` and the JSON report is written to
`#selftest`). Tier 3 runs the same self-test headlessly: `python -m foundry test --tier 3` (resource-guarded; skipped,
not passed, when no Chromium-based browser is found or memory is short).

three.js r183 is vendored under `vendor/three/` (MIT licence included) so the fixture works offline.

## Character runtime (Batch 3)

`foundry-character.mjs` ports the character / animation reference modules (`foundry/production/{rig,ik,animation,
retarget,locomotion,ground}.py`): forward kinematics, linear-blend skinning (`lbs`), hinge / ball joint constraints
(swing-twist), sockets, two-bone limb IK with pole vectors, FABRIK, foot placement on terrain, clip sampling with
looping / events / root motion, pose blending, additive layers with masks, the runtime `Animator` (blend space,
transitions with exit time and interrupts, layers, events), global-rotation retargeting, the kinematic capsule
controller (`controllerStep` / `simulateController`), the orbit camera with obstruction pull-in, target selection,
interaction queries and NPC path following (`PathFollower`). Conventions: z-up, metres, quaternions `[x, y, z, w]`,
characters face −Y; glTF / three.js conversion `(x, y, z) -> (x, z, −y)`.

Conformance is part of `python -m foundry conformance --js` (sections `character.*`): animator states and events
exact, all numeric values within 1e-9 (observed ≤ 1e-15).

### Character fixture (PROTOTYPE)

`character/` is labelled **PROTOTYPE**: a primitive capsule mannequin (`character.build_mesh`) with procedural
engineering clips (`anim.procedural_clips`), exported through `character.to_gltf`. It demonstrates the runtime
contracts; it is not a production character, animation set or combat system.

```
python -m foundry runtime-fixture          # regenerates character/data/{character.json, mannequin.gltf} too
python -m http.server 8765 --bind 127.0.0.1 --directory runtime/threejs
```

Open `http://127.0.0.1:8765/character/index.html`. Controls: WASD / left stick move (camera-relative), Shift sprint,
Ctrl walk, Space jump, mouse (click the canvas for pointer lock) / arrows / right stick orbit the camera, Q / E turn in place, Tab cycle targets,
F interact, R reset. Gamepad supported. A sword is attached to the `grip_R` socket; an NPC follows a grid-A* path
around the arena obstacles.

Self-tests:
- `node runtime/threejs/character/sim_selftest.mjs` - renderer-free scripted session (720 frames at 1/60 s, 13 checks:
  run / sprint speed, jump apex, animator states and blending, footsteps, turn-in-place root motion, camera look and
  distance, NPC movement, targeting, finite state, reset). Tier 2.
- `character/index.html?selftest=1` - the same script plus renderer checks (WebGL context, glTF character loaded,
  AnimationMixer playback of the exported samplers vs the Foundry sampler < 1e-6, three.js SkinnedMesh vertices vs
  `lbs` < 1e-4, frames rendered): 18 checks. Tier 3 (`tests/test_character_browser.py`, resource-guarded); deferred,
  not passed, until it runs with enough free memory.

glTF evidence is split on purpose: structural export validation (`gltf.validate`) is separate from deformation
(`character.to_gltf` re-skins from the exported accessors / samplers only and compares with `rig.skin_mesh`;
max error ≈ 1.5e-7 m).

Character limitations: the controller collides with axis-aligned boxes, the ground plane and heightfields only (no
slopes beyond the step / slope limits, no moving platforms, no capsule-capsule push). No automatic skin weighting
(rigid segment binding with blended joints), no clip import, no first-person camera, no combat system (only hit /
hurt-box queries and attack windows).

## Model assumptions and limitations

- Vehicle: planar single-track model with static axle loads, linear tyre stiffness saturated by a friction circle,
  speed-scheduled gears, power cap, drag and rolling resistance, basic traction-control / ABS fractions and an optional
  steering grip assist (arcade aid). No load transfer, suspension, Pacejka curves, clutch or reverse gear. Not
  simulation-grade.
- Traffic: IDM car following on lane centrelines, fixed-time signals, junction connector reservations, gate spawning.
  No lane changes, overtaking, pedestrians or adaptive signals. Not production-grade.
- Navigation: 8-connected grid A* without corner cutting and Dijkstra on directed road graphs. No navmesh.
