---
name: photoreal-kitbash-director
description: Choose and qualify licensed reusable assets, Blender modeling, precision surfaces, subdivision, native construction or hybrid methods for reference-led 3D production, especially foreground and interactive assets. Refine existing vehicle meshes in Blender with matched clay views, panel fitting and pivot validation.
metadata:
  version: "4.2.0"
---

# Photoreal Kitbash Director

When improving an existing vehicle or articulated hard-surface model, use the [vehicle revision workflow](references/vehicle-revision.md) for matched clay renders, reversible contour edits, pivot checks and sampled mesh intersections.

Classify an asset before sourcing or building it. Treat close approaches, long screen time, high coverage, a reference focal role, or a player-facing joint as reasons to use the hero review. An everyday vehicle or storefront can be the hero. Use the [production director](../aaa-game-director/SKILL.md) for the representative and final review gates.

| What needs to hold up | Suitable routes | Quick rejection test |
| --- | --- | --- |
| Worn common street props | Authorized scan or production library, or a measured reusable kit | In the nearest view, inspect silhouette, backside, materials and scale. Reject missing faces, baked lighting that clashes, or unavailable source rights. |
| Vehicle body or curved manufactured part | Direct Blender curves and lofts, precision surfaces, subdivision with feature-aligned supports, approved donor mesh or hybrid | Compare the roofline and wheel arches in profile, specular continuity in a three-quarter view, and separation of glass, lights and body panels. Check articulated parts independently. |
| Repeated architecture | An authored bay, native modules or the parametric kit after it can reproduce the approved prototype section | At the closest oblique angle check opening depth, joints, corner returns and the transition to grade. Use geometry for a silhouette, collision or visible parallax. |
| Irregular sculptural or organic form | Licensed base, direct sculpt and retopology, or local reconstruction used as an editable starting point | Check all exposed sides, surface continuity, required deformation and authored scale. One good source angle supplies limited evidence. |
| Hinged, sliding or handled component | Native assembly or precision modeled parts with an authored pivot and proxies | Compare silhouette, joint offsets and stops, then exercise the motion in the target runtime. |

When existing content is appropriate, do a bounded search of sources the user may use. For a small component family, start with a few candidates. Compare the nearest view, visible regions, modification effort, usable topology, UVs, material scale, pivots and provenance. Record source, rights and disposition. If no candidate meets the brief within the search budget, choose a modeling route and its first inspection view. Combine a licensed supporting kit with authored hero geometry where that preserves the visual hierarchy.

Tool entry points under the sibling director include `scripts/kitbash_fetcher.py --search "<asset>" --limit 5`, `lib/arch_kit.py`, `lib/hard_surface.py` and `scripts/blender_factory.py`. The optional `scripts/ai_3d_bridge.py` uses an available local reconstruction route. Preserve editable source and provenance. Select texture size from physical coverage, interaction distance and runtime constraints.

If a tested prototype is useful, keep its asset identity and review status explicit. Promote it only after the required model, materials and evidence exist. Record why the selected route outperformed the available alternatives for this component.

## Prominence and family review

Classify by screen coverage, reference importance, silhouette, contrast, proximity, camera exposure, interaction and frequency. Inspect a distant focal tower or long car silhouette independently when it shapes the reference frame. Compare nearest and most repeated sightlines for scale and support.

Before broad repetition of a visible family, review two substantially different samples and their assembled context. For façades, compare applicable profiles, structural span, setbacks, window rhythms, roof form, material breaks, storefront uses, utility connections and foreground occlusion. For vehicles and characters, inspect related parts or variants in the assembled vehicle or motion context. Document what changes silhouette, assembly, use or behavior. Color, naming and randomized dimensions alone do not qualify. Reuse geometry and instancing where the references and viewing regime justify repetition.
