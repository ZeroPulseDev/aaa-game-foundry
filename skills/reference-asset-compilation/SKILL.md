---
name: reference-asset-compilation
description: Convert structured observations from visual and technical game references into attributed component requirements, construction choices, and separate evidence gates. Use for image-led vehicle, character, building, mechanical, prop, environment, or modular level work.
---

# Reference asset compilation

1. Classify each source as technical, appearance, gameplay, interface, or a quality standard. Record permitted use and collect observations with a reference ID. Use technical measurements only when the source establishes them.
2. Run `python skills/reference-asset-compilation/scripts/run.py --input observed-asset.json`. Omit `--input` to run the original inspection-console example.
3. Read the requirements, unresolved observations and per-component authoring and finalization routes. For a blocked route, supply its dependency or get an explicit decision about a different method. Treat hidden details and unknown dimensions as unresolved.
4. Validate assembled geometry with `native.package_validate`; run `native.inspect_quality` with measured tolerances and explicit applicable pillars. Record technical, visual and functional evidence independently.

Python 3.11+ and NumPy run the deterministic compiler. A vision-capable agent supplies observations for images. Route selection targets Unity, Unreal or Three.js. Blender and mesh authoring are separate dependencies. L2 covers the compiler and fixture. Reference fidelity requires native captures and approval.

Use `foundry/production/recipes/native_inspection_console.json` for a complete small offline run. The machine-readable input and output schemas are in `contract.json`.

## Construct a reference-led asset

Use `production.build_asset` when the brief has attributed procedural parts with explicit metric construction parameters. Pass the original reconciliation and compiled brief. Give the viewing distance and required features for each detail level, assign surface, edge and reveal regions, and declare collision and sockets separately. A graph can contain other tools for later production. The build receipt reports them as blocked until a compatible execution adapter exists.

Use `production.repair_asset` to record localized repairs with the shared bounded ledger. Supply the previous part cache to preserve accepted meshes. Use `production.export_asset` after the build passes to write the textured glTF and the package sidecar. Run the [Stage 4 example](../../docs/agents/stage4-production-handoff.md) to see the actual output and its verification scope.
