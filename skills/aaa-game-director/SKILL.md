---
name: aaa-game-director
description: Lead reference-driven production of original playable 3D environments and game slices. Route specialist work, inspect hero assets before replication, target the requested engine, and deliver rendered and runtime evidence.
metadata:
  version: "5.0.0"
---

# AAA Game Director · Production Director V2

Use this workflow for an actual production or frontier request, including a single image and short prompt. Preserve the requested engine and fidelity. Read [construction and surfacing](references/production-craft.md) only for the families in the current brief. Use [evidence gates](references/production-evidence.md) at each transition. A single agent can make and record all specialist decisions.

1. **Read the reference before modeling.** Identify the focal subject, camera path and typical inspection distances. Break each important visible object into silhouette, primary volumes, secondary forms, construction, material regions and surface response. Record relationships, functional needs and occluded features. Attribute an observation to the image or brief and mark inferred dimensions. Use the existing reference compiler when it helps. A direct brief may carry the same information. The plan gate requires a brief for every declared component.
2. **Route by the role in the shot or game.** Treat foreground coverage, camera proximity, reference prominence, interaction and gameplay importance as hero signals. Load the [asset routing skill](../photoreal-kitbash-director/SKILL.md) for licensed candidates and modeling choices. Load [ground and infrastructure](../world-ground-and-road-architect/SKILL.md) or [urban dressing](../urban-connector-and-dress/SKILL.md) when those systems are visible. Consider native authoring, direct Blender, precision profiles, subdivision, approved licensed assets and Foundry tools at the component level. Keep a modest scope where it protects the fidelity of the requested output.
3. **Build and inspect a representative component.** Resolve one façade bay, deep storefront, roof section, window assembly, support or mechanical family before multiplication. Open neutral and intended-lighting detail, profile and construction views for hero assets. An attributed review should describe what was visible and what failed. Replicate only after the representative evidence gate issues clearance tied to that source revision.
4. **Assemble and repair.** Assemble the scene after representative evidence passes. Set material regions, transitions, collision and anchors as appropriate. Use [lighting review](../cinematic-atmosphere-and-fx/SKILL.md) before the effects pass. Repair the affected family or component, reuse unaffected assets, and rerender the same camera and exposure when practical. Give the pass an explicit time or attempt budget and report what remains when it runs out.
5. **Verify delivery.** Inspect the final scene in the target renderer and demonstrate the promised input, behavior and outcome in the runtime. Use the final evidence gate on the delivered artifact revision before saying it is ready for owner review. Record and preserve native blockers. Engineering fixtures support technical checks when the production renderer or runtime is unavailable.

## Optional tool routes

For factory projects, keep the existing [manifest](references/manifest-schema.json), source generators, `scripts/validate_manifest.py`, `scripts/blender_factory.py`, and export conventions. For native projects, author assets and assemble directly when that fits the brief. `lib/arch_kit.py` can implement a repeated bay already inspected. Use the [trim/ORM baker](../trim-sheet-and-orm-baker/SKILL.md) where UV strip reuse preserves the desired physical scale. Use [parallax interiors](../parallax-interior-baker/SKILL.md) when the camera cannot enter the opening and the rendered depth passes from oblique angles.

`scripts/visual_qa_sheet.py` is available for exported geometry. Equivalent actual native renders are valid when they show the same diagnostic views. Use `scripts/render_turntable.py` when motion or an all-around comparison is useful. Inspect the picture; tool exit status supports capture integrity.

For applicable engines, use [Unreal editor patterns](references/ue5-python-recipes.md), `scripts/ue5_headless_import.py` or `scripts/webgl_scaffold.py` when they fit the project. Maintain the requested renderer and project controls. [VFX](../aaa-vfx-foundry/SKILL.md) and [gameplay physics and audio](../gameplay-physics-and-audio/SKILL.md) apply only to behaviors in scope. Send heavyweight work through the Foundry resource guard. Record engine/build, runtime scope and actual inputs.

Record discovered, loaded, applied and verified skill contributions separately. Give each applied workflow a source revision, concrete decision and associated artifact. Native and custom execution qualify when supported by equivalent evidence.
