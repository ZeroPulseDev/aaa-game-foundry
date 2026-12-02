# Technical art quality bar

Count evaluated mesh triangles after bevels and before engine-specific vertex splits. Budgets are per asset and apply to LOD0. Use the bottom of the range for repeated props and modular parts. Hero vehicles and characters are static showcase meshes in this factory. Build rigged or animated counterparts with a dedicated skeletal workflow.

| Class | Working LOD0 range | LOD0 ceiling | LOD1 / LOD2 at ceiling |
| --- | ---: | ---: | ---: |
| `prop` | 300–6,000 | 12,000 | 6,000 / 2,400 |
| `modular_tile` | 500–12,000 | 24,000 | 12,000 / 4,800 |
| `hero_vehicle` | 35,000–75,000 | 90,000 | 45,000 / 18,000 |
| `hero_character` | 30,000–100,000 | 120,000 | 60,000 / 24,000 |

Use the measured LOD0 triangle count as the source for 0.50 and 0.20 collapse ratios. Allow up to two triangles of rounding for small meshes. Check that silhouettes survive at each intended viewing distance. Split small decorative detail into material variation before raising the triangle budget.

## Scale and transforms

- Author in meters with Z up. Bake transforms and center the LOD0 bounding box in XY, with its bottom on Z=0. Accept a maximum 0.002 m offset on each grounded pivot axis. Verify declared dimensions within the larger of 0.002 m and 2% per axis.
- The manifest is right-handed. WebGL uses Y up and maps a point to `(x, z, -y)`. Apply the same change of basis to rotations and reorder local scale to `(sx, sz, sy)`. The glTF exporter performs the mesh-axis conversion. Unreal places actors in left-handed Z-up centimeters with `(100x, -100y, 100z)` and `Rotator(roll=rx, pitch=-ry, yaw=-rz)`. Review an asymmetric placement with nonzero rotations on each target.
- Name static meshes `<asset_id>_LOD0` through `<asset_id>_LOD2`. Name the collision hull `UCX_<asset_id>_LOD0_00` so Unreal associates it with the render mesh. Use convex collision for solid props. Verify approximate hull coverage independently, especially near handles, wheels, gaps, and concave modular openings.
- Align modular interfaces to the declared tile grid. Give intentional floor and wall boundaries enough thickness to survive lighting, collision, and simplified LODs.

## Materials and edge treatment

- Author albedo channels within 0.04–0.80 in normalized sRGB. Pure black and white are rejectable. Convert hexadecimal swatches from sRGB to linear before assigning Blender shader color sockets. Store color and emission textures as sRGB and data textures as linear.
- Give each opaque Principled material deliberate roughness variation. Use a noise or AO mask remapped to a controlled interval. Use metallic values near 0 for dielectrics and near 1 for exposed metal. Use noise scale appropriate to a material's dimensions.
- Model chamfers that catch the key light. Use bevel widths of 0.005–0.02 m on principal manufactured edges and keep narrow detail readable at normal play distance.
- Keep the baked atlas free of overlap and use enough separation for the bake margin and mipmaps. Inspect the export at game scale, including the appearance of lower LOD UVs. The portable atlas carries base color, roughness, metallic, optional tangent-space normal, and optional low-dynamic-range emission. Bake custom node detail into those channels.

## Visual QA reject triggers

| Panel | Reject when |
| --- | --- |
| 3/4 hero PBR | The export shows missing textures, crushed or clipped albedo, flat roughness, shading seams, inverted faces, floaters, z-fighting, or softened silhouette features that identify the asset. |
| Side elevation | The pivot misses the center tolerance, the base visibly floats or sinks through the datum, scale conflicts with the manifest, or feet and seams land at inconsistent heights. |
| Top-down footprint | Protrusions or overhangs exceed the planned footprint, modular interfaces fail to align, or repeated components show unintended skew or overlap. |
| Wireframe | Faces are missing, coincident shells or slivers dominate the mesh, triangle density is concentrated away from useful silhouette, or budget and LOD telemetry violate the declared target. |

Reject a missing collision hull, insufficient collider coverage for the intended interaction, broken LODs, or unreadable panels. The hero sheet presents LOD0. Inspect simplified meshes or game-distance views whenever silhouette or baked texture behavior is in doubt.
