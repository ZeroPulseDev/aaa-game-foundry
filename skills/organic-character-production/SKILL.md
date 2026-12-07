---
name: organic-character-production
description: Build and verify organic character topology, skin weights, modular garments and retargeted motion. Use for attributed character concepts, anatomy sheets, authored rigs, and licensed meshes or clips.
---

# Organic character production

Use the shared schema, registry and recipe interfaces. Begin with `python -m foundry op stage7.reference` for a concept sheet, technical multiview or recorded motion. Mark occluded observations and uncertain proportions. Preserve the source's usage rights and keep private source files outside Git.

1. Run `stage7.route` with an explicit quality and engine. A procedural prototype can exercise a contract. For production or frontier requests, qualify an appropriately licensed mesh or schedule specialist sculpting and independent review.
2. Use `stage7.body` for the joined humanoid cage or pass an authored closed cage to `stage7.surface`. Keep anatomical loops, transitions and silhouette evidence associated with the source observations. Repair open seams, unreferenced points and reversed faces at the cage.
3. Bind with `stage7.weights` or transfer from an approved source with `stage7.transfer`. Examine arms, hips, knees and wrists under `stage7.deform`. Adjust eligible joints, weight pins and propagation barriers locally. Dual-quaternion correction is an offline comparison.
4. Use `stage7.face` with mesh landmarks and authorized deltas, `stage7.garment` for fit and socket work, and `stage7.materials` for authored PBR values and physical texture periods. Resolve missing material channels and check clearance on all approved poses.
5. Qualify source motion with `stage7.motion`, including whole-window and planted-hold drift. Set contact windows from evidence. Check large rate steps at blend boundaries. Test clip events in the existing gameplay flow with `stage7.gameplay`.
6. Export using `stage7.asset` and record `stage7.inspect`. Keep technical and artistic evidence distinct. Use the engine package preflight before commissioning a native check.

## Run and validate

- Lists and definitions are available via `python -m foundry ops --query stage7.` and `python -m foundry op stage7.weights`.
- Run the small recipe via `python -m foundry recipe run foundry/production/recipes/character_organic.json`.
- Run `python skills/organic-character-production/scripts/run.py` for the two-proportion engineering fixture and inspection receipt. Validate a custom job with `--job path/to/job.json --validate-only`.
- Optional Blender 4.5 or 5.x interchange uses the reviewed local executable and the benchmark's resource guard. Check armature, meshes and action counts in the receipt. Requalify additional source formats independently.

The shared Python operations and targeted fixtures have L2 engineering evidence. The Unity and Unreal routes remain L1. CPU comparison images show construction and deformation. Native deformation, garment dynamics, physically based character rendering, realistic likeness and professional motion require dedicated evidence. See [Stage 7 handoff](../../docs/agents/stage7-character-handoff.md).
