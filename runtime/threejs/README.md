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

## Model assumptions and limitations

- Vehicle: planar single-track model with static axle loads, linear tyre stiffness saturated by a friction circle,
  speed-scheduled gears, power cap, drag and rolling resistance, basic traction-control / ABS fractions and an optional
  steering grip assist (arcade aid). No load transfer, suspension, Pacejka curves, clutch or reverse gear. Not
  simulation-grade.
- Traffic: IDM car following on lane centrelines, fixed-time signals, junction connector reservations, gate spawning.
  No lane changes, overtaking, pedestrians or adaptive signals. Not production-grade.
- Navigation: 8-connected grid A* without corner cutting and Dijkstra on directed road graphs. No navmesh.
