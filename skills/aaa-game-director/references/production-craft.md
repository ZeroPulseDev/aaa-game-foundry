# Construction and surfacing

Use the closest expected player or hero-camera view to decide which edges, joints and material transitions need physical depth. Lock one neutral diagnostic camera, one oblique or profile camera that exposes section depth, and the intended scene camera early. Treat measurements from an uncalibrated image as estimates and document the scale anchor.

## Urban façades

- Set a street section and floor datums. Establish base, body, crown, setbacks and where the building changes use. Set a bay rhythm, then design a distinct corner and ground-floor section. Place columns or piers, slab edges, parapets and entry thresholds so each has a believable support and termination.
- Build an opening from outside to inside: outer surround, jamb and sill returns, recessed frame, glazing and an interior layer. Model the reveal and any reachable threshold. Test inset rooms or parallax at an oblique angle for inaccessible upper storeys. Use actual interior depth where the camera can approach, cross or see around the opening.
- Give storefronts depth behind the sign plane: overhead services, header, door and side frames, inset displays or vestibule, interior lighting and an accessible threshold. Support balconies with cantilevers or brackets and fix rails to slabs. Attach vents to ducts or a plausible plant room. Route conduit to junctions and feeders, with service clearances and signs attached to real mounts.
- Inspect one neutral and intended bay at player height and from the street camera. If an oblique view reads as a painted box, fix the opening section or massing. Repeat that tested kit, then vary corner, setback, base and crown by building type. Use silhouettes mainly where distance hides bay depth.

## Traditional or ornamental roof assemblies

- Draw span, rise, ridge, eave projection and a cross-section before adding tiles. Separate the running roof curvature from corner lift. Build columns on bases over a foundation datum, then beams, brackets, rafters/deck, fascia and roofing in load-path order.
- Trace the first and last tile course around the eave and corner. Give ridge caps transitions and convincing end closures. Align rafter tails to framing, carry the fascia through the turn, and resolve overlaps or flashing where roofs meet. For larger repeats use arrays or instances along the authored surface with local edits at boundaries.
- Inspect the section or wireframe and a raking-light close-up under the eave. Check the bracket-to-column bearing, interpreted joints, tile termination and changes in finish. Reference-visible craftsmanship deserves physical refinement around the hero approach. Represent inferred concealed details at the complexity the camera and function need.

## Infrastructure and streets

- Trace the pedestrian path and vehicle/service alignment. Establish grade, road crown or crossfall, curb reveal, ramps, thresholds and pavement joints. Place grates, channels and catch basins at low points with believable runoff paths. Align utility covers to service routes and attach conduit and cables to believable supports with camera and player clearance.
- For a viaduct or walkway, establish alignment, deck section, girder depth, bearings, pier cap, column, foundation and expansion joints. Bring drainage outlets and staining down from actual edges or joints. Inspect the underside and the approach. A material map can add joint staining while the joint gap and silhouettes at player distance may need geometry.
- Assign paving repairs, grit, ponding and directional runoff according to grade, footfall and service access. Review with motion across material boundaries. Use the [ground specialist](../../world-ground-and-road-architect/SKILL.md) as one available implementation route.

## Material artist

1. Draw a material-region map over the visible form. For each region record physical pattern scale, color and grain, roughness range and distinguishing detail at the nearest distance. Identify substrate, coating, exposed edges, dirt or cavities and water transport separately.
2. Prefer an appropriate licensed PBR set, authored surface or native material. Log source and license, channel color spaces, UV sets, physical repeat length and normal convention. Use trim coordinates for repeatable edges; use charts with sufficient padding and coherent seam directions where panels turn or grain follows a part. Check target renderer tangent handedness. Use decals or localized masks for drains, handling, shielding and directional damage.
3. Set separate dry, damp and pooled responses to ground slope and coverage. Dry aggregate retains microdetail, a damp film darkens and changes roughness while preserving relief, and pooled water smooths smaller relief with bounded ripple or reflection detail. Weather the contact and exposure locations that support the reference.
4. Inspect an actual neutral material detail and the same material under scene lighting. Check real-scale grain, boundaries, roughness separation, shading seams, reflections and the interaction between wear and UV orientation. Use [trim/ORM](../../trim-sheet-and-orm-baker/SKILL.md) when appropriate. A channel manifest supports technical validation; include attributed inspection of the actual rendered surface.

## Review the assembled result

Use the production scales in the evidence guide. Inspect one real join or surface transition, then the assembled asset, its repeated family or environment segment, and the relevant final camera or gameplay sequence. Trace vehicle wheel to wheelhouse, sill and body silhouette. Trace rig to motion and contact during gameplay. Trace building bay to roof family, services, ground transitions and street composition. Keep observed scale-specific deficiencies open. Inspect connected source and native shaders before relying on an attractive render.
