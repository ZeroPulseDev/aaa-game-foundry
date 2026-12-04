# Phase 2B.2.1 — Reference analysis (quality targets, not sources)

The owner supplied additional private images. They are **not licence-clear**: they stay in the
gitignored `references/private_visual_targets/` folder and nothing derived pixel-for-pixel from
them is published. Only file hashes and the generic design lessons below are recorded. No
manufacturer, model or badge is named, and no geometry was traced, measured or reproduced from
them. The Kestrel GT is an original design; the images only set the bar for surface quality.

| File (private) | SHA-256 (first 16) | Kind | Used for |
| --- | --- | --- | --- |
| `ref_01_hr.webp` | `4eb0bf9db3f3cfea` | higher-resolution copy of `ref_01` (perspective render) | surface quality target |
| `ref_03_hr.webp` | `ba58db87a0220b2d` | higher-resolution copy of `ref_03` (perspective render) | surface quality target |
| `ref_05.webp` | `d5106398b87ff4ea` | front three-quarter photograph | fascia architecture target |
| `ref_06.webp` | `c9bc7240042f1707` | rear three-quarter photograph | rear fascia / haunch target |
| `ref_07.png` | `df442e6671213837` | clay side render | side sculpture / proportion target |

None of these is an orthographic view with a scale, so none is used as validation evidence
(the Phase 2A.2 rule stands: no fabricated views, no derived measurements).

## What separates the targets from Kestrel GT V1

Observed in the targets, then checked against V1 renders in `benchmarks/v2/phase2b/renders`:

| Aspect | Targets (generic observation) | Kestrel V1 | V2 response (library capability) |
| --- | --- | --- | --- |
| Side sculpture | A single long character line rises from behind the front wheel to the rear haunch; below it the door is concave (a scallop that deepens rearward); above it the shoulder is convex. | Door is a flat slab between the rocker and belt creases. | Feature-aligned `Crease` (lip + concave scallop) declared as a mesh line in the main layout; classified as intended. |
| Fender volumes | Front and rear wheels are each wrapped by a distinct convex volume; the rear haunch is the widest, most muscular point. | Haunch is only a plan-view bulge of the section field. | `Bump` features on the front fender and rear quarter; width re-validated. |
| Greenhouse | Narrow cabin set into wide haunches (strong tumblehome / plan taper); the cabin reads as a separate volume. | Cabin rail and glass base close to the body side. | Spec: lower rail and greenhouse-base widths toward the rear. |
| Front fascia | Layered architecture: brow over slim recessed lamps, a deep central intake with an inner frame, side intakes with vertical blades and visible inner walls, sculpted cheeks between them, splitter integrated into the lower edge. | Openings are shallow with slats near the surface; lamp lens almost flush. | `recessed_opening` with entry roll, drafted walls and floor; lens layer set back in a housing; cheek `Bump`s on the nose region. |
| Rear fascia | Tail lamps recessed in a dark band; rear deck kicks up into a ducktail; a lower crease separates the body-colour bumper from a large diffuser with channels; exhausts sit in openings. | Tall smooth rear wall, lamp lens nearly flush, exhaust tips hang under the bumper. | Recessed tail-lamp housing, lower valance `Crease` on a mesh row, raised deck kick, recessed exhaust apertures. |
| Wheel fitment | Tyres fill the arches with a small even gap; tyre outer face close to the body side. | Arch clearance 48–50 mm. | Clearance reduced only as far as steering-lock and bump-travel checks allow (measured, see report). |
| Mirrors | Slim pods on thin arms. | Boxy pod on a wide stalk. | Not changed in this phase (logged). |

## What the targets were *not* used for

* No dimensions, ratios or curve coordinates were read from them.
* No image was projected onto the model or used as a texture.
* No realism score is computed against them; comparison is by owner review only.
