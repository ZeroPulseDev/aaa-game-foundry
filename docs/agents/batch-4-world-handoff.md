# Batch 4 handoff · Advanced World Engineering

The owner accepted Batch 3 as an engineering checkpoint at `7e852c5` and `3b9a5a7`. Batch 4 adds 19 executable operations for a total of 154, seven inventory entries for a total of 83, and five versioned schemas for a total of 25. The two world recipes produce explicitly labeled prototypes using shared metric Z-up world data. The production planner reports the remaining asset, rendering, engine, and gameplay dependencies for open-world racing, urban action, survival, fantasy RPG, and first-person exploration.

## Run the prototypes

From the repository root with Python 3.11+, NumPy, Pillow, psutil, and optional Node.js, run the two recipes through the shared CLI. Edit the structured `params.spec` fields defined by `world-spec` to adapt the terrain, streets, districts, and placement rules. The CLI writes compact reports under `workspace/runs/` by default. The fixture exporter writes the full scene payload.

```powershell
$env:PYTHONPATH='.'
python -m foundry recipe run foundry/production/recipes/world_crossroads.json
python -m foundry recipe run foundry/production/recipes/world_ridge.json
python -m foundry.production.world_fixture --check
node runtime/threejs/world/sim_selftest.mjs
python -m http.server 8000 --bind 127.0.0.1
```

Open `http://127.0.0.1:8000/runtime/threejs/world/` for the Crossroads fixture. WASD walks or drives, the arrow keys orbit, Space jumps, and V switches controllers. The HUD reports chunk and entity residency, queue depth, and renderer counters. Save and restore store the revision-bound stream snapshot locally. To export Ridge for the same adapter, run `python -m foundry.production.world_fixture --recipe ridge --out workspace/ridge.scene.json`.

## Executable contracts

| Area | Operations in the `world` namespace | Result |
| --- | --- | --- |
| Terrain | `terrain_generate`, `terrain_analyze`, `terrain_edit`, `terrain_chunks`, `terrain_seams` | Seeded elevation, masks, approximate erosion, upward normals, world UVs and collision, three LODs with matching boundaries, detection against real mesh edges |
| Environment | `biome_map`, `scatter_instances` | Elevation and climate rules, transition weights, seeded minimum-distance placement, exclusions, transforms and caps, external asset evidence |
| Infrastructure | `street_grid`, `road_build`, `road_earthwork` | Metric splines, grade and curvature checks, lane graph, junctions, shoulders, curbs and sidewalks, clearance boundaries, cut and fill estimates |
| Urban and modular architecture | `urban_layout`, `building_layout` | Planar road faces, districts, parcels, setbacks, reserved corridors, frontage routes, wall openings, floors, roofs, collision and connected ground-floor navigation |
| Shared world | `world_manifest`, `world_query`, `world_snapshot`, `stream_tick` | Stable IDs, indexed AABBs, ownership and references, terrain and surface queries, prioritized prefetch, hysteresis, reference counts and persistent restore |
| Performance | `performance_report` | Distance LOD with hysteresis, bounds visibility, and estimates for triangles, instances, textures and draw calls |
| Integration | `world_assemble`, `world_reference_sim` | Two parameterized layouts and a shared manifest consumed by existing traffic, navigation, character, vehicle, NPC, camera, input, ECS, save and HUD contracts |

Discover contracts with `python -m foundry ops --department world`, inspect one with `python -m foundry op world.stream_tick`, and run it through `run-op`, the recipe runner, or the existing stdio MCP adapter. Generated contracts include executable examples and failure details. The new schemas are `terrain-grid`, `terrain-chunks`, `world-spec`, `world-manifest`, and `world-state`. [Operation catalog](../modeling_ops.md) · [Schema index](../../foundry/schemas/departments/index.json)

## Evidence and scope

Crossroads uses a street grid and a park. Ridge uses a negative-origin heightfield, a curving route, a skewed block and an infrastructure reserve. The same operations generated both layouts. Python and Node compare the same bounds and surface queries and the full streaming trace, including asset reference counts, unloads and persistent entity restoration. The Node self-test also advances both controllers and follows a route from a building entrance into a room. [Crossroads recipe](../../foundry/production/recipes/world_crossroads.json) · [Ridge recipe](../../foundry/production/recipes/world_ridge.json) · [Tier 2 evidence](../../tests/test_world_integration.py)

| Fixture | Chunks | Road edges | Blocks | Buildings | Entities | LOD seam checks | Python recipe elapsed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Crossroads | 4 | 12 | 4 | 2 | 53 | 36 | 317 ms |
| Ridge | 4 | 6 | 1 | 4 | 42 | 36 | 82 ms |

The Python process used 41.6 MiB RSS after generating both recipes. The 479,515-byte Crossroads fixture ran the Node test in 24.7 ms with 64.2 MiB RSS sampled afterward. The Node trace exercised six lifecycle ticks, reached a maximum of two resident chunks, and emitted 12 asset disposal events. The runtime advanced 80 controller ticks and its NPC reached a room after 402 steps. These figures cover headless execution and sampled process memory. The resource guard recorded 4.82 GiB free and 11.6% host CPU at fixture export.

The 33 targeted Tier 1 and Tier 2 cases passed. The broader Tier 1 and Tier 2 selection recorded 356 passes, two existing fixture-sync failures, and the owner-deferred C++ case deselected. Both fixture-sync failures reproduce at `3b9a5a7` on the verification host. They compare one mannequin PNG whose pixels and decompressed scanlines match exactly while its compressed bytes differ. The existing tests and the checked mannequin remain intact. The fixture export, capability inventory, schema sync, Python compilation, and Python/JavaScript conformance checks passed.

The erosion operations approximate local transport within closed grids. The street solver covers planar surface roads, with bridge and tunnel alignment, portal and clearance interfaces. The architecture reference supports same-floor circulation and rectangular floor plans. The assembly uses primitive visual assets, and externally supplied environment assets carry their validation reference. The browser adapter consumes lifecycle state and invokes Three.js resource disposal. Headless evidence verifies the logical lifecycle. Browser execution, GPU resource behavior and frame rates still need measurement.

## Open work and next batch

Keep the Kestrel GT V3 contract checkpoint paused. C++ conformance after the steering fix, Tier 3 browser validation, Unreal compilation, and external MCP client acceptance remain deferred. Keep automatic skin weighting, animation clip import, first-person camera, advanced character collision, full combat, opponent AI, traffic lane changes, menus and packaging, advanced material and texture pipelines, and advanced mesh retopology open.

Recommended Batch 5 would use one guarded browser acceptance pass to measure world streaming and renderer resource release, then implement cancellable asynchronous Three.js asset loading and production asset promotion backed by measured evidence. Continue to report Unreal and C++ verification independently. [Machine-readable handoff](handoff.json) · [Regression backlog](../regression_backlog.md)
