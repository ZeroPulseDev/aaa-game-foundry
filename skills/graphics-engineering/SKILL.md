---
name: graphics-engineering
description: Author Foundry PBR materials and procedural texture sets, process texture maps and UV atlases, and configure or verify Three.js lighting, weather, post-processing, asset streaming, and resource budgets.
---

# Graphics engineering

Run from a Foundry checkout with `PYTHONPATH=.`. Discover one operation with `python -m foundry op material.surface_preset` or `python -m foundry ops --department graphics`. Use the same operation through `run-op`, a recipe or the stdio MCP adapter.

- For a surface job, run `python skills/graphics-engineering/scripts/run.py --preset painted-metal --out workspace/painted-metal`. The output contains PNGs, a provenance manifest and an embedded glTF material library. Use `material.pbr_gltf` with explicit primitive assignments for an existing mesh.
- For repeatable texture authoring, adapt `foundry/production/recipes/graphics_surface_library.json`. Blend color maps in linear light and preserve scalar masks as data. Use OpenGL positive-green tangent normals for glTF and compose detail with `material.normal_detail` before export.
- For sky, lighting, wetness and budget work, adapt `foundry/production/recipes/graphics_wet_lighting.json`. Query `graphics.backend_mapping` before selecting effects. Use renderer counters, sampled frame times and independent texture-byte estimates in performance evidence.
- For the chunk asset scheduler and resource ownership checks, run `node runtime/threejs/graphics/sim_selftest.mjs`. The browser fixture under `runtime/threejs/graphics/` exercises the same scheduler with WebGL objects. Keep renderer reports and headless lifecycle evidence separate.

Use the evidence level and the scope boundary in the capability inventory. The swatches and Crossroads page are engineering references. High-poly baking, shader-based subsurface, WebGPU execution and engine-specific acceptance need their own evidence.
