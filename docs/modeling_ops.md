# Foundry modeling operations (generated)

Generated from `foundry/modeling/registry.py` contracts by `python -m foundry modeling-contracts`. Do not edit by hand. The JSON form is `foundry/modeling/contracts.json`.

## Lanes

- **A**: procedural generators (wheels, brakes, rails, roads, package-driven parts)
- **B**: feature-driven subdivision (control cage, loops, creases, controlled subdivision)
- **C**: precision patches (B-spline / NURBS, boundary interpolation, blends, trims)
- **D**: sculpt / optional AI candidate interface (local only, validation-gated)
- **E**: component assembly (identities, transforms, pivots, materials, provenance, interfaces)
- **V**: validation and inspection (curvature, topology, continuity, intersections)
- **M**: materials (PBR definitions, parameter schemas, engine material export)
- **Q**: graphics (lighting, atmosphere, rendering and resource budgets)
- **R**: characters and rigging (skeleton hierarchies, retargeting maps)
- **N**: animation (state machines, blending)
- **W**: world (terrain, biomes, roads, chunk streaming)
- **G**: gameplay (entity-component systems, input, cameras, missions, save data, NPC behaviour)
- **U**: interface (HUD layout and safe areas)
- **P**: navigation (grid A*, reachability, re-planning, road routing, lane graphs, route progress)
- **T**: traffic (lane-following simulation, signals, junction reservations, collision risk)
- **Y**: vehicle dynamics (single-track reference model, drivetrain, brakes, state serialisation)
- **X**: interchange (glTF export validation, versioned department data schemas)
- **K**: inverse kinematics (two-bone limbs with poles and constraints, FABRIK chains, foot placement on terrain)
- **L**: character locomotion and third-person gameplay (character controller, orbit camera, targeting, interaction, NPC path following, combat queries)

## Lane A

### `package.arch_requirement`

Smallest arch / liner radius about a lateral axis that keeps a stated clearance from a swept envelope inside a lateral band, per angle.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `points` | polyline3 | required |  | envelope points (package.wheel_envelope) |
| `cx` | number | required |  |  |
| `cz` | number | required |  |  |
| `y_band` | vec2 | required |  | [|y| min, |y| max] of the band considered |
| `clearance` | number | required | [0.0, 0.2] |  |

Returns: any: {per_angle: [{angle_deg, required_radius_m}], required_radius_m}

Failure modes: `E_PARAM` (an argument violates the parameter contract)

```json
{"op": "package.arch_requirement", "setup": [{"id": "env", "op": "package.wheel_envelope", "args": {"centre": [0.0, 0.8, 0.33], "radius": 0.33, "width": 0.25, "rim_radius": 0.25, "side": 1, "steer_lock_deg": 30.0, "bump_m": 0.05, "rebound_m": 0.06, "kingpin": {"inclination_deg": 12.0, "caster_deg": 6.5, "scrub_radius_m": 0.012}, "n_steer": 3, "n_travel": 2}}], "args": {"points": "$env.points", "cx": 0.0, "cz": 0.33, "y_band": [0.6, 0.95], "clearance": 0.01}}
```

### `package.wheel_envelope`

Swept tyre envelope of one corner: tread, shoulders and sidewalls moved through the full steering range about the kingpin axis (inclination, caster, scrub) combined with bump and rebound travel.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `centre` | vec3 | required |  |  |
| `radius` | number | required | [0.05, 2.0] |  |
| `width` | number | required | [0.02, 1.0] |  |
| `rim_radius` | number | required | [0.02, 1.0] |  |
| `side` | enum | required | [1, -1] | +1 left (+y), -1 right |
| `steer_lock_deg` | number | 0.0 | [0.0, 70.0] |  |
| `bump_m` | number | 0.0 | [0.0, 0.5] |  |
| `rebound_m` | number | 0.0 | [0.0, 0.5] |  |
| `kingpin` | any | null |  | {inclination_deg, caster_deg, scrub_radius_m}; None = vertical axis through the wheel centre |
| `n_steer` | integer | 9 | [1, 61] |  |
| `n_travel` | integer | 5 | [2, 41] |  |

Returns: any: {states: [{steer_deg, travel_m, axis}], points: (n_states x m, 3) list, limits}

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_PARAM` (rim radius >= tyre radius)

```json
{"op": "package.wheel_envelope", "args": {"centre": [0.0, 0.8, 0.33], "radius": 0.33, "width": 0.25, "rim_radius": 0.25, "side": 1, "steer_lock_deg": 30.0, "bump_m": 0.05, "rebound_m": 0.06, "kingpin": {"inclination_deg": 12.0, "caster_deg": 6.5, "scrub_radius_m": 0.012}, "n_steer": 3, "n_travel": 2}}
```

### `procedural.surfacing_panel`

Phase 2B.2.1 surfacing-library demonstration panel (layout + sculpt field + recessed openings): door, fender or hood.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `kind` | enum | required | ['door', 'fender', 'hood'] |  |
| `params` | object | {} |  | keyword parameters of the library function |
| `finished` | boolean | false |  | rolled-edge finished panel instead of the design surface |

Returns: mesh: panel mesh (lane A)

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_LIBRARY` (the library rejects the parameters)

```json
{"op": "procedural.surfacing_panel", "setup": [], "args": {"kind": "hood", "params": {}, "finished": false}}
```

### `procedural.wheel_package`

Wheel package (rim, tyre, disc, caliper) of one corner of a vehicle design spec, from the existing generators.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec_path` | string | required |  |  |
| `corner` | enum | "FL" | ['FL', 'FR', 'RL', 'RR'] |  |

Returns: list: list of meshes, one per component (identities preserved)

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_SPEC` (spec cannot be loaded)

```json
{"op": "procedural.wheel_package", "setup": [], "args": {"spec_path": "references/phase2b/zp_kestrel_gt_v2/design_spec.json", "corner": "FL"}}
```

### `radial.revolve`

Revolve a (radius, axial) half-section about an axis into a valid mesh: on-axis profile points become single pole vertices with triangle fans (no zero-area faces), duplicates are dropped, self-crossing profiles are refused.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `profile` | polyline2 | required |  | [[radius, axial], ...] half-section; radius >= 0 |
| `segments` | integer | 32 | [3, 1024] |  |
| `origin` | vec3 | [0.0, 0.0, 0.0] |  |  |
| `axis` | vec3 | [0.0, 0.0, 1.0] |  |  |
| `ref` | vec3 | [1.0, 0.0, 0.0] |  | angle-zero direction (projected perpendicular to the axis) |
| `closed_profile` | boolean | false |  | join the last profile point to the first (torus-like sections) |
| `tag` | string | "revolve" |  |  |

Returns: mesh: PolyMesh; meta.radial reports poles, dropped duplicates and segments

Validation: 0 degenerate faces by construction (pole fans); profile simple and r >= 0

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_GEOMETRY` (profile crosses itself or the axis, two consecutive points lie on the axis, or a closed profile touches the axis)

```json
{"op": "radial.revolve", "args": {"profile": [[0.0, 0.0], [0.02, 0.0], [0.022, 0.012], [0.018, 0.026], [0.0, 0.03]], "segments": 32, "origin": [0.0, 0.0, 0.0], "axis": [0.0, 0.0, 1.0], "ref": [1.0, 0.0, 0.0], "closed_profile": false, "tag": "projector"}}
```

### `radial.sweep`

Sweep a 2-D section along a 3-D path with rotation-minimising frames; closed paths share their seam ring (closing twist distributed), open paths can be capped; refuses bends tighter than the section.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `path` | polyline3 | required |  |  |
| `section` | polyline2 | required |  | section points (u, v) in the frame normal plane |
| `closed_path` | boolean | false |  |  |
| `closed_section` | boolean | true |  |  |
| `up` | vec3 | [0.0, 0.0, 1.0] |  | initial frame normal hint (projected off the first tangent) |
| `caps` | boolean | false |  | close both ends of an open path (star-shaped sections) |
| `tag` | string | "sweep" |  |  |

Returns: mesh: PolyMesh; meta.sweep reports bend radius vs section extent and the closing twist

Validation: min path bend radius > section extent; closed path: no duplicate seam ring

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_GEOMETRY` (the path bends tighter than the section extent, or caps requested on a non star-shaped section)

```json
{"op": "radial.sweep", "args": {"path": [[0.1, 0.0, 0.0], [0.09986295347545739, 0.0026167978121471916, 0.0], [0.09945218953682733, 0.005226423163382673, 0.0], [0.09876883405951378, 0.007821723252011544, 0.0], [0.09781476007338058, 0.010395584540887966, 0.0], [0.09659258262890684, 0.012940952255126037, 0.0], [0.09510565162951536, 0.01545084971874737, 0.0], [0.09335804264972018, 0.01791839747726501, 0.0], [0.0913545457642601, 0.020336832153790008, 0.0], [0.0891006524188368, 0.02269952498697734, 0.0], [0.08660254037844388, 0.024999999999999998, 0.0], [0.08386705679454241, 0.02723195175075135, 0.0], [0.08090169943749476, 0.029389262614623657, 0.0], [0.07771459614569709, 0.03146601955249187, 0.0], [0.07431448254773944, 0.033456530317942906, 0.0], [0.07071067811865477, 0.03535533905932738, 0.0], [0.06691306063588583, 0.037157241273869705, 0.0], [0.06293203910498375, 0.038857298072848545, 0.0], [0.058778525229247314, 0.04045084971874738, 0.0], [0.05446390350150272, 0.0419335283972712, 0.0], [0.05000000000000002, 0.04330127018922193, 0.0], [0.045399049973954685, 0.044550326209418394, 0.0], [0.04067366430758004, 0.04567727288213005, 0.0], [0.03583679495453004, 0.04667902132486009, 0.0], [0.030901699437494747, 0.04755282581475768, 0.0], [0.025881904510252098, 0.04829629131445341, 0.0], [0.020791169081775945, 0.04890738003669028, 0.0], [0.015643446504023092, 0.04938441702975689, 0.0], [0.010452846326765368, 0.049726094768413664, 0.0], [0.005233595624294397, 0.04993147673772869, 0.0], [6.123233995736766e-18, 0.05, 0.0], [-0.0052335956242943625, 0.04993147673772869, 0.0], [-0.010452846326765334, 0.04972609476841367, 0.0], [-0.015643446504023082, 0.04938441702975689, 0.0], [-0.020791169081775914, 0.04890738003669029, 0.0], [-0.025881904510252064, 0.04829629131445342, 0.0], [-0.030901699437494736, 0.047552825814757685, 0.0], [-0.03583679495453001, 0.0466790213248601, 0.0], [-0.040673664307580015, 0.045677272882130054, 0.0], [-0.04539904997395468, 0.0445503262094184, 0.0], [-0.04999999999999998, 0.04330127018922194, 0.0], [-0.05446390350150268, 0.041933528397271214, 0.0], [-0.05877852522924731, 0.04045084971874738, 0.0], [-0.06293203910498373, 0.03885729807284855, 0.0], [-0.0669130606358858, 0.037157241273869726, 0.0], [-0.07071067811865475, 0.03535533905932738, 0.0], [-0.07431448254773941, 0.03345653031794292, 0.0], [-0.07771459614569708, 0.03146601955249189, 0.0], [-0.08090169943749474, 0.029389262614623664, 0.0], [-0.0838670567945424, 0.027231951750751368, 0.0], [-0.08660254037844385, 0.02500000000000002, 0.0], [-0.08910065241883679, 0.022699524986977346, 0.0], [-0.09135454576426008, 0.02033683215379002, 0.0], [-0.09335804264972017, 0.017918397477265032, 0.0], [-0.09510565162951536, 0.015450849718747377, 0.0], [-0.09659258262890683, 0.01294095225512605, 0.0], [-0.09781476007338057, 0.010395584540887987, 0.0], [-0.09876883405951377, 0.00782172325201155, 0.0], [-0.09945218953682733, 0.005226423163382687, 0.0], [-0.09986295347545739, 0.002616797812147213, 0.0], [-0.1, 6.123233995736766e-18, 0.0], [-0.09986295347545739, -0.002616797812147178, 0.0], [-0.09945218953682734, -0.005226423163382653, 0.0], [-0.09876883405951378, -0.007821723252011538, 0.0], [-0.09781476007338058, -0.010395584540887954, 0.0], [-0.09659258262890685, -0.012940952255126018, 0.0], [-0.09510565162951537, -0.015450849718747365, 0.0], [-0.0933580426497202, -0.017918397477265, 0.0], [-0.09135454576426011, -0.020336832153789994, 0.0], [-0.0891006524188368, -0.022699524986977332, 0.0], [-0.08660254037844389, -0.024999999999999988, 0.0], [-0.08386705679454243, -0.02723195175075134, 0.0], [-0.08090169943749476, -0.029389262614623653, 0.0], [-0.07771459614569712, -0.03146601955249186, 0.0], [-0.07431448254773945, -0.0334565303179429, 0.0], [-0.07071067811865477, -0.035355339059327376, 0.0], [-0.06691306063588585, -0.037157241273869705, 0.0], [-0.06293203910498378, -0.03885729807284853, 0.0], [-0.05877852522924733, -0.04045084971874737, 0.0], [-0.05446390350150278, -0.041933528397271186, 0.0], [-0.050000000000000044, -0.043301270189221926, 0.0], [-0.04539904997395469, -0.044550326209418394, 0.0], [-0.0406736643075801, -0.04567727288213003, 0.0], [-0.03583679495453007, -0.046679021324860084, 0.0], [-0.030901699437494757, -0.04755282581475768, 0.0], [-0.025881904510252154, -0.048296291314453406, 0.0], [-0.02079116908177598, -0.04890738003669028, 0.0], [-0.015643446504023103, -0.049384417029756884, 0.0], [-0.010452846326765424, -0.049726094768413664, 0.0], [-0.005233595624294431, -0.04993147673772869, 0.0], [-1.8369701987210297e-17, -0.05, 0.0], [0.005233595624294306, -0.0499314767377287, 0.0], [0.010452846326765299, -0.04972609476841367, 0.0], [0.015643446504023068, -0.04938441702975689, 0.0], [0.02079116908177586, -0.04890738003669029, 0.0], [0.025881904510252032, -0.04829629131445343, 0.0], [0.030901699437494726, -0.047552825814757685, 0.0], [0.03583679495452995, -0.046679021324860105, 0.0], [0.04067366430757998, -0.045677272882130054, 0.0], [0.045399049973954664, -0.0445503262094184, 0.0], [0.04999999999999993, -0.04330127018922195, 0.0], [0.05446390350150267, -0.041933528397271214, 0.0], [0.05877852522924729, -0.04045084971874738, 0.0], [0.06293203910498368, -0.03885729807284857, 0.0], [0.06691306063588578, -0.03715724127386973, 0.0], [0.07071067811865474, -0.03535533905932738, 0.0], [0.07431448254773937, -0.03345653031794294, 0.0], [0.07771459614569706, -0.03146601955249189, 0.0], [0.08090169943749474, -0.02938926261462367, 0.0], [0.08386705679454237, -0.02723195175075139, 0.0], [0.08660254037844384, -0.025000000000000022, 0.0], [0.08910065241883679, -0.02269952498697735, 0.0], [0.09135454576426005, -0.02033683215379005, 0.0], [0.09335804264972015, -0.01791839747726504, 0.0], [0.09510565162951536, -0.015450849718747384, 0.0], [0.09659258262890681, -0.012940952255126079, 0.0], [0.09781476007338057, -0.010395584540887993, 0.0], [0.09876883405951377, -0.007821723252011555, 0.0], [0.09945218953682733, -0.005226423163382715, 0.0], [0.09986295347545739, -0.0026167978121472185, 0.0]], "section": [[0.0045, 0.0], [0.003897114317029974, 0.0022499999999999994], [0.0022500000000000003, 0.0038971143170299736], [2.7554552980815444e-19, 0.0045], [-0.002249999999999999, 0.003897114317029974], [-0.0038971143170299727, 0.002250000000000001], [-0.0045, 5.510910596163089e-19], [-0.0038971143170299745, -0.0022499999999999985], [-0.002250000000000002, -0.0038971143170299727], [-8.266365894244633e-19, -0.0045], [0.002249999999999997, -0.0038971143170299753], [0.0038971143170299723, -0.002250000000000002]], "closed_path": true, "closed_section": true, "up": [0.0, 0.0, 1.0], "caps": false, "tag": "light_guide"}}
```

## Lane B

### `cage.cap`

Close a ring-shaped boundary loop (e.g. the crown of a dome built from closed rows) with a strip of quads across it; the two strip ends become valence-3 vertices.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `mesh` | mesh | required |  |  |
| `row` | string | required |  | name of a closed row whose vertices form a boundary loop |
| `tag` | string | "" |  |  |

Returns: mesh: copy with (n/2 - 1) cap quads, winding consistent with the rest

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_TOPOLOGY` (the row is not a boundary loop or has an odd vertex count)

```json
{"op": "cage.cap", "setup": [{"id": "ring", "op": "cage.from_rows", "args": {"rows": [[[0.1, 0.0, 0.0], [0.070711, 0.070711, 0.0], [0.0, 0.1, 0.0], [-0.070711, 0.070711, 0.0], [-0.1, 0.0, 0.0], [-0.070711, -0.070711, 0.0], [-0.0, -0.1, 0.0], [0.070711, -0.070711, 0.0]], [[0.09, 0.0, 0.05], [0.06364, 0.06364, 0.05], [0.0, 0.09, 0.05], [-0.06364, 0.06364, 0.05], [-0.09, 0.0, 0.05], [-0.06364, -0.06364, 0.05], [-0.0, -0.09, 0.05], [0.06364, -0.06364, 0.05]], [[0.06, 0.0, 0.1], [0.042426, 0.042426, 0.1], [0.0, 0.06, 0.1], [-0.042426, 0.042426, 0.1], [-0.06, 0.0, 0.1], [-0.042426, -0.042426, 0.1], [-0.0, -0.06, 0.1], [0.042426, -0.042426, 0.1]]], "row_names": ["lo", "mid", "hi"], "closed_u": true, "tag": "demo"}}], "args": {"mesh": "$ring", "row": "hi", "tag": "cap"}}
```

### `cage.corner`

Declare cage vertices as corners (OpenSubdiv vertex sharpness, infinite): the limit surface interpolates them and a boundary curve keeps a sharp turn there, as at a panel-border corner.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `mesh` | mesh | required |  |  |
| `vertices` | list | required |  | vertex names or indices |

Returns: mesh: copy with the vertices added to mesh.corners

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_LANDMARK` (a landmark name is unknown)

```json
{"op": "cage.corner", "setup": [{"id": "g", "op": "cage.from_rows", "args": {"rows": [[[0.0, 0.0, 0.0], [0.5, 0.0, 0.0], [1.0, 0.0, 0.0]], [[0.0, 0.5, 0.0], [0.5, 0.5, 0.05], [1.0, 0.5, 0.0]], [[0.0, 1.0, 0.0], [0.5, 1.0, 0.0], [1.0, 1.0, 0.0]]], "row_names": ["r0", "r1", "r2"], "tag": "demo"}}], "args": {"mesh": "$g", "vertices": ["r2@1"]}}
```

### `cage.crease`

Mark an edge path (landmarks or indices) with a crease sharpness (OpenSubdiv: >= 10 infinite, 1..9 semi-sharp).

| param | type | default | range / values | description |
|---|---|---|---|---|
| `mesh` | mesh | required |  |  |
| `path` | list | required |  | consecutive vertices (names or indices) along mesh edges |
| `sharpness` | number | 10 | [0, 10] |  |

Returns: mesh: copy with creases set

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_PATH` (two consecutive path vertices are not joined by an edge)

```json
{"op": "cage.crease", "setup": [{"id": "g", "op": "cage.from_rows", "args": {"rows": [[[0.0, 0.0, 0.0], [0.5, 0.0, 0.0], [1.0, 0.0, 0.0]], [[0.0, 0.5, 0.0], [0.5, 0.5, 0.05], [1.0, 0.5, 0.0]], [[0.0, 1.0, 0.0], [0.5, 1.0, 0.0], [1.0, 1.0, 0.0]]], "row_names": ["r0", "r1", "r2"], "tag": "demo"}}], "args": {"mesh": "$g", "path": ["r1@0", "r1@1", "r1@2"], "sharpness": 3.0}}
```

### `cage.crease_to_angle`

Crease control: solve the crease sharpness (fractional, 0..10) so the evaluated mesh reaches a target dihedral angle across the crease line at the output level. Reports when the cage cannot reach it.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `mesh` | mesh | required |  |  |
| `path` | list | required |  | consecutive vertices (names or indices) along mesh edges |
| `target_deg` | number | required | [0.0, 120.0] | dihedral across the crease line at `levels` (0 = flat) |
| `levels` | integer | 3 | [1, 5] | the export subdivision level the angle is measured at |
| `tol_deg` | number | 0.1 | [0.01, 5.0] |  |
| `quantize` | enum | "none" | ['none', 'integer'] | 'integer' picks the nearest whole sharpness (0..levels or 10): matches Blender/OpenSubdiv to < 1 um when the cage is exported with a live subdivision modifier; fractional values differ from Blender's crease mapping by up to ~0.8 mm (measured, Phase 2B.2.3) |

Returns: mesh: copy with the solved crease; meta.crease_control has sharpness, achieved angle and the reachable range (measured)

Validation: achieved angle measured on the evaluated mesh; |achieved - target| <= tol_deg or E_GEOMETRY

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_GEOMETRY` (the target is outside the angles reachable by sharpness 0..10 for this cage); `E_PATH` (consecutive path vertices are not joined by an edge)

```json
{"op": "cage.crease_to_angle", "setup": [{"id": "g5", "op": "cage.from_rows", "args": {"rows": [[[0.0, 0.0, 0.0], [0.16666666666666666, 0.0, 0.0], [0.3333333333333333, 0.0, 0.0], [0.5, 0.0, 0.0], [0.6666666666666666, 0.0, 0.0], [0.8333333333333334, 0.0, 0.0], [1.0, 0.0, 0.0]], [[0.0, 0.16666666666666666, 0.0], [0.16666666666666666, 0.16666666666666666, 0.012345679012345675], [0.3333333333333333, 0.16666666666666666, 0.019753086419753083], [0.5, 0.16666666666666666, 0.02222222222222222], [0.6666666666666666, 0.16666666666666666, 0.019753086419753083], [0.8333333333333334, 0.16666666666666666, 0.012345679012345675], [1.0, 0.16666666666666666, 0.0]], [[0.0, 0.3333333333333333, 0.0], [0.16666666666666666, 0.3333333333333333, 0.019753086419753083], [0.3333333333333333, 0.3333333333333333, 0.03160493827160494], [0.5, 0.3333333333333333, 0.035555555555555556], [0.6666666666666666, 0.3333333333333333, 0.03160493827160494], [0.8333333333333334, 0.3333333333333333, 0.019753086419753083], [1.0, 0.3333333333333333, 0.0]], [[0.0, 0.5, 0.0], [0.16666666666666666, 0.5, 0.02222222222222222], [0.3333333333333333, 0.5, 0.035555555555555556], [0.5, 0.5, 0.04], [0.6666666666666666, 0.5, 0.035555555555555556], [0.8333333333333334, 0.5, 0.02222222222222222], [1.0, 0.5, 0.0]], [[0.0, 0.6666666666666666, 0.0], [0.16666666666666666, 0.6666666666666666, 0.019753086419753086], [0.3333333333333333, 0.6666666666666666, 0.03160493827160494], [0.5, 0.6666666666666666, 0.035555555555555556], [0.6666666666666666, 0.6666666666666666, 0.03160493827160494], [0.8333333333333334, 0.6666666666666666, 0.019753086419753086], [1.0, 0.6666666666666666, 0.0]], [[0.0, 0.8333333333333334, 0.0], [0.16666666666666666, 0.8333333333333334, 0.012345679012345675], [0.3333333333333333, 0.8333333333333334, 0.019753086419753083], [0.5, 0.8333333333333334, 0.02222222222222222], [0.6666666666666666, 0.8333333333333334, 0.019753086419753083], [0.8333333333333334, 0.8333333333333334, 0.012345679012345675], [1.0, 0.8333333333333334, 0.0]], [[0.0, 1.0, 0.0], [0.16666666666666666, 1.0, 0.0], [0.3333333333333333, 1.0, 0.0], [0.5, 1.0, 0.0], [0.6666666666666666, 1.0, 0.0], [0.8333333333333334, 1.0, 0.0], [1.0, 1.0, 0.0]]], "row_names": ["r0", "r1", "r2", "r3", "r4", "r5", "r6"], "tag": "demo"}}], "args": {"mesh": "$g5", "path": ["r3@0", "r3@1", "r3@2", "r3@3", "r3@4", "r3@5", "r3@6"], "target_deg": 1.2, "levels": 2, "tol_deg": 0.1, "quantize": "none"}}
```

### `cage.extrude_boundary`

Extrude an open boundary loop (e.g. wheel-arch edge) by a vector or along the surface normal: returns, flanges and lips as real topology.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `mesh` | mesh | required |  |  |
| `path` | list | required |  | boundary vertices in order (names/indices) |
| `offset` | any | required |  | [dx,dy,dz] for all, or a number = distance along the inward surface normal (negative = outward) |
| `segments` | integer | 1 | [1, 4] |  |
| `name` | string | "ext" |  |  |
| `crease_root` | number | 0 | [0, 10] |  |

Returns: mesh: mesh with segments rows of new quads along the path; landmarks '<name>{k}@i'

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_PATH` (path is not along boundary edges)

```json
{"op": "cage.extrude_boundary", "setup": [{"id": "g", "op": "cage.from_rows", "args": {"rows": [[[0.0, 0.0, 0.0], [0.5, 0.0, 0.0], [1.0, 0.0, 0.0]], [[0.0, 0.5, 0.0], [0.5, 0.5, 0.05], [1.0, 0.5, 0.0]], [[0.0, 1.0, 0.0], [0.5, 1.0, 0.0], [1.0, 1.0, 0.0]]], "row_names": ["r0", "r1", "r2"], "tag": "demo"}}, {"id": "path", "op": "cage.row_path", "args": {"mesh": "$g", "row": "r0"}}], "args": {"mesh": "$g", "path": "$path", "offset": [0, 0, -0.03], "segments": 2}}
```

### `cage.fit_limit`

Fit the cage so its limit surface interpolates target points (one per cage vertex, or the current cage positions) - turns a feature-curve cage into an interpolating surface.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `mesh` | mesh | required |  |  |
| `targets` | any | null |  | (n,3) list or null = current cage vertices |
| `levels` | integer | 3 | [1, 5] |  |
| `iterations` | integer | 20 | [1, 60] |  |
| `fix_boundary` | boolean | false |  |  |

Returns: mesh: fitted cage; meta.fit has the residual history (measured)

Validation: max residual reported; a residual above 1 mm raises E_FIT

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_FIT` (the iteration does not reach 1 mm)

```json
{"op": "cage.fit_limit", "setup": [{"id": "g5", "op": "cage.from_rows", "args": {"rows": [[[0.0, 0.0, 0.0], [0.16666666666666666, 0.0, 0.0], [0.3333333333333333, 0.0, 0.0], [0.5, 0.0, 0.0], [0.6666666666666666, 0.0, 0.0], [0.8333333333333334, 0.0, 0.0], [1.0, 0.0, 0.0]], [[0.0, 0.16666666666666666, 0.0], [0.16666666666666666, 0.16666666666666666, 0.012345679012345675], [0.3333333333333333, 0.16666666666666666, 0.019753086419753083], [0.5, 0.16666666666666666, 0.02222222222222222], [0.6666666666666666, 0.16666666666666666, 0.019753086419753083], [0.8333333333333334, 0.16666666666666666, 0.012345679012345675], [1.0, 0.16666666666666666, 0.0]], [[0.0, 0.3333333333333333, 0.0], [0.16666666666666666, 0.3333333333333333, 0.019753086419753083], [0.3333333333333333, 0.3333333333333333, 0.03160493827160494], [0.5, 0.3333333333333333, 0.035555555555555556], [0.6666666666666666, 0.3333333333333333, 0.03160493827160494], [0.8333333333333334, 0.3333333333333333, 0.019753086419753083], [1.0, 0.3333333333333333, 0.0]], [[0.0, 0.5, 0.0], [0.16666666666666666, 0.5, 0.02222222222222222], [0.3333333333333333, 0.5, 0.035555555555555556], [0.5, 0.5, 0.04], [0.6666666666666666, 0.5, 0.035555555555555556], [0.8333333333333334, 0.5, 0.02222222222222222], [1.0, 0.5, 0.0]], [[0.0, 0.6666666666666666, 0.0], [0.16666666666666666, 0.6666666666666666, 0.019753086419753086], [0.3333333333333333, 0.6666666666666666, 0.03160493827160494], [0.5, 0.6666666666666666, 0.035555555555555556], [0.6666666666666666, 0.6666666666666666, 0.03160493827160494], [0.8333333333333334, 0.6666666666666666, 0.019753086419753086], [1.0, 0.6666666666666666, 0.0]], [[0.0, 0.8333333333333334, 0.0], [0.16666666666666666, 0.8333333333333334, 0.012345679012345675], [0.3333333333333333, 0.8333333333333334, 0.019753086419753083], [0.5, 0.8333333333333334, 0.02222222222222222], [0.6666666666666666, 0.8333333333333334, 0.019753086419753083], [0.8333333333333334, 0.8333333333333334, 0.012345679012345675], [1.0, 0.8333333333333334, 0.0]], [[0.0, 1.0, 0.0], [0.16666666666666666, 1.0, 0.0], [0.3333333333333333, 1.0, 0.0], [0.5, 1.0, 0.0], [0.6666666666666666, 1.0, 0.0], [0.8333333333333334, 1.0, 0.0], [1.0, 1.0, 0.0]]], "row_names": ["r0", "r1", "r2", "r3", "r4", "r5", "r6"], "tag": "demo"}}], "args": {"mesh": "$g5", "levels": 2, "iterations": 20}}
```

### `cage.fit_surface`

Approximating least-squares fit of the subdivision limit surface to a design shape (with a cage-fairness term), over chosen face tags. Preferred over cage.fit_limit when rows are close together: it does not ripple.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `mesh` | mesh | required |  |  |
| `shape` | any | required |  | callable (u,v)->xyz (recipe context) |
| `levels` | integer | 3 | [1, 4] |  |
| `smooth` | number | 0.02 | [0, 10] |  |
| `fit_tags` | list | [] |  | face tags to fit (empty = all) |

Returns: mesh: fitted cage; meta.fit has max / rms deviation (measured)

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_UV` (cage has no uv)

```json
{"op": "cage.fit_surface", "setup": [{"id": "g5", "op": "cage.from_rows", "args": {"rows": [[[0.0, 0.0, 0.0], [0.16666666666666666, 0.0, 0.0], [0.3333333333333333, 0.0, 0.0], [0.5, 0.0, 0.0], [0.6666666666666666, 0.0, 0.0], [0.8333333333333334, 0.0, 0.0], [1.0, 0.0, 0.0]], [[0.0, 0.16666666666666666, 0.0], [0.16666666666666666, 0.16666666666666666, 0.012345679012345675], [0.3333333333333333, 0.16666666666666666, 0.019753086419753083], [0.5, 0.16666666666666666, 0.02222222222222222], [0.6666666666666666, 0.16666666666666666, 0.019753086419753083], [0.8333333333333334, 0.16666666666666666, 0.012345679012345675], [1.0, 0.16666666666666666, 0.0]], [[0.0, 0.3333333333333333, 0.0], [0.16666666666666666, 0.3333333333333333, 0.019753086419753083], [0.3333333333333333, 0.3333333333333333, 0.03160493827160494], [0.5, 0.3333333333333333, 0.035555555555555556], [0.6666666666666666, 0.3333333333333333, 0.03160493827160494], [0.8333333333333334, 0.3333333333333333, 0.019753086419753083], [1.0, 0.3333333333333333, 0.0]], [[0.0, 0.5, 0.0], [0.16666666666666666, 0.5, 0.02222222222222222], [0.3333333333333333, 0.5, 0.035555555555555556], [0.5, 0.5, 0.04], [0.6666666666666666, 0.5, 0.035555555555555556], [0.8333333333333334, 0.5, 0.02222222222222222], [1.0, 0.5, 0.0]], [[0.0, 0.6666666666666666, 0.0], [0.16666666666666666, 0.6666666666666666, 0.019753086419753086], [0.3333333333333333, 0.6666666666666666, 0.03160493827160494], [0.5, 0.6666666666666666, 0.035555555555555556], [0.6666666666666666, 0.6666666666666666, 0.03160493827160494], [0.8333333333333334, 0.6666666666666666, 0.019753086419753086], [1.0, 0.6666666666666666, 0.0]], [[0.0, 0.8333333333333334, 0.0], [0.16666666666666666, 0.8333333333333334, 0.012345679012345675], [0.3333333333333333, 0.8333333333333334, 0.019753086419753083], [0.5, 0.8333333333333334, 0.02222222222222222], [0.6666666666666666, 0.8333333333333334, 0.019753086419753083], [0.8333333333333334, 0.8333333333333334, 0.012345679012345675], [1.0, 0.8333333333333334, 0.0]], [[0.0, 1.0, 0.0], [0.16666666666666666, 1.0, 0.0], [0.3333333333333333, 1.0, 0.0], [0.5, 1.0, 0.0], [0.6666666666666666, 1.0, 0.0], [0.8333333333333334, 1.0, 0.0], [1.0, 1.0, 0.0]]], "row_names": ["r0", "r1", "r2", "r3", "r4", "r5", "r6"], "tag": "demo"}}], "context": ["dome"], "args": {"mesh": "$g5", "shape": "$dome", "levels": 2, "smooth": 0.02}}
```

### `cage.from_rows`

Quad cage from rows of control points (each row a polyline with the same count).

| param | type | default | range / values | description |
|---|---|---|---|---|
| `rows` | list | required |  | list of rows; row = list of [x,y,z]; all rows the same length |
| `row_names` | list | null |  | optional names; landmarks '<row>@<column>' are created |
| `closed_u` | boolean | false |  | rows are closed loops (cylinder topology) |
| `tag` | string | "panel" |  | face tag |

Returns: mesh: cage with uv = (column / (n-1), row / (m-1))

Validation: all rows have equal point counts; no zero-area cage faces

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_SHAPE` (rows have different counts or < 2 points); `E_DEGENERATE` (a cage face has zero area)

```json
{"op": "cage.from_rows", "setup": [], "args": {"rows": [[[0, 0, 0], [1, 0, 0]], [[0, 0, 1], [1, 0, 1]]]}}
```

### `cage.from_sections`

Feature-aligned cage from cross-section curves: each section is resampled at named arc-length stations, so every feature (shoulder, belt...) becomes one cage row.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `sections` | list | required |  | ordered cross-section polylines (each list of [x,y,z]); the cage columns |
| `stations` | object | required |  | {feature_name: fraction or [fraction per section]}; fractions of section arc length, 0..1 |
| `tag` | string | "panel" |  |  |

Returns: mesh: cage; rows = stations sorted by mean fraction; landmarks '<feature>@<section>'

Validation: station fractions strictly increase along every section

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_ORDER` (stations cross on some section)

```json
{"op": "cage.from_sections", "setup": [], "args": {"sections": [[[0, 0, 0], [0, 0, 1]], [[1, 0, 0], [1, 0, 1]]], "stations": {"bottom": 0, "mid": 0.5, "top": 1}}}
```

### `cage.insert_loop`

Insert an edge loop across the edge ring through edge a-b, at fraction t from a's side.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `mesh` | mesh | required |  |  |
| `a` | any | required |  | vertex index or landmark name |
| `b` | any | required |  | vertex index or landmark name (a-b must be an edge) |
| `t` | number | 0.5 | [0.01, 0.99] | split fraction from the a side |
| `name` | string | "" |  | landmark prefix for the new loop vertices |

Returns: mesh: new mesh; new vertices appended; creases on split edges are inherited

Validation: every ring face is a quad; face count grows by the ring length

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_EDGE` (a-b is not an edge); `E_LANDMARK` (a landmark name is unknown)

```json
{"op": "cage.insert_loop", "setup": [{"id": "g", "op": "cage.from_rows", "args": {"rows": [[[0.0, 0.0, 0.0], [0.5, 0.0, 0.0], [1.0, 0.0, 0.0]], [[0.0, 0.5, 0.0], [0.5, 0.5, 0.05], [1.0, 0.5, 0.0]], [[0.0, 1.0, 0.0], [0.5, 1.0, 0.0], [1.0, 1.0, 0.0]]], "row_names": ["r0", "r1", "r2"], "tag": "demo"}}], "args": {"mesh": "$g", "a": "r0@0", "b": "r1@0", "t": 0.5, "name": "loop"}}
```

### `cage.move`

Boundary-constrained local edit: move vertices (names/indices) by a delta; neighbours within a radius follow with a C2 falloff; locked vertices never move.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `mesh` | mesh | required |  |  |
| `vertices` | list | required |  |  |
| `delta` | vec3 | required |  | metres |
| `radius` | number | 0.0 | [0, ] | falloff radius in metres (0 = only the listed vertices) |
| `lock_boundary` | boolean | true |  |  |
| `lock` | list | [] |  | extra locked vertices |

Returns: mesh: edited copy; meta.last_edit reports moved-vertex count

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_LOCKED` (every listed vertex is locked)

```json
{"op": "cage.move", "setup": [{"id": "g5", "op": "cage.from_rows", "args": {"rows": [[[0.0, 0.0, 0.0], [0.16666666666666666, 0.0, 0.0], [0.3333333333333333, 0.0, 0.0], [0.5, 0.0, 0.0], [0.6666666666666666, 0.0, 0.0], [0.8333333333333334, 0.0, 0.0], [1.0, 0.0, 0.0]], [[0.0, 0.16666666666666666, 0.0], [0.16666666666666666, 0.16666666666666666, 0.012345679012345675], [0.3333333333333333, 0.16666666666666666, 0.019753086419753083], [0.5, 0.16666666666666666, 0.02222222222222222], [0.6666666666666666, 0.16666666666666666, 0.019753086419753083], [0.8333333333333334, 0.16666666666666666, 0.012345679012345675], [1.0, 0.16666666666666666, 0.0]], [[0.0, 0.3333333333333333, 0.0], [0.16666666666666666, 0.3333333333333333, 0.019753086419753083], [0.3333333333333333, 0.3333333333333333, 0.03160493827160494], [0.5, 0.3333333333333333, 0.035555555555555556], [0.6666666666666666, 0.3333333333333333, 0.03160493827160494], [0.8333333333333334, 0.3333333333333333, 0.019753086419753083], [1.0, 0.3333333333333333, 0.0]], [[0.0, 0.5, 0.0], [0.16666666666666666, 0.5, 0.02222222222222222], [0.3333333333333333, 0.5, 0.035555555555555556], [0.5, 0.5, 0.04], [0.6666666666666666, 0.5, 0.035555555555555556], [0.8333333333333334, 0.5, 0.02222222222222222], [1.0, 0.5, 0.0]], [[0.0, 0.6666666666666666, 0.0], [0.16666666666666666, 0.6666666666666666, 0.019753086419753086], [0.3333333333333333, 0.6666666666666666, 0.03160493827160494], [0.5, 0.6666666666666666, 0.035555555555555556], [0.6666666666666666, 0.6666666666666666, 0.03160493827160494], [0.8333333333333334, 0.6666666666666666, 0.019753086419753086], [1.0, 0.6666666666666666, 0.0]], [[0.0, 0.8333333333333334, 0.0], [0.16666666666666666, 0.8333333333333334, 0.012345679012345675], [0.3333333333333333, 0.8333333333333334, 0.019753086419753083], [0.5, 0.8333333333333334, 0.02222222222222222], [0.6666666666666666, 0.8333333333333334, 0.019753086419753083], [0.8333333333333334, 0.8333333333333334, 0.012345679012345675], [1.0, 0.8333333333333334, 0.0]], [[0.0, 1.0, 0.0], [0.16666666666666666, 1.0, 0.0], [0.3333333333333333, 1.0, 0.0], [0.5, 1.0, 0.0], [0.6666666666666666, 1.0, 0.0], [0.8333333333333334, 1.0, 0.0], [1.0, 1.0, 0.0]]], "row_names": ["r0", "r1", "r2", "r3", "r4", "r5", "r6"], "tag": "demo"}}], "args": {"mesh": "$g5", "vertices": ["r3@3"], "delta": [0, 0, 0.01], "radius": 0.3}}
```

### `cage.move_to_target`

Target-constrained edit: move cage landmarks so the evaluated surface (limit-projected, at the export level) passes exactly through target points (solves the linear limit stencils), with a C2 falloff for local influence. Fixes the undershoot of cage.move, where moving a control point by d moves the surface by less than d.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `mesh` | mesh | required |  |  |
| `targets` | object | required |  | {landmark or index: [x,y,z]} limit-surface positions in metres |
| `radius` | number | 0.0 | [0, ] | falloff radius in metres (0 = only the listed vertices carry the edit) |
| `levels` | integer | 3 | [1, 5] | the export level: the evaluated mesh at this level passes through the targets. Near darts and semi-sharp creases the evaluated position depends on the level (measured up to 0.06 mm between levels 2 and 3), so use the level you export |
| `lock_boundary` | boolean | true |  |  |
| `lock` | list | [] |  | extra locked vertices |

Returns: mesh: edited copy; meta.last_edit reports the measured target error, moved-vertex count and displacement gain

Validation: the limit position of every target vertex is re-evaluated after the edit; an error above 1e-7 m raises E_FIT

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_LOCKED` (a target vertex is locked (boundary or lock list)); `E_FIT` (the stencil system is singular (targets share all their influence) or the residual exceeds 1e-7 m)

```json
{"op": "cage.move_to_target", "setup": [{"id": "g5", "op": "cage.from_rows", "args": {"rows": [[[0.0, 0.0, 0.0], [0.16666666666666666, 0.0, 0.0], [0.3333333333333333, 0.0, 0.0], [0.5, 0.0, 0.0], [0.6666666666666666, 0.0, 0.0], [0.8333333333333334, 0.0, 0.0], [1.0, 0.0, 0.0]], [[0.0, 0.16666666666666666, 0.0], [0.16666666666666666, 0.16666666666666666, 0.012345679012345675], [0.3333333333333333, 0.16666666666666666, 0.019753086419753083], [0.5, 0.16666666666666666, 0.02222222222222222], [0.6666666666666666, 0.16666666666666666, 0.019753086419753083], [0.8333333333333334, 0.16666666666666666, 0.012345679012345675], [1.0, 0.16666666666666666, 0.0]], [[0.0, 0.3333333333333333, 0.0], [0.16666666666666666, 0.3333333333333333, 0.019753086419753083], [0.3333333333333333, 0.3333333333333333, 0.03160493827160494], [0.5, 0.3333333333333333, 0.035555555555555556], [0.6666666666666666, 0.3333333333333333, 0.03160493827160494], [0.8333333333333334, 0.3333333333333333, 0.019753086419753083], [1.0, 0.3333333333333333, 0.0]], [[0.0, 0.5, 0.0], [0.16666666666666666, 0.5, 0.02222222222222222], [0.3333333333333333, 0.5, 0.035555555555555556], [0.5, 0.5, 0.04], [0.6666666666666666, 0.5, 0.035555555555555556], [0.8333333333333334, 0.5, 0.02222222222222222], [1.0, 0.5, 0.0]], [[0.0, 0.6666666666666666, 0.0], [0.16666666666666666, 0.6666666666666666, 0.019753086419753086], [0.3333333333333333, 0.6666666666666666, 0.03160493827160494], [0.5, 0.6666666666666666, 0.035555555555555556], [0.6666666666666666, 0.6666666666666666, 0.03160493827160494], [0.8333333333333334, 0.6666666666666666, 0.019753086419753086], [1.0, 0.6666666666666666, 0.0]], [[0.0, 0.8333333333333334, 0.0], [0.16666666666666666, 0.8333333333333334, 0.012345679012345675], [0.3333333333333333, 0.8333333333333334, 0.019753086419753083], [0.5, 0.8333333333333334, 0.02222222222222222], [0.6666666666666666, 0.8333333333333334, 0.019753086419753083], [0.8333333333333334, 0.8333333333333334, 0.012345679012345675], [1.0, 0.8333333333333334, 0.0]], [[0.0, 1.0, 0.0], [0.16666666666666666, 1.0, 0.0], [0.3333333333333333, 1.0, 0.0], [0.5, 1.0, 0.0], [0.6666666666666666, 1.0, 0.0], [0.8333333333333334, 1.0, 0.0], [1.0, 1.0, 0.0]]], "row_names": ["r0", "r1", "r2", "r3", "r4", "r5", "r6"], "tag": "demo"}}], "args": {"mesh": "$g5", "targets": {"r3@3": [0.5, 0.5, 0.06]}, "radius": 0.3, "levels": 2, "lock_boundary": true, "lock": []}}
```

### `cage.offset_rows`

Offset named cage rows along a direction (e.g. an arch-lip flare or a haunch crown pushed outward) with optional per-column scaling.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `mesh` | mesh | required |  |  |
| `rows` | list | required |  |  |
| `delta` | vec3 | required |  |  |
| `profile` | list | null |  | per-column factors (len = columns); default all 1 |

Returns: mesh: copy

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_LANDMARK` (row unknown)

```json
{"op": "cage.offset_rows", "setup": [{"id": "g", "op": "cage.from_rows", "args": {"rows": [[[0.0, 0.0, 0.0], [0.5, 0.0, 0.0], [1.0, 0.0, 0.0]], [[0.0, 0.5, 0.0], [0.5, 0.5, 0.05], [1.0, 0.5, 0.0]], [[0.0, 1.0, 0.0], [0.5, 1.0, 0.0], [1.0, 1.0, 0.0]]], "row_names": ["r0", "r1", "r2"], "tag": "demo"}}], "args": {"mesh": "$g", "rows": ["r1"], "delta": [0, 0, 0.01], "profile": [0, 0.5, 1]}}
```

### `cage.open`

Controlled opening: cut the cage faces inside a uv outline, route the new edge loop exactly onto the outline, add a support ring and optionally a recess (walls with draft + floor) - all quads.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `mesh` | mesh | required |  |  |
| `shape` | any | required |  | callable or mesh-evaluator name used to place uv -> xyz; use 'cage' to re-place by the cage's own bilinear map |
| `outline_uv` | polyline2 | required |  | closed outline in the cage uv domain |
| `depth` | number | 0.0 | [0, 0.5] | recess depth in metres along the inward normal (0 = through hole) |
| `draft_deg` | number | 6.0 | [0, 45] | wall draft (opening narrows with depth) |
| `lip` | number | 0.006 | [0, 0.05] | support ring width in metres (tight edge at the aperture) |
| `floor` | boolean | true |  |  |
| `name` | string | "open" |  |  |
| `crease_rim` | number | 0.0 | [0, 10] | crease on the aperture rim loop and the floor loop (crisp outline after subdivision) |
| `wall_mode` | enum | "mean" | ['mean', 'local'] | 'mean': walls along one mean inward normal, shrinking toward the centroid (flat-ish panels); 'local': every rim vertex steps along its own inward normal and its in-surface inward direction, and the floor follows the panel (openings that wrap round a curved shell) |

Returns: mesh: mesh with landmarks '<name>_rim@i', '<name>_wall@i', '<name>_floor@i'; meta.opening reports measured depth

Validation: new boundary loop lies on the outline (uv max error reported); recess depth measured from rim to floor

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_EMPTY` (outline contains no faces); `E_TOPOLOGY` (outline touches the panel border or splits the region); `E_UV` (mesh has no uv)

```json
{"op": "cage.open", "setup": [{"id": "g5", "op": "cage.from_rows", "args": {"rows": [[[0.0, 0.0, 0.0], [0.16666666666666666, 0.0, 0.0], [0.3333333333333333, 0.0, 0.0], [0.5, 0.0, 0.0], [0.6666666666666666, 0.0, 0.0], [0.8333333333333334, 0.0, 0.0], [1.0, 0.0, 0.0]], [[0.0, 0.16666666666666666, 0.0], [0.16666666666666666, 0.16666666666666666, 0.012345679012345675], [0.3333333333333333, 0.16666666666666666, 0.019753086419753083], [0.5, 0.16666666666666666, 0.02222222222222222], [0.6666666666666666, 0.16666666666666666, 0.019753086419753083], [0.8333333333333334, 0.16666666666666666, 0.012345679012345675], [1.0, 0.16666666666666666, 0.0]], [[0.0, 0.3333333333333333, 0.0], [0.16666666666666666, 0.3333333333333333, 0.019753086419753083], [0.3333333333333333, 0.3333333333333333, 0.03160493827160494], [0.5, 0.3333333333333333, 0.035555555555555556], [0.6666666666666666, 0.3333333333333333, 0.03160493827160494], [0.8333333333333334, 0.3333333333333333, 0.019753086419753083], [1.0, 0.3333333333333333, 0.0]], [[0.0, 0.5, 0.0], [0.16666666666666666, 0.5, 0.02222222222222222], [0.3333333333333333, 0.5, 0.035555555555555556], [0.5, 0.5, 0.04], [0.6666666666666666, 0.5, 0.035555555555555556], [0.8333333333333334, 0.5, 0.02222222222222222], [1.0, 0.5, 0.0]], [[0.0, 0.6666666666666666, 0.0], [0.16666666666666666, 0.6666666666666666, 0.019753086419753086], [0.3333333333333333, 0.6666666666666666, 0.03160493827160494], [0.5, 0.6666666666666666, 0.035555555555555556], [0.6666666666666666, 0.6666666666666666, 0.03160493827160494], [0.8333333333333334, 0.6666666666666666, 0.019753086419753086], [1.0, 0.6666666666666666, 0.0]], [[0.0, 0.8333333333333334, 0.0], [0.16666666666666666, 0.8333333333333334, 0.012345679012345675], [0.3333333333333333, 0.8333333333333334, 0.019753086419753083], [0.5, 0.8333333333333334, 0.02222222222222222], [0.6666666666666666, 0.8333333333333334, 0.019753086419753083], [0.8333333333333334, 0.8333333333333334, 0.012345679012345675], [1.0, 0.8333333333333334, 0.0]], [[0.0, 1.0, 0.0], [0.16666666666666666, 1.0, 0.0], [0.3333333333333333, 1.0, 0.0], [0.5, 1.0, 0.0], [0.6666666666666666, 1.0, 0.0], [0.8333333333333334, 1.0, 0.0], [1.0, 1.0, 0.0]]], "row_names": ["r0", "r1", "r2", "r3", "r4", "r5", "r6"], "tag": "demo"}}], "args": {"mesh": "$g5", "shape": "cage", "outline_uv": [[0.35, 0.35], [0.65, 0.35], [0.65, 0.65], [0.35, 0.65]], "depth": 0.02, "draft_deg": 6, "lip": 0.01, "name": "pocket", "crease_rim": 2.0}}
```

### `cage.orient`

Make face winding consistent and pointing towards an outward direction (openings recess against the normal).

| param | type | default | range / values | description |
|---|---|---|---|---|
| `mesh` | mesh | required |  |  |
| `outward` | vec3 | required |  |  |

Returns: mesh: copy, possibly flipped

Failure modes: `E_PARAM` (an argument violates the parameter contract)

```json
{"op": "cage.orient", "setup": [{"id": "g", "op": "cage.from_rows", "args": {"rows": [[[0.0, 0.0, 0.0], [0.5, 0.0, 0.0], [1.0, 0.0, 0.0]], [[0.0, 0.5, 0.0], [0.5, 0.5, 0.05], [1.0, 0.5, 0.0]], [[0.0, 1.0, 0.0], [0.5, 1.0, 0.0], [1.0, 1.0, 0.0]]], "row_names": ["r0", "r1", "r2"], "tag": "demo"}}], "args": {"mesh": "$g", "outward": [0, 0, -1]}}
```

### `cage.project_uv`

Construction-domain (u, v) of 3D points: nearest point on the cage's evaluated limit surface, uv interpolated barycentrically. Lets outlines authored in 3D drive cage.open.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `mesh` | mesh | required |  |  |
| `points` | list | required |  | [[x,y,z], ...] |
| `levels` | integer | 2 | [1, 4] |  |
| `tol` | number | 0.003 | [1e-06, 0.1] |  |

Returns: polyline2: uv per point (cage uv convention)

Validation: max point-to-limit-surface distance <= tol or E_GEOMETRY

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_UV` (mesh has no uv); `E_GEOMETRY` (a point lies farther than tol from the surface)

```json
{"op": "cage.project_uv", "setup": [{"id": "g5", "op": "cage.from_rows", "args": {"rows": [[[0.0, 0.0, 0.0], [0.16666666666666666, 0.0, 0.0], [0.3333333333333333, 0.0, 0.0], [0.5, 0.0, 0.0], [0.6666666666666666, 0.0, 0.0], [0.8333333333333334, 0.0, 0.0], [1.0, 0.0, 0.0]], [[0.0, 0.16666666666666666, 0.0], [0.16666666666666666, 0.16666666666666666, 0.012345679012345675], [0.3333333333333333, 0.16666666666666666, 0.019753086419753083], [0.5, 0.16666666666666666, 0.02222222222222222], [0.6666666666666666, 0.16666666666666666, 0.019753086419753083], [0.8333333333333334, 0.16666666666666666, 0.012345679012345675], [1.0, 0.16666666666666666, 0.0]], [[0.0, 0.3333333333333333, 0.0], [0.16666666666666666, 0.3333333333333333, 0.019753086419753083], [0.3333333333333333, 0.3333333333333333, 0.03160493827160494], [0.5, 0.3333333333333333, 0.035555555555555556], [0.6666666666666666, 0.3333333333333333, 0.03160493827160494], [0.8333333333333334, 0.3333333333333333, 0.019753086419753083], [1.0, 0.3333333333333333, 0.0]], [[0.0, 0.5, 0.0], [0.16666666666666666, 0.5, 0.02222222222222222], [0.3333333333333333, 0.5, 0.035555555555555556], [0.5, 0.5, 0.04], [0.6666666666666666, 0.5, 0.035555555555555556], [0.8333333333333334, 0.5, 0.02222222222222222], [1.0, 0.5, 0.0]], [[0.0, 0.6666666666666666, 0.0], [0.16666666666666666, 0.6666666666666666, 0.019753086419753086], [0.3333333333333333, 0.6666666666666666, 0.03160493827160494], [0.5, 0.6666666666666666, 0.035555555555555556], [0.6666666666666666, 0.6666666666666666, 0.03160493827160494], [0.8333333333333334, 0.6666666666666666, 0.019753086419753086], [1.0, 0.6666666666666666, 0.0]], [[0.0, 0.8333333333333334, 0.0], [0.16666666666666666, 0.8333333333333334, 0.012345679012345675], [0.3333333333333333, 0.8333333333333334, 0.019753086419753083], [0.5, 0.8333333333333334, 0.02222222222222222], [0.6666666666666666, 0.8333333333333334, 0.019753086419753083], [0.8333333333333334, 0.8333333333333334, 0.012345679012345675], [1.0, 0.8333333333333334, 0.0]], [[0.0, 1.0, 0.0], [0.16666666666666666, 1.0, 0.0], [0.3333333333333333, 1.0, 0.0], [0.5, 1.0, 0.0], [0.6666666666666666, 1.0, 0.0], [0.8333333333333334, 1.0, 0.0], [1.0, 1.0, 0.0]]], "row_names": ["r0", "r1", "r2", "r3", "r4", "r5", "r6"], "tag": "demo"}}], "args": {"mesh": "$g5", "points": [[0.4, 0.4, 0.03], [0.6, 0.45, 0.03]], "levels": 2, "tol": 0.02}}
```

### `cage.radial_band`

Opening-aligned cage: rows run concentric to an opening curve (arch, cut-out) and blend out to the panel border; columns radiate. Edge loops follow the opening by construction.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `inner_uv` | polyline2 | required |  | opening curve in the design (u,v) domain, ordered; row 0 |
| `outer_uv` | polyline2 | required |  | panel border path in (u,v) from the column-0 end to the last column end; last row |
| `columns` | integer | 13 | [3, 200] |  |
| `row_fracs` | list | required |  | blend fractions 0..1 for each row (0 = opening, 1 = border), increasing |
| `shape` | any | required |  | callable (u,v)->xyz design shape (from recipe context), evaluated at every cage vertex |
| `breaks` | list | [] |  | [[inner_fraction, outer_fraction], ...] column alignment (e.g. border corners) |
| `row_names` | list | null |  |  |
| `tag` | string | "panel" |  |  |

Returns: mesh: cage; uv set; landmarks '<row>@<column>'

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_ORDER` (row_fracs not increasing in [0,1]); `E_DEGENERATE` (inner and outer touch)

```json
{"op": "cage.radial_band", "setup": [], "context": ["dome"], "args": {"inner_uv": [[0.3, 0.0], [0.35, 0.15], [0.5, 0.22], [0.65, 0.15], [0.7, 0.0]], "outer_uv": [[0, 0], [0, 1], [1, 1], [1, 0]], "columns": 9, "row_fracs": [0, 0.4, 1.0], "shape": "$dome", "row_names": ["arch", "mid", "border"]}}
```

### `cage.row_path`

Vertex path of a named cage row (landmarks '<row>@0..n').

| param | type | default | range / values | description |
|---|---|---|---|---|
| `mesh` | mesh | required |  |  |
| `row` | string | required |  |  |

Returns: list: vertex indices in column order

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_LANDMARK` (no landmarks for that row)

```json
{"op": "cage.row_path", "setup": [{"id": "g", "op": "cage.from_rows", "args": {"rows": [[[0.0, 0.0, 0.0], [0.5, 0.0, 0.0], [1.0, 0.0, 0.0]], [[0.0, 0.5, 0.0], [0.5, 0.5, 0.05], [1.0, 0.5, 0.0]], [[0.0, 1.0, 0.0], [0.5, 1.0, 0.0], [1.0, 1.0, 0.0]]], "row_names": ["r0", "r1", "r2"], "tag": "demo"}}], "args": {"mesh": "$g", "row": "r1"}}
```

### `cage.set_positions`

Place named landmarks at absolute positions (reference alignment); other vertices unchanged.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `mesh` | mesh | required |  |  |
| `positions` | object | required |  | {landmark or index: [x,y,z]} |

Returns: mesh: copy

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_LANDMARK` (unknown landmark)

```json
{"op": "cage.set_positions", "setup": [{"id": "g", "op": "cage.from_rows", "args": {"rows": [[[0.0, 0.0, 0.0], [0.5, 0.0, 0.0], [1.0, 0.0, 0.0]], [[0.0, 0.5, 0.0], [0.5, 0.5, 0.05], [1.0, 0.5, 0.0]], [[0.0, 1.0, 0.0], [0.5, 1.0, 0.0], [1.0, 1.0, 0.0]]], "row_names": ["r0", "r1", "r2"], "tag": "demo"}}], "args": {"mesh": "$g", "positions": {"r1@1": [0.5, 0.5, 0.1]}}}
```

### `cage.set_uv`

Attach construction-domain (u, v) coordinates to a cage (one pair per vertex) so outline-based ops (openings, notches) can address it.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `mesh` | mesh | required |  |  |
| `uv` | polyline2 | required |  | (n, 2) values, n = vertex count |

Returns: mesh: copy with uv

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_SHAPE` (count differs from the vertex count)

```json
{"op": "cage.set_uv", "setup": [{"id": "g", "op": "cage.from_rows", "args": {"rows": [[[0.0, 0.0, 0.0], [0.5, 0.0, 0.0], [1.0, 0.0, 0.0]], [[0.0, 0.5, 0.0], [0.5, 0.5, 0.05], [1.0, 0.5, 0.0]], [[0.0, 1.0, 0.0], [0.5, 1.0, 0.0], [1.0, 1.0, 0.0]]], "row_names": ["r0", "r1", "r2"], "tag": "demo"}}], "args": {"mesh": "$g", "uv": [[0.0, 0.0], [0.5, 0.0], [1.0, 0.0], [0.0, 0.5], [0.5, 0.5], [1.0, 0.5], [0.0, 1.0], [0.5, 1.0], [1.0, 1.0]]}}
```

### `cage.shrinkwrap`

Project vertices onto a target mesh (closest point): conform a cage or a candidate to a reference / precision surface.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `mesh` | mesh | required |  |  |
| `target` | mesh | required |  |  |
| `vertices` | list | null |  | subset (names/indices); default all |
| `offset` | number | 0.0 |  | keep this distance along the target normal |

Returns: mesh: copy; meta.shrinkwrap reports max displacement

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_EMPTY` (target has no faces)

```json
{"op": "cage.shrinkwrap", "setup": [{"id": "g", "op": "cage.from_rows", "args": {"rows": [[[0.0, 0.0, 0.0], [0.5, 0.0, 0.0], [1.0, 0.0, 0.0]], [[0.0, 0.5, 0.0], [0.5, 0.5, 0.05], [1.0, 0.5, 0.0]], [[0.0, 1.0, 0.0], [0.5, 1.0, 0.0], [1.0, 1.0, 0.0]]], "row_names": ["r0", "r1", "r2"], "tag": "demo"}}, {"id": "s", "op": "subd.evaluate", "args": {"mesh": "$g", "levels": 2}}], "args": {"mesh": "$g", "target": "$s", "offset": 0.0}}
```

### `cage.solidify`

Give a panel thickness: offset along vertex normals and close the rim (closed shell for game export or wall parts).

| param | type | default | range / values | description |
|---|---|---|---|---|
| `mesh` | mesh | required |  |  |
| `thickness` | number | required | [0.0001, 0.2] | metres, applied inward (against normals) |
| `crease_rim` | number | 0 | [0, 10] | crease on the rim edges (0 = rounded rim after subdivision) |

Returns: mesh: closed shell (outer, inner reversed, rim quads)

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_TOPOLOGY` (input has no boundary)

```json
{"op": "cage.solidify", "setup": [{"id": "g", "op": "cage.from_rows", "args": {"rows": [[[0.0, 0.0, 0.0], [0.5, 0.0, 0.0], [1.0, 0.0, 0.0]], [[0.0, 0.5, 0.0], [0.5, 0.5, 0.05], [1.0, 0.5, 0.0]], [[0.0, 1.0, 0.0], [0.5, 1.0, 0.0], [1.0, 1.0, 0.0]]], "row_names": ["r0", "r1", "r2"], "tag": "demo"}}], "args": {"mesh": "$g", "thickness": 0.01, "crease_rim": 2.0}}
```

### `cage.split_panels`

Split a cage along a row path into two panels with a shut-line gap; each side gets a support loop so the subdivided edge stays tight.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `mesh` | mesh | required |  |  |
| `row` | string | required |  |  |
| `gap` | number | 0.004 | [0.0, 0.02] |  |
| `support` | number | 0.12 | [0.0, 0.45] | support loop offset fraction (0 = none) |

Returns: mesh: one mesh, two face-connected components tagged '<tag>_a' / '<tag>_b'

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_LANDMARK` (row unknown)

```json
{"op": "cage.split_panels", "setup": [{"id": "g5", "op": "cage.from_rows", "args": {"rows": [[[0.0, 0.0, 0.0], [0.16666666666666666, 0.0, 0.0], [0.3333333333333333, 0.0, 0.0], [0.5, 0.0, 0.0], [0.6666666666666666, 0.0, 0.0], [0.8333333333333334, 0.0, 0.0], [1.0, 0.0, 0.0]], [[0.0, 0.16666666666666666, 0.0], [0.16666666666666666, 0.16666666666666666, 0.012345679012345675], [0.3333333333333333, 0.16666666666666666, 0.019753086419753083], [0.5, 0.16666666666666666, 0.02222222222222222], [0.6666666666666666, 0.16666666666666666, 0.019753086419753083], [0.8333333333333334, 0.16666666666666666, 0.012345679012345675], [1.0, 0.16666666666666666, 0.0]], [[0.0, 0.3333333333333333, 0.0], [0.16666666666666666, 0.3333333333333333, 0.019753086419753083], [0.3333333333333333, 0.3333333333333333, 0.03160493827160494], [0.5, 0.3333333333333333, 0.035555555555555556], [0.6666666666666666, 0.3333333333333333, 0.03160493827160494], [0.8333333333333334, 0.3333333333333333, 0.019753086419753083], [1.0, 0.3333333333333333, 0.0]], [[0.0, 0.5, 0.0], [0.16666666666666666, 0.5, 0.02222222222222222], [0.3333333333333333, 0.5, 0.035555555555555556], [0.5, 0.5, 0.04], [0.6666666666666666, 0.5, 0.035555555555555556], [0.8333333333333334, 0.5, 0.02222222222222222], [1.0, 0.5, 0.0]], [[0.0, 0.6666666666666666, 0.0], [0.16666666666666666, 0.6666666666666666, 0.019753086419753086], [0.3333333333333333, 0.6666666666666666, 0.03160493827160494], [0.5, 0.6666666666666666, 0.035555555555555556], [0.6666666666666666, 0.6666666666666666, 0.03160493827160494], [0.8333333333333334, 0.6666666666666666, 0.019753086419753086], [1.0, 0.6666666666666666, 0.0]], [[0.0, 0.8333333333333334, 0.0], [0.16666666666666666, 0.8333333333333334, 0.012345679012345675], [0.3333333333333333, 0.8333333333333334, 0.019753086419753083], [0.5, 0.8333333333333334, 0.02222222222222222], [0.6666666666666666, 0.8333333333333334, 0.019753086419753083], [0.8333333333333334, 0.8333333333333334, 0.012345679012345675], [1.0, 0.8333333333333334, 0.0]], [[0.0, 1.0, 0.0], [0.16666666666666666, 1.0, 0.0], [0.3333333333333333, 1.0, 0.0], [0.5, 1.0, 0.0], [0.6666666666666666, 1.0, 0.0], [0.8333333333333334, 1.0, 0.0], [1.0, 1.0, 0.0]]], "row_names": ["r0", "r1", "r2", "r3", "r4", "r5", "r6"], "tag": "demo"}}], "args": {"mesh": "$g5", "row": "r3", "gap": 0.004, "support": 0.15}}
```

### `cage.support_loops`

Insert support loops on one or both sides of a row path at a fractional offset, tightening the subdivided surface along that line (a controlled radius, not a sharp crease).

| param | type | default | range / values | description |
|---|---|---|---|---|
| `mesh` | mesh | required |  |  |
| `row` | string | required |  | row name whose path gets support |
| `offset` | number | 0.15 | [0.02, 0.45] | fraction of the neighbouring row spacing |
| `sides` | enum | "both" | ['both', 'above', 'below'] |  |

Returns: mesh: mesh with 1-2 new loops; landmarks '<row>_sup_above/below@i'

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_EDGE` (the row has no neighbour on the requested side)

```json
{"op": "cage.support_loops", "setup": [{"id": "g", "op": "cage.from_rows", "args": {"rows": [[[0.0, 0.0, 0.0], [0.5, 0.0, 0.0], [1.0, 0.0, 0.0]], [[0.0, 0.5, 0.0], [0.5, 0.5, 0.05], [1.0, 0.5, 0.0]], [[0.0, 1.0, 0.0], [0.5, 1.0, 0.0], [1.0, 1.0, 0.0]]], "row_names": ["r0", "r1", "r2"], "tag": "demo"}}], "args": {"mesh": "$g", "row": "r1", "offset": 0.15}}
```

### `subd.evaluate`

Evaluate a cage: Catmull-Clark with creases to the given level, limit surface on by default (matches Blender Subdivision Surface, Keep Corners).

| param | type | default | range / values | description |
|---|---|---|---|---|
| `mesh` | mesh | required |  |  |
| `levels` | integer | 3 | [0, 6] |  |
| `limit` | boolean | true |  |  |

Returns: mesh: evaluated quad mesh; cage vertices keep their indices

Validation: face count = cage faces x 4^levels (for an all-quad cage)

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_BUDGET` (result would exceed 2,000,000 faces)

```json
{"op": "subd.evaluate", "setup": [{"id": "g", "op": "cage.from_rows", "args": {"rows": [[[0.0, 0.0, 0.0], [0.5, 0.0, 0.0], [1.0, 0.0, 0.0]], [[0.0, 0.5, 0.0], [0.5, 0.5, 0.05], [1.0, 0.5, 0.0]], [[0.0, 1.0, 0.0], [0.5, 1.0, 0.0], [1.0, 1.0, 0.0]]], "row_names": ["r0", "r1", "r2"], "tag": "demo"}}], "args": {"mesh": "$g", "levels": 2}}
```

## Lane C

### `curve.arc`

Circular arc in a plane (wheel arches, openings): centre, radius, start/end angle in degrees measured in the plane basis (u, v).

| param | type | default | range / values | description |
|---|---|---|---|---|
| `center` | vec3 | required |  |  |
| `radius` | number | required | [0.0001, ] |  |
| `start_deg` | number | required |  |  |
| `end_deg` | number | required |  |  |
| `u_axis` | vec3 | [1, 0, 0] |  |  |
| `v_axis` | vec3 | [0, 0, 1] |  |  |
| `samples` | integer | 64 | [2, 2000] |  |

Returns: polyline3: (samples, 3)

Failure modes: `E_PARAM` (an argument violates the parameter contract)

```json
{"op": "curve.arc", "setup": [], "args": {"center": [0, 0, 0], "radius": 0.5, "start_deg": 0, "end_deg": 90, "samples": 16}}
```

### `curve.closed_spline_uv`

Smooth closed free-form outline in uv through points (periodic centripetal Catmull-Rom), for curved / organic openings.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `points_uv` | polyline2 | required |  |  |
| `samples` | integer | 160 | [8, 4000] |  |
| `scale_uv` | vec2 | [1.0, 1.0] |  | metric scale (centripetal parametrisation in metres) |

Returns: polyline2: closed uv polyline (samples points)

Failure modes: `E_PARAM` (an argument violates the parameter contract)

```json
{"op": "curve.closed_spline_uv", "setup": [], "args": {"points_uv": [[0.3, 0.35], [0.6, 0.3], [0.7, 0.6], [0.4, 0.65]], "samples": 64, "scale_uv": [1.0, 1.0]}}
```

### `curve.interpolate`

Smooth feature curve through points (cubic B-spline, centripetal), sampled as a dense polyline.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `points` | polyline3 | required |  |  |
| `samples` | integer | 64 | [2, 2000] |  |
| `degree` | integer | 3 | [1, 5] |  |

Returns: polyline3: (samples, 3) array passing exactly through the points

Failure modes: `E_PARAM` (an argument violates the parameter contract)

```json
{"op": "curve.interpolate", "setup": [], "args": {"points": [[0, 0, 0], [0.5, 0.2, 0], [1, 0, 0]], "samples": 20}}
```

### `curve.rounded_outline`

Closed outline in a surface's uv domain with a per-corner radius in metres (0 = sharp corner; variable-radius corners); the rounding is done in the metric-scaled domain so radii are true lengths on an anisotropic patch.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `corners_uv` | polyline2 | required |  | polygon corners in uv (any orientation) |
| `radii_m` | any | required |  | one radius (m) for all corners, or a list with one per corner; 0 keeps the corner sharp |
| `scale_uv` | vec2 | required |  | metres per unit u and per unit v of the target surface (trim.local_metric) |
| `per_corner` | integer | 12 | [2, 64] |  |

Returns: polyline2: closed uv polyline

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_GEOMETRY` (two neighbouring corner radii do not fit on their shared edge)

```json
{"op": "curve.rounded_outline", "setup": [], "args": {"corners_uv": [[0.35, 0.35], [0.65, 0.35], [0.65, 0.65], [0.35, 0.65]], "radii_m": [0.0, 0.03, 0.06, 0.03], "scale_uv": [1.0, 1.0], "per_corner": 8}}
```

### `curve.surface_metric`

Metres per unit u and per unit v of a surface around a uv box (for metric outlines and radii).

| param | type | default | range / values | description |
|---|---|---|---|---|
| `surface` | surface | required |  |  |
| `lo` | vec2 | [0.0, 0.0] |  |  |
| `hi` | vec2 | [1.0, 1.0] |  |  |

Returns: vec2: [su, sv]

Failure modes: `E_PARAM` (an argument violates the parameter contract)

```json
{"op": "curve.surface_metric", "setup": [{"id": "p", "op": "nurbs.from_sections", "args": {"sections": [[[0.0, 0.0, 0.0], [0.0, 0.5, 0.05], [0.0, 1.0, 0.0]], [[0.5, 0.0, 0.02], [0.5, 0.5, 0.08], [0.5, 1.0, 0.02]], [[1.0, 0.0, 0.0], [1.0, 0.5, 0.05], [1.0, 1.0, 0.0]]], "samples": 6, "degree": 2, "name": "demo"}}], "args": {"surface": "$p", "lo": [0.3, 0.3], "hi": [0.7, 0.7]}}
```

### `network.build`

Declare a surface-patch network: patches joined edge to edge in any parameter direction; orientation detected, shared control rows snapped (exact G0), closedness checked.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `patches` | list | required |  | list of surfaces (BSplineSurface), names taken from .name (must be unique) |
| `joins` | list | required |  | [{a, a_edge, b, b_edge, continuity: G0|G1}] with edges u0|u1|v0|v1 |
| `open_edges` | list | [] |  | [[patch, edge]] boundary edges that are intentionally open |
| `snap` | boolean | true |  | average each shared control row (needs equal control counts and knots) |
| `tol` | number | 0.002 | [0, 0.05] | largest edge gap accepted before snapping (m) |

Returns: any: PatchNetwork; meta.joins has gap and normal jump per join; meta.unmatched_edges lists edges neither joined nor declared open

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_NETWORK` (a join's edges are farther apart than tol, or an edge is neither joined nor declared open); `E_COMPAT` (snap needs equal control counts / knots along a join)

```json
{"op": "network.build", "setup": [{"id": "p", "op": "nurbs.from_sections", "args": {"sections": [[[0.0, 0.0, 0.0], [0.0, 0.5, 0.05], [0.0, 1.0, 0.0]], [[0.5, 0.0, 0.02], [0.5, 0.5, 0.08], [0.5, 1.0, 0.02]], [[1.0, 0.0, 0.0], [1.0, 0.5, 0.05], [1.0, 1.0, 0.0]]], "samples": 6, "degree": 2, "name": "demo"}}, {"id": "p2", "op": "nurbs.from_sections", "args": {"sections": [[[1.0, 0.0, 0.0], [1.0, 0.5, 0.05], [1.0, 1.0, 0.0]], [[1.5, 0.0, 0.02], [1.5, 0.5, 0.08], [1.5, 1.0, 0.02]], [[2.0, 0.0, 0.0], [2.0, 0.5, 0.05], [2.0, 1.0, 0.0]]], "samples": 6, "degree": 2, "name": "demo2"}}], "args": {"patches": ["$p", "$p2"], "joins": [{"a": "demo", "a_edge": "v1", "b": "demo2", "b_edge": "v0", "continuity": "G1"}], "open_edges": [["demo", "u0"], ["demo", "u1"], ["demo", "v0"], ["demo2", "u0"], ["demo2", "u1"], ["demo2", "v1"]], "snap": true, "tol": 0.002}}
```

### `network.cap`

Crown / end cap: a 4-sided patch whose boundary rows are exactly four patch edges forming a closed loop (discrete Coons on the control nets); optional exact crown point at the cap centre.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `patches` | list | required |  | surfaces whose edges bound the cap |
| `loop` | list | required |  | [[patch_name, edge], x4] in loop order: they become the cap's v0, u1, v1 (reversed), u0 (reversed) |
| `crown_point` | any | null |  | [x,y,z] the cap passes through at (0.5, 0.5); moves interior controls only (outer two rows fixed so a later G1 alignment is kept) |
| `name` | string | "cap" |  |  |

Returns: surface: BSplineSurface; its boundary rows equal the given edges (G0 exact)

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_NETWORK` (the four edges do not form a closed loop (corner gap > 1e-6 m)); `E_COMPAT` (opposite edges differ in control count or knots)

```json
{"op": "network.cap", "setup": [{"id": "p", "op": "nurbs.from_sections", "args": {"sections": [[[0.0, 0.0, 0.0], [0.0, 0.5, 0.05], [0.0, 1.0, 0.0]], [[0.5, 0.0, 0.02], [0.5, 0.5, 0.08], [0.5, 1.0, 0.02]], [[1.0, 0.0, 0.0], [1.0, 0.5, 0.05], [1.0, 1.0, 0.0]]], "samples": 6, "degree": 2, "name": "demo"}}], "args": {"patches": ["$p"], "loop": [["demo", "v0"], ["demo", "u1"], ["demo", "v1"], ["demo", "u0"]], "crown_point": null, "name": "cap"}}
```

### `network.crown_surface`

Crowned cap surface for an n-sided boundary loop: a height-field B-spline over the loop's plan bounds fitted (regularised least squares) through the loop points and an optional crown point; trimmed to the loop by network.fill_loop.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `loop` | list | required |  | [[x,y,z], ...] closed boundary loop (e.g. the ring's top edge samples) |
| `crown_point` | any | null |  | [x,y,z] the surface should pass through (weighted like the loop points) |
| `axis` | enum | "z" | ['x', 'y', 'z'] | height axis (the cap is a graph over the other two) |
| `controls` | list | [12, 12] |  |  |
| `margin` | number | 0.04 | [0.0, 0.5] |  |
| `smooth` | number | 0.0001 | [0.0, 10.0] | thin-plate weight on control second differences |
| `name` | string | "crown" |  |  |

Returns: surface: BSplineSurface; .fit_report has loop / crown residuals (m)

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_FIT` (the loop is not a graph over the plan (folds back on itself in the height axis))

```json
{"op": "network.crown_surface", "args": {"loop": [[0.3, 0.0, 0.0], [0.298357, 0.020906, 0.0], [0.293444, 0.041582, 0.0], [0.285317, 0.061803, 0.0], [0.274064, 0.081347, 0.0], [0.259808, 0.1, 0.0], [0.242705, 0.117557, 0.0], [0.222943, 0.133826, 0.0], [0.200739, 0.148629, 0.0], [0.176336, 0.161803, 0.0], [0.15, 0.173205, 0.0], [0.122021, 0.182709, 0.0], [0.092705, 0.190211, 0.0], [0.062374, 0.19563, 0.0], [0.031359, 0.198904, 0.0], [0.0, 0.2, 0.0], [-0.031359, 0.198904, 0.0], [-0.062374, 0.19563, 0.0], [-0.092705, 0.190211, 0.0], [-0.122021, 0.182709, 0.0], [-0.15, 0.173205, 0.0], [-0.176336, 0.161803, 0.0], [-0.200739, 0.148629, 0.0], [-0.222943, 0.133826, 0.0], [-0.242705, 0.117557, 0.0], [-0.259808, 0.1, 0.0], [-0.274064, 0.081347, 0.0], [-0.285317, 0.061803, 0.0], [-0.293444, 0.041582, 0.0], [-0.298357, 0.020906, 0.0], [-0.3, 0.0, 0.0], [-0.298357, -0.020906, 0.0], [-0.293444, -0.041582, 0.0], [-0.285317, -0.061803, 0.0], [-0.274064, -0.081347, 0.0], [-0.259808, -0.1, 0.0], [-0.242705, -0.117557, 0.0], [-0.222943, -0.133826, 0.0], [-0.200739, -0.148629, 0.0], [-0.176336, -0.161803, 0.0], [-0.15, -0.173205, 0.0], [-0.122021, -0.182709, 0.0], [-0.092705, -0.190211, 0.0], [-0.062374, -0.19563, 0.0], [-0.031359, -0.198904, 0.0], [-0.0, -0.2, 0.0], [0.031359, -0.198904, 0.0], [0.062374, -0.19563, 0.0], [0.092705, -0.190211, 0.0], [0.122021, -0.182709, 0.0], [0.15, -0.173205, 0.0], [0.176336, -0.161803, 0.0], [0.200739, -0.148629, 0.0], [0.222943, -0.133826, 0.0], [0.242705, -0.117557, 0.0], [0.259808, -0.1, 0.0], [0.274064, -0.081347, 0.0], [0.285317, -0.061803, 0.0], [0.293444, -0.041582, 0.0], [0.298357, -0.020906, 0.0]], "crown_point": [0.0, 0.0, 0.08], "axis": "z", "controls": [8, 8], "margin": 0.04, "smooth": 0.0001, "name": "crown"}}
```

### `network.enforce_g1`

G1 across the network's G1 joins by aligning first interior control rows (align_g1), blended out toward corners shared by three or more patches; returns the network with the measured normal jump per join.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `network` | any | required |  |  |
| `free_span` | integer | 3 | [0, 20] | control legs over which G1 blends out toward a multi-patch corner |
| `ratio` | number | 0.0 | [0, 10] | leg length ratio (0 keeps B's own leg lengths) |

Returns: any: PatchNetwork copy; meta.joins re-measured (normal_jump_interior_max_deg excludes corner samples)

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_COMPAT` (a G1 join's edges differ in control count)

```json
{"op": "network.enforce_g1", "setup": [{"id": "p", "op": "nurbs.from_sections", "args": {"sections": [[[0.0, 0.0, 0.0], [0.0, 0.5, 0.05], [0.0, 1.0, 0.0]], [[0.5, 0.0, 0.02], [0.5, 0.5, 0.08], [0.5, 1.0, 0.02]], [[1.0, 0.0, 0.0], [1.0, 0.5, 0.05], [1.0, 1.0, 0.0]]], "samples": 6, "degree": 2, "name": "demo"}}, {"id": "p2", "op": "nurbs.from_sections", "args": {"sections": [[[1.0, 0.0, 0.0], [1.0, 0.5, 0.05], [1.0, 1.0, 0.0]], [[1.5, 0.0, 0.02], [1.5, 0.5, 0.08], [1.5, 1.0, 0.02]], [[2.0, 0.0, 0.0], [2.0, 0.5, 0.05], [2.0, 1.0, 0.0]]], "samples": 6, "degree": 2, "name": "demo2"}}, {"id": "net", "op": "network.build", "args": {"patches": ["$p", "$p2"], "joins": [{"a": "demo", "a_edge": "v1", "b": "demo2", "b_edge": "v0", "continuity": "G1"}], "open_edges": [["demo", "u0"], ["demo", "u1"], ["demo", "v0"], ["demo2", "u0"], ["demo2", "u1"], ["demo2", "v1"]]}}], "args": {"network": "$net", "free_span": 3, "ratio": 0.0}}
```

### `network.fill_loop`

Mesh a surface inside an exact 3D vertex loop (e.g. the welded top edge of a patch ring): curvature-aware grid inside the loop joined to the loop vertices by an orientation-checked zipper; the boundary vertices ARE the loop (watertight weld to the neighbours).

| param | type | default | range / values | description |
|---|---|---|---|---|
| `surface` | surface | required |  |  |
| `loop` | list | required |  | [[x,y,z], ...] closed loop in order |
| `max_edge` | number | 0.02 | [0.001, 1.0] |  |
| `max_angle_deg` | number | 4.0 | [0.5, 30] |  |
| `margin` | number | 0.8 | [0.3, 3.0] | grid kept this many cell sizes inside the loop before zippering |
| `tag` | string | "cap" |  |  |

Returns: mesh: PolyMesh; vertices 0..len(loop)-1 are the loop; meta.fill has the loop-to-surface distance (surface-level G0 deviation)

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_GEOMETRY` (the loop does not project into the surface domain, or no single interior region remains)

```json
{"op": "network.fill_loop", "setup": [{"id": "cs", "op": "network.crown_surface", "args": {"loop": [[0.3, 0.0, 0.0], [0.298357, 0.020906, 0.0], [0.293444, 0.041582, 0.0], [0.285317, 0.061803, 0.0], [0.274064, 0.081347, 0.0], [0.259808, 0.1, 0.0], [0.242705, 0.117557, 0.0], [0.222943, 0.133826, 0.0], [0.200739, 0.148629, 0.0], [0.176336, 0.161803, 0.0], [0.15, 0.173205, 0.0], [0.122021, 0.182709, 0.0], [0.092705, 0.190211, 0.0], [0.062374, 0.19563, 0.0], [0.031359, 0.198904, 0.0], [0.0, 0.2, 0.0], [-0.031359, 0.198904, 0.0], [-0.062374, 0.19563, 0.0], [-0.092705, 0.190211, 0.0], [-0.122021, 0.182709, 0.0], [-0.15, 0.173205, 0.0], [-0.176336, 0.161803, 0.0], [-0.200739, 0.148629, 0.0], [-0.222943, 0.133826, 0.0], [-0.242705, 0.117557, 0.0], [-0.259808, 0.1, 0.0], [-0.274064, 0.081347, 0.0], [-0.285317, 0.061803, 0.0], [-0.293444, 0.041582, 0.0], [-0.298357, 0.020906, 0.0], [-0.3, 0.0, 0.0], [-0.298357, -0.020906, 0.0], [-0.293444, -0.041582, 0.0], [-0.285317, -0.061803, 0.0], [-0.274064, -0.081347, 0.0], [-0.259808, -0.1, 0.0], [-0.242705, -0.117557, 0.0], [-0.222943, -0.133826, 0.0], [-0.200739, -0.148629, 0.0], [-0.176336, -0.161803, 0.0], [-0.15, -0.173205, 0.0], [-0.122021, -0.182709, 0.0], [-0.092705, -0.190211, 0.0], [-0.062374, -0.19563, 0.0], [-0.031359, -0.198904, 0.0], [-0.0, -0.2, 0.0], [0.031359, -0.198904, 0.0], [0.062374, -0.19563, 0.0], [0.092705, -0.190211, 0.0], [0.122021, -0.182709, 0.0], [0.15, -0.173205, 0.0], [0.176336, -0.161803, 0.0], [0.200739, -0.148629, 0.0], [0.222943, -0.133826, 0.0], [0.242705, -0.117557, 0.0], [0.259808, -0.1, 0.0], [0.274064, -0.081347, 0.0], [0.285317, -0.061803, 0.0], [0.293444, -0.041582, 0.0], [0.298357, -0.020906, 0.0]], "crown_point": [0.0, 0.0, 0.08], "controls": [8, 8]}}], "args": {"surface": "$cs", "loop": [[0.3, 0.0, 0.0], [0.298357, 0.020906, 0.0], [0.293444, 0.041582, 0.0], [0.285317, 0.061803, 0.0], [0.274064, 0.081347, 0.0], [0.259808, 0.1, 0.0], [0.242705, 0.117557, 0.0], [0.222943, 0.133826, 0.0], [0.200739, 0.148629, 0.0], [0.176336, 0.161803, 0.0], [0.15, 0.173205, 0.0], [0.122021, 0.182709, 0.0], [0.092705, 0.190211, 0.0], [0.062374, 0.19563, 0.0], [0.031359, 0.198904, 0.0], [0.0, 0.2, 0.0], [-0.031359, 0.198904, 0.0], [-0.062374, 0.19563, 0.0], [-0.092705, 0.190211, 0.0], [-0.122021, 0.182709, 0.0], [-0.15, 0.173205, 0.0], [-0.176336, 0.161803, 0.0], [-0.200739, 0.148629, 0.0], [-0.222943, 0.133826, 0.0], [-0.242705, 0.117557, 0.0], [-0.259808, 0.1, 0.0], [-0.274064, 0.081347, 0.0], [-0.285317, 0.061803, 0.0], [-0.293444, 0.041582, 0.0], [-0.298357, 0.020906, 0.0], [-0.3, 0.0, 0.0], [-0.298357, -0.020906, 0.0], [-0.293444, -0.041582, 0.0], [-0.285317, -0.061803, 0.0], [-0.274064, -0.081347, 0.0], [-0.259808, -0.1, 0.0], [-0.242705, -0.117557, 0.0], [-0.222943, -0.133826, 0.0], [-0.200739, -0.148629, 0.0], [-0.176336, -0.161803, 0.0], [-0.15, -0.173205, 0.0], [-0.122021, -0.182709, 0.0], [-0.092705, -0.190211, 0.0], [-0.062374, -0.19563, 0.0], [-0.031359, -0.198904, 0.0], [-0.0, -0.2, 0.0], [0.031359, -0.198904, 0.0], [0.062374, -0.19563, 0.0], [0.092705, -0.190211, 0.0], [0.122021, -0.182709, 0.0], [0.15, -0.173205, 0.0], [0.176336, -0.161803, 0.0], [0.200739, -0.148629, 0.0], [0.222943, -0.133826, 0.0], [0.242705, -0.117557, 0.0], [0.259808, -0.1, 0.0], [0.274064, -0.081347, 0.0], [0.285317, -0.061803, 0.0], [0.293444, -0.041582, 0.0], [0.298357, -0.020906, 0.0]], "max_edge": 0.04, "max_angle_deg": 5.0, "margin": 0.8, "tag": "cap"}}
```

### `network.measure`

Measure a network and its tessellation: per-join gap and normal jump, boundary loops, Euler characteristic (2 = closed sphere-like shell), non-manifold edges.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `network` | any | required |  |  |
| `mesh` | mesh | null |  |  |

Returns: any: dict

Failure modes: `E_PARAM` (an argument violates the parameter contract)

```json
{"op": "network.measure", "setup": [{"id": "p", "op": "nurbs.from_sections", "args": {"sections": [[[0.0, 0.0, 0.0], [0.0, 0.5, 0.05], [0.0, 1.0, 0.0]], [[0.5, 0.0, 0.02], [0.5, 0.5, 0.08], [0.5, 1.0, 0.02]], [[1.0, 0.0, 0.0], [1.0, 0.5, 0.05], [1.0, 1.0, 0.0]]], "samples": 6, "degree": 2, "name": "demo"}}, {"id": "p2", "op": "nurbs.from_sections", "args": {"sections": [[[1.0, 0.0, 0.0], [1.0, 0.5, 0.05], [1.0, 1.0, 0.0]], [[1.5, 0.0, 0.02], [1.5, 0.5, 0.08], [1.5, 1.0, 0.02]], [[2.0, 0.0, 0.0], [2.0, 0.5, 0.05], [2.0, 1.0, 0.0]]], "samples": 6, "degree": 2, "name": "demo2"}}, {"id": "net", "op": "network.build", "args": {"patches": ["$p", "$p2"], "joins": [{"a": "demo", "a_edge": "v1", "b": "demo2", "b_edge": "v0", "continuity": "G1"}], "open_edges": [["demo", "u0"], ["demo", "u1"], ["demo", "v0"], ["demo2", "u0"], ["demo2", "u1"], ["demo2", "v1"]]}}], "args": {"network": "$net"}}
```

### `network.tessellate`

Watertight tessellation of a patch network: shared-edge sampling (one curvature-aware sampling per chain of joined edges), optional openings per patch group (patches joined along u form one composite so a trim may span their seams), welded.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `network` | any | required |  |  |
| `max_edge` | number | 0.02 | [0.001, 1.0] |  |
| `max_angle_deg` | number | 4.0 | [0.5, 30] |  |
| `groups` | list | [] |  | [{patches: [names joined end to end along u], openings: [nurbs.trimmed_openings opening dicts; outline_3d allowed instead of outline_uv]}] |
| `trim_max_edge` | number | 0.008 | [0.0005, 0.2] |  |
| `tag` | string | "" |  |  |

Returns: mesh: PolyMesh (tags = patch / group names); meta.network has samples per class, boundary loops and weld report

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_NETWORK` (group patches are not joined end to end along u); `E_GEOMETRY` (an opening outline lies off the group surface)

```json
{"op": "network.tessellate", "setup": [{"id": "p", "op": "nurbs.from_sections", "args": {"sections": [[[0.0, 0.0, 0.0], [0.0, 0.5, 0.05], [0.0, 1.0, 0.0]], [[0.5, 0.0, 0.02], [0.5, 0.5, 0.08], [0.5, 1.0, 0.02]], [[1.0, 0.0, 0.0], [1.0, 0.5, 0.05], [1.0, 1.0, 0.0]]], "samples": 6, "degree": 2, "name": "demo"}}, {"id": "p2", "op": "nurbs.from_sections", "args": {"sections": [[[1.0, 0.0, 0.0], [1.0, 0.5, 0.05], [1.0, 1.0, 0.0]], [[1.5, 0.0, 0.02], [1.5, 0.5, 0.08], [1.5, 1.0, 0.02]], [[2.0, 0.0, 0.0], [2.0, 0.5, 0.05], [2.0, 1.0, 0.0]]], "samples": 6, "degree": 2, "name": "demo2"}}, {"id": "net", "op": "network.build", "args": {"patches": ["$p", "$p2"], "joins": [{"a": "demo", "a_edge": "v1", "b": "demo2", "b_edge": "v0", "continuity": "G1"}], "open_edges": [["demo", "u0"], ["demo", "u1"], ["demo", "v0"], ["demo2", "u0"], ["demo2", "u1"], ["demo2", "v1"]]}}], "args": {"network": "$net", "max_edge": 0.05, "max_angle_deg": 5.0, "groups": [], "trim_max_edge": 0.02, "tag": "demo"}}
```

### `nurbs.align_g1`

Make patch B tangent-plane (G1) continuous with patch A across a shared boundary by aligning B's first interior control row with A's last (collinear legs).

| param | type | default | range / values | description |
|---|---|---|---|---|
| `a` | surface | required |  |  |
| `b` | surface | required |  |  |
| `a_edge` | enum | required | ['u0', 'u1', 'v0', 'v1'] |  |
| `b_edge` | enum | required | ['u0', 'u1', 'v0', 'v1'] |  |
| `ratio` | number | 1.0 | [0.1, 10] | B leg length / A leg length (1 = C1 for equal knot spacing) |
| `free_ends` | list | [] |  | 'start' and/or 'end' of A's edge row: leave that end leg unaligned where the shared boundary ends at a panel-border corner (the border keeps its corner; the surface is G1 elsewhere along the edge) |
| `free_span` | integer | 4 | [1, 20] | control legs over which the alignment blends out toward a free end |

Returns: surface: modified copy of B; boundary rows snapped to A's

Validation: boundary control rows must have equal counts; max control-leg angle after alignment reported (0 by construction)

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_COMPAT` (edges have different control counts)

```json
{"op": "nurbs.align_g1", "setup": [{"id": "p", "op": "nurbs.from_sections", "args": {"sections": [[[0.0, 0.0, 0.0], [0.0, 0.5, 0.05], [0.0, 1.0, 0.0]], [[0.5, 0.0, 0.02], [0.5, 0.5, 0.08], [0.5, 1.0, 0.02]], [[1.0, 0.0, 0.0], [1.0, 0.5, 0.05], [1.0, 1.0, 0.0]]], "samples": 6, "degree": 2, "name": "demo"}}, {"id": "p2", "op": "nurbs.from_sections", "args": {"sections": [[[1.0, 0.0, 0.0], [1.0, 0.5, 0.05], [1.0, 1.0, 0.0]], [[1.5, 0.0, 0.02], [1.5, 0.5, 0.08], [1.5, 1.0, 0.02]], [[2.0, 0.0, 0.0], [2.0, 0.5, 0.05], [2.0, 1.0, 0.0]]], "samples": 6, "degree": 2, "name": "demo2"}}], "args": {"a": "$p", "b": "$p2", "a_edge": "v1", "b_edge": "v0", "ratio": 1.0, "free_ends": ["end"], "free_span": 2}}
```

### `nurbs.blend`

G1 blend patch between two boundary curves with their cross tangents (fillet / transition): cubic Hermite across, exact tangency to both sides.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `curve_a` | polyline3 | required |  |  |
| `tangent_a` | polyline3 | required |  | unit cross tangents at curve_a samples, pointing into the blend |
| `curve_b` | polyline3 | required |  |  |
| `tangent_b` | polyline3 | required |  | unit cross tangents at curve_b samples, pointing into the blend |
| `tension` | number | 0.5 | [0.1, 2.0] | leg length as a fraction of the gap |
| `samples` | integer | 12 | [4, 64] |  |
| `name` | string | "blend" |  |  |

Returns: surface: degree (3, 3) patch: v=0 on curve_a, v=1 on curve_b

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_SHAPE` (curves/tangents have different counts)

```json
{"op": "nurbs.blend", "setup": [], "args": {"curve_a": [[0.0, 0.0, 0.0], [0.5, 0.0, 0.02], [1.0, 0.0, 0.0]], "tangent_a": [[0, 1, 0], [0, 1, 0], [0, 1, 0]], "curve_b": [[0.0, 1.0, 0.1], [0.5, 1.0, 0.12000000000000001], [1.0, 1.0, 0.1]], "tangent_b": [[0, 1, 0], [0, 1, 0], [0, 1, 0]], "samples": 8}}
```

### `nurbs.composite`

Join patches end to end along u into one composite surface (one parameter domain) so a trim or recess can span adjoining patches; the shared edges must coincide.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `surfaces` | list | required |  | patches in order; patch k's u=1 edge must coincide with patch k+1's u=0 edge |
| `tol` | number | 1e-05 | [0, 0.01] |  |
| `name` | string | "composite" |  |  |

Returns: surface: CompositeSurface; .seams() reports position gap and normal jump per seam

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_GEOMETRY` (a shared edge does not coincide within tol)

```json
{"op": "nurbs.composite", "setup": [{"id": "p", "op": "nurbs.from_sections", "args": {"sections": [[[0.0, 0.0, 0.0], [0.0, 0.5, 0.05], [0.0, 1.0, 0.0]], [[0.5, 0.0, 0.02], [0.5, 0.5, 0.08], [0.5, 1.0, 0.02]], [[1.0, 0.0, 0.0], [1.0, 0.5, 0.05], [1.0, 1.0, 0.0]]], "samples": 6, "degree": 2, "name": "demo"}}, {"id": "p3", "op": "nurbs.from_sections", "args": {"sections": [[[0.0, 1.0, 0.0], [0.0, 1.5, 0.05], [0.0, 2.0, 0.0]], [[0.5, 1.0, 0.02], [0.5, 1.5, 0.08], [0.5, 2.0, 0.02]], [[1.0, 1.0, 0.0], [1.0, 1.5, 0.05], [1.0, 2.0, 0.0]]], "samples": 6, "degree": 2, "name": "demo3"}}], "args": {"surfaces": ["$p", "$p3"], "tol": 1e-05, "name": "demo"}}
```

### `nurbs.coons`

Bilinearly blended Coons patch from four boundary curves (boundary interpolation), as a B-spline control net.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `bottom` | polyline3 | required |  |  |
| `top` | polyline3 | required |  |  |
| `left` | polyline3 | required |  |  |
| `right` | polyline3 | required |  |  |
| `samples` | integer | 12 | [4, 64] |  |
| `degree` | integer | 3 | [1, 3] |  |
| `name` | string | "coons" |  |  |

Returns: surface: BSplineSurface interpolating the four boundaries

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_NETWORK` (boundary corners do not meet (> 2 mm))

```json
{"op": "nurbs.coons", "setup": [], "args": {"bottom": [[0.0, 0.0, 0.0], [0.5, 0.0, 0.02], [1.0, 0.0, 0.0]], "top": [[0.0, 1.0, 0.0], [0.5, 1.0, 0.02], [1.0, 1.0, 0.0]], "left": [[0, 0, 0], [0, 0.5, 0.03], [0, 1, 0]], "right": [[1, 0, 0], [1, 0.5, 0.03], [1, 1, 0]], "samples": 8}}
```

### `nurbs.from_sections`

Precision surface interpolating ordered section curves exactly (compatible B-spline skinning).

| param | type | default | range / values | description |
|---|---|---|---|---|
| `sections` | list | required |  | section polylines, ordered across the surface |
| `samples` | integer | 12 | [4, 64] | control points along each section |
| `degree` | integer | 3 | [1, 5] |  |
| `name` | string | "patch" |  |  |
| `v_params` | any | null |  | explicit parameters for the sections (share them between adjacent patches so common boundaries match exactly) |
| `u_params` | any | null |  | explicit parameters along the sections |

Returns: surface: BSplineSurface; u along sections, v across them

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_DEGREE` (too few sections for the degree)

```json
{"op": "nurbs.from_sections", "setup": [], "args": {"sections": [[[0, 0, 0], [1, 0, 0]], [[0, 0, 1], [1, 0, 1]]], "degree": 1}}
```

### `nurbs.gordon`

Gordon surface through a curve network (u-curves and v-curves meeting at a grid of intersections): exact network interpolation.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `u_curves` | list | required |  | curves running in u, ordered in v |
| `v_curves` | list | required |  | curves running in v, ordered in u |
| `samples` | integer | 14 | [4, 64] |  |
| `degree` | integer | 3 | [1, 3] |  |
| `name` | string | "gordon" |  |  |

Returns: surface: BSplineSurface (control net from skin(u) + skin(v) - tensor)

Validation: network intersection mismatch reported; > 2 mm raises E_NETWORK

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_NETWORK` (u- and v-curves do not meet)

```json
{"op": "nurbs.gordon", "setup": [], "args": {"u_curves": [[[0.0, 0.0, 0.0], [0.5, 0.0, 0.02], [1.0, 0.0, 0.0]], [[0.0, 0.5, 0.02], [0.5, 0.5, 0.04], [1.0, 0.5, 0.02]], [[0.0, 1.0, 0.0], [0.5, 1.0, 0.02], [1.0, 1.0, 0.0]]], "v_curves": [[[0, 0, 0], [0, 0.5, 0.02], [0, 1, 0]], [[0.5, 0, 0.02], [0.5, 0.5, 0.04], [0.5, 1, 0.02]], [[1, 0, 0], [1, 0.5, 0.02], [1, 1, 0]]], "samples": 8}}
```

### `nurbs.insert_knot`

Insert a knot (Boehm) in u or v; multiplicity = degree makes a deliberate C0 crease line that can then be shaped by moving its control row.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `surface` | surface | required |  |  |
| `direction` | enum | required | ['u', 'v'] |  |
| `t` | number | required | [0.001, 0.999] |  |
| `multiplicity` | integer | 1 | [1, 3] |  |

Returns: surface: refined copy (shape unchanged until control points move)

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_KNOT` (multiplicity exceeds the degree)

```json
{"op": "nurbs.insert_knot", "setup": [{"id": "p", "op": "nurbs.from_sections", "args": {"sections": [[[0.0, 0.0, 0.0], [0.0, 0.5, 0.05], [0.0, 1.0, 0.0]], [[0.5, 0.0, 0.02], [0.5, 0.5, 0.08], [0.5, 1.0, 0.02]], [[1.0, 0.0, 0.0], [1.0, 0.5, 0.05], [1.0, 1.0, 0.0]]], "samples": 6, "degree": 2, "name": "demo"}}], "args": {"surface": "$p", "direction": "u", "t": 0.37}}
```

### `nurbs.move_controls`

Direct control-net edit: move control points near a centre by a delta with a C2 falloff (optionally ramped along an axis) - a local, bounded edit of a precision patch.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `surface` | surface | required |  |  |
| `center` | vec3 | required |  |  |
| `radius` | number | required | [0.0001, 10] |  |
| `delta` | vec3 | required |  |  |
| `ramp_axis` | integer | -1 | [-1, 2] | scale delta linearly along this world axis (-1 = off) |
| `ramp_range` | list | [0.0, 1.0] |  | [lo, hi] axis coordinates mapped to 0..1 |
| `falloff_axis` | integer | -1 | [-1, 2] | measure the falloff distance along this axis only (-1 = full 3D) |

Returns: surface: edited copy; .edit_report has moved-point count

Failure modes: `E_PARAM` (an argument violates the parameter contract)

```json
{"op": "nurbs.move_controls", "setup": [{"id": "p", "op": "nurbs.from_sections", "args": {"sections": [[[0.0, 0.0, 0.0], [0.0, 0.5, 0.05], [0.0, 1.0, 0.0]], [[0.5, 0.0, 0.02], [0.5, 0.5, 0.08], [0.5, 1.0, 0.02]], [[1.0, 0.0, 0.0], [1.0, 0.5, 0.05], [1.0, 1.0, 0.0]]], "samples": 6, "degree": 2, "name": "demo"}}], "args": {"surface": "$p", "center": [0.5, 0.5, 0.08], "radius": 0.4, "delta": [0, 0, 0.01]}}
```

### `nurbs.move_to_target`

Target-constrained edit of a B-spline surface: control points move with a C2 falloff so the surface passes EXACTLY through each target (the point is linear in the controls). Fixes the undershoot of nurbs.move_controls.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `surface` | surface | required |  |  |
| `targets` | list | required |  | [{point: [x,y,z] on the surface, target: [x,y,z]}] |
| `radius` | number | 0.2 | [0.001, ] | control falloff radius (m) |

Returns: surface: edited copy; .edit_report has the measured target error and moved-control count

Validation: each target is re-evaluated after the edit; an error above 1e-7 m raises E_FIT

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_PARAM` (the surface is rational or composite); `E_FIT` (targets share their controls so the system is singular, or the residual exceeds 1e-7 m); `E_GEOMETRY` (a point lies farther than 2 mm from the surface)

```json
{"op": "nurbs.move_to_target", "setup": [{"id": "p", "op": "nurbs.from_sections", "args": {"sections": [[[0.0, 0.0, 0.0], [0.0, 0.5, 0.05], [0.0, 1.0, 0.0]], [[0.5, 0.0, 0.02], [0.5, 0.5, 0.08], [0.5, 1.0, 0.02]], [[1.0, 0.0, 0.0], [1.0, 0.5, 0.05], [1.0, 1.0, 0.0]]], "samples": 6, "degree": 2, "name": "demo"}}], "args": {"surface": "$p", "targets": [{"point": [0.5, 0.5, 0.0715], "target": [0.5, 0.5, 0.08]}], "radius": 0.4}}
```

### `nurbs.project_uv`

Closest-point projection of 3D points (e.g. a design outline) onto a precision surface: returns their (u, v), so outlines authored in 3D drive trims exactly.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `surface` | surface | required |  |  |
| `points` | list | required |  | [[x,y,z], ...] |
| `tol` | number | 0.002 | [1e-06, 0.1] | largest allowed point-to-surface distance (m) |

Returns: polyline2: uv per point; the measured max distance is checked against tol

Validation: max point-to-surface distance <= tol or E_GEOMETRY

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_GEOMETRY` (a point lies farther than tol from the surface)

```json
{"op": "nurbs.project_uv", "setup": [{"id": "p", "op": "nurbs.from_sections", "args": {"sections": [[[0.0, 0.0, 0.0], [0.0, 0.5, 0.05], [0.0, 1.0, 0.0]], [[0.5, 0.0, 0.02], [0.5, 0.5, 0.08], [0.5, 1.0, 0.02]], [[1.0, 0.0, 0.0], [1.0, 0.5, 0.05], [1.0, 1.0, 0.0]]], "samples": 6, "degree": 2, "name": "demo"}}], "args": {"surface": "$p", "points": [[0.4, 0.5, 0.075], [0.6, 0.4, 0.07]], "tol": 0.02}}
```

### `nurbs.swap_uv`

Swap a B-spline patch's u and v directions (transpose the control net and knots). Lets patches lofted section by section be joined across sections with nurbs.composite.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `surface` | surface | required |  |  |

Returns: surface: the same geometry with u and v exchanged

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_PARAM` (the surface is a composite)

```json
{"op": "nurbs.swap_uv", "setup": [{"id": "p", "op": "nurbs.from_sections", "args": {"sections": [[[0.0, 0.0, 0.0], [0.0, 0.5, 0.05], [0.0, 1.0, 0.0]], [[0.5, 0.0, 0.02], [0.5, 0.5, 0.08], [0.5, 1.0, 0.02]], [[1.0, 0.0, 0.0], [1.0, 0.5, 0.05], [1.0, 1.0, 0.0]]], "samples": 6, "degree": 2, "name": "demo"}}], "args": {"surface": "$p"}}
```

### `nurbs.tessellate`

Curvature-aware quad tessellation of a patch (optionally with a trim outline in uv routed exactly as an edge loop).

| param | type | default | range / values | description |
|---|---|---|---|---|
| `surface` | surface | required |  |  |
| `max_edge` | number | 0.02 | [0.001, 1.0] |  |
| `max_angle_deg` | number | 4.0 | [0.5, 30] |  |
| `trim_uv` | any | null |  | closed uv polyline; faces inside are removed and the hole loop lies exactly on it |
| `tag` | string | "" |  |  |
| `u_samples` | any | null |  | explicit u parameters (overrides adaptive sampling; share between patches for conforming seams) |
| `v_samples` | any | null |  | explicit v parameters |

Returns: mesh: quad mesh with uv = surface parameters; meta.tessellation has counts

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_EMPTY` (trim removes nothing)

```json
{"op": "nurbs.tessellate", "setup": [{"id": "p", "op": "nurbs.from_sections", "args": {"sections": [[[0.0, 0.0, 0.0], [0.0, 0.5, 0.05], [0.0, 1.0, 0.0]], [[0.5, 0.0, 0.02], [0.5, 0.5, 0.08], [0.5, 1.0, 0.02]], [[1.0, 0.0, 0.0], [1.0, 0.5, 0.05], [1.0, 1.0, 0.0]]], "samples": 6, "degree": 2, "name": "demo"}}], "args": {"surface": "$p", "max_edge": 0.05, "max_angle_deg": 5.0, "tag": "demo"}}
```

### `nurbs.trimmed_openings`

Several recessed or through openings on one precision surface (single or composite), each with its own conforming trim, drafted walls, optional floor fillet and floor; the grid is graded around every opening. Openings whose trim bands would touch are rejected, never merged.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `surface` | surface | required |  |  |
| `openings` | list | required |  | list of {outline_uv, depth, name?, draft_deg?, entry_radius?, floor_radius?, wall_rows?, corner_mode?, corner_deg?, depth_end?, depth_axis?, depth_direction?, through?, draw_direction?} with the nurbs.trimmed_recess meanings; depth_direction [x,y,z] picks depth_axis and the ramp sense from the surface; draw_direction [x,y,z] (outward unit vector) sinks walls and floor along one die-draw direction instead of the local normals, for pockets in tightly curved skins (a normal offset deeper than the local convex radius folds) |
| `max_edge` | number | 0.02 | [0.002, 0.2] |  |
| `max_angle_deg` | number | 4.0 | [0.5, 30] |  |
| `trim_max_edge` | number | null | [0.0005, 0.2] | edge length (m) around every opening |
| `grade` | number | 0.3 | [0.05, 2.0] |  |
| `tag` | string | "" |  |  |
| `u_samples` | any | null |  |  |
| `v_samples` | any | null |  |  |

Returns: mesh: single mesh; faces tagged '<tag>' (surface) and '<tag>_<name>_roll/_wall/_fillet/_floor'; meta.openings lists the measured recess data per opening

Validation: each opening is checked exactly as in nurbs.trimmed_recess (conform); trim bands of different openings may not share a tessellation vertex

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_PARAM` (an opening has an unknown key or no outline / depth); `E_GEOMETRY` (any per-opening check of nurbs.trimmed_recess fails, or two openings' trim bands touch); `E_TOPOLOGY` (an opening touches the surface border)

```json
{"op": "nurbs.trimmed_openings", "setup": [{"id": "p", "op": "nurbs.from_sections", "args": {"sections": [[[0.0, 0.0, 0.0], [0.0, 0.5, 0.05], [0.0, 1.0, 0.0]], [[0.5, 0.0, 0.02], [0.5, 0.5, 0.08], [0.5, 1.0, 0.02]], [[1.0, 0.0, 0.0], [1.0, 0.5, 0.05], [1.0, 1.0, 0.0]]], "samples": 6, "degree": 2, "name": "demo"}}], "args": {"surface": "$p", "openings": [{"name": "a", "outline_uv": [[0.37, 0.2], [0.38294, 0.2017], [0.395, 0.2067], [0.40536, 0.21464], [0.4133, 0.225], [0.4183, 0.23706], [0.42, 0.25], [0.42, 0.37], [0.4183, 0.38294], [0.4133, 0.395], [0.40536, 0.40536], [0.395, 0.4133], [0.38294, 0.4183], [0.37, 0.42], [0.25, 0.42], [0.23706, 0.4183], [0.225, 0.4133], [0.21464, 0.40536], [0.2067, 0.395], [0.2017, 0.38294], [0.2, 0.37], [0.2, 0.25], [0.2017, 0.23706], [0.2067, 0.225], [0.21464, 0.21464], [0.225, 0.2067], [0.23706, 0.2017], [0.25, 0.2]], "depth": 0.015, "draft_deg": 6, "entry_radius": 0.003}, {"name": "b", "outline_uv": [[0.75, 0.2], [0.76294, 0.2017], [0.775, 0.2067], [0.7853600000000001, 0.21464], [0.7933, 0.225], [0.7983, 0.23706], [0.8, 0.25], [0.8, 0.37], [0.7983, 0.38294], [0.7933, 0.395], [0.7853600000000001, 0.40536], [0.775, 0.4133], [0.76294, 0.4183], [0.75, 0.42], [0.63, 0.42], [0.6170599999999999, 0.4183], [0.605, 0.4133], [0.5946400000000001, 0.40536], [0.5867, 0.395], [0.5817, 0.38294], [0.5800000000000001, 0.37], [0.5800000000000001, 0.25], [0.5817, 0.23706], [0.5867, 0.225], [0.5946400000000001, 0.21464], [0.605, 0.2067], [0.6170599999999999, 0.2017], [0.63, 0.2]], "depth": 0.01, "draft_deg": 4, "entry_radius": 0.003, "through": true}], "max_edge": 0.03, "max_angle_deg": 4.0, "trim_max_edge": 0.02, "grade": 0.3, "tag": "demo", "u_samples": null, "v_samples": null}}
```

### `nurbs.trimmed_recess`

Trimmed precision surface with a recessed opening: the trim loop lies exactly on the outline (edge loop routed onto it), an entry roll leaves the surface tangentially (G1 by construction from the exact surface derivatives), walls are drafted, the floor is the trimmed-out region offset to depth. All quads.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `surface` | surface | required |  |  |
| `outline_uv` | polyline2 | required |  |  |
| `depth` | number | required | [0.002, 0.5] |  |
| `draft_deg` | number | 8.0 | [0, 40] |  |
| `entry_radius` | number | 0.006 | [0.0005, 0.05] |  |
| `roll_rows` | integer | 0 | [0, 24] | rows across the entry roll; 0 = auto (conform: one row per 7.5 deg of turning so the rim's smooth normal stays close to the surface's; band/route: 3) |
| `max_edge` | number | 0.02 | [0.002, 0.2] |  |
| `max_angle_deg` | number | 4.0 | [0.5, 30] |  |
| `tag` | string | "" |  |  |
| `u_samples` | any | null |  |  |
| `v_samples` | any | null |  |  |
| `trim_max_edge` | number | null | [0.0005, 0.2] | local density: edge length (m) inside the outline's box (+ margin) for directions whose samples are not given; use densify_params for shared samples |
| `trim` | enum | "conform" | ['conform', 'band', 'route'] | conform (default, 2B.2.3): rim sampled evenly on the exact outline, rim-aligned quad rings, grid joined by an orientation-checked zipper, exact section profile, floor meshed in uv; band: 2B.2.2 staircase band (kept for reproducibility); route: slide grid vertices onto the outline (oldest) |
| `floor_radius` | number | 0.0 | [0.0, 0.05] | fillet between wall and floor (conform only) |
| `floor_rows` | integer | 0 | [0, 24] | rows across the floor fillet; 0 = auto (one per 7.5 deg) |
| `wall_rows` | integer | 2 | [1, 8] |  |
| `corner_mode` | enum | "round" | ['round', 'mitre'] | round: corners must be rounded (checked); mitre: outline corners sharper than corner_deg are kept sharp with mitred walls (conform only) |
| `corner_deg` | number | 25.0 | [5, 150] |  |
| `depth_end` | number | null | [0.002, 0.5] | variable depth: depth ramps linearly to this value across the outline along depth_axis (conform only) |
| `depth_axis` | enum | "u" | ['u', 'v'] |  |
| `grade` | number | 0.3 | [0.05, 2.0] | max spacing growth per sample away from the dense trim region (conform only) |
| `through` | boolean | false |  | no floor: an open aperture with rolled, drafted walls (conform only) |

Returns: mesh: single mesh: surface + roll + walls + floor; meta.recess has measured depth and trim error; meta.trim describes the trim

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_EMPTY` (outline covers no tessellation cell); `E_TOPOLOGY` (outline touches the surface border); `E_GEOMETRY` (an outline corner radius is below 0.4 x the wall offset; the floor outline self-intersects (opening too narrow); the radii do not fit the depth; the band folds at a concave corner; a mitred corner is sharper than 20 deg; or no orientation-valid triangulation exists); `E_PARAM` (conform-only options with trim='band' or 'route')

```json
{"op": "nurbs.trimmed_recess", "setup": [{"id": "p", "op": "nurbs.from_sections", "args": {"sections": [[[0.0, 0.0, 0.0], [0.0, 0.5, 0.05], [0.0, 1.0, 0.0]], [[0.5, 0.0, 0.02], [0.5, 0.5, 0.08], [0.5, 1.0, 0.02]], [[1.0, 0.0, 0.0], [1.0, 0.5, 0.05], [1.0, 1.0, 0.0]]], "samples": 6, "degree": 2, "name": "demo"}}], "args": {"surface": "$p", "outline_uv": [[0.64, 0.3], [0.65553, 0.30204], [0.67, 0.30804], [0.68243, 0.31757], [0.69196, 0.33], [0.69796, 0.34447], [0.7, 0.36], [0.7, 0.64], [0.69796, 0.65553], [0.69196, 0.67], [0.68243, 0.68243], [0.67, 0.69196], [0.65553, 0.69796], [0.64, 0.7], [0.36, 0.7], [0.34447, 0.69796], [0.33, 0.69196], [0.31757, 0.68243], [0.30804, 0.67], [0.30204, 0.65553], [0.3, 0.64], [0.3, 0.36], [0.30204, 0.34447], [0.30804, 0.33], [0.31757, 0.31757], [0.33, 0.30804], [0.34447, 0.30204], [0.36, 0.3]], "depth": 0.02, "draft_deg": 6, "entry_radius": 0.004, "max_edge": 0.03, "tag": "demo", "trim_max_edge": 0.02}}
```

### `nurbs.trimmed_return`

Trim a precision surface by an outline that may cross its border (wheel arch, cut-out) and add a rolled return flange: the roll leaves the surface tangentially (exact derivatives) and turns into a return of given depth.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `surface` | surface | required |  |  |
| `outline_uv` | polyline2 | required |  |  |
| `roll_radius` | number | 0.005 | [0.001, 0.05] |  |
| `return_depth` | number | 0.025 | [0.0, 0.2] |  |
| `roll_rows` | integer | 3 | [1, 8] |  |
| `max_edge` | number | 0.02 | [0.002, 0.2] |  |
| `max_angle_deg` | number | 4.0 | [0.5, 30] |  |
| `tag` | string | "" |  |  |

Returns: mesh: trimmed surface + roll + return strip; meta.trim reports the trim error

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_EMPTY` (outline covers no tessellation cell)

```json
{"op": "nurbs.trimmed_return", "setup": [{"id": "p", "op": "nurbs.from_sections", "args": {"sections": [[[0.0, 0.0, 0.0], [0.0, 0.5, 0.05], [0.0, 1.0, 0.0]], [[0.5, 0.0, 0.02], [0.5, 0.5, 0.08], [0.5, 1.0, 0.02]], [[1.0, 0.0, 0.0], [1.0, 0.5, 0.05], [1.0, 1.0, 0.0]]], "samples": 6, "degree": 2, "name": "demo"}}], "args": {"surface": "$p", "outline_uv": [[0.3, -0.1], [0.3, 0.3], [0.5, 0.4], [0.7, 0.3], [0.7, -0.1]], "roll_radius": 0.004, "return_depth": 0.02, "max_edge": 0.03, "tag": "demo"}}
```

## Lane D

### `candidate.gate`

Validation gate for an external / AI candidate mesh: scale, finiteness, polygon quality, manifoldness, winding and triangle budget. Rejected candidates never enter an assembly.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `mesh` | mesh | required |  |  |
| `expected_size` | vec3 | required |  | expected bounding-box size in metres |
| `size_tolerance` | number | 0.15 | [0.01, 1.0] |  |
| `max_triangles` | integer | 200000 | [10, ] |  |

Returns: object: {accepted, reasons[], report}

Failure modes: `E_PARAM` (an argument violates the parameter contract)

```json
{"op": "candidate.gate", "setup": [{"id": "g", "op": "cage.from_rows", "args": {"rows": [[[0.0, 0.0, 0.0], [0.5, 0.0, 0.0], [1.0, 0.0, 0.0]], [[0.0, 0.5, 0.0], [0.5, 0.5, 0.05], [1.0, 0.5, 0.0]], [[0.0, 1.0, 0.0], [0.5, 1.0, 0.0], [1.0, 1.0, 0.0]]], "row_names": ["r0", "r1", "r2"], "tag": "demo"}}, {"id": "s", "op": "subd.evaluate", "args": {"mesh": "$g", "levels": 2}}], "args": {"mesh": "$s", "expected_size": [1.0, 1.0, 0.03], "size_tolerance": 0.5}}
```

### `candidate.reconstruct`

Rebuild a candidate surface with intentional topology: shrink-wrap a Lane B cage onto it and fit the limit surface to the projected points.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `candidate` | mesh | required |  |  |
| `cage` | mesh | required |  |  |
| `levels` | integer | 3 | [1, 4] |  |
| `iterations` | integer | 4 | [1, 10] |  |

Returns: mesh: fitted cage; meta.reconstruct reports deviation of the limit surface from the candidate

Failure modes: `E_PARAM` (an argument violates the parameter contract)

```json
{"op": "candidate.reconstruct", "setup": [{"id": "g", "op": "cage.from_rows", "args": {"rows": [[[0.0, 0.0, 0.0], [0.5, 0.0, 0.0], [1.0, 0.0, 0.0]], [[0.0, 0.5, 0.0], [0.5, 0.5, 0.05], [1.0, 0.5, 0.0]], [[0.0, 1.0, 0.0], [0.5, 1.0, 0.0], [1.0, 1.0, 0.0]]], "row_names": ["r0", "r1", "r2"], "tag": "demo"}}, {"id": "s", "op": "subd.evaluate", "args": {"mesh": "$g", "levels": 2}}], "args": {"candidate": "$s", "cage": "$g", "levels": 2, "iterations": 1}}
```

### `sculpt.brush`

Local sculpt stroke: draw (along normal), flatten (to the local plane), smooth (Laplacian) or pinch (towards the centre line), C2 falloff, tag-masked, boundary locked.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `mesh` | mesh | required |  |  |
| `kind` | enum | required | ['draw', 'flatten', 'smooth', 'pinch'] |  |
| `center` | vec3 | required |  |  |
| `radius` | number | required | [0.0001, 5.0] |  |
| `strength` | number | 0.005 | [-0.2, 0.2] | metres for draw; fraction 0..1 (abs) for flatten/smooth/pinch |
| `tags` | list | [] |  | only faces with these tags (empty = all) |
| `iterations` | integer | 1 | [1, 50] |  |

Returns: mesh: copy; meta.sculpt reports max displacement and affected vertices

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_EMPTY` (no vertex inside the brush)

```json
{"op": "sculpt.brush", "setup": [{"id": "g", "op": "cage.from_rows", "args": {"rows": [[[0.0, 0.0, 0.0], [0.5, 0.0, 0.0], [1.0, 0.0, 0.0]], [[0.0, 0.5, 0.0], [0.5, 0.5, 0.05], [1.0, 0.5, 0.0]], [[0.0, 1.0, 0.0], [0.5, 1.0, 0.0], [1.0, 1.0, 0.0]]], "row_names": ["r0", "r1", "r2"], "tag": "demo"}}, {"id": "s", "op": "subd.evaluate", "args": {"mesh": "$g", "levels": 2}}], "args": {"mesh": "$s", "kind": "draw", "center": [0.5, 0.5, 0.03], "radius": 0.3, "strength": 0.004}}
```

## Lane E

### `assembly.build`

Assemble meshes from any lane into named nodes with transforms, pivots, material slots, provenance and interface contracts; returns the assembly with a measured interface report.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `name` | string | required |  |  |
| `nodes` | list | required |  | [{name, mesh, lane, translate?, rotate_deg? [x,y,z], scale?, pivot?, materials?, parent?, provenance?}] |
| `interfaces` | list | [] |  | [{a, b, kind, region_min, region_max, max_depth_m, reason}] |

Returns: object: Assembly (manifest via .manifest(); report in .report)

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_DUPLICATE` (two nodes share a name); `E_PARENT` (parent listed after the child or missing)

```json
{"op": "assembly.build", "setup": [{"id": "g", "op": "cage.from_rows", "args": {"rows": [[[0.0, 0.0, 0.0], [0.5, 0.0, 0.0], [1.0, 0.0, 0.0]], [[0.0, 0.5, 0.0], [0.5, 0.5, 0.05], [1.0, 0.5, 0.0]], [[0.0, 1.0, 0.0], [0.5, 1.0, 0.0], [1.0, 1.0, 0.0]]], "row_names": ["r0", "r1", "r2"], "tag": "demo"}}, {"id": "s", "op": "subd.evaluate", "args": {"mesh": "$g", "levels": 2}}], "args": {"name": "demo", "nodes": [{"name": "a", "mesh": "$s"}, {"name": "b", "mesh": "$s", "translate": [0, 0, 0.2], "materials": ["paint"]}], "interfaces": []}}
```

### `interface.seat_loop`

Seat an insert's rim inside an aperture: each outline point moves down by `depth` (along a draw direction or the local host normal), then inward past the aperture wall until it is exactly `clearance` from the host. The loop cannot intersect the wall; the achieved clearance is measured.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `host` | mesh | required |  |  |
| `outline` | polyline3 | required |  | aperture outline on the host (closed loop) |
| `depth` | number | required | [0.0, 0.5] | how far below the outline the rim sits (m) |
| `clearance` | number | required | [0.0001, 0.05] | gap between the rim and the host (m) |
| `direction` | any | null |  | outward draw direction [x,y,z]; None = local host normal |
| `surface_tag` | any | null |  | host face tag used for normals (skip roll / wall faces) |
| `max_inset` | number | 0.05 | [0.001, 0.5] |  |
| `smooth` | integer | 0 | [0, 200] | Taubin smoothing passes after even resampling (removes corner bunching); clearance re-enforced |

Returns: polyline3: seated loop; the measured report comes from interface.seat_loop_points

Validation: achieved clearance within 1e-5 m of the request at every point; no point leaves the aperture

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_GEOMETRY` (no aperture wall is found inward of an outline point at that depth, or no host faces near the outline)

```json
{"op": "interface.seat_loop", "setup": [{"id": "duct", "op": "radial.revolve", "args": {"profile": [[0.06, 0.0], [0.03, 0.0], [0.03, -0.05]], "segments": 48, "tag": "duct"}}], "args": {"host": "$duct", "outline": [[0.032, 0.0, 0.0], [0.03172623556396193, 0.00417683815104165, 0.0], [0.030909626441250188, 0.008282209443280664, 0.0], [0.029564145040361176, 0.012245869835682873, 0.0], [0.027712812921102038, 0.015999999999999997, 0.0], [0.02538730688931953, 0.019480365728279058, 0.0], [0.022627416997969524, 0.022627416997969524, 0.0], [0.01948036572827906, 0.025387306889319526, 0.0], [0.016000000000000004, 0.027712812921102035, 0.0], [0.012245869835682875, 0.029564145040361176, 0.0], [0.008282209443280671, 0.030909626441250185, 0.0], [0.004176838151041655, 0.03172623556396193, 0.0], [1.959434878635765e-18, 0.032, 0.0], [-0.004176838151041644, 0.03172623556396194, 0.0], [-0.008282209443280661, 0.030909626441250188, 0.0], [-0.012245869835682864, 0.02956414504036118, 0.0], [-0.015999999999999993, 0.027712812921102038, 0.0], [-0.01948036572827905, 0.025387306889319533, 0.0], [-0.02262741699796952, 0.022627416997969524, 0.0], [-0.025387306889319523, 0.01948036572827907, 0.0], [-0.02771281292110203, 0.01600000000000001, 0.0], [-0.029564145040361176, 0.012245869835682877, 0.0], [-0.030909626441250185, 0.008282209443280673, 0.0], [-0.03172623556396193, 0.004176838151041664, 0.0], [-0.032, 3.91886975727153e-18, 0.0], [-0.03172623556396194, -0.004176838151041642, 0.0], [-0.03090962644125019, -0.008282209443280652, 0.0], [-0.029564145040361183, -0.012245869835682856, 0.0], [-0.02771281292110204, -0.01599999999999999, 0.0], [-0.025387306889319533, -0.01948036572827905, 0.0], [-0.022627416997969534, -0.02262741699796951, 0.0], [-0.01948036572827907, -0.02538730688931952, 0.0], [-0.016000000000000014, -0.02771281292110203, 0.0], [-0.01224586983568289, -0.02956414504036117, 0.0], [-0.008282209443280689, -0.030909626441250178, 0.0], [-0.00417683815104168, -0.03172623556396193, 0.0], [-5.8783046359072955e-18, -0.032, 0.0], [0.0041768381510416406, -0.03172623556396194, 0.0], [0.00828220944328065, -0.03090962644125019, 0.0], [0.012245869835682854, -0.029564145040361183, 0.0], [0.01599999999999998, -0.02771281292110205, 0.0], [0.019480365728279037, -0.025387306889319543, 0.0], [0.022627416997969517, -0.022627416997969527, 0.0], [0.02538730688931952, -0.019480365728279072, 0.0], [0.027712812921102028, -0.016000000000000014, 0.0], [0.02956414504036117, -0.012245869835682892, 0.0], [0.030909626441250178, -0.00828220944328069, 0.0], [0.03172623556396193, -0.004176838151041682, 0.0]], "depth": 0.005, "clearance": 0.001, "direction": [0.0, 0.0, 1.0]}}
```

### `interface.span_aperture`

Straight members (slats, louvres, bars) across a through duct: at each level they sit `back` behind the outline along the draw direction and run wall to wall (found by ray casting the real duct), each end embedded `embed` into the wall (a bonded joint of declared depth).

| param | type | default | range / values | description |
|---|---|---|---|---|
| `host` | mesh | required |  |  |
| `outline` | polyline3 | required |  |  |
| `direction` | vec3 | required |  | outward draw direction of the duct |
| `levels` | list | required |  | fractions (0,1) of the outline's extent along axis |
| `back` | number | required | [0.0, 0.5] |  |
| `embed` | number | required | [0.0, 0.05] |  |
| `n` | integer | 24 | [2, 200] |  |
| `axis` | vec3 | [0.0, 0.0, 1.0] |  |  |
| `max_span` | number | 2.0 | [0.01, 5.0] |  |
| `inset` | number | 0.0 | [0.0, 0.05] |  |

Returns: list: one polyline per level (member centre line)

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_GEOMETRY` (a level does not cross the outline twice, or no duct wall is found behind it)

```json
{"op": "interface.span_aperture", "setup": [{"id": "duct", "op": "radial.revolve", "args": {"profile": [[0.06, 0.0], [0.03, 0.0], [0.03, -0.05]], "segments": 48, "tag": "duct"}}], "args": {"host": "$duct", "outline": [[0.03, 0.0, 0.0], [0.02974334584121431, 0.003915785766601547, 0.0], [0.02897777478867205, 0.007764571353075622, 0.0], [0.0277163859753386, 0.011480502970952693, 0.0], [0.02598076211353316, 0.014999999999999998, 0.0], [0.023800600208737057, 0.018262842870261614, 0.0], [0.021213203435596427, 0.021213203435596427, 0.0], [0.018262842870261618, 0.023800600208737054, 0.0], [0.015000000000000003, 0.025980762113533156, 0.0], [0.011480502970952695, 0.0277163859753386, 0.0], [0.007764571353075628, 0.028977774788672046, 0.0], [0.003915785766601551, 0.02974334584121431, 0.0], [1.8369701987210296e-18, 0.03, 0.0], [-0.0039157857666015415, 0.029743345841214314, 0.0], [-0.007764571353075619, 0.02897777478867205, 0.0], [-0.011480502970952685, 0.027716385975338605, 0.0], [-0.014999999999999993, 0.02598076211353316, 0.0], [-0.01826284287026161, 0.02380060020873706, 0.0], [-0.021213203435596423, 0.021213203435596427, 0.0], [-0.02380060020873705, 0.018262842870261625, 0.0], [-0.025980762113533153, 0.01500000000000001, 0.0], [-0.0277163859753386, 0.011480502970952697, 0.0], [-0.028977774788672046, 0.00776457135307563, 0.0], [-0.02974334584121431, 0.00391578576660156, 0.0], [-0.03, 3.673940397442059e-18, 0.0], [-0.029743345841214314, -0.00391578576660154, 0.0], [-0.028977774788672053, -0.00776457135307561, 0.0], [-0.027716385975338608, -0.011480502970952676, 0.0], [-0.025980762113533163, -0.01499999999999999, 0.0], [-0.02380060020873706, -0.01826284287026161, 0.0], [-0.021213203435596437, -0.021213203435596413, 0.0], [-0.018262842870261625, -0.023800600208737047, 0.0], [-0.015000000000000013, -0.025980762113533153, 0.0], [-0.011480502970952709, -0.027716385975338594, 0.0], [-0.007764571353075646, -0.028977774788672042, 0.0], [-0.0039157857666015745, -0.029743345841214307, 0.0], [-5.510910596163089e-18, -0.03, 0.0], [0.003915785766601538, -0.029743345841214314, 0.0], [0.007764571353075608, -0.028977774788672053, 0.0], [0.011480502970952674, -0.027716385975338608, 0.0], [0.014999999999999979, -0.02598076211353317, 0.0], [0.018262842870261597, -0.02380060020873707, 0.0], [0.02121320343559642, -0.02121320343559643, 0.0], [0.023800600208737047, -0.018262842870261628, 0.0], [0.02598076211353315, -0.015000000000000013, 0.0], [0.027716385975338594, -0.01148050297095271, 0.0], [0.028977774788672042, -0.0077645713530756465, 0.0], [0.029743345841214307, -0.003915785766601577, 0.0]], "direction": [0.0, 0.0, 1.0], "levels": [0.35, 0.65], "back": 0.01, "embed": 0.001, "axis": [0.0, 1.0, 0.0]}}
```

### `mesh.join`

Join meshes into one (optionally welding coincident vertices, e.g. patches sharing exact boundaries).

| param | type | default | range / values | description |
|---|---|---|---|---|
| `meshes` | list | required |  |  |
| `weld_tol` | number | 0.0 | [0, ] | 0 = no welding |

Returns: mesh: joined mesh; face tags preserved

Failure modes: `E_PARAM` (an argument violates the parameter contract)

```json
{"op": "mesh.join", "setup": [{"id": "g", "op": "cage.from_rows", "args": {"rows": [[[0.0, 0.0, 0.0], [0.5, 0.0, 0.0], [1.0, 0.0, 0.0]], [[0.0, 0.5, 0.0], [0.5, 0.5, 0.05], [1.0, 0.5, 0.0]], [[0.0, 1.0, 0.0], [0.5, 1.0, 0.0], [1.0, 1.0, 0.0]]], "row_names": ["r0", "r1", "r2"], "tag": "demo"}}, {"id": "s", "op": "subd.evaluate", "args": {"mesh": "$g", "levels": 2}}], "args": {"meshes": ["$g", "$s"], "weld_tol": 0.0}}
```

### `mesh.panel_edge`

Panel shut-line edge: insets a panel's boundary by gap/2 + radius along the surface and adds a rolled return flange (quarter roll of the given radius, then a flange down to depth), so two panels cut from one surface show a consistent gap with rolled edges.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `mesh` | mesh | required |  |  |
| `gap` | number | 0.0035 | [0.0, 0.02] | visible gap between neighbouring panels (m) |
| `radius` | number | 0.0018 | [0.0002, 0.01] | edge roll radius (m) |
| `depth` | number | 0.009 | [0.001, 0.05] | flange depth below the surface (m) |
| `roll_rows` | int | 3 | [1, 8] |  |
| `loops` | any | "all" |  | 'all', 'outer' (longest loop), 'lowest' (lowest mean z) or a list of loop indices |

Returns: mesh: mesh with inset boundary and return flanges; meta.panel_edge has the achieved inset per loop (exact; nearby interior vertices relax monotonically so nothing folds)

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_GEOMETRY` (the mesh has no boundary loop)

```json
{"op": "mesh.panel_edge", "setup": [{"id": "p", "op": "nurbs.from_sections", "args": {"sections": [[[0.0, 0.0, 0.0], [0.0, 0.5, 0.05], [0.0, 1.0, 0.0]], [[0.5, 0.0, 0.02], [0.5, 0.5, 0.08], [0.5, 1.0, 0.02]], [[1.0, 0.0, 0.0], [1.0, 0.5, 0.05], [1.0, 1.0, 0.0]]], "samples": 6, "degree": 2, "name": "demo"}}, {"id": "t", "op": "nurbs.tessellate", "args": {"surface": "$p", "max_edge": 0.05, "max_angle_deg": 5.0}}], "args": {"mesh": "$t", "gap": 0.0035, "radius": 0.0018, "depth": 0.009, "roll_rows": 3, "loops": "outer"}}
```

### `mesh.shell`

Shell-aware thickness: local thickness limited to a fraction of the offset-side curvature radius (no fold where a uniform offset would exceed it), slope-limited, even-thickness normals, rim walls on every boundary loop; reports how much of the shell is thinner than requested.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `mesh` | mesh | required |  |  |
| `thickness` | number | required | [0.0001, 0.2] |  |
| `side` | enum | "inside" | ['inside', 'outside'] | offset against (inside) or along (outside) the vertex normals |
| `mode` | enum | "clamp" | ['clamp', 'strict'] | clamp: thin locally where curvature requires; strict: E_GEOMETRY instead |
| `frac` | number | 0.8 | [0.1, 0.95] | local thickness <= frac x offset-side radius |
| `min_thickness` | number | 0.0 | [0.0, 0.2] | hard floor: E_GEOMETRY if any vertex needs less |
| `slope` | number | 0.5 | [0.05, 2.0] | max |d thickness / d s| along the surface |
| `min_compression` | number | 0.2 | [0.05, 0.9] | measured guard: every inner edge keeps >= this fraction of its outer length (thickness reduced locally until it does) |

Returns: mesh: closed solid (outer, inner, rim walls); meta.shell has requested / min / median thickness, thinned fraction, and the radius that limited it

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_GEOMETRY` (strict mode and the curvature needs thinning, or min_thickness cannot be met)

```json
{"op": "mesh.shell", "setup": [{"id": "p", "op": "nurbs.from_sections", "args": {"sections": [[[0.0, 0.0, 0.0], [0.0, 0.5, 0.05], [0.0, 1.0, 0.0]], [[0.5, 0.0, 0.02], [0.5, 0.5, 0.08], [0.5, 1.0, 0.02]], [[1.0, 0.0, 0.0], [1.0, 0.5, 0.05], [1.0, 1.0, 0.0]]], "samples": 6, "degree": 2, "name": "demo"}}, {"id": "t", "op": "nurbs.tessellate", "args": {"surface": "$p", "max_edge": 0.05, "max_angle_deg": 5.0}}], "args": {"mesh": "$t", "thickness": 0.004, "side": "inside", "mode": "clamp", "frac": 0.8, "min_thickness": 0.0, "slope": 0.5}}
```

## Lane V

### `interface.clearance`

Clearance between two meshes: smallest vertex-to-surface distance both ways and the number of edge/triangle crossings (an intersection shows as crossings > 0 even when the vertex distance is small).

| param | type | default | range / values | description |
|---|---|---|---|---|
| `a` | mesh | required |  |  |
| `b` | mesh | required |  |  |
| `radius` | number | 0.05 | [0.001, 1.0] |  |

Returns: any: {min_m, a_to_b_min_m, b_to_a_min_m, crossings, search_radius_m} (inf when nothing is within radius)

Failure modes: `E_PARAM` (an argument violates the parameter contract)

```json
{"op": "interface.clearance", "setup": [{"id": "duct", "op": "radial.revolve", "args": {"profile": [[0.06, 0.0], [0.03, 0.0], [0.03, -0.05]], "segments": 48, "tag": "duct"}}, {"id": "plug", "op": "radial.revolve", "args": {"profile": [[0.0, -0.02], [0.02, -0.02], [0.02, -0.005], [0.0, -0.005]], "segments": 32, "tag": "plug"}}], "args": {"a": "$duct", "b": "$plug", "radius": 0.05}}
```

### `interface.seam_metrics`

Shut-line measurements between two panel edges: visible gap, flush along A's normal (valid on tangent seams), section flush (each edge extrapolated in its own surface to the design line; valid on tangent and crease seams), and the normal angle across the seam.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `edge_a` | polyline3 | required |  |  |
| `normals_a` | polyline3 | required |  | outward unit normals at edge_a |
| `edge_b` | polyline3 | required |  |  |
| `normals_b` | polyline3 | required |  | outward unit normals at edge_b |
| `edge_radius` | number | 0.0018 | [0.0, 0.05] |  |
| `inset` | number | 0.00355 | [0.0, 0.05] | set-back of each edge from the design line inside its surface (gap / 2 + edge radius) |
| `closed` | boolean | false |  |  |

Returns: any: {visible_gap_m, flush_normal_m, flush_section_m, normal_angle_deg}: each {median, p95, max} (gap also p5, min)

Validation: synthetic fixtures (tests/test_seam_metrics.py): coplanar, coplanar with a known step, 40 / 90 deg creases with and without a step, a tangent cylinder seam

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_PARAM` (point / normal counts differ)

```json
{"op": "interface.seam_metrics", "args": {"edge_a": [[0.0, -0.00355, 0.0], [0.02, -0.00355, 0.0], [0.04, -0.00355, 0.0], [0.06, -0.00355, 0.0], [0.08, -0.00355, 0.0], [0.1, -0.00355, 0.0], [0.12, -0.00355, 0.0], [0.14, -0.00355, 0.0], [0.16, -0.00355, 0.0], [0.18, -0.00355, 0.0], [0.2, -0.00355, 0.0]], "normals_a": [[0.0, 0.0, 1.0], [0.0, 0.0, 1.0], [0.0, 0.0, 1.0], [0.0, 0.0, 1.0], [0.0, 0.0, 1.0], [0.0, 0.0, 1.0], [0.0, 0.0, 1.0], [0.0, 0.0, 1.0], [0.0, 0.0, 1.0], [0.0, 0.0, 1.0], [0.0, 0.0, 1.0]], "edge_b": [[0.0, 0.0, -0.00355], [0.02, 0.0, -0.00355], [0.04, 0.0, -0.00355], [0.06, 0.0, -0.00355], [0.08, 0.0, -0.00355], [0.1, 0.0, -0.00355], [0.12, 0.0, -0.00355], [0.14, 0.0, -0.00355], [0.16, 0.0, -0.00355], [0.18, 0.0, -0.00355], [0.2, 0.0, -0.00355]], "normals_b": [[0.0, 1.0, 0.0], [0.0, 1.0, 0.0], [0.0, 1.0, 0.0], [0.0, 1.0, 0.0], [0.0, 1.0, 0.0], [0.0, 1.0, 0.0], [0.0, 1.0, 0.0], [0.0, 1.0, 0.0], [0.0, 1.0, 0.0], [0.0, 1.0, 0.0], [0.0, 1.0, 0.0]], "edge_radius": 0.0018, "inset": 0.00355}}
```

### `package.envelope_clearance`

Clearance of a swept wheel envelope against obstacle meshes per motion state: worst state, closest component and location.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `centre` | vec3 | required |  |  |
| `radius` | number | required | [0.05, 2.0] |  |
| `width` | number | required | [0.02, 1.0] |  |
| `rim_radius` | number | required | [0.02, 1.0] |  |
| `side` | enum | required | [1, -1] |  |
| `obstacles` | list | required |  | list of meshes (results of earlier steps) |
| `min_clearance` | number | 0.01 | [0.0, 0.2] |  |
| `steer_lock_deg` | number | 0.0 | [0.0, 70.0] |  |
| `bump_m` | number | 0.0 | [0.0, 0.5] |  |
| `rebound_m` | number | 0.0 | [0.0, 0.5] |  |
| `kingpin` | any | null |  |  |

Returns: any: {states: [...], worst, min_clearance_m, required_m, all_ok, limits}

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_PARAM` (an obstacle is not a mesh)

```json
{"op": "package.envelope_clearance", "setup": [{"id": "arch", "op": "radial.revolve", "args": {"profile": [[0.42, -0.2], [0.42, 0.2]], "segments": 64, "origin": [0.0, 0.8, 0.33], "axis": [0.0, 1.0, 0.0], "tag": "arch"}}], "args": {"centre": [0.0, 0.8, 0.33], "radius": 0.33, "width": 0.25, "rim_radius": 0.25, "side": 1, "steer_lock_deg": 30.0, "bump_m": 0.05, "rebound_m": 0.06, "kingpin": {"inclination_deg": 12.0, "caster_deg": 6.5, "scrub_radius_m": 0.012}, "obstacles": ["$arch"], "min_clearance": 0.01}}
```

### `validate.mesh`

Full validation report for a mesh: topology, polygon quality, dihedral (sharp edges off declared creases), curvature noise and self-intersections.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `mesh` | mesh | required |  |  |
| `threshold_deg` | number | 8.0 | [1, 45] |  |
| `check_self_intersections` | boolean | true |  |  |

Returns: object: report dict; 'passed' is true when there are no non-manifold edges, needles, degenerate faces, inconsistent windings or self-intersections

Failure modes: `E_PARAM` (an argument violates the parameter contract)

```json
{"op": "validate.mesh", "setup": [{"id": "g", "op": "cage.from_rows", "args": {"rows": [[[0.0, 0.0, 0.0], [0.5, 0.0, 0.0], [1.0, 0.0, 0.0]], [[0.0, 0.5, 0.0], [0.5, 0.5, 0.05], [1.0, 0.5, 0.0]], [[0.0, 1.0, 0.0], [0.5, 1.0, 0.0], [1.0, 1.0, 0.0]]], "row_names": ["r0", "r1", "r2"], "tag": "demo"}}, {"id": "s", "op": "subd.evaluate", "args": {"mesh": "$g", "levels": 2}}], "args": {"mesh": "$s", "threshold_deg": 8.0, "check_self_intersections": true}}
```

### `validate.sections`

Slice a mesh with planes and count curvature sign changes (inflections) along each slice - the curvature-defect measure.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `mesh` | mesh | required |  |  |
| `normal` | vec3 | required |  |  |
| `offsets` | list | required |  |  |
| `step` | number | 0.01 | [0.001, 0.2] |  |
| `k_min` | number | 0.15 | [0, ] | curvature (1/m) below which the sign is ignored |

Returns: object: {sections: [{offset, length_m, inflections, k_range}]}

Failure modes: `E_PARAM` (an argument violates the parameter contract)

```json
{"op": "validate.sections", "setup": [{"id": "g", "op": "cage.from_rows", "args": {"rows": [[[0.0, 0.0, 0.0], [0.5, 0.0, 0.0], [1.0, 0.0, 0.0]], [[0.0, 0.5, 0.0], [0.5, 0.5, 0.05], [1.0, 0.5, 0.0]], [[0.0, 1.0, 0.0], [0.5, 1.0, 0.0], [1.0, 1.0, 0.0]]], "row_names": ["r0", "r1", "r2"], "tag": "demo"}}, {"id": "s", "op": "subd.evaluate", "args": {"mesh": "$g", "levels": 2}}], "args": {"mesh": "$s", "normal": [1, 0, 0], "offsets": [0.25, 0.5], "step": 0.02}}
```

## Lane M

### `material.library_validate`

Validate a list of materials: every entry, unique names, and a per-library summary (counts of errors / warnings).

| param | type | default | range / values | description |
|---|---|---|---|---|
| `materials` | list | required |  |  |

Returns: object: {valid, count, invalid: [names], duplicate_names, results: [...]}

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_SCHEMA` (an entry lacks required fields)

```json
{"op": "material.library_validate", "args": {"materials": [{"name": "car_paint_red", "base_color": "#8c0a08", "metallic": 0.0, "roughness": 0.35, "clearcoat": 1.0, "clearcoat_roughness": 0.03, "category": "paint"}, {"name": "brushed_aluminium", "base_color": [0.91, 0.92, 0.92], "metallic": 1.0, "roughness": 0.3, "category": "metal", "textures": {"normal": "textures/brushed_n.png", "orm": "textures/brushed_orm.png"}}, {"name": "asphalt_wet", "base_color": "#3a3a3a", "metallic": 0.0, "roughness": 0.15, "category": "ground", "textures": {"base_color": "textures/asphalt_bc.png", "orm": "textures/asphalt_orm.png", "normal": "textures/asphalt_n.png"}, "texel_density_px_per_m": 512}, {"name": "headlamp_lens", "base_color": [1.0, 1.0, 1.0], "metallic": 0.0, "roughness": 0.02, "opacity": 0.15, "alpha_mode": "blend", "category": "glass"}]}}
```

### `material.normal_detail`

Compose two OpenGL tangent-space maps with reoriented normal mapping.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `base` | object | required |  |  |
| `detail` | object | required |  |  |

Returns: object: {raster,orientation}

Validation: flat detail preserves base direction; result is normalized

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_WORLD` (graphics input violates a nested data contract); `E_BUDGET` (work exceeds the reference resource bounds)

```json
{"op": "material.normal_detail", "setup": [], "args": {"base": {"schema": "aaa-foundry/texture-raster/1", "width": 2, "height": 2, "channels": 3, "encoding": "data", "data": [0.5, 0.5, 1, 0.5, 0.5, 1, 0.5, 0.5, 1, 0.5, 0.5, 1]}, "detail": {"schema": "aaa-foundry/texture-raster/1", "width": 2, "height": 2, "channels": 3, "encoding": "data", "data": [0.5, 0.5, 1, 0.5, 0.5, 1, 0.5, 0.5, 1, 0.5, 0.5, 1]}}}
```

### `material.pbr_contract`

Normalize a reusable linear-light PBR surface and report backend feature availability.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {material,dielectric_f0,normal_convention,compatibility}

Validation: color arrays are linear and hex is sRGB; unavailable features are reported explicitly

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_WORLD` (graphics input violates a nested data contract); `E_BUDGET` (work exceeds the reference resource bounds)

```json
{"op": "material.pbr_contract", "setup": [], "args": {"spec": {"id": "coated", "base_color": "#86583d", "roughness": 0.42, "clearcoat": 0.6}}}
```

### `material.pbr_gltf`

Export the common PBR material and texture assignments as a validated glTF material library.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |
| `manifest` | object | required |  |  |
| `asset` | object | null |  |  |

Returns: object: {gltf,validation,limitations}

Validation: valid embedded image references; retain explicit limitations and source provenance

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_WORLD` (graphics input violates a nested data contract); `E_BUDGET` (work exceeds the reference resource bounds)

```json
{"op": "material.pbr_gltf", "setup": [{"id": "maps", "op": "material.texture_manifest", "args": {"spec": {"textures": {"orm": {"raster": {"schema": "aaa-foundry/texture-raster/1", "width": 2, "height": 2, "channels": 3, "encoding": "data", "data": [0.5, 0.5, 1, 0.5, 0.5, 1, 0.5, 0.5, 1, 0.5, 0.5, 1]}, "provenance": {"source": "foundry:example", "license": "repository license", "type": "procedural"}}}}}}], "args": {"spec": {"id": "coated", "base_color": "#86583d", "roughness": 0.42, "clearcoat": 0.6, "textures": {"orm": "orm"}}, "manifest": "$maps"}}
```

### `material.surface_maps`

Derive roughness, color variation, scratches, dirt and wear from an authored height signal.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `heightmap` | object | required |  |  |
| `spec` | object | required |  |  |
| `geometry` | object | null |  |  |

Returns: object: {maps,geometry_assisted}

Validation: pack ORM in R/G/B order; label approximate cavity when no geometry input exists

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_WORLD` (graphics input violates a nested data contract); `E_BUDGET` (work exceeds the reference resource bounds)

```json
{"op": "material.surface_maps", "setup": [], "args": {"heightmap": {"schema": "aaa-foundry/texture-raster/1", "width": 4, "height": 4, "encoding": "data", "channels": 1, "data": [0, 0.3, 0.7, 1, 0, 0.3, 0.7, 1, 0, 0.3, 0.7, 1, 0, 0.3, 0.7, 1]}, "spec": {"roughness": 0.67, "exposed_metal": 0.5}}}
```

### `material.surface_preset`

Generate a bounded material swatch and its authored texture maps from a reusable preset.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {material,maps,provenance,quality}

Validation: all results are labeled reference swatches

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_WORLD` (graphics input violates a nested data contract); `E_BUDGET` (work exceeds the reference resource bounds)

```json
{"op": "material.surface_preset", "setup": [], "args": {"spec": {"preset": "fabric", "size": 8, "seed": 7}}}
```

### `material.texel_density`

Measure UV-space area coverage relative to metric triangle area.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {texels_per_m,world_area_m2,uv_area,degenerate_faces}

Validation: metric dimensions; exclude zero-area faces and report their count

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_WORLD` (graphics input violates a nested data contract); `E_BUDGET` (work exceeds the reference resource bounds)

```json
{"op": "material.texel_density", "setup": [], "args": {"spec": {"positions": [[0, 0, 0], [2, 0, 0], [0, 2, 0]], "uv": [[0, 0], [1, 0], [0, 1]], "triangles": [[0, 1, 2]], "texture_size": [64, 64]}}}
```

### `material.texture_atlas`

Bake aligned texture tiles into a UV atlas with edge-dilated padding.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `tiles` | list | required |  |  |
| `spec` | object | required |  |  |

Returns: object: {raster,regions,padding_px}

Validation: bake actual pixels into atlas; record UV bounds in bottom-left convention

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_WORLD` (graphics input violates a nested data contract); `E_BUDGET` (work exceeds the reference resource bounds)

```json
{"op": "material.texture_atlas", "setup": [], "args": {"tiles": [{"id": "strip", "texture": {"schema": "aaa-foundry/texture-raster/1", "width": 2, "height": 2, "channels": 1, "encoding": "data", "data": [0, 0.3, 0.7, 1]}}], "spec": {"tile_px": 8}}}
```

### `material.texture_combine`

Pack scalar channels or blend aligned textures in linear space with a mask.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `sources` | list | required |  |  |
| `spec` | object | required |  |  |

Returns: object: {raster}

Validation: keep channel order; preserve mask semantics

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_WORLD` (graphics input violates a nested data contract); `E_BUDGET` (work exceeds the reference resource bounds)

```json
{"op": "material.texture_combine", "setup": [], "args": {"sources": [{"schema": "aaa-foundry/texture-raster/1", "width": 2, "height": 2, "channels": 1, "encoding": "data", "data": [0, 0.3, 0.7, 1]}, {"schema": "aaa-foundry/texture-raster/1", "width": 2, "height": 2, "channels": 1, "encoding": "data", "data": [0, 0.3, 0.7, 1]}, {"schema": "aaa-foundry/texture-raster/1", "width": 2, "height": 2, "channels": 1, "encoding": "data", "data": [0, 0.3, 0.7, 1]}], "spec": {"action": "pack"}}}
```

### `material.texture_compress`

Compress an authored texture with an optional local Khronos toktx executable.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {status,encoding,uri?,bytes?}

Validation: returns explicit unavailable status if toktx is absent; never installs a compressor

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_WORLD` (graphics input violates a nested data contract); `E_BUDGET` (work exceeds the reference resource bounds)

```json
{"op": "material.texture_compress", "setup": [], "args": {"spec": {"texture": {"schema": "aaa-foundry/texture-raster/1", "width": 2, "height": 2, "channels": 3, "encoding": "data", "data": [0.5, 0.5, 1, 0.5, 0.5, 1, 0.5, 0.5, 1, 0.5, 0.5, 1]}, "inspect": true}}}
```

### `material.texture_manifest`

Encode validated rasters as embedded PNG assets and roll up estimated texture memory.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {schema,textures,estimated_decoded_bytes,compression_tools}

Validation: record raw PNG SHA-256 and provenance; color-space labels follow usage; optional compressors are detected locally

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_WORLD` (graphics input violates a nested data contract); `E_BUDGET` (work exceeds the reference resource bounds)

```json
{"op": "material.texture_manifest", "setup": [], "args": {"spec": {"textures": {"orm": {"raster": {"schema": "aaa-foundry/texture-raster/1", "width": 2, "height": 2, "channels": 3, "encoding": "data", "data": [0.5, 0.5, 1, 0.5, 0.5, 1, 0.5, 0.5, 1, 0.5, 0.5, 1]}, "provenance": {"source": "foundry:example", "license": "repository license", "type": "procedural"}}}}}}
```

### `material.texture_pattern`

Synthesize seeded tileable value noise, fBm, Voronoi or periodic surface patterns.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {raster,periodic,pattern,seed}

Validation: continuous periodic sampler; samples in [0,1]

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_WORLD` (graphics input violates a nested data contract); `E_BUDGET` (work exceeds the reference resource bounds)

```json
{"op": "material.texture_pattern", "setup": [], "args": {"spec": {"pattern": "voronoi", "width": 16, "height": 16, "seed": 13}}}
```

### `material.texture_process`

Convert color spaces, area-resize, build mips or derive tangent normals with periodic derivatives.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `texture` | object | required |  |  |
| `spec` | object | required |  |  |

Returns: object: {raster,mips,normal_orientation?}

Validation: filter sRGB in linear space; preserve data channels and renormalize normal mip samples

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_WORLD` (graphics input violates a nested data contract); `E_BUDGET` (work exceeds the reference resource bounds)

```json
{"op": "material.texture_process", "setup": [], "args": {"texture": {"schema": "aaa-foundry/texture-raster/1", "width": 2, "height": 2, "channels": 1, "encoding": "data", "data": [0, 0.3, 0.7, 1]}, "spec": {"action": "normal"}}}
```

### `material.to_gltf`

Export validated Foundry PBR materials as glTF 2.0 materials: metallic-roughness factors, base colour / ORM / normal / emissive texture references (ORM packing maps directly to glTF occlusion + metallicRoughness), alpha modes and cutoff, and KHR_materials_clearcoat / emissive_strength / specular extensions where needed.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `materials` | list | required |  |  |
| `path` | string | null |  | optional .gltf file to write |

Returns: object: {gltf, extensions_used, warnings, path?}

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_MATERIAL` (a material fails material.validate)

```json
{"op": "material.to_gltf", "args": {"materials": [{"name": "car_paint_red", "base_color": "#8c0a08", "metallic": 0.0, "roughness": 0.35, "clearcoat": 1.0, "clearcoat_roughness": 0.03, "category": "paint"}, {"name": "brushed_aluminium", "base_color": [0.91, 0.92, 0.92], "metallic": 1.0, "roughness": 0.3, "category": "metal", "textures": {"normal": "textures/brushed_n.png", "orm": "textures/brushed_orm.png"}}, {"name": "asphalt_wet", "base_color": "#3a3a3a", "metallic": 0.0, "roughness": 0.15, "category": "ground", "textures": {"base_color": "textures/asphalt_bc.png", "orm": "textures/asphalt_orm.png", "normal": "textures/asphalt_n.png"}, "texel_density_px_per_m": 512}, {"name": "headlamp_lens", "base_color": [1.0, 1.0, 1.0], "metallic": 0.0, "roughness": 0.02, "opacity": 0.15, "alpha_mode": "blend", "category": "glass"}]}}
```

### `material.to_threejs`

Export a validated material as Three.js MeshPhysicalMaterial constructor parameters (JSON); texture paths become map / normalMap / aoMap+roughnessMap+metalnessMap (ORM).

| param | type | default | range / values | description |
|---|---|---|---|---|
| `material` | object | required |  |  |

Returns: object: {type: 'MeshPhysicalMaterial', params: {...}, textures: {threejs_slot: {path, colorSpace, channel?}}}

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INVALID` (the material fails material.validate)

```json
{"op": "material.to_threejs", "args": {"material": {"name": "asphalt_wet", "base_color": "#3a3a3a", "metallic": 0.0, "roughness": 0.15, "category": "ground", "textures": {"base_color": "textures/asphalt_bc.png", "orm": "textures/asphalt_orm.png", "normal": "textures/asphalt_n.png"}, "texel_density_px_per_m": 512}}}
```

### `material.to_unreal`

Export a validated material as an Unreal Engine material-instance parameter set (scalar / vector / texture parameters for a metallic-roughness master material with packed ORM).

| param | type | default | range / values | description |
|---|---|---|---|---|
| `material` | object | required |  |  |
| `parent` | string | "/Game/Foundry/Materials/M_FoundryMaster" |  |  |

Returns: object: {asset_name, parent, scalar, vector, texture, blend_mode}

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INVALID` (the material fails material.validate)

```json
{"op": "material.to_unreal", "args": {"material": {"name": "brushed_aluminium", "base_color": [0.91, 0.92, 0.92], "metallic": 1.0, "roughness": 0.3, "category": "metal", "textures": {"normal": "textures/brushed_n.png", "orm": "textures/brushed_orm.png"}}}}
```

### `material.validate`

Validate a PBR metallic-roughness material definition: schema, value ranges, physically plausible albedo / metal reflectance, alpha mode consistency, texture slots; returns the normalized (linear, defaults filled) definition.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `material` | object | required |  | material definition (see foundry/production/materials.py SCHEMA) |

Returns: object: {name, valid, errors: [{code, message, hint}], warnings: [...], normalized}

Validation: errors make valid false; warnings never do

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_SCHEMA` (required field missing or unknown field)

```json
{"op": "material.validate", "args": {"material": {"name": "car_paint_red", "base_color": "#8c0a08", "metallic": 0.0, "roughness": 0.35, "clearcoat": 1.0, "clearcoat_roughness": 0.03, "category": "paint"}}}
```

### `stage7.materials`

Validate character-specific PBR regions and physical detail scale.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {regions,scope}

Validation: renderer limitations carried from the shared material contract

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "stage7.materials", "args": {"spec": {"regions": [{"id": "skin", "kind": "skin", "texture_period_m": 0.081}, {"id": "vest", "kind": "fabric", "texture_period_m": 0.15, "parameters": {"base_color": "#335b61"}}]}}}
```

## Lane Q

### `graphics.backend_mapping`

Produce engine bindings and explicit fallback diagnostics from shared graphics inputs.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {backend,mappings,features,post}

Validation: preserve parameters and identify unsupported rendering methods

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_WORLD` (graphics input violates a nested data contract); `E_BUDGET` (work exceeds the reference resource bounds)

```json
{"op": "graphics.backend_mapping", "setup": [], "args": {"spec": {"backend": "three_webgl", "post": {"ambient_occlusion": "screen"}}}}
```

### `graphics.lighting_spec`

Validate lights, environment, shadow budgets and reflection-probe influence volumes.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {schema,lights,environment,probes,exposure_ev,shadow_distance_m,limitations}

Validation: spot and directional orientations are metric Z-up; capability boundaries remain explicit

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_WORLD` (graphics input violates a nested data contract); `E_BUDGET` (work exceeds the reference resource bounds)

```json
{"op": "graphics.lighting_spec", "setup": [], "args": {"spec": {"lights": [{"id": "sun", "type": "directional", "temperature_k": 5200, "shadow": {"enabled": true}}], "environment": {"texture": "sky"}, "probes": [{"id": "shop", "asset": "interior", "position": [2, 1, 1]}]}}}
```

### `graphics.quality_budget`

Apply low, medium, high, ultra or custom budgets and report observations separately from estimates.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {schema,profile,budgets,violations,observations,adaptive}

Validation: measure frame time only from supplied samples; texture bytes remain estimates

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_WORLD` (graphics input violates a nested data contract); `E_BUDGET` (work exceeds the reference resource bounds)

```json
{"op": "graphics.quality_budget", "setup": [], "args": {"spec": {"profile": "low", "counters": {"shadow_lights": 2}}}}
```

### `graphics.reflection_select`

Pick the highest-priority containing HDR probe or the scene environment.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `lighting` | object | required |  |  |
| `query` | object | required |  |  |

Returns: object: {asset,probe,distance_m}

Validation: cross-engine deterministic tie break

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_WORLD` (graphics input violates a nested data contract); `E_BUDGET` (work exceeds the reference resource bounds)

```json
{"op": "graphics.reflection_select", "setup": [{"id": "light", "op": "graphics.lighting_spec", "args": {"spec": {"lights": [{"id": "sun", "type": "directional", "temperature_k": 5200, "shadow": {"enabled": true}}], "environment": {"texture": "sky"}, "probes": [{"id": "shop", "asset": "interior", "position": [2, 1, 1]}]}}}], "args": {"lighting": "$light", "query": {"position": [3, 2, 1]}}}
```

### `graphics.streaming_policy`

Normalize asynchronous chunk-asset scheduler limits and retry policy.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {schema,concurrency,retries,cache_entries}

Validation: retry count excludes the first attempt; cache bounds apply to unowned assets

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_WORLD` (graphics input violates a nested data contract); `E_BUDGET` (work exceeds the reference resource bounds)

```json
{"op": "graphics.streaming_policy", "setup": [], "args": {"spec": {"concurrency": 2, "retries": 1, "cache_entries": 1}}}
```

### `graphics.weather_step`

Advance a bounded weather state and derive approximate sky, sun, fog and material wetness.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `state` | object | required |  |  |
| `target` | object | required |  |  |
| `dt_s` | number | required | [0, 86400] |  |

Returns: object: {schema,hour,rain,cloud,wetness,wind_mps,daylight,sun_direction,sky_linear,fog_linear,visibility_m,environment_intensity}

Validation: exponential weather blending and drying; portable deterministic model with metric up axis

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_WORLD` (graphics input violates a nested data contract); `E_BUDGET` (work exceeds the reference resource bounds)

```json
{"op": "graphics.weather_step", "setup": [], "args": {"state": {"hour": 16, "rain": 0.15}, "target": {"rain": 0.75}, "dt_s": 3}}
```

### `graphics.wet_surface`

Apply weather wetness to material roughness, clearcoat and dielectric darkening.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `material` | object | required |  |  |
| `weather` | object | required |  |  |

Returns: object: {roughness_multiplier,clearcoat,base_color_multiplier,wetness}

Validation: dry state preserves base parameters; use wet response per material

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_WORLD` (graphics input violates a nested data contract); `E_BUDGET` (work exceeds the reference resource bounds)

```json
{"op": "graphics.wet_surface", "setup": [], "args": {"material": {"id": "coated", "base_color": "#86583d", "roughness": 0.42, "clearcoat": 0.6}, "weather": {"wetness": 0.7}}}
```

## Lane R

### `character.assemble`

Modular character assembly: validate interchangeable components / equipment (unique ids and slots, sockets and joints exist, requirements and slot conflicts) and compute rigid attachment transforms at a pose.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `character` | object | required |  | character from character.build_skeleton |
| `components` | list | required |  | [{id, slot, kind: rigid|skinned, socket? (rigid), joints? (skinned), requires: [ids], conflicts_with: [slots]}] |
| `pose` | object | null |  |  |

Returns: object: {valid, errors, attached: [{id, slot, kind, socket, joint, world: {r, t}, matrix}], slots}

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_SLOT` (two components claim one slot); `E_SOCKET` (a rigid component names an unknown socket)

```json
{"op": "character.assemble", "setup": [{"id": "c", "op": "character.build_skeleton", "args": {}}], "args": {"character": "$c", "components": [{"id": "sword", "slot": "main_hand", "kind": "rigid", "socket": "grip_R"}, {"id": "shield", "slot": "off_hand", "kind": "rigid", "socket": "grip_L"}, {"id": "scabbard", "slot": "back", "kind": "rigid", "socket": "back", "requires": ["sword"]}, {"id": "jacket", "slot": "torso", "kind": "skinned", "joints": ["spine", "chest", "upperarm_L", "upperarm_R"]}]}}
```

### `character.build_mesh`

Labelled prototype mannequin mesh for a character: tapered (elliptical for the torso) tubes per bone with caps, normals, UVs and smooth two-joint skin weights across every joint (an engineering fixture, not a production model).

| param | type | default | range / values | description |
|---|---|---|---|---|
| `character` | object | required |  | character from character.build_skeleton |
| `sides` | integer | 10 | [4, 32] |  |
| `rings` | integer | 5 | [3, 16] |  |

Returns: object: {positions, normals, uvs, joints, weights, indices, parts: {joint: [start, end]}, label}

Validation: weights pass rig.skin_weights_validate

Failure modes: `E_PARAM` (an argument violates the parameter contract)

```json
{"op": "character.build_mesh", "setup": [{"id": "c", "op": "character.build_skeleton", "args": {}}], "args": {"character": "$c", "sides": 8, "rings": 4}}
```

### `character.build_skeleton`

Character construction from a proportion spec: humanoid skeleton (22 joints, world-aligned rest frames, T or A rest pose, joint constraints), standardized landmarks, equipment sockets, collision capsule and per-bone hurtboxes, dimensions and conventions.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | {} |  | {height_m, proportions: {hip_height, head, neck, shoulder_width, hip_width, upper_arm, forearm, hand, thigh, shin, foot} (fractions of height), rest_pose: T|A, a_pose_deg, build, prefix, side_style: _L|.L|Left, name} |

Returns: object: {schema: aaa-foundry/character/1, skeleton, landmarks, sockets, collision: {capsule, hurtboxes}, dimensions, rest_pose, conventions}

Validation: skeleton passes rig.validate_skeleton with mirrored pairs; landmarks lie on the joints they name

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_PROPORTION` (a proportion is outside its humanoid range or bones do not fit); `E_PARAM` (rest_pose or side_style unknown)

```json
{"op": "character.build_skeleton", "args": {"spec": {"name": "short_a_pose", "height_m": 1.55, "rest_pose": "A", "a_pose_deg": 40, "build": 1.3, "prefix": "mixamorig:", "side_style": "Left", "proportions": {"hip_height": 0.48, "head": 0.15, "shoulder_width": 0.26, "thigh": 0.22, "shin": 0.215}}}}
```

### `rig.apply_constraints`

Clamp a pose to the skeleton's joint constraints (hinge: rotation about one axis within [min, max]; ball: swing cone and twist limits about the bone axis) and report violations in degrees.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `skeleton` | object | required |  | skeleton {name, up: z|y, handedness: right, joints: [{name, parent, head, tail, rest_rotation?, constraint?}]} |
| `pose` | object | null |  | {joint: {r: [x,y,z,w] local absolute, t: [x,y,z] local}}; missing joints keep rest |

Returns: object: {pose, violations: {joint: degrees}, constrained_joints}

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_CONSTRAINT` (unknown constraint type)

```json
{"op": "rig.apply_constraints", "setup": [{"id": "c", "op": "character.build_skeleton", "args": {}}], "args": {"skeleton": "$c.skeleton", "pose": {"shin_L": {"r": [-0.5, 0.0, 0.0, 0.8660254]}, "forearm_L": {"r": [0.3826834, 0.0, 0.0, 0.9238795]}}}}
```

### `rig.forward_kinematics`

Hierarchical pose evaluation (forward kinematics): local absolute joint rotations / translations -> global joint transforms, head / tail positions and equipment-socket transforms.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `skeleton` | object | required |  | skeleton {name, up: z|y, handedness: right, joints: [{name, parent, head, tail, rest_rotation?, constraint?}]} |
| `pose` | object | null |  | {joint: {r: [x,y,z,w] local absolute, t: [x,y,z] local}}; missing joints keep rest |
| `sockets` | list | [] |  | [{name, joint, offset, rotation}] (local to the joint) |

Returns: object: {joints: {name: {r, t, head, tail}}, sockets: {name: {r, t, matrix}}}

Validation: rest pose reproduces rest heads / tails; child heads stay at constant distance from parent heads

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_POSE` (a pose entry is malformed); `E_JOINT` (a socket names an unknown joint)

```json
{"op": "rig.forward_kinematics", "setup": [{"id": "c", "op": "character.build_skeleton", "args": {}}], "args": {"skeleton": "$c.skeleton", "pose": {"forearm_L": {"r": [0.0, 0.0, -0.7071068, 0.7071068]}}, "sockets": "$c.sockets"}}
```

### `rig.normalize_weights`

Repair skin weights: drop invalid / negative / tiny influences, merge duplicates, keep the strongest max_influences, renormalise to 1, assign the nearest bone to vertices with no influence; output padded fixed-width lists.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `skeleton` | object | required |  | skeleton {name, up: z|y, handedness: right, joints: [{name, parent, head, tail, rest_rotation?, constraint?}]} |
| `mesh` | object | required |  |  |
| `max_influences` | integer | 4 | [1, 8] |  |
| `prune_below` | number | 0.0001 | [0.0, 0.5] |  |

Returns: object: {joints, weights, repaired_vertices, pruned_influences, report}

Validation: output passes rig.skin_weights_validate

Failure modes: `E_PARAM` (an argument violates the parameter contract)

```json
{"op": "rig.normalize_weights", "setup": [{"id": "c", "op": "character.build_skeleton", "args": {}}], "args": {"skeleton": "$c.skeleton", "mesh": {"positions": [[0.5, 0, 1.45], [0.1, 0, 0.7]], "joints": [[8, 9, 9], [15, 99]], "weights": [[0.6, 0.3, 0.3], [-1.0, 0.5]]}}}
```

### `rig.rest_matrices`

Rest-pose evaluation of a skeleton: local and global rest transforms, column-major 4x4 rest matrices and inverse bind matrices (with the IBM * global = identity residual), topological order, bone lengths.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `skeleton` | object | required |  | skeleton {name, up: z|y, handedness: right, joints: [{name, parent, head, tail, rest_rotation?, constraint?}]} |

Returns: object: {order, joints: [{name, parent, local: {r, t}, global_matrix, inverse_bind_matrix, length}], max_ibm_residual}

Validation: inverse_bind_matrix * global_matrix = identity within 1e-9

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_SKELETON` (the skeleton fails rig.validate_skeleton); `E_COORDINATES` (unsupported up axis or left-handed frame)

```json
{"op": "rig.rest_matrices", "setup": [{"id": "c", "op": "character.build_skeleton", "args": {}}], "args": {"skeleton": "$c.skeleton"}}
```

### `rig.retarget_map`

Build a joint-name retargeting map from a source skeleton to a target skeleton (canonical names, side suffixes and common aliases); reports unmapped required joints instead of guessing.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `source` | object | required |  |  |
| `target` | object | required |  |  |
| `required` | list | ["hips", "spine", "head", "upperarm", "forearm", "hand", "thigh", "shin", "foot"] |  | canonical joints that must map (sided ones are required on both sides) |

Returns: object: {map: {source: target}, unmapped_source, unmapped_target, missing_required, complete}

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_SCHEMA` (a skeleton has no joints)

```json
{"op": "rig.retarget_map", "args": {"source": {"name": "humanoid", "up": "z", "joints": [{"name": "mixamorig:root", "parent": null, "head": [0, 0, 0], "tail": [0, 0, 0.1]}, {"name": "mixamorig:hips", "parent": "mixamorig:root", "head": [0, 0, 0.95], "tail": [0, 0, 1.05]}, {"name": "mixamorig:spine", "parent": "mixamorig:hips", "head": [0, 0, 1.05], "tail": [0, 0, 1.25]}, {"name": "mixamorig:chest", "parent": "mixamorig:spine", "head": [0, 0, 1.25], "tail": [0, 0, 1.45]}, {"name": "mixamorig:neck", "parent": "mixamorig:chest", "head": [0, 0, 1.45], "tail": [0, 0, 1.55]}, {"name": "mixamorig:head", "parent": "mixamorig:neck", "head": [0, 0, 1.55], "tail": [0, 0, 1.75]}, {"name": "mixamorig:upperarmLeft", "parent": "mixamorig:chest", "head": [0.18, 0, 1.42], "tail": [0.45, 0, 1.42]}, {"name": "mixamorig:forearmLeft", "parent": "mixamorig:upperarmLeft", "head": [0.45, 0, 1.42], "tail": [0.7, 0, 1.42]}, {"name": "mixamorig:handLeft", "parent": "mixamorig:forearmLeft", "head": [0.7, 0, 1.42], "tail": [0.8, 0, 1.42]}, {"name": "mixamorig:thighLeft", "parent": "mixamorig:hips", "head": [0.1, 0, 0.95], "tail": [0.1, 0, 0.52]}, {"name": "mixamorig:shinLeft", "parent": "mixamorig:thighLeft", "head": [0.1, 0, 0.52], "tail": [0.1, 0, 0.09]}, {"name": "mixamorig:footLeft", "parent": "mixamorig:shinLeft", "head": [0.1, 0, 0.09], "tail": [0.1, 0.14, 0.02]}, {"name": "mixamorig:toeLeft", "parent": "mixamorig:footLeft", "head": [0.1, 0.14, 0.02], "tail": [0.1, 0.2, 0.02]}, {"name": "mixamorig:upperarmRight", "parent": "mixamorig:chest", "head": [-0.18, 0, 1.42], "tail": [-0.45, 0, 1.42]}, {"name": "mixamorig:forearmRight", "parent": "mixamorig:upperarmRight", "head": [-0.45, 0, 1.42], "tail": [-0.7, 0, 1.42]}, {"name": "mixamorig:handRight", "parent": "mixamorig:forearmRight", "head": [-0.7, 0, 1.42], "tail": [-0.8, 0, 1.42]}, {"name": "mixamorig:thighRight", "parent": "mixamorig:hips", "head": [-0.1, 0, 0.95], "tail": [-0.1, 0, 0.52]}, {"name": "mixamorig:shinRight", "parent": "mixamorig:thighRight", "head": [-0.1, 0, 0.52], "tail": [-0.1, 0, 0.09]}, {"name": "mixamorig:footRight", "parent": "mixamorig:shinRight", "head": [-0.1, 0, 0.09], "tail": [-0.1, 0.14, 0.02]}, {"name": "mixamorig:toeRight", "parent": "mixamorig:footRight", "head": [-0.1, 0.14, 0.02], "tail": [-0.1, 0.2, 0.02]}]}, "target": {"name": "humanoid", "up": "z", "joints": [{"name": "root", "parent": null, "head": [0, 0, 0], "tail": [0, 0, 0.1]}, {"name": "hips", "parent": "root", "head": [0, 0, 0.95], "tail": [0, 0, 1.05]}, {"name": "spine", "parent": "hips", "head": [0, 0, 1.05], "tail": [0, 0, 1.25]}, {"name": "chest", "parent": "spine", "head": [0, 0, 1.25], "tail": [0, 0, 1.45]}, {"name": "neck", "parent": "chest", "head": [0, 0, 1.45], "tail": [0, 0, 1.55]}, {"name": "head", "parent": "neck", "head": [0, 0, 1.55], "tail": [0, 0, 1.75]}, {"name": "upperarm_L", "parent": "chest", "head": [0.18, 0, 1.42], "tail": [0.45, 0, 1.42]}, {"name": "forearm_L", "parent": "upperarm_L", "head": [0.45, 0, 1.42], "tail": [0.7, 0, 1.42]}, {"name": "hand_L", "parent": "forearm_L", "head": [0.7, 0, 1.42], "tail": [0.8, 0, 1.42]}, {"name": "thigh_L", "parent": "hips", "head": [0.1, 0, 0.95], "tail": [0.1, 0, 0.52]}, {"name": "shin_L", "parent": "thigh_L", "head": [0.1, 0, 0.52], "tail": [0.1, 0, 0.09]}, {"name": "foot_L", "parent": "shin_L", "head": [0.1, 0, 0.09], "tail": [0.1, 0.14, 0.02]}, {"name": "toe_L", "parent": "foot_L", "head": [0.1, 0.14, 0.02], "tail": [0.1, 0.2, 0.02]}, {"name": "upperarm_R", "parent": "chest", "head": [-0.18, 0, 1.42], "tail": [-0.45, 0, 1.42]}, {"name": "forearm_R", "parent": "upperarm_R", "head": [-0.45, 0, 1.42], "tail": [-0.7, 0, 1.42]}, {"name": "hand_R", "parent": "forearm_R", "head": [-0.7, 0, 1.42], "tail": [-0.8, 0, 1.42]}, {"name": "thigh_R", "parent": "hips", "head": [-0.1, 0, 0.95], "tail": [-0.1, 0, 0.52]}, {"name": "shin_R", "parent": "thigh_R", "head": [-0.1, 0, 0.52], "tail": [-0.1, 0, 0.09]}, {"name": "foot_R", "parent": "shin_R", "head": [-0.1, 0, 0.09], "tail": [-0.1, 0.14, 0.02]}, {"name": "toe_R", "parent": "foot_R", "head": [-0.1, 0.14, 0.02], "tail": [-0.1, 0.2, 0.02]}]}}}
```

### `rig.skin_mesh`

Linear blend skinning: deform mesh vertices (and normals) by a pose using S_j = G_j * inverse(G_rest_j); returns deformed positions and displacement statistics.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `skeleton` | object | required |  | skeleton {name, up: z|y, handedness: right, joints: [{name, parent, head, tail, rest_rotation?, constraint?}]} |
| `mesh` | object | required |  | {positions, normals?, joints, weights} in skeleton space (rest pose) |
| `pose` | object | null |  | {joint: {r: [x,y,z,w] local absolute, t: [x,y,z] local}}; missing joints keep rest |
| `validate` | boolean | true |  |  |

Returns: object: {positions, normals, max_displacement_m, moved_vertices}

Validation: rest pose leaves vertices unchanged; a vertex weighted 1.0 to a joint moves rigidly with it

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_WEIGHTS` (weights fail rig.skin_weights_validate)

```json
{"op": "rig.skin_mesh", "setup": [{"id": "c", "op": "character.build_skeleton", "args": {}}, {"id": "m", "op": "character.build_mesh", "args": {"character": "$c", "sides": 8, "rings": 4}}], "args": {"skeleton": "$c.skeleton", "mesh": "$m", "pose": {"forearm_L": {"r": [0.0, 0.0, -0.7071068, 0.7071068]}}}}
```

### `rig.skin_weights_validate`

Detect invalid skin influences: count mismatches, out-of-range joint indices, negative / non-finite / zero / unnormalised weights, too many influences, duplicates, tiny weights, vertices weighted to distant bones, unused joints.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `skeleton` | object | required |  | skeleton {name, up: z|y, handedness: right, joints: [{name, parent, head, tail, rest_rotation?, constraint?}]} |
| `mesh` | object | required |  | {positions, joints: [[j...]], weights: [[w...]]} |
| `max_influences` | integer | 4 | [1, 8] |  |
| `tolerance` | number | 0.001 | [1e-09, 0.1] |  |
| `distant_factor` | number | null |  | warn when a vertex is farther than factor x bone length from an influencing bone |

Returns: object: {valid, errors: [{code, message, hint, count, vertices}], warnings, unused_joints, max_influences_found}

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_SCHEMA` (mesh lists missing)

```json
{"op": "rig.skin_weights_validate", "setup": [{"id": "c", "op": "character.build_skeleton", "args": {}}, {"id": "m", "op": "character.build_mesh", "args": {"character": "$c", "sides": 8, "rings": 4}}], "args": {"skeleton": "$c.skeleton", "mesh": "$m", "distant_factor": 2.0}}
```

### `rig.to_gltf_skin`

Export a validated skeleton as a glTF 2.0 skin: joint node hierarchy (local rest translations, z-up converted to glTF y-up), inverse bind matrices, a skinned mesh with JOINTS_0 / WEIGHTS_0 (a diagnostic bone-box mesh unless a mesh is supplied), optional material, and basic animation channels (translation / rotation / scale, LINEAR or STEP).

| param | type | default | range / values | description |
|---|---|---|---|---|
| `skeleton` | object | required |  |  |
| `animations` | list | [] |  | [{name, channels: [{joint, path: rotation|translation|scale, times: [...], values: [[...]...], interpolation}]}] (rotation values are quaternions [x, y, z, w] in skeleton space) |
| `mesh` | object | null |  | {positions, joints, weights, indices} in skeleton space (default: diagnostic bone boxes) |
| `material` | object | null |  | Foundry material for the mesh |
| `path` | string | null |  |  |

Returns: object: {gltf, joints, vertices, animations, path?}

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_SKELETON` (skeleton fails rig.validate_skeleton); `E_ANIM` (a channel targets an unknown joint, has non-increasing times or mismatched value counts)

```json
{"op": "rig.to_gltf_skin", "args": {"skeleton": {"name": "humanoid", "up": "z", "joints": [{"name": "root", "parent": null, "head": [0, 0, 0], "tail": [0, 0, 0.1]}, {"name": "hips", "parent": "root", "head": [0, 0, 0.95], "tail": [0, 0, 1.05]}, {"name": "spine", "parent": "hips", "head": [0, 0, 1.05], "tail": [0, 0, 1.25]}, {"name": "chest", "parent": "spine", "head": [0, 0, 1.25], "tail": [0, 0, 1.45]}, {"name": "neck", "parent": "chest", "head": [0, 0, 1.45], "tail": [0, 0, 1.55]}, {"name": "head", "parent": "neck", "head": [0, 0, 1.55], "tail": [0, 0, 1.75]}, {"name": "upperarm_L", "parent": "chest", "head": [0.18, 0, 1.42], "tail": [0.45, 0, 1.42]}, {"name": "forearm_L", "parent": "upperarm_L", "head": [0.45, 0, 1.42], "tail": [0.7, 0, 1.42]}, {"name": "hand_L", "parent": "forearm_L", "head": [0.7, 0, 1.42], "tail": [0.8, 0, 1.42]}, {"name": "thigh_L", "parent": "hips", "head": [0.1, 0, 0.95], "tail": [0.1, 0, 0.52]}, {"name": "shin_L", "parent": "thigh_L", "head": [0.1, 0, 0.52], "tail": [0.1, 0, 0.09]}, {"name": "foot_L", "parent": "shin_L", "head": [0.1, 0, 0.09], "tail": [0.1, 0.14, 0.02]}, {"name": "toe_L", "parent": "foot_L", "head": [0.1, 0.14, 0.02], "tail": [0.1, 0.2, 0.02]}, {"name": "upperarm_R", "parent": "chest", "head": [-0.18, 0, 1.42], "tail": [-0.45, 0, 1.42]}, {"name": "forearm_R", "parent": "upperarm_R", "head": [-0.45, 0, 1.42], "tail": [-0.7, 0, 1.42]}, {"name": "hand_R", "parent": "forearm_R", "head": [-0.7, 0, 1.42], "tail": [-0.8, 0, 1.42]}, {"name": "thigh_R", "parent": "hips", "head": [-0.1, 0, 0.95], "tail": [-0.1, 0, 0.52]}, {"name": "shin_R", "parent": "thigh_R", "head": [-0.1, 0, 0.52], "tail": [-0.1, 0, 0.09]}, {"name": "foot_R", "parent": "shin_R", "head": [-0.1, 0, 0.09], "tail": [-0.1, 0.14, 0.02]}, {"name": "toe_R", "parent": "foot_R", "head": [-0.1, 0.14, 0.02], "tail": [-0.1, 0.2, 0.02]}]}, "animations": [{"name": "wave", "channels": [{"joint": "forearm_L", "path": "rotation", "times": [0.0, 0.5, 1.0], "values": [[0, 0, 0, 1], [0, 0.3826834, 0, 0.9238795], [0, 0, 0, 1]]}]}]}}
```

### `rig.validate_skeleton`

Validate a skeleton hierarchy: single root, no cycles, unique names, resolvable parents, non-zero bones, mirrored _L/_R pairs symmetric across x = 0.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `skeleton` | object | required |  | {name, joints: [{name, parent, head, tail}]} (metres, rest pose) |
| `mirror_tolerance` | number | 0.005 | [0.0, 0.1] |  |

Returns: object: {valid, joints, root, max_depth, mirrored_pairs, errors, warnings}

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_SCHEMA` (no joints list)

```json
{"op": "rig.validate_skeleton", "args": {"skeleton": {"name": "humanoid", "up": "z", "joints": [{"name": "root", "parent": null, "head": [0, 0, 0], "tail": [0, 0, 0.1]}, {"name": "hips", "parent": "root", "head": [0, 0, 0.95], "tail": [0, 0, 1.05]}, {"name": "spine", "parent": "hips", "head": [0, 0, 1.05], "tail": [0, 0, 1.25]}, {"name": "chest", "parent": "spine", "head": [0, 0, 1.25], "tail": [0, 0, 1.45]}, {"name": "neck", "parent": "chest", "head": [0, 0, 1.45], "tail": [0, 0, 1.55]}, {"name": "head", "parent": "neck", "head": [0, 0, 1.55], "tail": [0, 0, 1.75]}, {"name": "upperarm_L", "parent": "chest", "head": [0.18, 0, 1.42], "tail": [0.45, 0, 1.42]}, {"name": "forearm_L", "parent": "upperarm_L", "head": [0.45, 0, 1.42], "tail": [0.7, 0, 1.42]}, {"name": "hand_L", "parent": "forearm_L", "head": [0.7, 0, 1.42], "tail": [0.8, 0, 1.42]}, {"name": "thigh_L", "parent": "hips", "head": [0.1, 0, 0.95], "tail": [0.1, 0, 0.52]}, {"name": "shin_L", "parent": "thigh_L", "head": [0.1, 0, 0.52], "tail": [0.1, 0, 0.09]}, {"name": "foot_L", "parent": "shin_L", "head": [0.1, 0, 0.09], "tail": [0.1, 0.14, 0.02]}, {"name": "toe_L", "parent": "foot_L", "head": [0.1, 0.14, 0.02], "tail": [0.1, 0.2, 0.02]}, {"name": "upperarm_R", "parent": "chest", "head": [-0.18, 0, 1.42], "tail": [-0.45, 0, 1.42]}, {"name": "forearm_R", "parent": "upperarm_R", "head": [-0.45, 0, 1.42], "tail": [-0.7, 0, 1.42]}, {"name": "hand_R", "parent": "forearm_R", "head": [-0.7, 0, 1.42], "tail": [-0.8, 0, 1.42]}, {"name": "thigh_R", "parent": "hips", "head": [-0.1, 0, 0.95], "tail": [-0.1, 0, 0.52]}, {"name": "shin_R", "parent": "thigh_R", "head": [-0.1, 0, 0.52], "tail": [-0.1, 0, 0.09]}, {"name": "foot_R", "parent": "shin_R", "head": [-0.1, 0, 0.09], "tail": [-0.1, 0.14, 0.02]}, {"name": "toe_R", "parent": "foot_R", "head": [-0.1, 0.14, 0.02], "tail": [-0.1, 0.2, 0.02]}]}}}
```

### `stage7.asset`

Export and independently validate a skinned modular prototype with qualified material slots.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {gltf,metrics,validation,scope}

Validation: existing glTF independent skin evaluator; named material and garment slots

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "stage7.asset", "setup": [{"id": "body", "op": "stage7.body", "args": {"spec": {"character": {"name": "sectional_prototype", "height_m": 1.78, "build": 1.0, "rest_pose": "A", "a_pose_deg": 38}}}}, {"id": "surf", "op": "stage7.surface", "args": {"spec": {"cage": "$body.cage", "levels": 1}}}, {"id": "skin", "op": "stage7.weights", "args": {"spec": {"mesh": "$surf.mesh", "skeleton": "$body.character.skeleton", "allowed_joints": ["hips", "spine", "chest", "neck", "head", "upperarm_L", "forearm_L", "hand_L", "thigh_L", "shin_L", "foot_L", "toe_L", "upperarm_R", "forearm_R", "hand_R", "thigh_R", "shin_R", "foot_R", "toe_R"], "mirror": true}}}, {"id": "garment", "op": "stage7.garment", "args": {"spec": {"body": "$skin.mesh", "skeleton": "$body.character.skeleton", "regions": ["torso"], "material_region": "vest"}}}, {"id": "material", "op": "stage7.materials", "args": {"spec": {"regions": [{"id": "skin", "kind": "skin", "texture_period_m": 0.081}, {"id": "vest", "kind": "fabric", "texture_period_m": 0.15, "parameters": {"base_color": "#335b61"}}]}}}], "args": {"spec": {"character": "$body.character", "body": "$skin.mesh", "materials": "$material", "parts": [{"mesh": "$garment.mesh", "slot": "vest"}]}}}
```

### `stage7.body`

Generate a joined humanoid sectional control cage from rig proportions.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {character,cage,route,scope}

Validation: branch loops share vertices with trunk and pelvis; no disconnected body primitives

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "stage7.body", "args": {"spec": {"character": {"name": "sectional_prototype", "height_m": 1.78, "build": 1.0, "rest_pose": "A", "a_pose_deg": 38}}}}
```

### `stage7.deform`

Measure posed skin deformation and compare LBS with bounded dual quaternion correction.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {poses,scope}

Validation: evaluate authored bend poses; positive-volume and edge metrics are separate from visual approval

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "stage7.deform", "setup": [{"id": "body", "op": "stage7.body", "args": {"spec": {"character": {"name": "sectional_prototype", "height_m": 1.78, "build": 1.0, "rest_pose": "A", "a_pose_deg": 38}}}}, {"id": "surf", "op": "stage7.surface", "args": {"spec": {"cage": "$body.cage", "levels": 1}}}, {"id": "skin", "op": "stage7.weights", "args": {"spec": {"mesh": "$surf.mesh", "skeleton": "$body.character.skeleton", "allowed_joints": ["hips", "spine", "chest", "neck", "head", "upperarm_L", "forearm_L", "hand_L", "thigh_L", "shin_L", "foot_L", "toe_L", "upperarm_R", "forearm_R", "hand_R", "thigh_R", "shin_R", "foot_R", "toe_R"], "mirror": true}}}], "args": {"spec": {"mesh": "$skin.mesh", "skeleton": "$body.character.skeleton", "poses": [{"id": "shoulder-elbow-wrist", "pose": {"upperarm_L": {"r": [-0.0, -0.0, -0.17364817766693033, 0.984807753012208]}, "forearm_L": {"r": [-0.49808059632040996, -0.0, -0.6375140914180475, 0.5877852522924731]}, "hand_L": {"r": [0.0, 0.224951054343865, 0.0, 0.9743700647852352]}}}]}}}
```

### `stage7.face`

Map explicit facial landmarks and apply authored jaw and shape deltas on indexed geometry.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {positions,landmarks,controls,eyes,validation,scope}

Validation: signed opening and retained face area checks

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "stage7.face", "args": {"spec": {"mesh": {"positions": [[0, 0, 0], [0.18, 0, 0], [0, 0.19, 0], [0, 0, 0.23]], "indices": [0, 2, 1, 0, 1, 3, 1, 2, 3, 2, 0, 3]}, "landmarks": {"chin": 0, "lip_top": 3, "lip_bottom": 0}, "lip_pair": ["lip_top", "lip_bottom"], "jaw": {"pivot_m": [0, 0.06, 0.04], "degrees": 10, "weights": {"0": 1}}}}}
```

### `stage7.garment`

Fit a modular garment from selected regions or an independent supplied mesh and transfer its skin.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {mesh,clearance,component,sockets,scope}

Validation: posed point-to-surface clearance and body penetration estimate

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "stage7.garment", "setup": [{"id": "body", "op": "stage7.body", "args": {"spec": {"character": {"name": "sectional_prototype", "height_m": 1.78, "build": 1.0, "rest_pose": "A", "a_pose_deg": 38}}}}, {"id": "surf", "op": "stage7.surface", "args": {"spec": {"cage": "$body.cage", "levels": 1}}}, {"id": "skin", "op": "stage7.weights", "args": {"spec": {"mesh": "$surf.mesh", "skeleton": "$body.character.skeleton", "allowed_joints": ["hips", "spine", "chest", "neck", "head", "upperarm_L", "forearm_L", "hand_L", "thigh_L", "shin_L", "foot_L", "toe_L", "upperarm_R", "forearm_R", "hand_R", "thigh_R", "shin_R", "foot_R", "toe_R"], "mirror": true}}}], "args": {"spec": {"body": "$skin.mesh", "skeleton": "$body.character.skeleton", "regions": ["torso"], "material_region": "vest"}}}
```

### `stage7.inspect`

Collect six-pillar character evidence with distinct technical and artistic gates.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {status,pillars,blocking,scope}

Validation: open measurements stay open; prototype cannot qualify production art

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "stage7.inspect", "setup": [{"id": "ref", "op": "stage7.reference", "args": {"spec": {"id": "sectional_character", "references": [{"id": "author_spec", "purpose": "technical", "category": "character", "provenance": {"source": "Original analytic engineering fixture", "rights": "approved", "license": "repository license"}, "views": [{"id": "front", "projection": "orthographic", "orientation": "front", "size_px": [100, 200]}, {"id": "side", "projection": "orthographic", "orientation": "side", "size_px": [100, 200]}]}], "observations": [{"reference": "author_spec", "view": "front", "category": "shoulder_hip", "basis": "image_measurement", "visibility": "visible", "feature": "shoulder_span", "points_px": [[27, 51], [73, 51]], "confidence": 1.0, "description": "Authored measurement endpoints in the synthetic frontal fixture."}, {"reference": "author_spec", "view": "side", "category": "silhouette", "basis": "model_observation", "visibility": "partial", "feature": "side_silhouette", "confidence": 0.7, "description": "Pelvis and knees are distinct in profile."}], "uncertainties": ["The drawing has no real-world scale and does not establish unseen anatomy."]}}}, {"id": "body", "op": "stage7.body", "args": {"spec": {"character": {"name": "sectional_prototype", "height_m": 1.78, "build": 1.0, "rest_pose": "A", "a_pose_deg": 38}}}}, {"id": "surf", "op": "stage7.surface", "args": {"spec": {"cage": "$body.cage", "levels": 1}}}, {"id": "material", "op": "stage7.materials", "args": {"spec": {"regions": [{"id": "skin", "kind": "skin", "texture_period_m": 0.081}, {"id": "vest", "kind": "fabric", "texture_period_m": 0.15, "parameters": {"base_color": "#335b61"}}]}}}], "args": {"spec": {"reference": "$ref", "geometry": "$surf.geometry", "materials": "$material"}}}
```

### `stage7.native_character`

Resolve versioned character API routes and project dependencies.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {engine,status,routes,maturity,blockers}

Validation: native compilation and playtest require isolated verification

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "stage7.native_character", "args": {"spec": {"engine": "unreal", "features": ["skeletal", "retarget"], "editor_version": "5.8.1", "packages": ["IKRig"]}}}
```

### `stage7.reference`

Compile character observations with per-view visibility, evidence and provenance.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {observations,multiview,uncertainties,scope}

Validation: occluded anatomy is never an observed measurement

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "stage7.reference", "args": {"spec": {"id": "sectional_character", "references": [{"id": "author_spec", "purpose": "technical", "category": "character", "provenance": {"source": "Original analytic engineering fixture", "rights": "approved", "license": "repository license"}, "views": [{"id": "front", "projection": "orthographic", "orientation": "front", "size_px": [100, 200]}, {"id": "side", "projection": "orthographic", "orientation": "side", "size_px": [100, 200]}]}], "observations": [{"reference": "author_spec", "view": "front", "category": "shoulder_hip", "basis": "image_measurement", "visibility": "visible", "feature": "shoulder_span", "points_px": [[27, 51], [73, 51]], "confidence": 1.0, "description": "Authored measurement endpoints in the synthetic frontal fixture."}, {"reference": "author_spec", "view": "side", "category": "silhouette", "basis": "model_observation", "visibility": "partial", "feature": "side_silhouette", "confidence": 0.7, "description": "Pelvis and knees are distinct in profile."}], "uncertainties": ["The drawing has no real-world scale and does not establish unseen anatomy."]}}}
```

### `stage7.route`

Route authored character requirements among procedural, licensed, and reconstruction workflows.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {routes,blocked,scope}

Validation: production requirements never use a prototype route silently

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "stage7.route", "setup": [{"id": "ref", "op": "stage7.reference", "args": {"spec": {"id": "sectional_character", "references": [{"id": "author_spec", "purpose": "technical", "category": "character", "provenance": {"source": "Original analytic engineering fixture", "rights": "approved", "license": "repository license"}, "views": [{"id": "front", "projection": "orthographic", "orientation": "front", "size_px": [100, 200]}, {"id": "side", "projection": "orthographic", "orientation": "side", "size_px": [100, 200]}]}], "observations": [{"reference": "author_spec", "view": "front", "category": "shoulder_hip", "basis": "image_measurement", "visibility": "visible", "feature": "shoulder_span", "points_px": [[27, 51], [73, 51]], "confidence": 1.0, "description": "Authored measurement endpoints in the synthetic frontal fixture."}, {"reference": "author_spec", "view": "side", "category": "silhouette", "basis": "model_observation", "visibility": "partial", "feature": "side_silhouette", "confidence": 0.7, "description": "Pelvis and knees are distinct in profile."}], "uncertainties": ["The drawing has no real-world scale and does not establish unseen anatomy."]}}}], "args": {"spec": {"reference": "$ref", "quality": "prototype", "engine": "threejs", "features": [{"id": "body", "method": "procedural"}]}}}
```

### `stage7.surface`

Subdivide a closed authored organic cage with local section, edge-path and volume checks.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {mesh,geometry,scope}

Validation: reuse Catmull–Clark; preserve one closed mesh; bounded local volume correction

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "stage7.surface", "args": {"spec": {"cage": {"positions": [[0, 0, 0], [0.18, 0, 0], [0, 0.19, 0], [0, 0, 0.23]], "faces": [[0, 2, 1], [0, 1, 3], [1, 2, 3], [2, 0, 3]]}, "levels": 1, "volume_preservation": 0.3}}}
```

### `stage7.transfer`

Transfer validated weights to a compatible mesh using closest triangles and barycentric interpolation.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {mesh,diagnostics,validation,scope}

Validation: strict distance cutoff; same rest coordinates and skeleton required

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "stage7.transfer", "setup": [{"id": "body", "op": "stage7.body", "args": {"spec": {"character": {"name": "sectional_prototype", "height_m": 1.78, "build": 1.0, "rest_pose": "A", "a_pose_deg": 38}}}}, {"id": "surf", "op": "stage7.surface", "args": {"spec": {"cage": "$body.cage", "levels": 1}}}, {"id": "skin", "op": "stage7.weights", "args": {"spec": {"mesh": "$surf.mesh", "skeleton": "$body.character.skeleton", "allowed_joints": ["hips", "spine", "chest", "neck", "head", "upperarm_L", "forearm_L", "hand_L", "thigh_L", "shin_L", "foot_L", "toe_L", "upperarm_R", "forearm_R", "hand_R", "thigh_R", "shin_R", "foot_R", "toe_R"], "mirror": true}}}], "args": {"spec": {"source": "$skin.mesh", "target": "$surf.mesh", "skeleton": "$body.character.skeleton"}}}
```

### `stage7.weights`

Bind an indexed rest mesh with envelopes, graph diffusion and explicit barriers.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {mesh,validation,diagnostics,scope}

Validation: bounded automatic influences; pinned weights and semantic side masks survive diffusion

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "stage7.weights", "setup": [{"id": "body", "op": "stage7.body", "args": {"spec": {"character": {"name": "sectional_prototype", "height_m": 1.78, "build": 1.0, "rest_pose": "A", "a_pose_deg": 38}}}}, {"id": "surf", "op": "stage7.surface", "args": {"spec": {"cage": "$body.cage", "levels": 1}}}], "args": {"spec": {"mesh": "$surf.mesh", "skeleton": "$body.character.skeleton", "allowed_joints": ["hips", "spine", "chest", "neck", "head", "upperarm_L", "forearm_L", "hand_L", "thigh_L", "shin_L", "foot_L", "toe_L", "upperarm_R", "forearm_R", "hand_R", "thigh_R", "shin_R", "foot_R", "toe_R"], "mirror": true}}}
```

## Lane N

### `anim.animator_simulate`

Run an animation graph deterministically: states play clips or 1-D blend spaces (phase-synchronised), transitions with conditions, priorities, blend durations, exit times (one-shots), triggers and interruption rules (none / higher_priority / any, with an inertial pose snapshot), masked override / additive layers, animation events and root-motion accumulation.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `skeleton` | object | required |  |  |
| `clips` | list | required |  |  |
| `graph` | object | required |  | {initial, parameters, triggers, states: {name: {clip | blend_space: {parameter, points}, speed}}, transitions: [{from, to, when, blend_s, priority, exit_time, min_time_s, interrupt}], layers: [{name, clip, mask, mode, weight | weight_parameter}], extract_root_motion} |
| `timeline` | list | required |  | parameter updates per tick |
| `dt` | number | 0.016666666666666666 | [0.0001, 0.5] |  |
| `pose_every` | integer | 0 | [0, ] |  |

Returns: object: {final_state, trace: [{tick, state, phase, blend, events, pose_checksum}], root_motion: {position, yaw}, checksum, final_pose, poses?}

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_GRAPH` (graph references undefined states, clips or parameters)

```json
{"op": "anim.animator_simulate", "setup": [{"id": "c", "op": "character.build_skeleton", "args": {}}, {"id": "all", "op": "anim.procedural_clips", "args": {"character": "$c", "fps": 20}}], "args": {"skeleton": "$c.skeleton", "clips": "$all", "graph": {"initial": "locomotion", "parameters": {"speed": 0.0, "grounded": true, "jump": false, "vertical_speed": 0.0, "turn": 0.0}, "triggers": ["jump"], "states": {"locomotion": {"blend_space": {"parameter": "speed", "points": [[0.0, "idle"], [1.4, "walk"], [3.5, "run"], [6.0, "run"]]}}, "jump": {"clip": "jump"}, "fall": {"clip": "fall"}, "turn_left": {"clip": "turn_left"}, "turn_right": {"clip": "turn_right"}}, "transitions": [{"from": "locomotion", "to": "jump", "when": [["jump", "eq", true], ["grounded", "eq", true]], "blend_s": 0.08, "priority": 10}, {"from": "turn_left", "to": "jump", "when": [["jump", "eq", true]], "blend_s": 0.08, "priority": 10, "interrupt": "any"}, {"from": "jump", "to": "locomotion", "when": [["grounded", "eq", true]], "blend_s": 0.2, "exit_time": 1.0}, {"from": "jump", "to": "fall", "when": [["grounded", "eq", false], ["vertical_speed", "lt", -1.0]], "blend_s": 0.15, "exit_time": 0.55}, {"from": "locomotion", "to": "fall", "when": [["grounded", "eq", false], ["vertical_speed", "lt", -1.0]], "blend_s": 0.2, "priority": 5}, {"from": "fall", "to": "locomotion", "when": [["grounded", "eq", true]], "blend_s": 0.15, "priority": 6, "interrupt": "any"}, {"from": "locomotion", "to": "turn_left", "when": [["turn", "gt", 0.5], ["speed", "lt", 0.2]], "blend_s": 0.1}, {"from": "locomotion", "to": "turn_right", "when": [["turn", "lt", -0.5], ["speed", "lt", 0.2]], "blend_s": 0.1}, {"from": "turn_left", "to": "locomotion", "when": [], "blend_s": 0.15, "exit_time": 1.0}, {"from": "turn_right", "to": "locomotion", "when": [], "blend_s": 0.15, "exit_time": 1.0}]}, "timeline": [{"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 1.4}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 3.5}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"speed": 0.0}, {"turn": 1.0}, {"turn": 0.0}, {"turn": 0.0}, {"turn": 0.0}, {"turn": 0.0}, {"turn": 0.0}, {"turn": 0.0}, {"turn": 0.0}, {"turn": 0.0}, {"turn": 0.0}, {"turn": 0.0}, {"turn": 0.0}, {"turn": 0.0}, {"turn": 0.0}, {"turn": 0.0}, {"turn": 0.0}, {"turn": 0.0}, {"turn": 0.0}, {"turn": 0.0}, {"turn": 0.0}], "dt": 0.016666666666666666}}
```

### `anim.blend_poses`

Skeletal pose blending and layering: weighted blend of full poses (hemisphere-aligned nlerp), then optional layers applied in order - override (slerp) or additive (delta relative to a reference pose) - restricted to a body mask (upper_body, lower_body, full or a joint list).

| param | type | default | range / values | description |
|---|---|---|---|---|
| `skeleton` | object | required |  |  |
| `poses` | list | required |  |  |
| `weights` | list | null |  |  |
| `layers` | list | [] |  | [{pose, weight, mask, mode: override|additive, reference? (additive)}] |

Returns: object: {pose, checksum}

Validation: blending identical poses returns the pose; weights (1, 0) return the first pose

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_WEIGHTS` (weights sum to zero or count mismatch); `E_MASK` (unknown mask)

```json
{"op": "anim.blend_poses", "setup": [{"id": "c", "op": "character.build_skeleton", "args": {}}], "args": {"skeleton": "$c.skeleton", "poses": [{}, {"spine": {"r": [0.0872, 0, 0, 0.9962]}}], "weights": [0.5, 0.5], "layers": [{"pose": {"upperarm_L": {"r": [0, 0.5, 0, 0.866]}}, "weight": 1.0, "mask": "upper_body"}]}}
```

### `anim.blend_space`

1-D blend space: weights of the two clips bracketing a parameter value (e.g. speed between idle / walk / run thresholds); clamps outside the range.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `points` | list | required |  | [[threshold, clip], ...] (any order) |
| `value` | number | required |  |  |

Returns: object: {clip: weight} summing to 1

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_PARAM` (duplicate thresholds)

```json
{"op": "anim.blend_space", "args": {"points": [[0.0, "idle"], [1.5, "walk"], [5.0, "run"]], "value": 2.0}}
```

### `anim.procedural_clips`

Generate procedural engineering clips for a canonical humanoid (idle, walk, run, jump, fall, turn_left, turn_right): keyframed at a fixed rate, looping gaits with root motion and footstep events, a one-shot jump with takeoff / land events, in-place turns with root yaw. Engineering demonstrations, not motion capture.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `character` | object | required |  | character from character.build_skeleton (or a skeleton with canonical joint names) |
| `fps` | integer | 30 | [5, 120] |  |
| `walk_speed` | number | 1.4 | [0.2, 3.0] |  |
| `run_speed` | number | 3.5 | [1.0, 10.0] |  |
| `which` | list | ["idle", "walk", "run", "jump", "fall", "turn_left", "turn_right"] |  |  |

Returns: list: [clip]

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_SKELETON` (canonical humanoid joints are missing)

```json
{"op": "anim.procedural_clips", "setup": [{"id": "c", "op": "character.build_skeleton", "args": {}}], "args": {"character": "$c", "which": ["walk", "jump"], "fps": 20}}
```

### `anim.retarget`

Retarget a pose or an animation clip between humanoid skeletons with different proportions, joint names, rest poses (T / A) and up axes: global-rotation transfer with rest-pose bone alignment, missing-joint handling, scaled root / hips translation, root motion carried over, structured mapping errors.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `source` | object | required |  | source skeleton |
| `target` | object | required |  | target skeleton |
| `pose` | object | null |  | source pose to retarget |
| `clip` | object | null |  | source clip to retarget (resampled) |
| `mapping` | object | null |  | {source joint: target joint} (default: rig.retarget_map) |
| `root_mode` | string | "scaled" | ['scaled', 'absolute', 'none'] |  |
| `fps` | integer | 30 | [5, 120] |  |
| `allow_missing` | boolean | false |  |  |

Returns: object: {pose? | clip?, mapping, unmapped_target, warnings}

Validation: identical rest poses map rest to rest; mapped bone directions match the source pose directions

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_MAPPING_INCOMPLETE` (required joints have no counterpart); `E_MAPPING_SIDE` (left mapped to right); `E_HIERARCHY` (mapped hierarchies disagree); `E_COORDINATES` (unsupported up axis / handedness)

```json
{"op": "anim.retarget", "setup": [{"id": "c", "op": "character.build_skeleton", "args": {}}, {"id": "b", "op": "character.build_skeleton", "args": {"spec": {"name": "short_a_pose", "height_m": 1.55, "rest_pose": "A", "a_pose_deg": 40, "build": 1.3, "prefix": "mixamorig:", "side_style": "Left", "proportions": {"hip_height": 0.48, "head": 0.15, "shoulder_width": 0.26, "thigh": 0.22, "shin": 0.215}}}}, {"id": "clips", "op": "anim.procedural_clips", "args": {"character": "$c", "which": ["idle", "walk"], "fps": 20}}], "args": {"source": "$c.skeleton", "target": "$b.skeleton", "clip": "$clips.1", "fps": 20}}
```

### `anim.sample_clip`

Sample an animation clip at a time (looping or clamped): quaternion slerp / translation lerp / STEP keys, returning the local pose, events crossed since an optional previous time and the root-motion delta.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `clip` | object | required |  |  |
| `time_s` | number | required |  |  |
| `previous_time_s` | number | null |  |  |
| `skeleton` | object | null |  | fill missing joints with rest and strip root motion |
| `in_place` | boolean | false |  |  |

Returns: object: {pose, clip_time_s, events, root_delta, root_yaw_delta}

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_CLIP` (clip fails anim.validate_clip)

```json
{"op": "anim.sample_clip", "setup": [{"id": "c", "op": "character.build_skeleton", "args": {}}, {"id": "clips", "op": "anim.procedural_clips", "args": {"character": "$c", "which": ["idle", "walk"], "fps": 20}}], "args": {"clip": "$clips.1", "time_s": 0.6, "previous_time_s": 0.2, "skeleton": "$c.skeleton", "in_place": true}}
```

### `anim.state_machine_simulate`

Run a state machine deterministically over a parameter timeline (one dict of parameter updates per tick) and return the active state and cross-fade weights per tick.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `machine` | object | required |  |  |
| `timeline` | list | required |  | list of {parameter: value} updates, one per tick |
| `dt` | number | 0.03333333333333333 | [0.0001, 1.0] |  |

Returns: object: {final_state, trace: [{tick, state, weights}]}

Validation: weights of each tick sum to 1

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INVALID` (the machine fails validation)

```json
{"op": "anim.state_machine_simulate", "args": {"machine": {"initial": "idle", "parameters": {"speed": 0.0, "grounded": true, "jump": false}, "states": {"idle": {"clip": "idle", "loop": true}, "walk": {"clip": "walk", "loop": true}, "run": {"clip": "run", "loop": true}, "jump": {"clip": "jump"}, "fall": {"clip": "fall", "loop": true}}, "transitions": [{"from": "idle", "to": "walk", "when": [["speed", ">", 0.2]], "blend_s": 0.2}, {"from": "walk", "to": "idle", "when": [["speed", "<=", 0.2]], "blend_s": 0.25}, {"from": "walk", "to": "run", "when": [["speed", ">", 3.0]], "blend_s": 0.2}, {"from": "run", "to": "walk", "when": [["speed", "<=", 3.0]], "blend_s": 0.2}, {"from": "*", "to": "jump", "when": [["jump", "eq", true], ["grounded", "eq", true]], "blend_s": 0.05, "priority": 10}, {"from": "jump", "to": "fall", "when": [["grounded", "eq", false]], "blend_s": 0.1, "min_time_s": 0.1}, {"from": "fall", "to": "idle", "when": [["grounded", "eq", true]], "blend_s": 0.15}]}, "timeline": [{"speed": 0.0}, {"speed": 1.0}, {"speed": 4.0}, {"speed": 4.0}], "dt": 0.1}}
```

### `anim.state_machine_validate`

Validate an animation / behaviour state machine: initial state, transition endpoints, condition syntax, declared parameters; reports unreachable and dead-end states.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `machine` | object | required |  | {initial, parameters, states, transitions: [{from|'*', to, when: [[param, op, value]], blend_s, priority, min_time_s}]} |

Returns: object: {valid, states, transitions, unreachable, errors, warnings}

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_SCHEMA` (no states)

```json
{"op": "anim.state_machine_validate", "args": {"machine": {"initial": "idle", "parameters": {"speed": 0.0, "grounded": true, "jump": false}, "states": {"idle": {"clip": "idle", "loop": true}, "walk": {"clip": "walk", "loop": true}, "run": {"clip": "run", "loop": true}, "jump": {"clip": "jump"}, "fall": {"clip": "fall", "loop": true}}, "transitions": [{"from": "idle", "to": "walk", "when": [["speed", ">", 0.2]], "blend_s": 0.2}, {"from": "walk", "to": "idle", "when": [["speed", "<=", 0.2]], "blend_s": 0.25}, {"from": "walk", "to": "run", "when": [["speed", ">", 3.0]], "blend_s": 0.2}, {"from": "run", "to": "walk", "when": [["speed", "<=", 3.0]], "blend_s": 0.2}, {"from": "*", "to": "jump", "when": [["jump", "eq", true], ["grounded", "eq", true]], "blend_s": 0.05, "priority": 10}, {"from": "jump", "to": "fall", "when": [["grounded", "eq", false]], "blend_s": 0.1, "min_time_s": 0.1}, {"from": "fall", "to": "idle", "when": [["grounded", "eq", true]], "blend_s": 0.15}]}}}
```

### `anim.validate_clip`

Validate an animation clip: key counts and ordering, key times inside the duration, quaternion / vector arity, interpolation modes, events, loop seams and (with a skeleton) track joints.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `clip` | object | required |  |  |
| `skeleton` | object | null |  |  |

Returns: object: {valid, errors, warnings, tracks, duration_s}

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_SCHEMA` (no tracks object)

```json
{"op": "anim.validate_clip", "setup": [{"id": "c", "op": "character.build_skeleton", "args": {}}, {"id": "clips", "op": "anim.procedural_clips", "args": {"character": "$c", "which": ["idle", "walk"], "fps": 20}}], "args": {"clip": "$clips.1", "skeleton": "$c.skeleton"}}
```

### `stage6.actions`

Execute animation-timed fictional actions, capsule queries and defense/recovery state.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {health,events,action,phase,scope}

Validation: clip hit window validated before using existing skeletal collision; one hit per action and target; defense, interruption and recovery are explicit

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "stage6.actions", "args": {"spec": {"attacker": {"skeleton": {"joints": [{"name": "root", "head": [0, 0, 0], "tail": [0, 0, 1]}, {"name": "tip", "parent": "root", "head": [0, 0, 1], "tail": [0, 0, 2]}]}}, "defenders": [{"id": "training_target", "skeleton": {"joints": [{"name": "root", "head": [0, 0, 0], "tail": [0, 0, 1]}, {"name": "tip", "parent": "root", "head": [0, 0, 1], "tail": [0, 0, 2]}]}, "position": [0, -0.25, 0], "hurtboxes": [{"joint": "tip", "radius": 0.17}]}], "actions": {"swing": {"clip": {"name": "test_swing", "duration_s": 0.27, "loop": false, "tracks": {}, "events": [{"t": 0.065, "name": "hit_start"}, {"t": 0.16, "name": "hit_end"}]}, "damage": 12, "hitboxes": [{"joint": "tip", "radius": 0.2}]}}, "timeline": [{"action": "swing", "ticks": 18}]}}}
```

### `stage6.motion`

Sample gameplay motion with optional glTF import, body layering, grounded IK and equipment sockets.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {clip,pose,root_delta,events,contacts,sockets,scope}

Validation: uses existing import and solver contracts; IK runs only for declared grounded feet in the supplied pose-space terrain

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "stage6.motion", "args": {"spec": {"skeleton": {"joints": [{"name": "root", "head": [0, 0, 0], "tail": [0, 0, 1]}, {"name": "tip", "parent": "root", "head": [0, 0, 1], "tail": [0, 0, 2]}]}, "import": {"gltf": {"asset": {"version": "2.0"}, "nodes": [{"name": "root", "children": [1]}, {"name": "tip"}], "scene": 0, "scenes": [{"nodes": [0]}], "buffers": [{"byteLength": 32, "uri": "data:application/octet-stream;base64,AAAAAAAAgD8AAAAAAAAAAAAAAAAAAAAAAAAAAM3MzL4="}], "bufferViews": [{"buffer": 0, "byteLength": 8}, {"buffer": 0, "byteOffset": 8, "byteLength": 24}], "accessors": [{"type": "SCALAR", "componentType": 5126, "bufferView": 0, "count": 2, "min": [0], "max": [1]}, {"type": "VEC3", "componentType": 5126, "bufferView": 1, "count": 2}], "animations": [{"name": "advance", "samplers": [{"input": 0, "output": 1, "interpolation": "LINEAR"}], "channels": [{"sampler": 0, "target": {"node": 0, "path": "translation"}}]}]}, "events": [{"t": 0.2, "name": "contact"}]}, "time_s": 0.4, "sockets": [{"name": "tool", "joint": "tip"}]}}}
```

### `stage7.motion`

Trim, retarget and sample a clip with foot-contact constraints and measured drift.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {clip,baseline_root_delta_m,contacts,metrics,origin,scope}

Validation: preserve endpoints and authored events; measure corrected and uncorrected tracks

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "stage7.motion", "args": {"spec": {"source": {"name": "sectional_prototype", "up": "z", "handedness": "right", "joint_orientation": "world_aligned", "facing": "-y", "joints": [{"name": "root", "parent": null, "head": [0, 0, 0], "tail": [0, 0, 0.178]}, {"name": "hips", "parent": "root", "head": [0, 0, 0.9434], "tail": [0, 0, 1.0502], "constraint": {"type": "ball", "swing_deg": 60, "twist_deg": 60}}, {"name": "spine", "parent": "hips", "head": [0, 0, 1.0502], "tail": [0, 0, 1.24244], "constraint": {"type": "ball", "swing_deg": 35, "twist_deg": 35}}, {"name": "chest", "parent": "spine", "head": [0, 0, 1.24244], "tail": [0, 0, 1.4596], "constraint": {"type": "ball", "swing_deg": 30, "twist_deg": 30}}, {"name": "neck", "parent": "chest", "head": [0, 0, 1.4596], "tail": [0, 0, 1.5486], "constraint": {"type": "ball", "swing_deg": 45, "twist_deg": 60}}, {"name": "head", "parent": "neck", "head": [0, 0, 1.5486], "tail": [0, 0, 1.78], "constraint": {"type": "ball", "swing_deg": 40, "twist_deg": 70}}, {"name": "clavicle_L", "parent": "chest", "head": [0.0356, 0.0, 1.4418], "tail": [0.2047, 0.0, 1.4418], "constraint": {"type": "ball", "swing_deg": 20, "twist_deg": 10}}, {"name": "upperarm_L", "parent": "clavicle_L", "head": [0.2047, 0.0, 1.4418], "tail": [0.443152054041, 0.0, 1.255500837566], "constraint": {"type": "ball", "swing_deg": 110, "twist_deg": 90}}, {"name": "forearm_L", "parent": "upperarm_L", "head": [0.443152054041, 0.0, 1.255500837566], "tail": [0.653550925254, 0.0, 1.091119223655], "constraint": {"type": "hinge", "axis": [-0.6156614753256583, -0.0, -0.7880107536067219], "min_deg": 0, "max_deg": 150}}, {"name": "hand_L", "parent": "forearm_L", "head": [0.653550925254, 0.0, 1.091119223655], "tail": [0.793816839396, 0.0, 0.981531481047], "constraint": {"type": "ball", "swing_deg": 70, "twist_deg": 15}}, {"name": "thigh_L", "parent": "hips", "head": [0.0979, 0.0, 0.9434], "tail": [0.0979, 0.0, 0.5073], "constraint": {"type": "ball", "swing_deg": 110, "twist_deg": 45}}, {"name": "shin_L", "parent": "thigh_L", "head": [0.0979, 0.0, 0.5073], "tail": [0.0979, 0.0, 0.0712], "constraint": {"type": "hinge", "axis": [1.0, 0.0, 0.0], "min_deg": -5, "max_deg": 150}}, {"name": "foot_L", "parent": "shin_L", "head": [0.0979, 0.0, 0.0712], "tail": [0.0979, -0.19224, 0.0356], "constraint": {"type": "ball", "swing_deg": 45, "twist_deg": 20}}, {"name": "toe_L", "parent": "foot_L", "head": [0.0979, -0.19224, 0.0356], "tail": [0.0979, -0.25899, 0.0267], "constraint": {"type": "hinge", "axis": [1.0, 0.0, 0.0], "min_deg": -50, "max_deg": 40}}, {"name": "clavicle_R", "parent": "chest", "head": [-0.0356, 0.0, 1.4418], "tail": [-0.2047, 0.0, 1.4418], "constraint": {"type": "ball", "swing_deg": 20, "twist_deg": 10}}, {"name": "upperarm_R", "parent": "clavicle_R", "head": [-0.2047, 0.0, 1.4418], "tail": [-0.443152054041, 0.0, 1.255500837566], "constraint": {"type": "ball", "swing_deg": 110, "twist_deg": 90}}, {"name": "forearm_R", "parent": "upperarm_R", "head": [-0.443152054041, 0.0, 1.255500837566], "tail": [-0.653550925254, 0.0, 1.091119223655], "constraint": {"type": "hinge", "axis": [-0.6156614753256583, 0.0, 0.7880107536067219], "min_deg": 0, "max_deg": 150}}, {"name": "hand_R", "parent": "forearm_R", "head": [-0.653550925254, 0.0, 1.091119223655], "tail": [-0.793816839396, 0.0, 0.981531481047], "constraint": {"type": "ball", "swing_deg": 70, "twist_deg": 15}}, {"name": "thigh_R", "parent": "hips", "head": [-0.0979, 0.0, 0.9434], "tail": [-0.0979, 0.0, 0.5073], "constraint": {"type": "ball", "swing_deg": 110, "twist_deg": 45}}, {"name": "shin_R", "parent": "thigh_R", "head": [-0.0979, 0.0, 0.5073], "tail": [-0.0979, 0.0, 0.0712], "constraint": {"type": "hinge", "axis": [1.0, 0.0, 0.0], "min_deg": -5, "max_deg": 150}}, {"name": "foot_R", "parent": "shin_R", "head": [-0.0979, 0.0, 0.0712], "tail": [-0.0979, -0.19224, 0.0356], "constraint": {"type": "ball", "swing_deg": 45, "twist_deg": 20}}, {"name": "toe_R", "parent": "foot_R", "head": [-0.0979, -0.19224, 0.0356], "tail": [-0.0979, -0.25899, 0.0267], "constraint": {"type": "hinge", "axis": [1.0, 0.0, 0.0], "min_deg": -50, "max_deg": 40}}]}, "target": {"name": "sectional_prototype", "up": "z", "handedness": "right", "joint_orientation": "world_aligned", "facing": "-y", "joints": [{"name": "root", "parent": null, "head": [0, 0, 0], "tail": [0, 0, 0.191]}, {"name": "hips", "parent": "root", "head": [0, 0, 1.0123], "tail": [0, 0, 1.1269], "constraint": {"type": "ball", "swing_deg": 60, "twist_deg": 60}}, {"name": "spine", "parent": "hips", "head": [0, 0, 1.1269], "tail": [0, 0, 1.33318], "constraint": {"type": "ball", "swing_deg": 35, "twist_deg": 35}}, {"name": "chest", "parent": "spine", "head": [0, 0, 1.33318], "tail": [0, 0, 1.5662], "constraint": {"type": "ball", "swing_deg": 30, "twist_deg": 30}}, {"name": "neck", "parent": "chest", "head": [0, 0, 1.5662], "tail": [0, 0, 1.6617], "constraint": {"type": "ball", "swing_deg": 45, "twist_deg": 60}}, {"name": "head", "parent": "neck", "head": [0, 0, 1.6617], "tail": [0, 0, 1.91], "constraint": {"type": "ball", "swing_deg": 40, "twist_deg": 70}}, {"name": "clavicle_L", "parent": "chest", "head": [0.0382, 0.0, 1.5471], "tail": [0.21965, 0.0, 1.5471], "constraint": {"type": "ball", "swing_deg": 20, "twist_deg": 10}}, {"name": "upperarm_L", "parent": "clavicle_L", "head": [0.21965, 0.0, 1.5471], "tail": [0.475517091696, 0.0, 1.347194718962], "constraint": {"type": "ball", "swing_deg": 110, "twist_deg": 90}}, {"name": "forearm_L", "parent": "upperarm_L", "head": [0.475517091696, 0.0, 1.347194718962], "tail": [0.701282172604, 0.0, 1.170807706281], "constraint": {"type": "hinge", "axis": [-0.6156614753256583, -0.0, -0.7880107536067219], "min_deg": 0, "max_deg": 150}}, {"name": "hand_L", "parent": "forearm_L", "head": [0.701282172604, 0.0, 1.170807706281], "tail": [0.851792226543, 0.0, 1.053216364494], "constraint": {"type": "ball", "swing_deg": 70, "twist_deg": 15}}, {"name": "thigh_L", "parent": "hips", "head": [0.10505, 0.0, 1.0123], "tail": [0.10505, 0.0, 0.54435], "constraint": {"type": "ball", "swing_deg": 110, "twist_deg": 45}}, {"name": "shin_L", "parent": "thigh_L", "head": [0.10505, 0.0, 0.54435], "tail": [0.10505, 0.0, 0.0764], "constraint": {"type": "hinge", "axis": [1.0, 0.0, 0.0], "min_deg": -5, "max_deg": 150}}, {"name": "foot_L", "parent": "shin_L", "head": [0.10505, 0.0, 0.0764], "tail": [0.10505, -0.20628, 0.0382], "constraint": {"type": "ball", "swing_deg": 45, "twist_deg": 20}}, {"name": "toe_L", "parent": "foot_L", "head": [0.10505, -0.20628, 0.0382], "tail": [0.10505, -0.277905, 0.02865], "constraint": {"type": "hinge", "axis": [1.0, 0.0, 0.0], "min_deg": -50, "max_deg": 40}}, {"name": "clavicle_R", "parent": "chest", "head": [-0.0382, 0.0, 1.5471], "tail": [-0.21965, 0.0, 1.5471], "constraint": {"type": "ball", "swing_deg": 20, "twist_deg": 10}}, {"name": "upperarm_R", "parent": "clavicle_R", "head": [-0.21965, 0.0, 1.5471], "tail": [-0.475517091696, 0.0, 1.347194718962], "constraint": {"type": "ball", "swing_deg": 110, "twist_deg": 90}}, {"name": "forearm_R", "parent": "upperarm_R", "head": [-0.475517091696, 0.0, 1.347194718962], "tail": [-0.701282172604, 0.0, 1.170807706281], "constraint": {"type": "hinge", "axis": [-0.6156614753256583, 0.0, 0.7880107536067219], "min_deg": 0, "max_deg": 150}}, {"name": "hand_R", "parent": "forearm_R", "head": [-0.701282172604, 0.0, 1.170807706281], "tail": [-0.851792226543, 0.0, 1.053216364494], "constraint": {"type": "ball", "swing_deg": 70, "twist_deg": 15}}, {"name": "thigh_R", "parent": "hips", "head": [-0.10505, 0.0, 1.0123], "tail": [-0.10505, 0.0, 0.54435], "constraint": {"type": "ball", "swing_deg": 110, "twist_deg": 45}}, {"name": "shin_R", "parent": "thigh_R", "head": [-0.10505, 0.0, 0.54435], "tail": [-0.10505, 0.0, 0.0764], "constraint": {"type": "hinge", "axis": [1.0, 0.0, 0.0], "min_deg": -5, "max_deg": 150}}, {"name": "foot_R", "parent": "shin_R", "head": [-0.10505, 0.0, 0.0764], "tail": [-0.10505, -0.20628, 0.0382], "constraint": {"type": "ball", "swing_deg": 45, "twist_deg": 20}}, {"name": "toe_R", "parent": "foot_R", "head": [-0.10505, -0.20628, 0.0382], "tail": [-0.10505, -0.277905, 0.02865], "constraint": {"type": "hinge", "axis": [1.0, 0.0, 0.0], "min_deg": -50, "max_deg": 40}}]}, "clip": {"name": "authored-service-step", "duration_s": 1.0, "root_motion": true, "root_joint": "root", "loop": false, "events": [{"t": 0.25, "name": "foot_contact"}, {"t": 0.64, "name": "press"}], "tracks": {"root": {"t": {"times": [0, 0.25, 0.5, 0.75, 1.0], "values": [[0, 0, 0], [0, -0.027, 0], [0, -0.069, 0], [0, -0.116, 0], [0, -0.15, 0]]}}, "hips": {"t": {"times": [0, 0.25, 0.5, 0.75, 1.0], "values": [[0, 0, 0.9078], [0, 0, 0.9078], [0, 0, 0.9078], [0, 0, 0.9078], [0, 0, 0.9078]]}}, "thigh_L": {"r": {"times": [0, 0.25, 0.5, 0.75, 1.0], "values": [[-0.0697564737441253, -0.0, -0.0, 0.9975640502598242], [-0.03489949670250097, -0.0, -0.0, 0.9993908270190958], [-0.008726535498373935, -0.0, -0.0, 0.9999619230641713], [-0.0697564737441253, -0.0, -0.0, 0.9975640502598242], [-0.10452846326765347, -0.0, -0.0, 0.9945218953682733]]}}, "shin_L": {"r": {"times": [0, 0.25, 0.5, 0.75, 1.0], "values": [[0.13917310096006544, 0.0, 0.0, 0.9902680687415704], [0.13052619222005157, 0.0, 0.0, 0.9914448613738104], [0.13917310096006544, 0.0, 0.0, 0.9902680687415704], [0.16504760586067765, 0.0, 0.0, 0.9862856015372314], [0.224951054343865, 0.0, 0.0, 0.9743700647852352]]}}}}, "origin": "authored", "trim_s": [0.04, 0.96], "contacts": [{"chain": ["thigh_L", "shin_L", "foot_L"], "window_s": [0.14, 0.52], "blend_s": 0.05}]}}}
```

### `stage7.secondary`

Integrate bounded accessory angular response under motion or impact.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {angles,velocities,scope}

Validation: fixed step and stable spring stiffness budget

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "stage7.secondary", "args": {"spec": {"targets_deg": [0, 8, 15, 0, -14, 0, 0], "limit_deg": 24}}}
```

## Lane W

### `world.biome_map`

Select elevation, temperature, moisture and slope biomes with transition weights.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `heightfield` | object | required |  |  |
| `rules` | list | required |  |  |
| `climate` | object | null |  |  |

Returns: object: {origin, cell_m, biomes, labels[y][x], temperature_c, moisture, transitions: {biome: grid}}

Validation: priority resolves overlap; transition weights sum to one; uncovered cells require a fallback

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_WORLD` (nested data or geometry violates the world contract); `E_BUDGET` (the request exceeds the bounded reference workload)

```json
{"op": "world.biome_map", "setup": [{"id": "h", "op": "world.terrain_generate", "args": {"spec": {"resolution": 9, "cell_m": 8, "seed": 5, "elevation_m": [0, 0.25]}}}], "args": {"heightfield": "$h", "rules": [{"name": "meadow"}]}}
```

### `world.biome_validate`

Validate a biome specification: each biome's altitude / slope / moisture ranges are well formed, the set covers the declared domain without gaps (sampled), and overlapping rules have explicit priorities.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `biomes` | list | required |  | [{name, altitude_m: [lo, hi], slope_deg: [lo, hi], moisture: [lo, hi], priority, materials: [...], scatter: [...]}] |
| `domain` | object | required |  | {altitude_m: [lo, hi], slope_deg: [lo, hi], moisture: [lo, hi]} |
| `samples` | integer | 12 | [2, 64] |  |

Returns: object: {valid, uncovered_fraction, uncovered_examples, ambiguous_examples, errors}

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_SCHEMA` (a biome misses a range)

```json
{"op": "world.biome_validate", "args": {"biomes": [{"name": "beach", "altitude_m": [0, 5], "slope_deg": [0, 90], "moisture": [0, 1], "priority": 3}, {"name": "cliff", "altitude_m": [0, 400], "slope_deg": [35, 90], "moisture": [0, 1], "priority": 2}, {"name": "forest", "altitude_m": [5, 300], "slope_deg": [0, 35], "moisture": [0.4, 1], "priority": 1}, {"name": "grassland", "altitude_m": [5, 300], "slope_deg": [0, 35], "moisture": [0, 0.4], "priority": 1}, {"name": "alpine", "altitude_m": [300, 400], "slope_deg": [0, 35], "moisture": [0, 1], "priority": 1}], "domain": {"altitude_m": [0, 400], "slope_deg": [0, 90], "moisture": [0, 1]}, "samples": 8}}
```

### `world.building_layout`

Assemble metric floor plates, walls with actual openings, room access and roof geometry.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {schema,footprint,parts,facade,roof_mesh,collision,nav,entrance,bounds}

Validation: entry and every ground-floor room connect to a walkable corridor; upper-floor vertical circulation is outside this contract

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_WORLD` (nested data or geometry violates the world contract); `E_BUDGET` (the request exceeds the bounded reference workload)

```json
{"op": "world.building_layout", "setup": [], "args": {"spec": {"id": "store", "footprint": [[0, 0], [8, 12]], "roof": "gable"}}}
```

### `world.chunk_stream_set`

World streaming contract: which square chunks (and at which LOD ring) should be resident for a viewer position, with load / unload sets relative to a previous resident set.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `position` | vec3 | required |  |  |
| `chunk_size_m` | number | required | [1.0, 100000.0] |  |
| `lod_radii_m` | list | required |  | increasing radii; ring i = LOD i |
| `world_bounds_m` | list | null |  | [[xmin, ymin], [xmax, ymax]] (optional clamp) |
| `resident` | list | [] |  | previously resident chunk keys 'i_j' |

Returns: object: {chunks: {key: lod}, load: [...], unload: [...], count}

Validation: every chunk within lod_radii_m[-1] of the viewer (nearest point of the chunk) is listed

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_PARAM` (radii not increasing)

```json
{"op": "world.chunk_stream_set", "args": {"position": [130.0, 40.0, 0.0], "chunk_size_m": 128.0, "lod_radii_m": [128.0, 384.0]}}
```

### `world.heightfield`

Deterministic fractal value-noise terrain heightfield (seeded) with summary statistics and slope distribution; a planning / blockout generator, not a final terrain.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `size_m` | number | required | [1.0, 100000.0] |  |
| `resolution` | integer | required | [2, 2049] |  |
| `seed` | integer | 0 |  |  |
| `octaves` | integer | 5 | [1, 10] |  |
| `base_cells` | integer | 4 | [1, 256] |  |
| `height_m` | number | 100.0 | [0.0, 10000.0] |  |
| `persistence` | number | 0.5 | [0.05, 0.95] |  |
| `return_heights` | boolean | false |  | include the full height grid (large) |

Returns: object: {resolution, spacing_m, min_m, max_m, mean_m, slope_deg: {p50, p95, max}, checksum, heights?}

Validation: same seed and parameters give the same checksum

Failure modes: `E_PARAM` (an argument violates the parameter contract)

```json
{"op": "world.heightfield", "args": {"size_m": 1024.0, "resolution": 65, "seed": 7, "height_m": 120.0}}
```

### `world.performance_report`

Select LODs and report triangle, instance, texture and draw-call budget estimates.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `world` | object | required |  |  |
| `view` | object | required |  |  |
| `budget` | object | required |  |  |

Returns: object: {estimated,visible,lods,counts,chunks,violations}

Validation: hysteresis stabilizes distance LOD, bounds filter visibility, figures are estimates

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_WORLD` (nested data or geometry violates the world contract); `E_BUDGET` (the request exceeds the bounded reference workload)

```json
{"op": "world.performance_report", "setup": [{"id": "h", "op": "world.terrain_generate", "args": {"spec": {"resolution": 9, "cell_m": 8, "seed": 5, "elevation_m": [0, 0.25]}}}, {"id": "t", "op": "world.terrain_chunks", "args": {"heightfield": "$h", "chunk_cells": 4}}, {"id": "w", "op": "world.world_manifest", "args": {"spec": {"id": "contract-demo"}, "heightfield": "$h", "terrain": "$t", "entities": [], "assets": []}}], "args": {"world": "$w", "view": {"position": [5, 8, 0]}, "budget": {}}}
```

### `world.road_build`

Build metric splines, road sections, junctions and navigation lanes from one road specification.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |
| `heightfield` | object | required |  |  |

Returns: object: {schema, valid, errors, network, lane_graph, surfaces, junctions, structures, road_zones, collision_boundaries}

Validation: one surface specification drives navigation and traffic lanes; report grade, curvature and undeclared intersections; bridge and tunnel entries are interface-only and absent from the traversable network

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_WORLD` (nested data or geometry violates the world contract); `E_BUDGET` (the request exceeds the bounded reference workload)

```json
{"op": "world.road_build", "setup": [{"id": "h", "op": "world.terrain_generate", "args": {"spec": {"resolution": 9, "cell_m": 8, "seed": 5, "elevation_m": [0, 0.25]}}}, {"id": "s", "op": "world.street_grid", "args": {"spec": {"bounds": [[8, 8], [56, 56]]}}}], "args": {"spec": "$s", "heightfield": "$h"}}
```

### `world.road_earthwork`

Grade the terrain along road formation and feather the cut or fill into adjacent ground.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `heightfield` | object | required |  |  |
| `roads` | object | required |  |  |
| `transition_m` | number | 3 | [0.05, 100] |  |

Returns: object: {heightfield, cut_m3_estimate, fill_m3_estimate, affected_samples, max_change_m}

Validation: ground centerline is projected from the same sampled profile as the road; earthwork filters interface-only structures

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_WORLD` (nested data or geometry violates the world contract); `E_BUDGET` (the request exceeds the bounded reference workload)

```json
{"op": "world.road_earthwork", "setup": [{"id": "h", "op": "world.terrain_generate", "args": {"spec": {"resolution": 9, "cell_m": 8, "seed": 5, "elevation_m": [0, 0.25]}}}, {"id": "s", "op": "world.street_grid", "args": {"spec": {"bounds": [[8, 8], [56, 56]]}}}, {"id": "r", "op": "world.road_build", "args": {"spec": "$s", "heightfield": "$h"}}], "args": {"heightfield": "$h", "roads": "$r"}}
```

### `world.road_network_validate`

Validate a road graph: nodes / edges resolve, the network is connected, junction degrees are within limits, polyline segments meet a minimum curve radius for their design speed, and grades stay below a maximum.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `network` | object | required |  | {nodes: {id: [x, y, z]}, edges: [{id, a, b, points: [[x,y,z]...] (interior), speed_kph, lanes}]} |
| `max_grade` | number | 0.12 | [0.0, 1.0] |  |
| `max_degree` | integer | 4 | [2, 8] |  |
| `friction` | number | 0.15 | [0.05, 1.5] | side friction factor for R_min = v^2 / (127 (e + f)) |
| `superelevation` | number | 0.06 | [0.0, 0.15] |  |

Returns: object: {valid, nodes, edges, components, length_m, errors, warnings}

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_SCHEMA` (nodes / edges missing)

```json
{"op": "world.road_network_validate", "args": {"network": {"nodes": {"a": [0, 0, 0], "b": [200, 0, 2], "c": [400, 150, 6], "d": [200, -250, 0]}, "edges": [{"id": "ab", "a": "a", "b": "b", "speed_kph": 80, "lanes": 2}, {"id": "bc", "a": "b", "b": "c", "points": [[300, 20, 4], [360, 80, 5]], "speed_kph": 60, "lanes": 2}, {"id": "bd", "a": "b", "b": "d", "points": [[220, -120, 1]], "speed_kph": 50, "lanes": 1}]}}}
```

### `world.scatter_instances`

Scatter supplied vegetation, rocks and ground detail with metric spacing, masks and exclusion zones.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `heightfield` | object | required |  |  |
| `biomes` | object | required |  |  |
| `assets` | list | required |  |  |
| `rules` | list | required |  |  |
| `params` | object | null |  |  |
| `exclusions` | list | [] |  |  |

Returns: object: {instances:[{id,asset,kind,position,yaw_rad,scale}], assets, budget, rejected, quality}

Validation: deterministic transforms; honors minimum separation, exclusion geometry and instance limits; external asset evidence is carried through as supplied

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_WORLD` (nested data or geometry violates the world contract); `E_BUDGET` (the request exceeds the bounded reference workload)

```json
{"op": "world.scatter_instances", "setup": [{"id": "h", "op": "world.terrain_generate", "args": {"spec": {"resolution": 9, "cell_m": 8, "seed": 5, "elevation_m": [0, 0.25]}}}, {"id": "b", "op": "world.biome_map", "args": {"heightfield": "$h", "rules": [{"name": "meadow"}]}}], "args": {"heightfield": "$h", "biomes": "$b", "assets": [{"id": "rock", "kind": "rock", "provenance": "prototype"}], "rules": [{"asset": "rock", "distance_m": 2}], "params": {"max_instances": 4}}}
```

### `world.stream_tick`

Plan and apply one deterministic distance-driven world lifecycle tick.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `world` | object | required |  |  |
| `viewer` | object | required |  |  |
| `policy` | object | required |  |  |
| `state` | object | null |  |  |
| `modifications` | object | null |  |  |

Returns: object: {state,queues,events,metrics}

Validation: bounded residency, directional prefetch and hysteresis; state survives unload and assets release only when the last chunk lets go

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_WORLD` (nested data or geometry violates the world contract); `E_BUDGET` (the request exceeds the bounded reference workload)

```json
{"op": "world.stream_tick", "setup": [{"id": "h", "op": "world.terrain_generate", "args": {"spec": {"resolution": 9, "cell_m": 8, "seed": 5, "elevation_m": [0, 0.25]}}}, {"id": "t", "op": "world.terrain_chunks", "args": {"heightfield": "$h", "chunk_cells": 4}}, {"id": "w", "op": "world.world_manifest", "args": {"spec": {"id": "contract-demo"}, "heightfield": "$h", "terrain": "$t", "entities": [], "assets": []}}], "args": {"world": "$w", "viewer": {"position": [15, 18]}, "policy": {"active_limit": 2}}}
```

### `world.street_grid`

Create a connected rectangular road specification with configurable metric spacing.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {nodes,edges,lane_width_m,sidewalk_m,shoulder_m,sample_m}

Validation: positive spacing and connected orthogonal road topology

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_WORLD` (nested data or geometry violates the world contract); `E_BUDGET` (the request exceeds the bounded reference workload)

```json
{"op": "world.street_grid", "setup": [], "args": {"spec": {"bounds": [[8, 8], [56, 56]]}}}
```

### `world.terrain_analyze`

Derive upward normals, slope, elevation and combined threshold masks.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `heightfield` | object | required |  |  |
| `mask` | object | null |  |  |

Returns: object: {elevation_m, slope_deg, normals, mask, dimensions, min_m, max_m}

Validation: axis order is [y,x]; normals are normalized and share global samples with chunk meshes

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_WORLD` (nested data or geometry violates the world contract); `E_BUDGET` (the request exceeds the bounded reference workload)

```json
{"op": "world.terrain_analyze", "setup": [{"id": "h", "op": "world.terrain_generate", "args": {"spec": {"resolution": 9, "cell_m": 8, "seed": 5, "elevation_m": [0, 0.25]}}}], "args": {"heightfield": "$h", "mask": {"slope_deg": [0, 25]}}}
```

### `world.terrain_chunks`

Subdivide a heightfield into render LODs with full-resolution shared rims and collision grids.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `heightfield` | object | required |  |  |
| `chunk_cells` | integer | required | [2, 128] |  |
| `lod_steps` | list | [1, 2, 4] |  |  |

Returns: object: {schema, origin, cell_m, chunk_size_m, chunks: {id: {bounds, grid, collision, lods}}}

Validation: all LODs retain the same boundary vertices and edges; collision tiles include both shared edges

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_WORLD` (nested data or geometry violates the world contract); `E_BUDGET` (the request exceeds the bounded reference workload)

```json
{"op": "world.terrain_chunks", "setup": [{"id": "h", "op": "world.terrain_generate", "args": {"spec": {"resolution": 9, "cell_m": 8, "seed": 5, "elevation_m": [0, 0.25]}}}], "args": {"heightfield": "$h", "chunk_cells": 4}}
```

### `world.terrain_edit`

Blend compatible grids using a mask and apply optional thermal and hydraulic erosion approximations.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `heightfield` | object | required |  |  |
| `blend` | object | null |  |  |
| `erosion` | object | null |  |  |

Returns: object: {heightfield, metrics: {max_change_m, thermal_steps, hydraulic_steps, model}}

Validation: blends require matching coordinates; closed boundaries conserve the approximate bed load

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_WORLD` (nested data or geometry violates the world contract); `E_BUDGET` (the request exceeds the bounded reference workload)

```json
{"op": "world.terrain_edit", "setup": [{"id": "h", "op": "world.terrain_generate", "args": {"spec": {"resolution": 9, "cell_m": 8, "seed": 5, "elevation_m": [0, 0.25]}}}], "args": {"heightfield": "$h", "erosion": {"thermal_steps": 2, "hydraulic_steps": 2}}}
```

### `world.terrain_generate`

Generate a seeded multi-octave elevation grid with an optional radial profile.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {schema, type, origin, cell_m, heights}

Validation: seed and inputs reproduce identical samples; elevation stays inside the specified range

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_WORLD` (nested data or geometry violates the world contract); `E_BUDGET` (the request exceeds the bounded reference workload)

```json
{"op": "world.terrain_generate", "setup": [], "args": {"spec": {"resolution": 9, "cell_m": 8, "seed": 5, "elevation_m": [0, 0.25]}}}
```

### `world.terrain_seams`

Compare actual boundary segments across every neighboring LOD pair and collision tile.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `terrain` | object | required |  |  |
| `tolerance_m` | number | 1e-06 | [1e-09, 0.1] |  |

Returns: object: {valid, checked_pairs, errors}

Validation: detect mismatched border heights and T-junctions

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_WORLD` (nested data or geometry violates the world contract); `E_BUDGET` (the request exceeds the bounded reference workload)

```json
{"op": "world.terrain_seams", "setup": [{"id": "h", "op": "world.terrain_generate", "args": {"spec": {"resolution": 9, "cell_m": 8, "seed": 5, "elevation_m": [0, 0.25]}}}, {"id": "t", "op": "world.terrain_chunks", "args": {"heightfield": "$h", "chunk_cells": 4}}], "args": {"terrain": "$t"}}
```

### `world.urban_layout`

Subdivide closed street blocks into reserved land and accessible buildable parcels.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `roads` | object | required |  |  |
| `spec` | object | required |  |  |

Returns: object: {schema,blocks,parcels,parks,corridors,pedestrian_routes,rejected}

Validation: derive bounded faces from authored planar road graphs; keep parcels inside road reserves and connect frontage

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_WORLD` (nested data or geometry violates the world contract); `E_BUDGET` (the request exceeds the bounded reference workload)

```json
{"op": "world.urban_layout", "setup": [{"id": "h", "op": "world.terrain_generate", "args": {"spec": {"resolution": 9, "cell_m": 8, "seed": 5, "elevation_m": [0, 0.25]}}}, {"id": "s", "op": "world.street_grid", "args": {"spec": {"bounds": [[8, 8], [56, 56]]}}}, {"id": "r", "op": "world.road_build", "args": {"spec": "$s", "heightfield": "$h"}}], "args": {"roads": "$r", "spec": {"seed": 1}}}
```

### `world.world_assemble`

Build a small parameterized world with connected terrain, streets, architecture and environment placements.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {quality,world,layout,buildings,seams,earthwork,runtime}

Validation: requires explicit prototype quality; use the same manifest for rendering and reference simulation

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_WORLD` (nested data or geometry violates the world contract); `E_BUDGET` (the request exceeds the bounded reference workload)

```json
{"op": "world.world_assemble", "setup": [], "args": {"spec": {"id": "crossroads", "quality": "prototype", "seed": 12, "terrain": {"resolution": 17, "cell_m": 6, "elevation_m": [0, 0]}, "grid": {"bounds": [[8, 8], [88, 88]], "columns": 3, "rows": 3}, "districts": {"park_every": 4}, "max_instances": 30}}}
```

### `world.world_manifest`

Build the versioned spatial index, chunk ownership, and asset/dependency manifests.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |
| `heightfield` | object | required |  |  |
| `terrain` | object | required |  |  |
| `entities` | list | required |  |  |
| `assets` | list | required |  |  |

Returns: object: {schema,id,seed,coordinates,terrain,ground,roads,assets,entities,chunks,revision}

Validation: one metric Z-up world, one spawning owner, overlapping chunk references, validated dependency IDs

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_WORLD` (nested data or geometry violates the world contract); `E_BUDGET` (the request exceeds the bounded reference workload)

```json
{"op": "world.world_manifest", "setup": [{"id": "h", "op": "world.terrain_generate", "args": {"spec": {"resolution": 9, "cell_m": 8, "seed": 5, "elevation_m": [0, 0.25]}}}, {"id": "t", "op": "world.terrain_chunks", "args": {"heightfield": "$h", "chunk_cells": 4}}], "args": {"spec": {"id": "contract-demo"}, "heightfield": "$h", "terrain": "$t", "entities": [], "assets": []}}
```

### `world.world_query`

Query world and chunk coordinates, broad-phase bounds, and shared ground, friction and collision.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `world` | object | required |  |  |
| `query` | object | required |  |  |

Returns: object: {chunk,local_xy,world_xy,surface,entities,hit}

Validation: bounds include overlapping chunk references; collision uses the established ground and ray proxy contract

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_WORLD` (nested data or geometry violates the world contract); `E_BUDGET` (the request exceeds the bounded reference workload)

```json
{"op": "world.world_query", "setup": [{"id": "h", "op": "world.terrain_generate", "args": {"spec": {"resolution": 9, "cell_m": 8, "seed": 5, "elevation_m": [0, 0.25]}}}, {"id": "t", "op": "world.terrain_chunks", "args": {"heightfield": "$h", "chunk_cells": 4}}, {"id": "w", "op": "world.world_manifest", "args": {"spec": {"id": "contract-demo"}, "heightfield": "$h", "terrain": "$t", "entities": [], "assets": []}}], "args": {"world": "$w", "query": {"xy": [5, 8]}}}
```

### `world.world_reference_sim`

Exercise a shared world with vehicle, character, NPC navigation, traffic and lifecycle systems.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `fixture` | object | required |  |  |
| `steps` | integer | 30 | [1, 160] |  |

Returns: object: {character,vehicle,camera,npc,traffic,stream,save,runtime_save,hud,ecs,budget}

Validation: both reference controllers consume shared terrain and collision; runs without rendering

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_WORLD` (nested data or geometry violates the world contract); `E_BUDGET` (the request exceeds the bounded reference workload)

```json
{"op": "world.world_reference_sim", "setup": [{"id": "fixture", "op": "world.world_assemble", "args": {"spec": {"id": "crossroads", "quality": "prototype", "seed": 12, "terrain": {"resolution": 17, "cell_m": 6, "elevation_m": [0, 0]}, "grid": {"bounds": [[8, 8], [88, 88]], "columns": 3, "rows": 3}, "districts": {"park_every": 4}, "max_instances": 30}}}], "args": {"fixture": "$fixture", "steps": 12}}
```

### `world.world_snapshot`

Serialize or restore a versioned world lifecycle snapshot with revision validation.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `world` | object | required |  |  |
| `snapshot` | object | required |  |  |

Returns: object: {state,json,digest}

Validation: canonical JSON, active references validated, restoration bound to the world revision

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_WORLD` (nested data or geometry violates the world contract); `E_BUDGET` (the request exceeds the bounded reference workload)

```json
{"op": "world.world_snapshot", "setup": [{"id": "h", "op": "world.terrain_generate", "args": {"spec": {"resolution": 9, "cell_m": 8, "seed": 5, "elevation_m": [0, 0.25]}}}, {"id": "t", "op": "world.terrain_chunks", "args": {"heightfield": "$h", "chunk_cells": 4}}, {"id": "w", "op": "world.world_manifest", "args": {"spec": {"id": "contract-demo"}, "heightfield": "$h", "terrain": "$t", "entities": [], "assets": []}}, {"id": "lifecycle", "op": "world.stream_tick", "args": {"world": "$w", "viewer": {"position": [15, 18]}, "policy": {"active_limit": 2}}}], "args": {"world": "$w", "snapshot": "$lifecycle.state"}}
```

## Lane G

### `gameplay.chase_camera`

Critically damped chase-camera reference: follows a target path at a fixed offset behind its heading with spring smoothing; returns camera positions and lag statistics for tuning.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `target_path` | polyline3 | required |  | target positions per tick |
| `dt` | number | 0.016666666666666666 | [0.0001, 1.0] |  |
| `distance_m` | number | 6.0 | [0.1, 100.0] |  |
| `height_m` | number | 2.0 | [-10.0, 50.0] |  |
| `stiffness` | number | 8.0 | [0.1, 200.0] | angular frequency (1/s) of the critically damped spring |

Returns: object: {positions, max_lag_m, mean_lag_m}

Failure modes: `E_PARAM` (an argument violates the parameter contract)

```json
{"op": "gameplay.chase_camera", "args": {"target_path": [[0.0, 0.0, 0.0], [0.5, 0.0, 0.0], [1.0, 0.0, 0.0], [1.5, 0.0, 0.0], [2.0, 0.0, 0.0], [2.5, 0.0, 0.0], [3.0, 0.0, 0.0], [3.5, 0.0, 0.0], [4.0, 0.0, 0.0], [4.5, 0.0, 0.0], [5.0, 0.0, 0.0], [5.5, 0.0, 0.0], [6.0, 0.0, 0.0], [6.5, 0.0, 0.0], [7.0, 0.0, 0.0], [7.5, 0.0, 0.0], [8.0, 0.0, 0.0], [8.5, 0.0, 0.0], [9.0, 0.0, 0.0], [9.5, 0.0, 0.0], [10.0, 0.0, 0.0], [10.5, 0.0, 0.0], [11.0, 0.0, 0.0], [11.5, 0.0, 0.0], [12.0, 0.0, 0.0], [12.5, 0.0, 0.0], [13.0, 0.0, 0.0], [13.5, 0.0, 0.0], [14.0, 0.0, 0.0], [14.5, 0.0, 0.0], [15.0, 0.0, 0.0], [15.5, 0.0, 0.0], [16.0, 0.0, 0.0], [16.5, 0.0, 0.0], [17.0, 0.0, 0.0], [17.5, 0.0, 0.0], [18.0, 0.0, 0.0], [18.5, 0.0, 0.0], [19.0, 0.0, 0.0], [19.5, 0.0, 0.0], [20.0, 0.0, 0.0], [20.5, 0.0, 0.0], [21.0, 0.0, 0.0], [21.5, 0.0, 0.0], [22.0, 0.0, 0.0], [22.5, 0.0, 0.0], [23.0, 0.0, 0.0], [23.5, 0.0, 0.0], [24.0, 0.0, 0.0], [24.5, 0.0, 0.0], [25.0, 0.0, 0.0], [25.5, 0.0, 0.0], [26.0, 0.0, 0.0], [26.5, 0.0, 0.0], [27.0, 0.0, 0.0], [27.5, 0.0, 0.0], [28.0, 0.0, 0.0], [28.5, 0.0, 0.0], [29.0, 0.0, 0.0], [29.5, 0.0, 0.0]], "dt": 0.016666666666666666}}
```

### `gameplay.ecs_simulate`

Run a deterministic entity-component simulation: spawn entities from component dicts, run built-in systems in order for N fixed steps, return the final component snapshot and a checksum (cross-engine determinism oracle).

| param | type | default | range / values | description |
|---|---|---|---|---|
| `entities` | list | required |  | [{component_type: {field: value}}] |
| `systems` | list | required |  | ordered built-in system names: integrate_velocity, linear_drag, lifetime |
| `steps` | integer | required | [0, 100000] |  |
| `dt` | number | 0.016666666666666666 | [1e-05, 1.0] |  |

Returns: object: {snapshot, checksum, entities, steps}

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_SYSTEM` (unknown system name)

```json
{"op": "gameplay.ecs_simulate", "args": {"entities": [{"transform": {"x": 0}, "velocity": {"vx": 10}, "drag": {"k": 0.5}}], "systems": ["linear_drag", "integrate_velocity"], "steps": 60}}
```

### `gameplay.fixed_step_schedule`

Fixed-timestep scheduling contract: given variable frame times, the number of simulation steps per frame (with a max-substep cap that drops whole excess steps) and the render interpolation alpha; identical in the runtime adapters.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `frame_dts` | list | required |  |  |
| `dt` | number | required | [0.0001, 1.0] |  |
| `max_substeps` | integer | 8 | [1, 1000] |  |

Returns: object: {steps, alphas, dropped_steps, total_steps}

Failure modes: `E_PARAM` (an argument violates the parameter contract)

```json
{"op": "gameplay.fixed_step_schedule", "args": {"frame_dts": [0.016, 0.017, 0.033, 0.25, 0.008], "dt": 0.008333333333333333, "max_substeps": 8}}
```

### `gameplay.input_map_validate`

Validate an input map: actions (button / axis) bound per device and context, no binding used twice in one context, every action reachable on each required device, axis bindings carry a scale.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `input_map` | object | required |  | {actions: {name: {type: button|axis}}, contexts: {name: [{action, device, key, scale?}]}} |
| `required_devices` | list | ["keyboard", "gamepad"] |  |  |

Returns: object: {valid, errors, warnings, coverage: {context: {device: [unbound actions]}}}

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_SCHEMA` (actions or contexts missing)

```json
{"op": "gameplay.input_map_validate", "args": {"input_map": {"actions": {"throttle": {"type": "axis"}, "steer": {"type": "axis"}, "brake": {"type": "axis"}, "handbrake": {"type": "button"}, "pause": {"type": "button"}, "camera_cycle": {"type": "button"}}, "contexts": {"driving": [{"action": "throttle", "device": "keyboard", "key": "W", "scale": 1}, {"action": "brake", "device": "keyboard", "key": "S", "scale": 1}, {"action": "steer", "device": "keyboard", "key": "A", "scale": -1}, {"action": "steer", "device": "keyboard", "key": "D", "scale": 1}, {"action": "handbrake", "device": "keyboard", "key": "Space"}, {"action": "pause", "device": "keyboard", "key": "Escape"}, {"action": "camera_cycle", "device": "keyboard", "key": "C"}, {"action": "throttle", "device": "gamepad", "key": "RightTrigger", "scale": 1}, {"action": "brake", "device": "gamepad", "key": "LeftTrigger", "scale": 1}, {"action": "steer", "device": "gamepad", "key": "LeftStickX", "scale": 1}, {"action": "handbrake", "device": "gamepad", "key": "FaceButtonBottom"}, {"action": "pause", "device": "gamepad", "key": "Start"}, {"action": "camera_cycle", "device": "gamepad", "key": "FaceButtonTop"}]}}}}
```

### `gameplay.input_resolve`

Resolve device state into action values for one input context: axis bindings sum scale * value (clamped to [-1, 1], per-binding deadzone), button bindings are pressed at >= 0.5; the runtime adapters implement the same function.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `input_map` | object | required |  |  |
| `context` | string | required |  |  |
| `pressed` | object | required |  | {'device:key': value} |

Returns: object: {action: value}

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_CONTEXT` (unknown context)

```json
{"op": "gameplay.input_resolve", "args": {"input_map": {"actions": {"throttle": {"type": "axis"}, "steer": {"type": "axis"}, "brake": {"type": "axis"}, "handbrake": {"type": "button"}, "pause": {"type": "button"}, "camera_cycle": {"type": "button"}}, "contexts": {"driving": [{"action": "throttle", "device": "keyboard", "key": "W", "scale": 1}, {"action": "brake", "device": "keyboard", "key": "S", "scale": 1}, {"action": "steer", "device": "keyboard", "key": "A", "scale": -1}, {"action": "steer", "device": "keyboard", "key": "D", "scale": 1}, {"action": "handbrake", "device": "keyboard", "key": "Space"}, {"action": "pause", "device": "keyboard", "key": "Escape"}, {"action": "camera_cycle", "device": "keyboard", "key": "C"}, {"action": "throttle", "device": "gamepad", "key": "RightTrigger", "scale": 1}, {"action": "brake", "device": "gamepad", "key": "LeftTrigger", "scale": 1}, {"action": "steer", "device": "gamepad", "key": "LeftStickX", "scale": 1}, {"action": "handbrake", "device": "gamepad", "key": "FaceButtonBottom"}, {"action": "pause", "device": "gamepad", "key": "Start"}, {"action": "camera_cycle", "device": "gamepad", "key": "FaceButtonTop"}]}}, "context": "driving", "pressed": {"keyboard:W": 1, "keyboard:D": 1, "gamepad:LeftStickX": -0.4}}}
```

### `gameplay.mission_graph_validate`

Validate a mission / progression graph: unique ids, prerequisites resolve, no cycles, every mission reachable from the start set, rewards / unlocks reference declared items.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `graph` | object | required |  | {missions: [{id, requires: [...], unlocks: [...], rewards: {...}}], items: [...], start: [...]} |

Returns: object: {valid, order (topological), unreachable, errors}

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_SCHEMA` (missions missing)

```json
{"op": "gameplay.mission_graph_validate", "args": {"graph": {"items": ["car_coupe", "track_coast", "track_city"], "start": ["intro"], "missions": [{"id": "intro", "unlocks": ["car_coupe"]}, {"id": "coast_sprint", "requires": ["intro"], "unlocks": ["track_coast"]}, {"id": "city_circuit", "requires": ["intro"], "unlocks": ["track_city"]}, {"id": "championship", "requires": ["coast_sprint", "city_circuit"]}]}}}
```

### `gameplay.save_roundtrip`

Save-data contract: serialise a game state to versioned canonical JSON with a checksum, migrate older versions through declared steps (add / rename / remove), verify required fields and that load(save(x)) == x.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `state` | object | required |  |  |
| `version` | integer | required | [1, ] |  |
| `required` | list | [] |  |  |
| `migrations` | object | {} |  | {'<from version>': {to, add: {}, rename: {}, remove: []}} |
| `legacy` | object | null |  | an older save {version, state} to migrate and check |

Returns: object: {ok, bytes, checksum, roundtrip_equal, migrated_version?, missing_required}

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_SAVE` (state is not JSON-serialisable)

```json
{"op": "gameplay.save_roundtrip", "args": {"state": {"money": 1200, "cars": ["car_coupe"], "progress": {"intro": true}}, "version": 2, "required": ["money", "cars"], "migrations": {"1": {"to": 2, "rename": {"credits": "money"}, "add": {"cars": []}}}, "legacy": {"version": 1, "state": {"credits": 300}}}}
```

### `stage6.compile`

Validate a shared gameplay scene and compile authored paths and collision proxies.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {scene,scope,sha256}

Validation: reject unsafe static travel, unreachable patrols, unbound inputs and missing mission sources

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "stage6.compile", "args": {"spec": {"schema": "aaa-foundry/gameplay-scene/1", "id": "short_scene", "grid": ["#####", "#...#", "#####"], "spawn": [1.5, 1.5, 0], "camera_yaw": 1.55, "missions": [{"id": "authorize", "label": "Authorize power", "checkpoint": true}], "objects": [{"id": "console", "kind": "button", "position": [2.0, 1.5, 0.9], "mission": "authorize", "animation": "press"}], "input_map": {"actions": {"forward": {"type": "axis"}, "strafe": {"type": "axis"}, "turn": {"type": "axis"}, "jump": {"type": "button"}, "sprint": {"type": "button"}, "crouch": {"type": "button"}, "interact": {"type": "button"}, "reset": {"type": "button"}, "camera": {"type": "button"}}, "contexts": {"play": [{"action": "forward", "device": "keyboard", "key": "KeyW", "scale": 1}, {"action": "strafe", "device": "keyboard", "key": "KeyD", "scale": 1}, {"action": "turn", "device": "keyboard", "key": "ArrowRight", "scale": 1}, {"action": "jump", "device": "keyboard", "key": "Space"}, {"action": "sprint", "device": "keyboard", "key": "ShiftLeft"}, {"action": "crouch", "device": "keyboard", "key": "ControlLeft"}, {"action": "interact", "device": "keyboard", "key": "KeyE"}, {"action": "reset", "device": "keyboard", "key": "KeyR"}, {"action": "camera", "device": "keyboard", "key": "KeyV"}]}}, "hud": [{"id": "objective", "anchor": "top_left", "size": [480, 30], "bind": "objective"}]}}}
```

### `stage6.functional_asset`

Validate physical and behavioral bindings to an existing visual package.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {id,visual,physics,behavior,events,persistence,budget,sha256}

Validation: component and socket references resolve in the unmodified package; does not mutate rendering assets

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "stage6.functional_asset", "setup": [{"id": "ref", "op": "intel.reconcile", "args": {"spec": {"id": "sample_module", "references": [{"id": "drawing", "purpose": "technical", "category": "mechanical", "provenance": {"source": "Foundry original engineering example", "rights": "approved", "license": "repository license"}, "observations": [{"component": "shell", "feature": "aperture", "kind": "fact", "value": "through", "confidence": 1.0, "statement": "The diagram includes an axial opening and a retained upper bolt."}]}]}}}, {"id": "brief", "op": "intel.compile", "args": {"spec": {"id": "sample_module", "scope": "architecture", "prompt": "Build a service portal.", "reference": "$ref", "components": [{"id": "shell", "shape": "repeatable", "references": ["drawing"]}, {"id": "bolt", "parent": "shell", "shape": "repeatable", "references": ["drawing"]}]}}}, {"id": "good", "op": "production.build_asset", "args": {"spec": {"brief": "$brief", "reference": "$ref", "provenance": {"source": "Foundry original engineering example", "rights": "approved", "license": "repository license"}, "parts": [{"id": "shell", "geometry": {"id": "shell", "kind": "panel", "size_m": [1.2, 1.1, 0.2], "bevel_m": 0.01, "opening_m": [0.8, 0.7], "opening": "through", "regions": {"surface": "paint", "edge": "paint", "reveal": "paint"}}}, {"id": "bolt", "parent": "shell", "geometry": {"kind": "fastener", "radius_m": 0.025, "head_m": 0.013, "length_m": 0.035, "regions": {"surface": "paint"}}}], "materials": [{"id": "paint", "pbr": {"base_color": "#536954", "roughness": 0.5}}], "features": [{"id": "pass", "tier": "secondary", "component": "shell", "feature": "through-opening", "size_m": 0.7, "view_distance_m": 1.0}, {"id": "bolt", "tier": "tertiary", "component": "bolt", "feature": "hex-head", "size_m": 0.05, "view_distance_m": 1.0}]}}}], "args": {"spec": {"package": "$good.package", "component": "bolt", "kind": "button", "physics": {"mass_kg": 0.4}, "events": {"audio": "toggle", "animation": "press"}, "persistence": "checkpoint"}}}
```

### `stage6.inspect`

Check mechanics, gameplay events, movement, objective reachability, HUD and state recovery.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {status,checks,missing,runtime,experience,sha256}

Validation: executes the supplied input instead of trusting a claimed result; offline evidence and experiential acceptance stay separate

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "stage6.inspect", "setup": [{"id": "level", "op": "stage6.compile", "args": {"spec": {"schema": "aaa-foundry/gameplay-scene/1", "id": "short_scene", "grid": ["#####", "#...#", "#####"], "spawn": [1.5, 1.5, 0], "camera_yaw": 1.55, "missions": [{"id": "authorize", "label": "Authorize power", "checkpoint": true}], "objects": [{"id": "console", "kind": "button", "position": [2.0, 1.5, 0.9], "mission": "authorize", "animation": "press"}], "input_map": {"actions": {"forward": {"type": "axis"}, "strafe": {"type": "axis"}, "turn": {"type": "axis"}, "jump": {"type": "button"}, "sprint": {"type": "button"}, "crouch": {"type": "button"}, "interact": {"type": "button"}, "reset": {"type": "button"}, "camera": {"type": "button"}}, "contexts": {"play": [{"action": "forward", "device": "keyboard", "key": "KeyW", "scale": 1}, {"action": "strafe", "device": "keyboard", "key": "KeyD", "scale": 1}, {"action": "turn", "device": "keyboard", "key": "ArrowRight", "scale": 1}, {"action": "jump", "device": "keyboard", "key": "Space"}, {"action": "sprint", "device": "keyboard", "key": "ShiftLeft"}, {"action": "crouch", "device": "keyboard", "key": "ControlLeft"}, {"action": "interact", "device": "keyboard", "key": "KeyE"}, {"action": "reset", "device": "keyboard", "key": "KeyR"}, {"action": "camera", "device": "keyboard", "key": "KeyV"}]}}, "hud": [{"id": "objective", "anchor": "top_left", "size": [480, 30], "bind": "objective"}]}}}], "args": {"spec": {"compiled": "$level", "timeline": [{"control": {"forward": 0.8}, "ticks": 9}, {"keys": {"keyboard:KeyE": 1}}], "mechanisms": ["console"], "animation": ["press"]}}}
```

### `stage6.native_gameplay`

Map verified reference mechanics to version-aware native API and dependency routes.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {engine,maturity,status,routes,blockers,sha256}

Validation: dependency presence only qualifies project preparation; native build, collision, animation, packaging and playtest require isolated evidence

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "stage6.native_gameplay", "args": {"spec": {"engine": "unreal", "editor_version": "5.8.1", "features": ["character", "mechanisms"], "packages": ["EnhancedInput"]}}}
```

### `stage6.simulate`

Run a validated fixed-step interactive scene with actual input, motion, mission state and typed events.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {state,hud,widgets,entities,history,save,scope}

Validation: uses existing character motor, camera, input and HUD contracts; save and restore keep mission, equipment, mechanisms and NPC state

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "stage6.simulate", "setup": [{"id": "level", "op": "stage6.compile", "args": {"spec": {"schema": "aaa-foundry/gameplay-scene/1", "id": "short_scene", "grid": ["#####", "#...#", "#####"], "spawn": [1.5, 1.5, 0], "camera_yaw": 1.55, "missions": [{"id": "authorize", "label": "Authorize power", "checkpoint": true}], "objects": [{"id": "console", "kind": "button", "position": [2.0, 1.5, 0.9], "mission": "authorize", "animation": "press"}], "input_map": {"actions": {"forward": {"type": "axis"}, "strafe": {"type": "axis"}, "turn": {"type": "axis"}, "jump": {"type": "button"}, "sprint": {"type": "button"}, "crouch": {"type": "button"}, "interact": {"type": "button"}, "reset": {"type": "button"}, "camera": {"type": "button"}}, "contexts": {"play": [{"action": "forward", "device": "keyboard", "key": "KeyW", "scale": 1}, {"action": "strafe", "device": "keyboard", "key": "KeyD", "scale": 1}, {"action": "turn", "device": "keyboard", "key": "ArrowRight", "scale": 1}, {"action": "jump", "device": "keyboard", "key": "Space"}, {"action": "sprint", "device": "keyboard", "key": "ShiftLeft"}, {"action": "crouch", "device": "keyboard", "key": "ControlLeft"}, {"action": "interact", "device": "keyboard", "key": "KeyE"}, {"action": "reset", "device": "keyboard", "key": "KeyR"}, {"action": "camera", "device": "keyboard", "key": "KeyV"}]}}, "hud": [{"id": "objective", "anchor": "top_left", "size": [480, 30], "bind": "objective"}]}}}], "args": {"spec": {"compiled": "$level", "timeline": [{"keys": {"keyboard:KeyE": 1}}]}}}
```

### `stage7.gameplay`

Apply an authored animation cue to real Stage 6 interaction input.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {state,changed_objectives,trace,scope}

Validation: only cues crossed on the playback interval dispatch interaction

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "stage7.gameplay", "setup": [{"id": "level", "op": "stage6.compile", "args": {"spec": {"schema": "aaa-foundry/gameplay-scene/1", "id": "short_scene", "grid": ["#####", "#...#", "#####"], "spawn": [1.5, 1.5, 0], "camera_yaw": 1.55, "missions": [{"id": "authorize", "label": "Authorize power", "checkpoint": true}], "objects": [{"id": "console", "kind": "button", "position": [2.0, 1.5, 0.9], "mission": "authorize", "animation": "press"}], "input_map": {"actions": {"forward": {"type": "axis"}, "strafe": {"type": "axis"}, "turn": {"type": "axis"}, "jump": {"type": "button"}, "sprint": {"type": "button"}, "crouch": {"type": "button"}, "interact": {"type": "button"}, "reset": {"type": "button"}, "camera": {"type": "button"}}, "contexts": {"play": [{"action": "forward", "device": "keyboard", "key": "KeyW", "scale": 1}, {"action": "strafe", "device": "keyboard", "key": "KeyD", "scale": 1}, {"action": "turn", "device": "keyboard", "key": "ArrowRight", "scale": 1}, {"action": "jump", "device": "keyboard", "key": "Space"}, {"action": "sprint", "device": "keyboard", "key": "ShiftLeft"}, {"action": "crouch", "device": "keyboard", "key": "ControlLeft"}, {"action": "interact", "device": "keyboard", "key": "KeyE"}, {"action": "reset", "device": "keyboard", "key": "KeyR"}, {"action": "camera", "device": "keyboard", "key": "KeyV"}]}}, "hud": [{"id": "objective", "anchor": "top_left", "size": [480, 30], "bind": "objective"}]}}}], "args": {"spec": {"compiled": "$level", "clip": {"name": "authored-service-step", "duration_s": 1.0, "root_motion": true, "root_joint": "root", "loop": false, "events": [{"t": 0.25, "name": "foot_contact"}, {"t": 0.64, "name": "press"}], "tracks": {"root": {"t": {"times": [0, 0.25, 0.5, 0.75, 1.0], "values": [[0, 0, 0], [0, -0.027, 0], [0, -0.069, 0], [0, -0.116, 0], [0, -0.15, 0]]}}, "hips": {"t": {"times": [0, 0.25, 0.5, 0.75, 1.0], "values": [[0, 0, 0.9078], [0, 0, 0.9078], [0, 0, 0.9078], [0, 0, 0.9078], [0, 0, 0.9078]]}}, "thigh_L": {"r": {"times": [0, 0.25, 0.5, 0.75, 1.0], "values": [[-0.0697564737441253, -0.0, -0.0, 0.9975640502598242], [-0.03489949670250097, -0.0, -0.0, 0.9993908270190958], [-0.008726535498373935, -0.0, -0.0, 0.9999619230641713], [-0.0697564737441253, -0.0, -0.0, 0.9975640502598242], [-0.10452846326765347, -0.0, -0.0, 0.9945218953682733]]}}, "shin_L": {"r": {"times": [0, 0.25, 0.5, 0.75, 1.0], "values": [[0.13917310096006544, 0.0, 0.0, 0.9902680687415704], [0.13052619222005157, 0.0, 0.0, 0.9914448613738104], [0.13917310096006544, 0.0, 0.0, 0.9902680687415704], [0.16504760586067765, 0.0, 0.0, 0.9862856015372314], [0.224951054343865, 0.0, 0.0, 0.9743700647852352]]}}}}, "interval_s": [0.6, 0.7], "cue": "press"}}}
```

## Lane U

### `ui.hud_bind`

HUD data binding contract: resolve each widget's anchored pixel rectangle at a resolution and format its bound value ('bind' path into the data, 'format' with {value}, {value:.Nf} or {value:d}); unresolved bindings are reported. The runtime adapters implement the same function.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `widgets` | list | required |  |  |
| `data` | object | required |  |  |
| `resolution` | list | [1920, 1080] |  |  |

Returns: object: {widgets: {id: {rect: [x0, y0, x1, y1], text}}, unresolved: [ids]}

Failure modes: `E_PARAM` (an argument violates the parameter contract)

```json
{"op": "ui.hud_bind", "args": {"widgets": [{"id": "speed", "anchor": "bottom_right", "size": [0.16, 0.1], "offset": [-0.06, -0.06], "bind": "vehicle.speed_kph", "format": "{value:.0f} km/h"}, {"id": "gear", "anchor": "bottom_right", "size": [0.06, 0.06], "offset": [-0.06, -0.17], "bind": "vehicle.gear", "format": "G{value:d}"}, {"id": "position", "anchor": "top_left", "size": [0.12, 0.08], "offset": [0.06, 0.06], "bind": "race.position", "format": "P{value}"}, {"id": "traffic", "anchor": "top_right", "size": [0.2, 0.08], "offset": [-0.06, 0.06], "bind": "traffic.active", "format": "{value} vehicles"}], "data": {"vehicle": {"speed_kph": 87.4, "gear": 3}, "race": {"position": 2}}}}
```

### `ui.hud_layout_validate`

Validate a HUD layout at several resolutions / aspect ratios: anchored widgets stay inside the title-safe area, do not overlap within a layer, and keep a minimum readable size.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `widgets` | list | required |  | [{id, anchor, size: [w, h], offset: [x, y], relative: true, layer: 0, min_px: [w, h]}] |
| `resolutions` | list | [[1920, 1080], [2560, 1080], [1280, 800], [3840, 2160]] |  |  |
| `safe_area` | number | 0.9 | [0.5, 1.0] | title-safe fraction of each dimension |

Returns: object: {valid, errors: [{code, message, resolution}], rects}

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_SCHEMA` (unknown anchor or missing size)

```json
{"op": "ui.hud_layout_validate", "args": {"widgets": [{"id": "speedometer", "anchor": "bottom_right", "size": [0.16, 0.2], "offset": [-0.06, -0.06], "min_px": [160, 160]}, {"id": "minimap", "anchor": "bottom_left", "size": [0.16, 0.25], "offset": [0.06, -0.06], "min_px": [160, 160]}, {"id": "position", "anchor": "top_left", "size": [0.12, 0.08], "offset": [0.06, 0.06]}, {"id": "lap_timer", "anchor": "top_right", "size": [0.14, 0.08], "offset": [-0.06, 0.06]}]}}
```

## Lane P

### `nav.grid_path`

Deterministic weighted A* on a 2D grid: per-cell traversal costs, obstacles, optional 8-connectivity without corner cutting, octile heuristic, fixed tie-breaking (f, h, y, x); structured unreachable errors name the nearest reachable cell.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `grid` | list | required |  | rows: strings using legend characters, or lists of costs (null / <= 0 = obstacle) |
| `start` | list | required |  | [column, row] |
| `goal` | list | required |  | [column, row] |
| `diagonal` | boolean | true |  |  |
| `legend` | object | null |  | char -> cost (null = obstacle); default # . ~ , = |

Returns: object: {path: [[x, y]...], cost, length, expanded}

Validation: path cost equals the sum of step_length * entered-cell cost; same inputs give the same path

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_UNREACHABLE` (no traversable connection); `E_BLOCKED_ENDPOINT` (start or goal is an obstacle); `E_BOUNDS` (start or goal outside the grid)

```json
{"op": "nav.grid_path", "args": {"grid": ["............", "..####......", "..#..#..~~..", "..#..#..~~..", "..#.....~~..", "..######....", "......,,,,..", "............"], "start": [0, 0], "goal": [4, 3]}}
```

### `nav.grid_reachability`

Reachability flood (Dijkstra) from a start cell: number of reachable cells and, per goal, whether it is reachable and at what cost (no exception for unreachable goals).

| param | type | default | range / values | description |
|---|---|---|---|---|
| `grid` | list | required |  |  |
| `start` | list | required |  |  |
| `goals` | list | [] |  |  |
| `diagonal` | boolean | true |  |  |
| `legend` | object | null |  |  |

Returns: object: {reachable_cells, traversable_cells, goals: [{goal, reachable, cost}]}

Failure modes: `E_PARAM` (an argument violates the parameter contract)

```json
{"op": "nav.grid_reachability", "args": {"grid": ["............", "..####......", "..#..#..~~..", "..#..#..~~..", "..#.....~~..", "..######....", "......,,,,..", "............"], "start": [0, 0], "goals": [[4, 3], [11, 7]]}}
```

### `nav.grid_replan`

Dynamic obstacle update: apply cell changes (new obstacles or costs) to a grid, check whether the remaining part of a path is still valid and optimal-cost-consistent, and re-plan from the agent's current cell if it is not.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `grid` | list | required |  |  |
| `path` | list | required |  | current path [[x, y]...] |
| `index` | integer | 0 | [0, ] | agent's current index along path |
| `changes` | list | required |  | [{cell: [x, y], cost: number | null}] (null = obstacle) |
| `diagonal` | boolean | true |  |  |
| `legend` | object | null |  |  |

Returns: object: {invalidated, reason, blocked_at, path, cost, grid_changes}

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_UNREACHABLE` (the change cuts the agent off from its goal)

```json
{"op": "nav.grid_replan", "args": {"grid": ["............", "..####......", "..#..#..~~..", "..#..#..~~..", "..#.....~~..", "..######....", "......,,,,..", "............"], "path": [[0, 6], [1, 6], [2, 6], [3, 6], [4, 6]], "index": 0, "changes": [{"cell": [2, 6], "cost": null}]}}
```

### `nav.lane_graph`

Build a lane-level graph from a road network: right-hand lane centerlines offset from each directed edge, trimmed at junctions, straight junction connectors (lane-index preserving; the outermost lane fans out to extra exit lanes; no U-turns) classified as straight / left / right, connector conflict sets (crossing or merging), gates (degree-1 nodes) as sources / sinks, and connectivity warnings.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `network` | object | required |  |  |
| `lane_width` | number | 3.5 | [2.0, 6.0] |  |
| `junction_radius` | number | 8.0 | [0.0, 50.0] |  |
| `compact` | boolean | false |  | return only summary, sources, sinks and warnings |

Returns: object: {lanes: {id: {edge, dir, index, from_node, to_node, speed_mps, points, length}}, connectors: {id: {node, from, to, turn, conflicts}}, nodes, sources, sinks, warnings, summary}

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_SCHEMA` (network malformed)

```json
{"op": "nav.lane_graph", "args": {"network": {"nodes": {"j00": [0, 0, 0], "j10": [150, 0, 0], "j20": [300, 0, 0], "j01": [0, 150, 0], "j11": [150, 150, 0], "j21": [300, 150, 0], "gW": [-120, 0, 0], "gS": [150, -120, 0], "gS2": [300, -120, 0], "gN": [150, 270, 0], "gE": [420, 150, 0]}, "edges": [{"id": "w0", "a": "gW", "b": "j00", "speed_kph": 50, "lanes": 1}, {"id": "h00", "a": "j00", "b": "j10", "speed_kph": 50, "lanes": 2}, {"id": "h01", "a": "j10", "b": "j20", "speed_kph": 50, "lanes": 2}, {"id": "h10", "a": "j01", "b": "j11", "speed_kph": 40, "lanes": 1}, {"id": "h11", "a": "j11", "b": "j21", "speed_kph": 40, "lanes": 1}, {"id": "v0", "a": "j00", "b": "j01", "speed_kph": 40, "lanes": 1}, {"id": "v1", "a": "j10", "b": "j11", "speed_kph": 50, "lanes": 1}, {"id": "v2", "a": "j20", "b": "j21", "speed_kph": 40, "lanes": 1, "direction": "forward"}, {"id": "s1", "a": "gS", "b": "j10", "speed_kph": 50, "lanes": 1}, {"id": "s2", "a": "gS2", "b": "j20", "speed_kph": 40, "lanes": 1}, {"id": "n1", "a": "j11", "b": "gN", "speed_kph": 50, "lanes": 1}, {"id": "e1", "a": "j21", "b": "gE", "speed_kph": 50, "lanes": 1}]}, "compact": true}}
```

### `nav.road_route`

Shortest route over a directed road network (edges are two-way unless direction is forward / reverse; per-direction lane counts; closed edges via avoid_edges) by distance or travel time; deterministic Dijkstra with (cost, node id) tie-breaking.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `network` | object | required |  | world.road_network format + optional direction, lanes_forward, lanes_reverse per edge |
| `start` | string | required |  |  |
| `goal` | string | required |  |  |
| `metric` | string | "distance" | ['distance', 'time'] |  |
| `avoid_edges` | list | [] |  | edge ids treated as closed (dynamic closures) |
| `return_polyline` | boolean | true |  |  |

Returns: object: {nodes, edges: [{id, dir}], length_m, time_s, cost, polyline?}

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_UNREACHABLE` (no directed connection); `E_NODE` (unknown node id)

```json
{"op": "nav.road_route", "args": {"network": {"nodes": {"j00": [0, 0, 0], "j10": [150, 0, 0], "j20": [300, 0, 0], "j01": [0, 150, 0], "j11": [150, 150, 0], "j21": [300, 150, 0], "gW": [-120, 0, 0], "gS": [150, -120, 0], "gS2": [300, -120, 0], "gN": [150, 270, 0], "gE": [420, 150, 0]}, "edges": [{"id": "w0", "a": "gW", "b": "j00", "speed_kph": 50, "lanes": 1}, {"id": "h00", "a": "j00", "b": "j10", "speed_kph": 50, "lanes": 2}, {"id": "h01", "a": "j10", "b": "j20", "speed_kph": 50, "lanes": 2}, {"id": "h10", "a": "j01", "b": "j11", "speed_kph": 40, "lanes": 1}, {"id": "h11", "a": "j11", "b": "j21", "speed_kph": 40, "lanes": 1}, {"id": "v0", "a": "j00", "b": "j01", "speed_kph": 40, "lanes": 1}, {"id": "v1", "a": "j10", "b": "j11", "speed_kph": 50, "lanes": 1}, {"id": "v2", "a": "j20", "b": "j21", "speed_kph": 40, "lanes": 1, "direction": "forward"}, {"id": "s1", "a": "gS", "b": "j10", "speed_kph": 50, "lanes": 1}, {"id": "s2", "a": "gS2", "b": "j20", "speed_kph": 40, "lanes": 1}, {"id": "n1", "a": "j11", "b": "gN", "speed_kph": 50, "lanes": 1}, {"id": "e1", "a": "j21", "b": "gE", "speed_kph": 50, "lanes": 1}]}, "start": "gW", "goal": "gE", "metric": "time"}}
```

### `nav.route_progress`

Route-progress tracking: project a position onto a route polyline (optionally within a window around the previous arc length, so loops do not jump), returning arc length, remaining distance, fraction, segment, signed lateral offset (+ left) and an off-route flag.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `points` | polyline3 | required |  | route polyline (e.g. nav.road_route polyline) |
| `position` | list | required |  | [x, y] or [x, y, z] |
| `hint_s` | number | null |  |  |
| `window_m` | number | null |  |  |
| `off_route_m` | number | 5.0 | [0.0, ] |  |

Returns: object: {s, total, remaining, fraction, segment, lateral_m, distance_m, off_route}

Failure modes: `E_PARAM` (an argument violates the parameter contract)

```json
{"op": "nav.route_progress", "args": {"points": [[0, 0, 0], [100, 0, 0], [100, 50, 0]], "position": [100.5, 20.0]}}
```

## Lane T

### `traffic.signal_plan_validate`

Validate a fixed-time signal plan against the lane graph: signalised nodes exist and are junctions, every incoming approach edge receives green in some phase, conflicting movements never share a green phase, and timings are positive.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `network` | object | required |  |  |
| `signals` | object | required |  |  |
| `lane_width` | number | 3.5 |  |  |
| `junction_radius` | number | 8.0 |  |  |

Returns: object: {valid, cycles_s: {node: s}, errors, warnings}

Failure modes: `E_PARAM` (an argument violates the parameter contract)

```json
{"op": "traffic.signal_plan_validate", "args": {"network": {"nodes": {"j00": [0, 0, 0], "j10": [150, 0, 0], "j20": [300, 0, 0], "j01": [0, 150, 0], "j11": [150, 150, 0], "j21": [300, 150, 0], "gW": [-120, 0, 0], "gS": [150, -120, 0], "gS2": [300, -120, 0], "gN": [150, 270, 0], "gE": [420, 150, 0]}, "edges": [{"id": "w0", "a": "gW", "b": "j00", "speed_kph": 50, "lanes": 1}, {"id": "h00", "a": "j00", "b": "j10", "speed_kph": 50, "lanes": 2}, {"id": "h01", "a": "j10", "b": "j20", "speed_kph": 50, "lanes": 2}, {"id": "h10", "a": "j01", "b": "j11", "speed_kph": 40, "lanes": 1}, {"id": "h11", "a": "j11", "b": "j21", "speed_kph": 40, "lanes": 1}, {"id": "v0", "a": "j00", "b": "j01", "speed_kph": 40, "lanes": 1}, {"id": "v1", "a": "j10", "b": "j11", "speed_kph": 50, "lanes": 1}, {"id": "v2", "a": "j20", "b": "j21", "speed_kph": 40, "lanes": 1, "direction": "forward"}, {"id": "s1", "a": "gS", "b": "j10", "speed_kph": 50, "lanes": 1}, {"id": "s2", "a": "gS2", "b": "j20", "speed_kph": 40, "lanes": 1}, {"id": "n1", "a": "j11", "b": "gN", "speed_kph": 50, "lanes": 1}, {"id": "e1", "a": "j21", "b": "gE", "speed_kph": 50, "lanes": 1}]}, "signals": {"j10": {"phases": [{"green": ["h00", "h01"], "duration_s": 20}, {"green": ["v1", "s1"], "duration_s": 15}], "yellow_s": 4}, "j11": {"phases": [{"green": ["h10", "h11"], "duration_s": 18}, {"green": ["v1", "n1"], "duration_s": 14}], "yellow_s": 4, "offset_s": 10}}}}
```

### `traffic.simulate`

Deterministic fixed-timestep traffic simulation on a road network: lane-centerline following with IDM car-following, speed limits, acceleration / braking limits, seeded spawning at gates, routed trips (nav.road_route), fixed-time traffic signals, junction connector reservations with conflict sets, exit-lane blocking, despawning, and per-tick collision-risk measurement (gaps, TTC, junction conflicts, red entries).

| param | type | default | range / values | description |
|---|---|---|---|---|
| `network` | object | required |  |  |
| `signals` | object | {} |  | {node: {phases: [{green: [edge ids], duration_s}], yellow_s, offset_s}} |
| `spawns` | list | [] |  | [{node (gate), rate_per_min}] |
| `initial_vehicles` | list | [] |  | [{origin, destination, lane_index, s, v, factor}] |
| `steps` | integer | required | [0, 200000] |  |
| `dt` | number | 0.05 | [0.005, 0.5] |  |
| `seed` | integer | 1 |  |  |
| `driver` | object | null |  | IDM overrides: a, b, T, s0, length, b_max |
| `max_vehicles` | integer | 40 | [1, 2000] |  |
| `lane_width` | number | 3.5 |  |  |
| `junction_radius` | number | 8.0 |  |  |
| `trace_every` | integer | 0 | [0, ] |  |

Returns: object: {metrics: {spawned, despawned, active, collisions, junction_conflicts, red_entries, stop_line_overruns, min_gap_m, min_ttc_s, risk_vehicle_steps, max_speed_ratio, mean_speed_mps}, vehicles, trace?, checksum}

Validation: same seed and inputs give the same checksum; collisions, junction_conflicts and red_entries are 0 on the reference fixture

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_SPAWN` (spawn node is not a gate); `E_SIGNAL` (signal at an unknown node)

```json
{"op": "traffic.simulate", "args": {"network": {"nodes": {"j00": [0, 0, 0], "j10": [150, 0, 0], "j20": [300, 0, 0], "j01": [0, 150, 0], "j11": [150, 150, 0], "j21": [300, 150, 0], "gW": [-120, 0, 0], "gS": [150, -120, 0], "gS2": [300, -120, 0], "gN": [150, 270, 0], "gE": [420, 150, 0]}, "edges": [{"id": "w0", "a": "gW", "b": "j00", "speed_kph": 50, "lanes": 1}, {"id": "h00", "a": "j00", "b": "j10", "speed_kph": 50, "lanes": 2}, {"id": "h01", "a": "j10", "b": "j20", "speed_kph": 50, "lanes": 2}, {"id": "h10", "a": "j01", "b": "j11", "speed_kph": 40, "lanes": 1}, {"id": "h11", "a": "j11", "b": "j21", "speed_kph": 40, "lanes": 1}, {"id": "v0", "a": "j00", "b": "j01", "speed_kph": 40, "lanes": 1}, {"id": "v1", "a": "j10", "b": "j11", "speed_kph": 50, "lanes": 1}, {"id": "v2", "a": "j20", "b": "j21", "speed_kph": 40, "lanes": 1, "direction": "forward"}, {"id": "s1", "a": "gS", "b": "j10", "speed_kph": 50, "lanes": 1}, {"id": "s2", "a": "gS2", "b": "j20", "speed_kph": 40, "lanes": 1}, {"id": "n1", "a": "j11", "b": "gN", "speed_kph": 50, "lanes": 1}, {"id": "e1", "a": "j21", "b": "gE", "speed_kph": 50, "lanes": 1}]}, "signals": {"j10": {"phases": [{"green": ["h00", "h01"], "duration_s": 20}, {"green": ["v1", "s1"], "duration_s": 15}], "yellow_s": 4}, "j11": {"phases": [{"green": ["h10", "h11"], "duration_s": 18}, {"green": ["v1", "n1"], "duration_s": 14}], "yellow_s": 4, "offset_s": 10}}, "spawns": [{"node": "gW", "rate_per_min": 6}, {"node": "gS", "rate_per_min": 5}, {"node": "gS2", "rate_per_min": 4}, {"node": "gN", "rate_per_min": 5}, {"node": "gE", "rate_per_min": 6}], "initial_vehicles": [{"origin": "gW", "destination": "gE", "lane_index": 0, "s": 30.0, "v": 10.0}, {"origin": "gE", "destination": "gS", "lane_index": 0, "s": 20.0, "v": 8.0}, {"origin": "gN", "destination": "gW", "lane_index": 0, "s": 10.0, "v": 5.0}, {"origin": "gS2", "destination": "gN", "lane_index": 0, "s": 15.0, "v": 6.0}], "steps": 400, "seed": 7}}
```

## Lane Y

### `stage6.driving_plan`

Plan a route-aware speed envelope and gap-qualified opponent lane intention.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {line,route_length_m,decision,progress,scope}

Validation: braking profile anticipates curvature; no lane request without forward and rear clearance

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "stage6.driving_plan", "args": {"spec": {"network": {"nodes": {"a": [0, 0, 0], "b": [200, 0, 2], "c": [400, 150, 6], "d": [200, -250, 0]}, "edges": [{"id": "ab", "a": "a", "b": "b", "speed_kph": 80, "lanes": 2}, {"id": "bc", "a": "b", "b": "c", "points": [[300, 20, 4], [360, 80, 5]], "speed_kph": 60, "lanes": 2}, {"id": "bd", "a": "b", "b": "d", "points": [[220, -120, 1]], "speed_kph": 50, "lanes": 1}]}, "start": "a", "goal": "c", "lane": 0, "lane_count": 2, "speed_mps": 11, "traffic": [{"lane": 0, "offset_m": 7}, {"lane": 1, "offset_m": 45}]}}}
```

### `stage6.vehicle`

Run the opt-in dynamic axle load reference with contact, suspension and impact telemetry.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {state,samples,collision_events,damage,scope}

Validation: maintain total axle load and friction limits; legacy single-track Python, JS and C++ use their original default

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "stage6.vehicle", "args": {"spec": {"inputs": [{"throttle": 0.8, "ticks": 60}, {"brake": 0.65, "grip": 0.6, "ticks": 30}]}}}
```

### `vehicle.simulate`

Deterministic fixed-timestep vehicle-dynamics simulation (single-track model, friction-circle tyre saturation, drivetrain with automatic gears, brakes with bias, drag, rolling resistance, per-segment surface friction, low-speed kinematic blend) from an input schedule; returns the final serialisable state, optional samples, handling metrics and a replay checksum.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `params` | object | {} |  |  |
| `segments` | list | required |  | [{duration_s, throttle 0..1, brake 0..1, steer -1 (left)..+1 (right), mu?}] |
| `dt` | number | 0.008333333333333333 | [0.0001, 0.05] |  |
| `state` | object | null |  | resume from a state (vehicle-state/1 'state' object) |
| `sample_every` | integer | 0 | [0, ] | record [t, x, y, yaw, vx, vy, yaw_rate, steer, gear] every N steps |

Returns: object: {state, state_blob, samples?, metrics: {max_speed_mps, max_abs_lat_g, t_0_100_s, finite}, checksum, steps}

Validation: replaying the same inputs gives the same checksum; resuming from a serialised state reproduces an uninterrupted run

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_UNSTABLE` (state became non-finite); `E_CG` (CG outside the wheelbase)

```json
{"op": "vehicle.simulate", "args": {"params": {"mass_kg": 1400.0, "wheelbase_m": 2.6, "cg_to_front_m": 1.15, "max_power_kw": 220.0, "mu": 1.0}, "segments": [{"duration_s": 4.0, "throttle": 1.0}, {"duration_s": 2.0, "throttle": 0.5, "steer": 0.15}, {"duration_s": 1.5, "brake": 0.6, "steer": -0.1, "mu": 0.7}, {"duration_s": 1.0, "throttle": 0.3}], "sample_every": 60}}
```

### `vehicle.validate_params`

Validate vehicle-dynamics parameters (mass, wheelbase, CG, inertia, tyre stiffness, friction, drag, rolling resistance, drivetrain, brakes) and report derived handling quantities: static axle loads, understeer gradient, characteristic / critical speed, power-limited top speed.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `params` | object | required |  | overrides of the defaults (see foundry/production/vehicle.py DEFAULTS) |

Returns: object: {valid, errors, params, derived: {front_load_fraction, understeer_gradient_rad_per_mps2, characteristic_speed_mps | critical_speed_mps, top_speed_mps}}

Failure modes: `E_PARAM` (an argument violates the parameter contract)

```json
{"op": "vehicle.validate_params", "args": {"params": {"mass_kg": 1400.0, "wheelbase_m": 2.6, "cg_to_front_m": 1.15, "max_power_kw": 220.0, "mu": 1.0}}}
```

## Lane X

### `character.to_gltf`

Export a character fixture as glTF 2.0: joint hierarchy with rest transforms, inverse bind matrices, skinned mesh (POSITION / NORMAL / TEXCOORD_0 / JOINTS_0 / WEIGHTS_0), material with an embedded or referenced PNG base-colour texture, and animation samplers / channels from Foundry clips; validates the structure and checks deformation by re-skinning from the exported data alone.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `character` | object | required |  |  |
| `mesh` | object | null |  | default: character.build_mesh |
| `clips` | list | [] |  |  |
| `material` | object | null |  |  |
| `texture` | string | "embedded" | ['embedded', 'referenced', 'none'] |  |
| `path` | string | null |  |  |
| `check_deformation` | boolean | true |  |  |

Returns: object: {gltf, joints, vertices, triangles, animations, validation: {valid, errors, stats}, deformation_check: {max_error_m, samples}, path?}

Validation: gltf.validate passes; deformation from exported data matches rig.lbs within 1e-5 m (float32)

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_ANIM` (a clip fails anim.validate_clip); `E_PARAM` (referenced texture without a path)

```json
{"op": "character.to_gltf", "setup": [{"id": "c", "op": "character.build_skeleton", "args": {}}, {"id": "w", "op": "anim.procedural_clips", "args": {"character": "$c", "which": ["walk"], "fps": 15}}], "args": {"character": "$c", "clips": "$w"}}
```

### `fidelity.build`

Execute a routed fidelity asset with per-region PBR textures and reusable geometry cache.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {status,asset,profile,regions,plan_sha256,sha256}

Validation: detect stale plan inputs and unsupported detail; reuse canonical package and export contracts

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "fidelity.build", "setup": [{"id": "ref", "op": "intel.reconcile", "args": {"spec": {"id": "frame_example", "references": [{"id": "drawing", "purpose": "technical", "category": "mechanical", "provenance": {"source": "Foundry original engineering example", "rights": "approved", "license": "repository license"}, "observations": [{"component": "frame", "feature": "finish", "kind": "fact", "value": "enamel", "confidence": 1, "statement": "The authored drawing specifies enamel on the main frame."}]}]}}}, {"id": "target", "op": "fidelity.profile", "args": {"spec": {"profile": "engineering"}}}, {"id": "brief", "op": "intel.compile", "args": {"spec": {"id": "frame_example", "scope": "mechanical", "prompt": "Build a frame for an instrument pod.", "reference": "$ref", "components": [{"id": "frame", "shape": "repeatable", "references": ["drawing"]}]}}}, {"id": "plan", "op": "fidelity.plan", "args": {"spec": {"brief": "$brief", "reference": "$ref", "profile": "$target", "parts": [{"id": "frame", "geometry": {"id": "frame", "kind": "rolled_panel", "size_m": [0.42, 0.34, 0.055], "roll_m": 0.007, "corner_radii_m": [0.034, 0.02, 0.03, 0.022], "opening_m": [0.25, 0.19], "opening": "through", "regions": {"body": "coat", "roll": "coat", "lip": "coat", "reveal": "coat"}}}], "requirements": [{"id": "form", "component": "frame", "tier": "primary", "feature": "volume", "size_m": 0.42, "trace": {"kind": "reference", "reference": "drawing", "component": "frame", "feature": "finish"}}, {"id": "pivot", "component": "frame", "tier": "runtime", "feature": "pivot", "size_m": 0.025, "trace": {"kind": "functional", "basis": "Mount from the center fixture datum.", "interface": "mount"}}]}}}, {"id": "maps", "op": "fidelity.surfaces", "args": {"spec": {"reference": "$ref", "jobs": [{"region": {"id": "coat", "category": "painted-metal", "finish": "machined enamel", "physical_repeat_m": 0.12, "trace": {"reference": "drawing", "component": "frame", "feature": "finish"}, "pbr": {"base_color": "#3b7779", "metallic": 0, "roughness": 0.42}}, "layers": [{"id": "cutter_lines", "kind": "manufacturing", "basis": "Directional tooling specified in the fixture.", "mask": {"kind": "pattern", "axis": "u", "count": 3, "contrast": 0.6}, "height_m": 0.0003, "roughness": 0.61}], "size": 8}]}}}], "args": {"spec": {"plan": "$plan", "surfaces": "$maps.surfaces", "asset": {"brief": "$brief", "reference": "$ref", "parts": [{"id": "frame", "geometry": {"id": "frame", "kind": "rolled_panel", "size_m": [0.42, 0.34, 0.055], "roll_m": 0.007, "corner_radii_m": [0.034, 0.02, 0.03, 0.022], "opening_m": [0.25, 0.19], "opening": "through", "regions": {"body": "coat", "roll": "coat", "lip": "coat", "reveal": "coat"}}}], "provenance": {"source": "Foundry original engineering example", "rights": "approved", "license": "repository license"}}}}}
```

### `fidelity.inspect`

Compare declared fidelity requirements with construction and surface evidence and keep artistic acceptance independent.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {status,geometry,materials,pillars,artistic,issues,sha256}

Validation: measured feature receipts and map evidence are distinct from visual review

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "fidelity.inspect", "setup": [{"id": "ref", "op": "intel.reconcile", "args": {"spec": {"id": "frame_example", "references": [{"id": "drawing", "purpose": "technical", "category": "mechanical", "provenance": {"source": "Foundry original engineering example", "rights": "approved", "license": "repository license"}, "observations": [{"component": "frame", "feature": "finish", "kind": "fact", "value": "enamel", "confidence": 1, "statement": "The authored drawing specifies enamel on the main frame."}]}]}}}, {"id": "target", "op": "fidelity.profile", "args": {"spec": {"profile": "engineering"}}}, {"id": "brief", "op": "intel.compile", "args": {"spec": {"id": "frame_example", "scope": "mechanical", "prompt": "Build a frame for an instrument pod.", "reference": "$ref", "components": [{"id": "frame", "shape": "repeatable", "references": ["drawing"]}]}}}, {"id": "plan", "op": "fidelity.plan", "args": {"spec": {"brief": "$brief", "reference": "$ref", "profile": "$target", "parts": [{"id": "frame", "geometry": {"id": "frame", "kind": "rolled_panel", "size_m": [0.42, 0.34, 0.055], "roll_m": 0.007, "corner_radii_m": [0.034, 0.02, 0.03, 0.022], "opening_m": [0.25, 0.19], "opening": "through", "regions": {"body": "coat", "roll": "coat", "lip": "coat", "reveal": "coat"}}}], "requirements": [{"id": "form", "component": "frame", "tier": "primary", "feature": "volume", "size_m": 0.42, "trace": {"kind": "reference", "reference": "drawing", "component": "frame", "feature": "finish"}}, {"id": "pivot", "component": "frame", "tier": "runtime", "feature": "pivot", "size_m": 0.025, "trace": {"kind": "functional", "basis": "Mount from the center fixture datum.", "interface": "mount"}}]}}}, {"id": "maps", "op": "fidelity.surfaces", "args": {"spec": {"reference": "$ref", "jobs": [{"region": {"id": "coat", "category": "painted-metal", "finish": "machined enamel", "physical_repeat_m": 0.12, "trace": {"reference": "drawing", "component": "frame", "feature": "finish"}, "pbr": {"base_color": "#3b7779", "metallic": 0, "roughness": 0.42}}, "layers": [{"id": "cutter_lines", "kind": "manufacturing", "basis": "Directional tooling specified in the fixture.", "mask": {"kind": "pattern", "axis": "u", "count": 3, "contrast": 0.6}, "height_m": 0.0003, "roughness": 0.61}], "size": 8}]}}}, {"id": "build", "op": "fidelity.build", "args": {"spec": {"plan": "$plan", "surfaces": "$maps.surfaces", "asset": {"brief": "$brief", "reference": "$ref", "parts": [{"id": "frame", "geometry": {"id": "frame", "kind": "rolled_panel", "size_m": [0.42, 0.34, 0.055], "roll_m": 0.007, "corner_radii_m": [0.034, 0.02, 0.03, 0.022], "opening_m": [0.25, 0.19], "opening": "through", "regions": {"body": "coat", "roll": "coat", "lip": "coat", "reveal": "coat"}}}], "provenance": {"source": "Foundry original engineering example", "rights": "approved", "license": "repository license"}}}}}], "args": {"spec": {"plan": "$plan", "build": "$build"}}}
```

### `fidelity.layer_surface`

Bake ordered reference-informed coating, wear, grime and microdetail to PBR maps.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {region,definition,textures,layers,stats,scope,sha256}

Validation: linear color compositing, physical repeat and normalized tangent normals; records explicit mask sources and treatment scope

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "fidelity.layer_surface", "setup": [{"id": "ref", "op": "intel.reconcile", "args": {"spec": {"id": "frame_example", "references": [{"id": "drawing", "purpose": "technical", "category": "mechanical", "provenance": {"source": "Foundry original engineering example", "rights": "approved", "license": "repository license"}, "observations": [{"component": "frame", "feature": "finish", "kind": "fact", "value": "enamel", "confidence": 1, "statement": "The authored drawing specifies enamel on the main frame."}]}]}}}, {"id": "region", "op": "fidelity.material_region", "args": {"spec": {"id": "coat", "category": "painted-metal", "finish": "machined enamel", "physical_repeat_m": 0.12, "trace": {"reference": "drawing", "component": "frame", "feature": "finish"}, "pbr": {"base_color": "#3b7779", "metallic": 0, "roughness": 0.42}, "reference": "$ref"}}}], "args": {"spec": {"region": "$region", "layers": [{"id": "cutter_lines", "kind": "manufacturing", "basis": "Directional tooling specified in the fixture.", "mask": {"kind": "pattern", "axis": "u", "count": 3, "contrast": 0.6}, "height_m": 0.0003, "roughness": 0.61}], "size": 8}}}
```

### `fidelity.lods`

Rebuild coarser analytic parts with feature, material, envelope and silhouette gates.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {levels,scope,sha256}

Validation: for supported parametric parts; no arbitrary mesh retopology or native LOD registration

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "fidelity.lods", "args": {"spec": {"part": {"id": "frame", "kind": "rolled_panel", "size_m": [0.42, 0.34, 0.055], "roll_m": 0.007, "corner_radii_m": [0.034, 0.02, 0.03, 0.022], "opening_m": [0.25, 0.19], "opening": "through", "regions": {"body": "coat", "roll": "coat", "lip": "coat", "reveal": "coat"}}, "segments": [4, 2]}}}
```

### `fidelity.material_region`

Qualify a material region independently of a component from an approved or attributed reference decision.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {id,category,pbr,physical_repeat_m,required_channels,patterns,uncertainties,trace,sha256}

Validation: physical scale and interpretation remain explicit; no unobserved reflectance is promoted to a measured fact

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "fidelity.material_region", "setup": [{"id": "ref", "op": "intel.reconcile", "args": {"spec": {"id": "frame_example", "references": [{"id": "drawing", "purpose": "technical", "category": "mechanical", "provenance": {"source": "Foundry original engineering example", "rights": "approved", "license": "repository license"}, "observations": [{"component": "frame", "feature": "finish", "kind": "fact", "value": "enamel", "confidence": 1, "statement": "The authored drawing specifies enamel on the main frame."}]}]}}}], "args": {"spec": {"id": "coat", "category": "painted-metal", "finish": "machined enamel", "physical_repeat_m": 0.12, "trace": {"reference": "drawing", "component": "frame", "feature": "finish"}, "pbr": {"base_color": "#3b7779", "metallic": 0, "roughness": 0.42}, "reference": "$ref"}}}
```

### `fidelity.native_preflight`

Resolve native import prerequisites and preserve authored surface and mesh constraints.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {engine,status,maturity,requirements,components,bindings,unsupported,sha256}

Validation: source package and target axes validated offline; native integrations retain L1

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "fidelity.native_preflight", "setup": [{"id": "ref", "op": "intel.reconcile", "args": {"spec": {"id": "frame_example", "references": [{"id": "drawing", "purpose": "technical", "category": "mechanical", "provenance": {"source": "Foundry original engineering example", "rights": "approved", "license": "repository license"}, "observations": [{"component": "frame", "feature": "finish", "kind": "fact", "value": "enamel", "confidence": 1, "statement": "The authored drawing specifies enamel on the main frame."}]}]}}}, {"id": "target", "op": "fidelity.profile", "args": {"spec": {"profile": "engineering"}}}, {"id": "brief", "op": "intel.compile", "args": {"spec": {"id": "frame_example", "scope": "mechanical", "prompt": "Build a frame for an instrument pod.", "reference": "$ref", "components": [{"id": "frame", "shape": "repeatable", "references": ["drawing"]}]}}}, {"id": "plan", "op": "fidelity.plan", "args": {"spec": {"brief": "$brief", "reference": "$ref", "profile": "$target", "parts": [{"id": "frame", "geometry": {"id": "frame", "kind": "rolled_panel", "size_m": [0.42, 0.34, 0.055], "roll_m": 0.007, "corner_radii_m": [0.034, 0.02, 0.03, 0.022], "opening_m": [0.25, 0.19], "opening": "through", "regions": {"body": "coat", "roll": "coat", "lip": "coat", "reveal": "coat"}}}], "requirements": [{"id": "form", "component": "frame", "tier": "primary", "feature": "volume", "size_m": 0.42, "trace": {"kind": "reference", "reference": "drawing", "component": "frame", "feature": "finish"}}, {"id": "pivot", "component": "frame", "tier": "runtime", "feature": "pivot", "size_m": 0.025, "trace": {"kind": "functional", "basis": "Mount from the center fixture datum.", "interface": "mount"}}]}}}, {"id": "maps", "op": "fidelity.surfaces", "args": {"spec": {"reference": "$ref", "jobs": [{"region": {"id": "coat", "category": "painted-metal", "finish": "machined enamel", "physical_repeat_m": 0.12, "trace": {"reference": "drawing", "component": "frame", "feature": "finish"}, "pbr": {"base_color": "#3b7779", "metallic": 0, "roughness": 0.42}}, "layers": [{"id": "cutter_lines", "kind": "manufacturing", "basis": "Directional tooling specified in the fixture.", "mask": {"kind": "pattern", "axis": "u", "count": 3, "contrast": 0.6}, "height_m": 0.0003, "roughness": 0.61}], "size": 8}]}}}, {"id": "build", "op": "fidelity.build", "args": {"spec": {"plan": "$plan", "surfaces": "$maps.surfaces", "asset": {"brief": "$brief", "reference": "$ref", "parts": [{"id": "frame", "geometry": {"id": "frame", "kind": "rolled_panel", "size_m": [0.42, 0.34, 0.055], "roll_m": 0.007, "corner_radii_m": [0.034, 0.02, 0.03, 0.022], "opening_m": [0.25, 0.19], "opening": "through", "regions": {"body": "coat", "roll": "coat", "lip": "coat", "reveal": "coat"}}}], "provenance": {"source": "Foundry original engineering example", "rights": "approved", "license": "repository license"}}}}}], "args": {"spec": {"build": "$build", "engine": "unreal", "editor_version": "5.8.1", "packages": ["Interchange"]}}}
```

### `fidelity.part`

Construct rounded panels, threaded fittings and hardware or execute an attributed subdivision cage.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {mesh,kind,features,landmarks,dimensions_m,triangles}

Validation: real openings and refinable curved transition geometry; closed manifold and declared region bindings

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "fidelity.part", "args": {"spec": {"id": "frame", "kind": "rolled_panel", "size_m": [0.42, 0.34, 0.055], "roll_m": 0.007, "corner_radii_m": [0.034, 0.02, 0.03, 0.022], "opening_m": [0.25, 0.19], "opening": "through", "regions": {"body": "coat", "roll": "coat", "lip": "coat", "reveal": "coat"}}}}
```

### `fidelity.plan`

Attach multiscale requirements to Stage 3 component routes and identify executable, material-only or blocked work.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {id,profile,requirements,components,blockers,brief_sha256,reference_sha256,sha256}

Validation: trace each layer and preserve selected method constraints; hero and frontier do not authorize stand-ins

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "fidelity.plan", "setup": [{"id": "ref", "op": "intel.reconcile", "args": {"spec": {"id": "frame_example", "references": [{"id": "drawing", "purpose": "technical", "category": "mechanical", "provenance": {"source": "Foundry original engineering example", "rights": "approved", "license": "repository license"}, "observations": [{"component": "frame", "feature": "finish", "kind": "fact", "value": "enamel", "confidence": 1, "statement": "The authored drawing specifies enamel on the main frame."}]}]}}}, {"id": "target", "op": "fidelity.profile", "args": {"spec": {"profile": "engineering"}}}, {"id": "brief", "op": "intel.compile", "args": {"spec": {"id": "frame_example", "scope": "mechanical", "prompt": "Build a frame for an instrument pod.", "reference": "$ref", "components": [{"id": "frame", "shape": "repeatable", "references": ["drawing"]}]}}}], "args": {"spec": {"brief": "$brief", "reference": "$ref", "profile": "$target", "parts": [{"id": "frame", "geometry": {"id": "frame", "kind": "rolled_panel", "size_m": [0.42, 0.34, 0.055], "roll_m": 0.007, "corner_radii_m": [0.034, 0.02, 0.03, 0.022], "opening_m": [0.25, 0.19], "opening": "through", "regions": {"body": "coat", "roll": "coat", "lip": "coat", "reveal": "coat"}}}], "requirements": [{"id": "form", "component": "frame", "tier": "primary", "feature": "volume", "size_m": 0.42, "trace": {"kind": "reference", "reference": "drawing", "component": "frame", "feature": "finish"}}, {"id": "pivot", "component": "frame", "tier": "runtime", "feature": "pivot", "size_m": 0.025, "trace": {"kind": "functional", "basis": "Mount from the center fixture datum.", "interface": "mount"}}]}}}
```

### `fidelity.profile`

Resolve a reusable production-detail target with measurable budgets and explicit review gates.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {profile,viewing,geometry,materials,runtime,review,sha256}

Validation: profiles are targets, not acceptance decisions

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "fidelity.profile", "args": {"spec": {"profile": "hero"}}}
```

### `fidelity.project`

Bake a real bounded local XY projection from the highest visible +Z surface.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {maps,coverage,regions,depth_range_m,texel_density,scope,sha256}

Validation: orthographic chart only; vertical surfaces, occlusion bakes and general UV transfer are unsupported

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "fidelity.project", "setup": [{"id": "mesh", "op": "fidelity.part", "args": {"spec": {"id": "frame", "kind": "rolled_panel", "size_m": [0.42, 0.34, 0.055], "roll_m": 0.007, "corner_radii_m": [0.034, 0.02, 0.03, 0.022], "opening_m": [0.25, 0.19], "opening": "through", "regions": {"body": "coat", "roll": "coat", "lip": "coat", "reveal": "coat"}}}}], "args": {"spec": {"mesh": "$mesh.mesh", "size": 16}}}
```

### `fidelity.surfaces`

Qualify and bake an ordered collection of reference region jobs with optional per-region cache receipts.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {regions,surfaces,reused}

Validation: unaffected textures reuse verified receipts

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "fidelity.surfaces", "setup": [{"id": "ref", "op": "intel.reconcile", "args": {"spec": {"id": "frame_example", "references": [{"id": "drawing", "purpose": "technical", "category": "mechanical", "provenance": {"source": "Foundry original engineering example", "rights": "approved", "license": "repository license"}, "observations": [{"component": "frame", "feature": "finish", "kind": "fact", "value": "enamel", "confidence": 1, "statement": "The authored drawing specifies enamel on the main frame."}]}]}}}], "args": {"spec": {"reference": "$ref", "jobs": [{"region": {"id": "coat", "category": "painted-metal", "finish": "machined enamel", "physical_repeat_m": 0.12, "trace": {"reference": "drawing", "component": "frame", "feature": "finish"}, "pbr": {"base_color": "#3b7779", "metallic": 0, "roughness": 0.42}}, "layers": [{"id": "cutter_lines", "kind": "manufacturing", "basis": "Directional tooling specified in the fixture.", "mask": {"kind": "pattern", "axis": "u", "count": 3, "contrast": 0.6}, "height_m": 0.0003, "roughness": 0.61}], "size": 8}]}}}
```

### `gltf.validate`

Structural glTF 2.0 validation for the features Foundry exports: asset version, buffers / views / accessors in range and aligned, node hierarchy (single parent, no cycles, scene roots), mesh attributes and indices, normalised WEIGHTS_0 and in-range JOINTS_0, inverse bind matrices that invert the joint rest pose, animation sampler / channel consistency, PBR factor ranges, alpha modes and declared extensions.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `gltf` | object | null |  | glTF JSON document |
| `path` | string | null |  | or a .gltf file |

Returns: object: {valid, errors, warnings, stats: {nodes, meshes, skins, joints, animations, channels, materials, accessors, buffer_bytes}}

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_PARAM` (neither gltf nor path given)

```json
{"op": "gltf.validate", "setup": [{"id": "skin", "op": "rig.to_gltf_skin", "args": {"skeleton": {"name": "humanoid", "up": "z", "joints": [{"name": "root", "parent": null, "head": [0, 0, 0], "tail": [0, 0, 0.1]}, {"name": "hips", "parent": "root", "head": [0, 0, 0.95], "tail": [0, 0, 1.05]}, {"name": "spine", "parent": "hips", "head": [0, 0, 1.05], "tail": [0, 0, 1.25]}, {"name": "chest", "parent": "spine", "head": [0, 0, 1.25], "tail": [0, 0, 1.45]}, {"name": "neck", "parent": "chest", "head": [0, 0, 1.45], "tail": [0, 0, 1.55]}, {"name": "head", "parent": "neck", "head": [0, 0, 1.55], "tail": [0, 0, 1.75]}, {"name": "upperarm_L", "parent": "chest", "head": [0.18, 0, 1.42], "tail": [0.45, 0, 1.42]}, {"name": "forearm_L", "parent": "upperarm_L", "head": [0.45, 0, 1.42], "tail": [0.7, 0, 1.42]}, {"name": "hand_L", "parent": "forearm_L", "head": [0.7, 0, 1.42], "tail": [0.8, 0, 1.42]}, {"name": "thigh_L", "parent": "hips", "head": [0.1, 0, 0.95], "tail": [0.1, 0, 0.52]}, {"name": "shin_L", "parent": "thigh_L", "head": [0.1, 0, 0.52], "tail": [0.1, 0, 0.09]}, {"name": "foot_L", "parent": "shin_L", "head": [0.1, 0, 0.09], "tail": [0.1, 0.14, 0.02]}, {"name": "toe_L", "parent": "foot_L", "head": [0.1, 0.14, 0.02], "tail": [0.1, 0.2, 0.02]}, {"name": "upperarm_R", "parent": "chest", "head": [-0.18, 0, 1.42], "tail": [-0.45, 0, 1.42]}, {"name": "forearm_R", "parent": "upperarm_R", "head": [-0.45, 0, 1.42], "tail": [-0.7, 0, 1.42]}, {"name": "hand_R", "parent": "forearm_R", "head": [-0.7, 0, 1.42], "tail": [-0.8, 0, 1.42]}, {"name": "thigh_R", "parent": "hips", "head": [-0.1, 0, 0.95], "tail": [-0.1, 0, 0.52]}, {"name": "shin_R", "parent": "thigh_R", "head": [-0.1, 0, 0.52], "tail": [-0.1, 0, 0.09]}, {"name": "foot_R", "parent": "shin_R", "head": [-0.1, 0, 0.09], "tail": [-0.1, 0.14, 0.02]}, {"name": "toe_R", "parent": "foot_R", "head": [-0.1, 0.14, 0.02], "tail": [-0.1, 0.2, 0.02]}]}}}], "args": {"gltf": "$skin.gltf"}}
```

### `intel.compile`

Compile a cold or warm asset/game brief into reusable production requirements and acceptance gates.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {id,genre,engine,profile,graph,components,creative,assumptions,blockers,gates,sha256}

Validation: explicit user engine and requirements override defaults; frontier is a target with production gates

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "intel.compile", "args": {"spec": {"id": "hall", "prompt": "Explore a pump hall in a browser.", "profile": "prototype"}}}
```

### `intel.direct`

Compile persistent creative decisions and require explicit supersession for approved changes.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {id,revision,decisions,sha256}

Validation: decisions keep status and authority; approved values cannot drift implicitly

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "intel.direct", "args": {"spec": {"id": "hall", "decisions": {"palette": {"value": ["#202f30", "#935731"], "status": "proposal"}}}}}
```

### `intel.inspect`

Run applicable package, animation, navigation and interface validations and attach scoped evidence.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {id,contract_sha256,findings,deficiencies,technical,functional,artistic,sha256}

Validation: independent gate status; missing playtest evidence cannot pass an offline check

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "intel.inspect", "setup": [{"id": "quality", "op": "intel.quality_contract", "args": {"spec": {"id": "hall", "profile": "prototype", "applicable": ["gameplay"], "requirements": [{"id": "route", "component": "corridor", "pillar": "gameplay", "statement": "Reach the beacon.", "checks": [{"kind": "nav_path", "params": {"start": [0, 0], "goal": [2, 0]}}]}]}}}], "args": {"spec": {"contract": "$quality", "artifacts": {"corridor": {"grid": ["..."]}}}}}
```

### `intel.memory`

Read or atomically checkpoint project-local production continuity with revision checks.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {status,record}

Validation: private media stays out of the memory document; stale writers cannot overwrite a revision

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "intel.memory", "args": {"spec": {"id": "hall", "action": "preview", "expected_revision": 0, "data": {}}}}
```

### `intel.quality_contract`

Compile six-pillar requirements with authored tolerances, reference attribution and separate evidence channels.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {id,profile,reference_sha256,creative_sha256,pillars,sha256}

Validation: applicable checks remain independent; no universal realism or aggregate score

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "intel.quality_contract", "args": {"spec": {"id": "hall", "profile": "prototype", "applicable": ["gameplay"], "requirements": [{"id": "route", "component": "corridor", "pillar": "gameplay", "statement": "Reach the beacon.", "checks": [{"kind": "nav_path", "params": {"start": [0, 0], "goal": [2, 0]}}]}]}}}
```

### `intel.reconcile`

Reconcile attributed multi-view references and measure bounded silhouettes or calibrated spans.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {id,references,claims,resolutions,conflicts,correspondences,silhouette_comparisons,sha256}

Validation: perspective landmarks cannot yield physical dimensions; priority proposes a candidate without erasing disagreement

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "intel.reconcile", "args": {"spec": {"id": "hall", "references": [{"id": "route-notes", "purpose": "gameplay", "category": "gameplay", "provenance": {"source": "Foundry original fixture notes", "rights": "approved", "license": "repository license"}, "observations": [{"component": "corridor", "feature": "path", "kind": "fact", "value": "entry to beacon", "confidence": 0.9, "statement": "The player starts at the entry and travels to a beacon."}]}]}}}
```

### `intel.repair`

Plan or apply one local repair, recheck its dependency cone, and preserve bounded before/after history.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {status,target,invalidated_cache,kept,ledger,inspection,sha256}

Validation: unaffected artifacts stay byte-equivalent; regressions stay visible and consume the attempt budget

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "intel.repair", "setup": [{"id": "quality", "op": "intel.quality_contract", "args": {"spec": {"id": "hall", "profile": "prototype", "applicable": ["gameplay"], "requirements": [{"id": "route", "component": "corridor", "pillar": "gameplay", "statement": "Reach the beacon.", "checks": [{"kind": "nav_path", "params": {"start": [0, 0], "goal": [2, 0]}}]}]}}}], "args": {"spec": {"contract": "$quality", "components": [{"id": "corridor", "cache": "corridor-nav"}], "artifacts": {"corridor": {"grid": [".#."]}}, "replacement": {"corridor": {"grid": ["..."]}}}}}
```

### `native.acceptance`

Evaluate technical and artistic evidence records and limit repair to affected components.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {schema,technical,artistic,ready_for_owner,repair_components,attempts_left}

Validation: artistic and technical gates stay independent; prototype assets cannot qualify as production

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_NATIVE_INPUT` (an input is invalid); `E_NATIVE_PROJECT` (project metadata is untrusted, missing or invalid)

```json
{"op": "native.acceptance", "args": {"spec": {"quality": "production", "attempt": 0}}}
```

### `native.adapter`

Dispatch discovery, inspection and explicitly requested isolated fixtures through the shared adapter.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {engine,action,status,result?,failure?}

Validation: arbitrary native mutations remain gated; fixture execution requires scoped opt-in

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_NATIVE_INPUT` (an input is invalid); `E_NATIVE_PROJECT` (project metadata is untrusted, missing or invalid)

```json
{"op": "native.adapter", "args": {"spec": {"engine": "unreal", "action": "discover"}}}
```

### `native.asset_plan`

Validate a canonical asset and derive engine coordinate and import contracts for selected outputs.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {schema,asset,source,channels,targets}

Validation: one metric source; component transforms and winding conversion are explicit

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_NATIVE_INPUT` (an input is invalid); `E_NATIVE_PROJECT` (project metadata is untrusted, missing or invalid)

```json
{"op": "native.asset_plan", "args": {"spec": {"id": "station_module", "provenance": {"source": "Foundry native preflight fixture", "rights": "approved", "license": "repository license"}, "channels": ["mesh_hierarchy", "uv_channels", "material_slots", "collision", "sockets"], "targets": [{"engine": "unity", "format": "glb"}, {"engine": "unreal", "format": "fbx"}]}}}
```

### `native.asset_transform`

Convert flat transforms, directions, tangent signs and triangle winding between supported bases.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {target,transforms,vertices,normals,tangents,triangles}

Validation: unit conversion applies to lengths only; reflection also reverses winding

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_NATIVE_INPUT` (an input is invalid); `E_NATIVE_PROJECT` (project metadata is untrusted, missing or invalid)

```json
{"op": "native.asset_transform", "args": {"spec": {"target": "unreal", "vertices": [[0, 0, 0], [1, 0, 0], [0, 1, 0]], "triangles": [[0, 1, 2]]}}}
```

### `native.catalog`

Discover provider roles, specialist work tracks, and documented engine compatibility bounds.

| param | type | default | range / values | description |
|---|---|---|---|---|

Returns: object: {schema,providers,specialist_tracks}

Validation: vendor availability and Foundry maturity have separate states

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_NATIVE_INPUT` (an input is invalid); `E_NATIVE_PROJECT` (project metadata is untrusted, missing or invalid)

```json
{"op": "native.catalog", "args": {}}
```

### `native.compile_asset`

Compile model-supplied visual observations and choose an authoring method per component.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {schema,id,category,brief,components,limitations}

Validation: trace observations to references; unknown geometry stays unresolved

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_NATIVE_INPUT` (an input is invalid); `E_NATIVE_PROJECT` (project metadata is untrusted, missing or invalid)

```json
{"op": "native.compile_asset", "setup": [{"id": "fixture", "op": "native.fixture_package", "args": {"spec": {}}}], "args": {"spec": "$fixture.reference"}}
```

### `native.detect`

Detect local editors, CLI binaries and hardware evidence without launching tools.

| param | type | default | range / values | description |
|---|---|---|---|---|

Returns: object: {schema,tools,versions,hardware}

Validation: missing or unprobed facts remain unknown; never attach to active projects

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_NATIVE_INPUT` (an input is invalid); `E_NATIVE_PROJECT` (project metadata is untrusted, missing or invalid)

```json
{"op": "native.detect", "args": {}}
```

### `native.fixture_package`

Build the lightweight inspection console package and its offline acceptance criteria.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {schema,reference,spec,criteria}

Validation: original portable geometry; source dimensions and interaction stable

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_NATIVE_INPUT` (an input is invalid); `E_NATIVE_PROJECT` (project metadata is untrusted, missing or invalid)

```json
{"op": "native.fixture_package", "args": {"spec": {}}}
```

### `native.inspect`

Inspect metadata for one explicitly named Unity or Unreal project.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {schema,engine,version,packages,plugins,observed}

Validation: bounded metadata reads; no engine startup or project mutation

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_NATIVE_INPUT` (an input is invalid); `E_NATIVE_PROJECT` (project metadata is untrusted, missing or invalid)

```json
{"op": "native.inspect", "args": {"spec": {"engine": "unity", "project": "tests/fixtures/native/unity"}}}
```

### `native.inspect_quality`

Check package criteria and report objective, native-functional, and visual evidence independently for each pillar.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {schema,asset,pillars,issues,production_acceptance}

Validation: no inferred artistic score; no native proof from source geometry

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_NATIVE_INPUT` (an input is invalid); `E_NATIVE_PROJECT` (project metadata is untrusted, missing or invalid)

```json
{"op": "native.inspect_quality", "setup": [{"id": "fixture", "op": "native.fixture_package", "args": {"spec": {}}}], "args": {"spec": {"package": "$fixture.spec", "criteria": "$fixture.criteria", "prototype": true}}}
```

### `native.material_bindings`

Map a common PBR specification to native binding names and explicit engine gaps.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {schema,engine,profile,parameters,textures,unsupported}

Validation: linear color at the native boundary; unsupported fields never disappear

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_NATIVE_INPUT` (an input is invalid); `E_NATIVE_PROJECT` (project metadata is untrusted, missing or invalid)

```json
{"op": "native.material_bindings", "setup": [{"id": "fixture", "op": "native.fixture_package", "args": {"spec": {}}}], "args": {"spec": {"engine": "unreal", "material": "$fixture.spec.materials.0"}}}
```

### `native.maturity`

Evaluate independent, content-addressed evidence gates from L0 to L7.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {schema,subject,level,label,evidence,blockers}

Validation: later gates cannot bypass missing earlier receipts; report ignored or invalid evidence

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_NATIVE_INPUT` (an input is invalid); `E_NATIVE_PROJECT` (project metadata is untrusted, missing or invalid)

```json
{"op": "native.maturity", "args": {"spec": {"subject": "inspection_console"}}}
```

### `native.package_convert`

Derive direct native construction data and qualified material bindings from one package.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {schema,id,engine,units,materials,meshes,components,textures,interaction}

Validation: axis and winding match the shared conversion; no editor execution

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_NATIVE_INPUT` (an input is invalid); `E_NATIVE_PROJECT` (project metadata is untrusted, missing or invalid)

```json
{"op": "native.package_convert", "setup": [{"id": "fixture", "op": "native.fixture_package", "args": {"spec": {}}}], "args": {"spec": {"engine": "unity", "package": "$fixture.spec"}}}
```

### `native.package_validate`

Validate a bounded asset package including hierarchy, meshes, material slots and evidence fields.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {schema,id,package,metrics,native_acceptance}

Validation: invalid mesh, references and hierarchy fail before writing

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_NATIVE_INPUT` (an input is invalid); `E_NATIVE_PROJECT` (project metadata is untrusted, missing or invalid)

```json
{"op": "native.package_validate", "setup": [{"id": "fixture", "op": "native.fixture_package", "args": {"spec": {}}}], "args": {"spec": "$fixture.spec"}}
```

### `native.prepare_project`

Prepare an isolated, versioned native fixture or preview its dependencies.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {schema,status,engine,job,required_dependencies,files}

Validation: never writes to an existing native project

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_NATIVE_INPUT` (an input is invalid); `E_NATIVE_PROJECT` (project metadata is untrusted, missing or invalid)

```json
{"op": "native.prepare_project", "args": {"spec": {"engine": "unreal", "preview": true}}}
```

### `native.reference_spec`

Compile a cold or warm reference brief with classified observations and explicit uncertainty.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {schema,prompt,brief_kind,pillars,references}

Validation: only documented technical dimensions become measurements

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_NATIVE_INPUT` (an input is invalid); `E_NATIVE_PROJECT` (project metadata is untrusted, missing or invalid)

```json
{"op": "native.reference_spec", "args": {"spec": {"prompt": "Explore a compact rain-soaked transit station.", "brief_kind": "cold", "pillars": {"environment": "credible wet weather"}, "references": [{"id": "station-light", "kind": "appearance", "observation": "Warm windows against cool pavement", "pillars": ["materials", "environment"], "provenance": {"source": "example observation", "rights": "reference_only"}}]}}}
```

### `native.route`

Rank engine and specialist routes against declared constraints and report qualification gaps.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `request` | object | required |  |  |
| `environment` | object | required |  |  |

Returns: object: {schema,target,requested_engine,selected_engine,ready,candidates,production_tools}

Validation: configured engines are not implicitly replaced; documented native features never imply verified execution

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_NATIVE_INPUT` (an input is invalid); `E_NATIVE_PROJECT` (project metadata is untrusted, missing or invalid)

```json
{"op": "native.route", "args": {"request": {"engine": "unity", "platform": "desktop", "genre": "exploration", "quality": "production", "required_techniques": ["asset_import", "pbr"], "asset_formats": ["glb"], "asset_rights": "approved", "licenses": {"unity": "approved"}, "budget": {"max_seconds": 120, "min_free_gb": 4, "min_cpu_threads": 4}}, "environment": {"tools": {"unity_cli": true, "blender": true}, "versions": {"unity": ["6000.0.25f1"]}, "project": {"engine": "unity", "version": "6000.0.25f1", "packages": {"com.unity.pipeline": "0.8.2", "com.unity.cloud.gltfast": "6.11.0"}}, "hardware": {"cpu_threads": 8, "free_memory_gb": 11, "vram_gb": 8, "gpu_features": ["hdrp"]}}}}
```

### `native.unreal_execute`

Run the generated Unreal 5.8 editor fixture with scoped authorization and a memory guard.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {schema,status,engine_version,guard,checks,evidence}

Validation: generated project only; preview never starts the editor

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_NATIVE_INPUT` (an input is invalid); `E_NATIVE_PROJECT` (project metadata is untrusted, missing or invalid)

```json
{"op": "native.unreal_execute", "args": {"spec": {"execute": false}}}
```

### `production.aperture_check`

Measure straight-through clearance by clipping the supplied panel triangles against a swept rectangular envelope.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {status,blocked_triangles,scope}

Validation: uses actual triangle geometry; rejects a solid wall or recessed cavity

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "production.aperture_check", "setup": [{"id": "panel", "op": "production.part", "args": {"spec": {"id": "shell", "kind": "panel", "size_m": [1.2, 1.1, 0.2], "bevel_m": 0.01, "opening_m": [0.8, 0.7], "opening": "through", "regions": {"surface": "paint", "edge": "paint", "reveal": "paint"}}}}], "args": {"spec": {"mesh": "$panel.mesh", "min_m": [-0.2, -0.2], "max_m": [0.2, 0.2]}}}
```

### `production.bind_weights`

Compute bounded inverse-distance skin weights for a body or garment with authored anatomical landmarks.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {mesh,landmarks,validation,quality}

Validation: validated influences and semantic joint whitelist; reference weights require deformation review

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "production.bind_weights", "args": {"spec": {"skeleton": {"joints": [{"name": "root", "head": [0, 0, 0], "tail": [0, 0, 1]}, {"name": "tip", "parent": "root", "head": [0, 0, 1], "tail": [0, 0, 2]}]}, "positions": [[0, 0, 0.2], [0.05, 0, 1.8]], "max_influences": 2}}}
```

### `production.build_asset`

Execute qualified reference-derived components and validate a bounded assembly, textures and detail requirements.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {id,status,package,material_manifest,execution,features,interaction,cache,sha256}

Validation: unsupported routes are returned as blockers; mesh, source and cache receipts are checked

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "production.build_asset", "setup": [{"id": "ref", "op": "intel.reconcile", "args": {"spec": {"id": "sample_module", "references": [{"id": "drawing", "purpose": "technical", "category": "mechanical", "provenance": {"source": "Foundry original engineering example", "rights": "approved", "license": "repository license"}, "observations": [{"component": "shell", "feature": "aperture", "kind": "fact", "value": "through", "confidence": 1.0, "statement": "The diagram includes an axial opening and a retained upper bolt."}]}]}}}, {"id": "brief", "op": "intel.compile", "args": {"spec": {"id": "sample_module", "scope": "architecture", "prompt": "Build a service portal.", "reference": "$ref", "components": [{"id": "shell", "shape": "repeatable", "references": ["drawing"]}, {"id": "bolt", "parent": "shell", "shape": "repeatable", "references": ["drawing"]}]}}}], "args": {"spec": {"brief": "$brief", "reference": "$ref", "provenance": {"source": "Foundry original engineering example", "rights": "approved", "license": "repository license"}, "parts": [{"id": "shell", "geometry": {"id": "shell", "kind": "panel", "size_m": [1.2, 1.1, 0.2], "bevel_m": 0.01, "opening_m": [0.8, 0.7], "opening": "through", "regions": {"surface": "paint", "edge": "paint", "reveal": "paint"}}}, {"id": "bolt", "parent": "shell", "geometry": {"kind": "fastener", "radius_m": 0.025, "head_m": 0.013, "length_m": 0.035, "regions": {"surface": "paint"}}}], "materials": [{"id": "paint", "pbr": {"base_color": "#536954", "roughness": 0.5}}], "features": [{"id": "pass", "tier": "secondary", "component": "shell", "feature": "through-opening", "size_m": 0.7, "view_distance_m": 1.0}, {"id": "bolt", "tier": "tertiary", "component": "bolt", "feature": "hex-head", "size_m": 0.05, "view_distance_m": 1.0}]}}}
```

### `production.export_asset`

Validate a built textured glTF and optionally publish a scoped artifact with collision/source sidecars.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {id,status,stats,path?,files?,native,visual_scope,sha256}

Validation: content-addressed workspace output; blocked builds cannot export

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "production.export_asset", "setup": [{"id": "ref", "op": "intel.reconcile", "args": {"spec": {"id": "sample_module", "references": [{"id": "drawing", "purpose": "technical", "category": "mechanical", "provenance": {"source": "Foundry original engineering example", "rights": "approved", "license": "repository license"}, "observations": [{"component": "shell", "feature": "aperture", "kind": "fact", "value": "through", "confidence": 1.0, "statement": "The diagram includes an axial opening and a retained upper bolt."}]}]}}}, {"id": "brief", "op": "intel.compile", "args": {"spec": {"id": "sample_module", "scope": "architecture", "prompt": "Build a service portal.", "reference": "$ref", "components": [{"id": "shell", "shape": "repeatable", "references": ["drawing"]}, {"id": "bolt", "parent": "shell", "shape": "repeatable", "references": ["drawing"]}]}}}, {"id": "good", "op": "production.build_asset", "args": {"spec": {"brief": "$brief", "reference": "$ref", "provenance": {"source": "Foundry original engineering example", "rights": "approved", "license": "repository license"}, "parts": [{"id": "shell", "geometry": {"id": "shell", "kind": "panel", "size_m": [1.2, 1.1, 0.2], "bevel_m": 0.01, "opening_m": [0.8, 0.7], "opening": "through", "regions": {"surface": "paint", "edge": "paint", "reveal": "paint"}}}, {"id": "bolt", "parent": "shell", "geometry": {"kind": "fastener", "radius_m": 0.025, "head_m": 0.013, "length_m": 0.035, "regions": {"surface": "paint"}}}], "materials": [{"id": "paint", "pbr": {"base_color": "#536954", "roughness": 0.5}}], "features": [{"id": "pass", "tier": "secondary", "component": "shell", "feature": "through-opening", "size_m": 0.7, "view_distance_m": 1.0}, {"id": "bolt", "tier": "tertiary", "component": "bolt", "feature": "hex-head", "size_m": 0.05, "view_distance_m": 1.0}]}}}], "args": {"spec": {"build": "$good"}}}
```

### `production.first_person`

Simulate bounded first-person camera, collision, real input intent, beacon interaction and reset.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {state,history,camera,scope}

Validation: input edges, visibility and proximity are required for activation

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "production.first_person", "args": {"spec": {"layout": {"level_grid": ["...", "##."], "spawn": [0, 0], "objective_cell": [2, 0]}, "timeline": [{"forward": 1, "frames": 58}, {"interact": true}]}}}
```

### `production.gameplay_events`

Apply idempotent inventory, equipment, animation-contact, combat reaction and mission events.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {state,applied,duplicates,scope}

Validation: events are ordered and deduplicated by ID; health and equipment invariants hold

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "production.gameplay_events", "args": {"spec": {"events": [{"id": "pick", "kind": "pickup", "target": "key"}, {"id": "equip", "kind": "equip", "target": "key", "slot": "hand"}]}}}
```

### `production.import_clip`

Import named glTF 2.0 rotation and translation tracks from bounded embedded buffers and verify skeleton mapping.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {clip,validation,limitations}

Validation: reject unsupported interpolation and channel paths; convert metres and axes explicitly

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "production.import_clip", "args": {"spec": {"gltf": {"asset": {"version": "2.0"}, "nodes": [{"name": "root", "children": [1]}, {"name": "tip"}], "scene": 0, "scenes": [{"nodes": [0]}], "buffers": [{"byteLength": 32, "uri": "data:application/octet-stream;base64,AAAAAAAAgD8AAAAAAAAAAAAAAAAAAAAAAAAAAM3MzL4="}], "bufferViews": [{"buffer": 0, "byteLength": 8}, {"buffer": 0, "byteOffset": 8, "byteLength": 24}], "accessors": [{"type": "SCALAR", "componentType": 5126, "bufferView": 0, "count": 2, "min": [0], "max": [1]}, {"type": "VEC3", "componentType": 5126, "bufferView": 1, "count": 2}], "animations": [{"name": "advance", "samplers": [{"input": 0, "output": 1, "interpolation": "LINEAR"}], "channels": [{"sampler": 0, "target": {"node": 0, "path": "translation"}}]}]}, "skeleton": {"joints": [{"name": "root", "head": [0, 0, 0], "tail": [0, 0, 1]}, {"name": "tip", "parent": "root", "head": [0, 0, 1], "tail": [0, 0, 2]}]}}}}
```

### `production.npc_perception`

Classify a grid-based NPC sight cone and progress patrol, alert and investigate timers.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {state,visible,scope}

Validation: range, cone and occlusion all apply; lost sight has bounded persistence

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "production.npc_perception", "args": {"spec": {"layout": {"level_grid": ["...", "##."], "spawn": [0, 0], "objective_cell": [2, 0]}, "observer": [0.5, 0.5], "target": [2.5, 0.5]}}}
```

### `production.part`

Build closed manufactured blocks, opening panels, fasteners, routed tubes or continuous stairs.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {mesh,features,dimensions_m,texture_repeat_m,triangles}

Validation: closed outward mesh; real apertures and metric dimensions

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "production.part", "args": {"spec": {"id": "shell", "kind": "panel", "size_m": [1.2, 1.1, 0.2], "bevel_m": 0.01, "opening_m": [0.8, 0.7], "opening": "through", "regions": {"surface": "paint", "edge": "paint", "reveal": "paint"}}}}
```

### `production.repair_asset`

Apply the shared bounded repair ledger to a localized assembly delta and verify unaffected mesh receipts.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {status,component,kept_part_count,before_sha256,after_sha256,ledger}

Validation: repaired build preserves identical unaffected components

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "production.repair_asset", "setup": [{"id": "ref", "op": "intel.reconcile", "args": {"spec": {"id": "sample_module", "references": [{"id": "drawing", "purpose": "technical", "category": "mechanical", "provenance": {"source": "Foundry original engineering example", "rights": "approved", "license": "repository license"}, "observations": [{"component": "shell", "feature": "aperture", "kind": "fact", "value": "through", "confidence": 1.0, "statement": "The diagram includes an axial opening and a retained upper bolt."}]}]}}}, {"id": "brief", "op": "intel.compile", "args": {"spec": {"id": "sample_module", "scope": "architecture", "prompt": "Build a service portal.", "reference": "$ref", "components": [{"id": "shell", "shape": "repeatable", "references": ["drawing"]}, {"id": "bolt", "parent": "shell", "shape": "repeatable", "references": ["drawing"]}]}}}, {"id": "good", "op": "production.build_asset", "args": {"spec": {"brief": "$brief", "reference": "$ref", "provenance": {"source": "Foundry original engineering example", "rights": "approved", "license": "repository license"}, "parts": [{"id": "shell", "geometry": {"id": "shell", "kind": "panel", "size_m": [1.2, 1.1, 0.2], "bevel_m": 0.01, "opening_m": [0.8, 0.7], "opening": "through", "regions": {"surface": "paint", "edge": "paint", "reveal": "paint"}}}, {"id": "bolt", "parent": "shell", "geometry": {"kind": "fastener", "radius_m": 0.025, "head_m": 0.013, "length_m": 0.035, "regions": {"surface": "paint"}}}], "materials": [{"id": "paint", "pbr": {"base_color": "#536954", "roughness": 0.5}}], "features": [{"id": "pass", "tier": "secondary", "component": "shell", "feature": "through-opening", "size_m": 0.7, "view_distance_m": 1.0}, {"id": "bolt", "tier": "tertiary", "component": "bolt", "feature": "hex-head", "size_m": 0.05, "view_distance_m": 1.0}]}}}, {"id": "bad", "op": "production.build_asset", "args": {"spec": {"brief": "$brief", "reference": "$ref", "provenance": {"source": "Foundry original engineering example", "rights": "approved", "license": "repository license"}, "parts": [{"id": "shell", "geometry": {"id": "shell", "kind": "panel", "size_m": [1.2, 1.1, 0.2], "bevel_m": 0.01, "opening_m": [0.8, 0.7], "opening": "through", "regions": {"surface": "paint", "edge": "paint", "reveal": "paint"}}}], "materials": [{"id": "paint", "pbr": {"base_color": "#536954", "roughness": 0.5}}], "features": [{"id": "pass", "tier": "secondary", "component": "shell", "feature": "through-opening", "size_m": 0.7, "view_distance_m": 1.0}, {"id": "bolt", "tier": "tertiary", "component": "bolt", "feature": "hex-head", "size_m": 0.05, "view_distance_m": 1.0}]}}}, {"id": "quality", "op": "intel.quality_contract", "args": {"spec": {"id": "sample_module", "applicable": ["geometry"], "requirements": [{"id": "bolt", "component": "bolt", "pillar": "geometry", "statement": "The upper fastener is required.", "checks": [{"kind": "component_present"}]}]}}}], "args": {"spec": {"contract": "$quality", "components": [{"id": "bolt", "cache": "bolt"}], "component": "bolt", "before": "$bad", "after": "$good"}}}
```

### `production.retarget_contacts`

Retarget a supplied clip and test authored planted-contact intervals and joint limits.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `spec` | object | required |  |  |

Returns: object: {clip,contacts,quality}

Validation: contact drift is measured in metres; checks flag violations without inventing a fix

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_INTEL_INPUT` (a production intelligence input is invalid); `E_INTEL_CONFLICT` (approved decision, graph or memory revision conflicts); `E_INTEL_STORAGE` (a local record or receipt is missing, altered or inaccessible)

```json
{"op": "production.retarget_contacts", "setup": [{"id": "clip", "op": "production.import_clip", "args": {"spec": {"gltf": {"asset": {"version": "2.0"}, "nodes": [{"name": "root", "children": [1]}, {"name": "tip"}], "scene": 0, "scenes": [{"nodes": [0]}], "buffers": [{"byteLength": 32, "uri": "data:application/octet-stream;base64,AAAAAAAAgD8AAAAAAAAAAAAAAAAAAAAAAAAAAM3MzL4="}], "bufferViews": [{"buffer": 0, "byteLength": 8}, {"buffer": 0, "byteOffset": 8, "byteLength": 24}], "accessors": [{"type": "SCALAR", "componentType": 5126, "bufferView": 0, "count": 2, "min": [0], "max": [1]}, {"type": "VEC3", "componentType": 5126, "bufferView": 1, "count": 2}], "animations": [{"name": "advance", "samplers": [{"input": 0, "output": 1, "interpolation": "LINEAR"}], "channels": [{"sampler": 0, "target": {"node": 0, "path": "translation"}}]}]}, "skeleton": {"joints": [{"name": "root", "head": [0, 0, 0], "tail": [0, 0, 1]}, {"name": "tip", "parent": "root", "head": [0, 0, 1], "tail": [0, 0, 2]}]}}}}], "args": {"spec": {"source": {"joints": [{"name": "root", "head": [0, 0, 0], "tail": [0, 0, 1]}, {"name": "tip", "parent": "root", "head": [0, 0, 1], "tail": [0, 0, 2]}]}, "target": {"joints": [{"name": "root", "head": [0, 0, 0], "tail": [0, 0, 1]}, {"name": "tip", "parent": "root", "head": [0, 0, 1], "tail": [0, 0, 2]}]}, "clip": "$clip.clip", "mapping": {"root": "root", "tip": "tip"}, "contacts": [{"joint": "tip", "start_s": 0.0, "end_s": 1.0, "tolerance_m": 0.5}]}}}
```

### `schema.catalog`

List the versioned department schemas with ids, versions, defs and the generated file paths (and whether the files are in sync with the source definitions).

| param | type | default | range / values | description |
|---|---|---|---|---|

Returns: object: {schemas: {name: {id, version, defs, file}}, stale_files}

Failure modes: `E_PARAM` (an argument violates the parameter contract)

```json
{"op": "schema.catalog", "args": {}}
```

### `schema.validate`

Validate department data against a versioned Foundry JSON schema (material, skeleton, character, animation_clip, animation_graph, character_controller, state_machine, blend_space, heightfield, biomes, road_network, world_chunks, navigation, traffic, vehicle, entities, mission_graph, input_map, save_state, hud_layout; '#/$defs/<name>' selects a sub-schema) with path-addressed errors, repair hints and major-version checks.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `name` | string | required |  | schema name, optionally with #/$defs/<def> |
| `data` | any | required |  |  |

Returns: object: {schema, version, valid, errors: [{path, code, message, hint}], error_count}

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_SCHEMA_NAME` (unknown schema)

```json
{"op": "schema.validate", "args": {"name": "road_network", "data": {"nodes": {"j00": [0, 0, 0], "j10": [150, 0, 0], "j20": [300, 0, 0], "j01": [0, 150, 0], "j11": [150, 150, 0], "j21": [300, 150, 0], "gW": [-120, 0, 0], "gS": [150, -120, 0], "gS2": [300, -120, 0], "gN": [150, 270, 0], "gE": [420, 150, 0]}, "edges": [{"id": "w0", "a": "gW", "b": "j00", "speed_kph": 50, "lanes": 1}, {"id": "h00", "a": "j00", "b": "j10", "speed_kph": 50, "lanes": 2}, {"id": "h01", "a": "j10", "b": "j20", "speed_kph": 50, "lanes": 2}, {"id": "h10", "a": "j01", "b": "j11", "speed_kph": 40, "lanes": 1}, {"id": "h11", "a": "j11", "b": "j21", "speed_kph": 40, "lanes": 1}, {"id": "v0", "a": "j00", "b": "j01", "speed_kph": 40, "lanes": 1}, {"id": "v1", "a": "j10", "b": "j11", "speed_kph": 50, "lanes": 1}, {"id": "v2", "a": "j20", "b": "j21", "speed_kph": 40, "lanes": 1, "direction": "forward"}, {"id": "s1", "a": "gS", "b": "j10", "speed_kph": 50, "lanes": 1}, {"id": "s2", "a": "gS2", "b": "j20", "speed_kph": 40, "lanes": 1}, {"id": "n1", "a": "j11", "b": "gN", "speed_kph": 50, "lanes": 1}, {"id": "e1", "a": "j21", "b": "gE", "speed_kph": 50, "lanes": 1}]}}}
```

## Lane K

### `ik.fabrik`

FABRIK multi-joint IK: solve a joint chain (spine, tail, tentacle, finger) toward a target with optional per-joint bend limits; with a skeleton and joint names it returns the pose that realises the solved positions.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `points` | list | null |  | chain positions root -> tip (or use skeleton + joints) |
| `target` | list | required |  |  |
| `skeleton` | object | null |  |  |
| `joints` | list | null |  |  |
| `pose` | object | null |  |  |
| `iterations` | integer | 32 | [1, 1000] |  |
| `tolerance` | number | 1e-05 | [1e-09, 0.1] |  |
| `max_angle_deg` | number | null |  | maximum bend between consecutive segments |

Returns: object: {positions, iterations, error_m, reachable, converged, reach_m, pose?}

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_CHAIN` (fewer than two joints or zero-length segments)

```json
{"op": "ik.fabrik", "args": {"points": [[0, 0, 0], [0, 0, 1], [0, 0, 2], [0, 0, 3]], "target": [1.5, 0, 2], "max_angle_deg": 60}}
```

### `ik.foot_placement`

Foot placement with terrain adaptation: project each foot onto the ground (plane, heightfield or box steps), lower the pelvis when a foot cannot reach, solve leg IK with knee poles along the facing direction and tilt feet to the ground normal (clamped).

| param | type | default | range / values | description |
|---|---|---|---|---|
| `skeleton` | object | required |  | skeleton (see rig.rest_matrices) |
| `pose` | object | null |  |  |
| `terrain` | object | required |  | {base: plane|heightfield, boxes: [...]} |
| `legs` | list | required |  | [{thigh, shin, foot}] |
| `forward` | list | [0.0, -1.0, 0.0] |  |  |
| `max_pelvis_drop` | number | 0.35 | [0.0, 1.0] |  |
| `align_feet` | boolean | true |  |  |
| `max_tilt_deg` | number | 35.0 | [0.0, 80.0] |  |
| `pelvis` | string | "hips" |  |  |

Returns: object: {pose, pelvis_drop_m, feet: [{foot, ground_z, on_box, target, reached, error_m, tilt_deg}], all_reached}

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_TERRAIN` (terrain malformed)

```json
{"op": "ik.foot_placement", "setup": [{"id": "c", "op": "character.build_skeleton", "args": {}}], "args": {"skeleton": "$c.skeleton", "terrain": {"base": {"type": "plane", "z": 0.0}, "boxes": [{"id": "step", "min": [0.0, -0.5, 0.0], "max": [0.5, 0.5, 0.18]}]}, "legs": [{"thigh": "thigh_L", "shin": "shin_L", "foot": "foot_L"}, {"thigh": "thigh_R", "shin": "shin_R", "foot": "foot_R"}]}}
```

### `ik.limb`

Skeleton limb IK (arm / leg): rotate an upper -> mid -> end joint chain so the end joint reaches a target, bend plane set by a pole point, hinge constraints honoured exactly (mid rotates only about its hinge axis, clamped to limits), ball limits applied to the upper joint, end-effector orientation kept or set (hand attachment / foot alignment).

| param | type | default | range / values | description |
|---|---|---|---|---|
| `skeleton` | object | required |  | skeleton (see rig.rest_matrices) |
| `pose` | object | null |  |  |
| `upper` | string | required |  |  |
| `mid` | string | required |  |  |
| `end` | string | required |  |  |
| `target` | list | required |  |  |
| `pole` | list | null |  |  |
| `end_rotation` | list | null |  | world quaternion for the end joint (grip / foot) |
| `keep_end_rotation` | boolean | true |  |  |
| `respect_constraints` | boolean | true |  |  |

Returns: object: {pose, reachable, reached, error_m, end_position, mid_position, max_reach, min_reach, constraint_violations}

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_CHAIN` (joints are not a parent chain); `E_JOINT` (unknown joint)

```json
{"op": "ik.limb", "setup": [{"id": "c", "op": "character.build_skeleton", "args": {}}], "args": {"skeleton": "$c.skeleton", "upper": "upperarm_L", "mid": "forearm_L", "end": "hand_L", "target": [0.45, -0.35, 1.25], "pole": [0.6, 0.3, 1.2]}}
```

### `ik.two_bone`

Analytic two-bone IK on positions: given root, mid and end joint positions, a target and a pole point, return the solved mid / end positions, reachability (min / max reach) and the bend plane; bone lengths are preserved exactly.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `root` | list | required |  |  |
| `mid` | list | required |  |  |
| `end` | list | required |  |  |
| `target` | list | required |  |  |
| `pole` | list | null |  |  |

Returns: object: {mid, end, reachable, distance, max_reach, min_reach, bend, dir}

Validation: bone lengths preserved to 1e-12; reachable targets are hit exactly; unreachable ones are approached along the target line

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_CHAIN` (a bone has zero length)

```json
{"op": "ik.two_bone", "args": {"root": [0, 0, 1], "mid": [0.3, 0, 1], "end": [0.6, 0, 1], "target": [0.3, -0.3, 0.8], "pole": [0.3, 0.5, 1.0]}}
```

## Lane L

### `camera.orbit_follow`

Third-person orbit camera over a target trajectory: yaw / pitch from look input with pitch limits, shoulder offset, obstruction handling (pull in against boxes and terrain, never through geometry; smooth recovery), returning camera position, look-at and the ground-plane basis for camera-relative movement.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `targets` | list | required |  | target (character feet) positions per tick |
| `look` | list | null |  | [dyaw, dpitch] radians per tick |
| `terrain` | object | {"base": {"type": "plane", "z": 0.0}} |  | {base: plane|heightfield, boxes: [{min, max, id}]} |
| `config` | object | null |  | overrides of distance, min_distance, pivot_height, shoulder, pitch_min_deg, pitch_max_deg, probe_radius, recover_speed, terrain_step |
| `initial` | object | null |  | {yaw, pitch_deg} |
| `dt` | number | 0.016666666666666666 | [0.0001, 0.1] |  |

Returns: object: {frames: [{position, look_at, distance, obstructed, hit, yaw, pitch}], obstructed_frames, min_distance}

Validation: camera segment pivot -> position never intersects a box; pitch stays within limits

Failure modes: `E_PARAM` (an argument violates the parameter contract)

```json
{"op": "camera.orbit_follow", "args": {"targets": [[0, -10, 0], [0, -10, 0], [0, -10, 0], [0, -10, 0], [0, -10, 0], [0, -10, 0], [0, -10, 0], [0, -10, 0], [0, -10, 0], [0, -10, 0], [0, -10, 0], [0, -10, 0], [0, -10, 0], [0, -10, 0], [0, -10, 0], [0, -10, 0], [0, -10, 0], [0, -10, 0], [0, -10, 0], [0, -10, 0]], "terrain": {"base": {"type": "plane", "z": 0.0}, "boxes": [{"id": "wall_n", "min": [-12, -12.5, 0], "max": [12, -12, 3]}, {"id": "wall_s", "min": [-12, 12, 0], "max": [12, 12.5, 3]}, {"id": "wall_w", "min": [-12.5, -12, 0], "max": [-12, 12, 3]}, {"id": "wall_e", "min": [12, -12, 0], "max": [12.5, 12, 3]}, {"id": "step1", "min": [3, -6, 0], "max": [6, -3, 0.25]}, {"id": "step2", "min": [3.6, -5.4, 0.25], "max": [5.4, -3.6, 0.5]}, {"id": "crate", "min": [-5, -5, 0], "max": [-3.5, -3.5, 1.2]}, {"id": "pillar", "min": [-1, 4, 0], "max": [0, 5, 3]}]}, "initial": {"yaw": 3.14159, "pitch_deg": 10}}}
```

### `character.controller_simulate`

Deterministic kinematic character controller: camera-relative input, walk / run / sprint speeds with acceleration and deceleration, air control, gravity, jumping with coyote time, ground detection and snapping, step-up, slope limit, wall sliding against boxes, ceiling clamp, rate-limited facing (or strafe), fixed timestep.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `inputs` | list | required |  | per tick: {move: [right, forward] in camera space, sprint, walk, jump, camera_yaw} |
| `terrain` | object | {"base": {"type": "plane", "z": 0.0}} |  | {base: plane|heightfield, boxes: [{min, max, id}]} |
| `params` | object | null |  | overrides of radius, height, walk_speed, run_speed, sprint_speed, accel, decel, air_accel, turn_rate_deg, gravity, jump_height, coyote_s, step_height, snap_down, slope_limit_deg, strafe |
| `dt` | number | 0.016666666666666666 | [0.0001, 0.1] |  |
| `state` | object | null |  |  |
| `sample_every` | integer | 1 | [0, ] |  |

Returns: object: {state, samples: [{t, pos, vel, yaw, grounded, gait}], events: [{tick, event}], checksum}

Validation: jump apex = jump_height within 2 %; never ends inside a wall box; same inputs give the same checksum

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_PARAM` (unknown or non-positive parameter); `E_TERRAIN` (terrain malformed)

```json
{"op": "character.controller_simulate", "args": {"inputs": [{"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1]}, {"move": [0, 1], "jump": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}, {"move": [1, 0], "sprint": true}], "terrain": {"base": {"type": "plane", "z": 0.0}, "boxes": [{"id": "wall_n", "min": [-12, -12.5, 0], "max": [12, -12, 3]}, {"id": "wall_s", "min": [-12, 12, 0], "max": [12, 12.5, 3]}, {"id": "wall_w", "min": [-12.5, -12, 0], "max": [-12, 12, 3]}, {"id": "wall_e", "min": [12, -12, 0], "max": [12.5, 12, 3]}, {"id": "step1", "min": [3, -6, 0], "max": [6, -3, 0.25]}, {"id": "step2", "min": [3.6, -5.4, 0.25], "max": [5.4, -3.6, 0.5]}, {"id": "crate", "min": [-5, -5, 0], "max": [-3.5, -3.5, 1.2]}, {"id": "pillar", "min": [-1, 4, 0], "max": [0, 5, 3]}]}, "sample_every": 30}}
```

### `combat.hit_query`

Combat-system interface: hitbox capsules on attacker joints vs hurtbox capsules on defender joints over posed frames, active only inside the attack timing window (from animation events), one hit per defender per attack; reports hit time, joints and the declared damage. Health, reactions, blocking and combos are not implemented.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `attacker` | object | required |  | {skeleton, position, yaw} |
| `defenders` | list | required |  | [{id, skeleton, position, yaw, hurtboxes: [{joint, radius}]}] |
| `attack` | object | required |  | {hitboxes: [{joint, radius, a?, b?}], window: [start_s, end_s], damage} |
| `frames` | list | required |  | [{t, attacker_pose, defender_poses: {id: pose}}] |

Returns: object: {hits: [{t, defender, hitbox, hurtbox, damage}], checks, window, note}

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_ATTACK` (missing or inverted timing window, or no hitboxes); `E_HURTBOX` (a defender has no hurtboxes)

```json
{"op": "combat.hit_query", "setup": [{"id": "c", "op": "character.build_skeleton", "args": {}}], "args": {"attacker": {"skeleton": "$c.skeleton", "position": [0, 0, 0], "yaw": 0.0}, "defenders": [{"id": "dummy", "skeleton": "$c.skeleton", "position": [0.0, -0.9, 0.0], "yaw": 3.14159, "hurtboxes": [{"joint": "chest", "radius": 0.2}]}], "attack": {"hitboxes": [{"joint": "hand_R", "radius": 0.08}], "window": [0.1, 0.3], "damage": 10}, "frames": [{"t": 0.0, "attacker_pose": {}}, {"t": 0.2, "attacker_pose": {"upperarm_R": {"r": [0.0, 0.0, -0.7071068, 0.7071068]}}}]}}
```

### `gameplay.interaction_query`

Interaction detection: interactables within their radius and height band, inside a facing cone and with line of sight; returns the best prompt and everything in range.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `origin` | list | required |  |  |
| `yaw` | number | required |  |  |
| `interactables` | list | required |  | [{id, position, radius, facing_deg, prompt, max_height_diff}] |
| `terrain` | object | null |  |  |

Returns: object: {available: {id, prompt, distance, angle_deg} | null, in_range}

Failure modes: `E_PARAM` (an argument violates the parameter contract)

```json
{"op": "gameplay.interaction_query", "args": {"origin": [0, 0, 0], "yaw": 0.0, "interactables": [{"id": "door", "position": [0.2, -1.0, 1.0], "radius": 1.5, "prompt": "open"}, {"id": "chest", "position": [0, 1.0, 0.3], "radius": 1.5}]}}
```

### `gameplay.npc_follow_path`

NPC movement along a navigation path: drives the character controller with look-ahead waypoint steering and arrival slowdown over a world-space path (or a grid path from nav.grid_path with cell size), on the same terrain; reports arrival, time and trajectory.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `path` | list | required |  | world points [[x, y, z], ...] or grid cells [[x, y], ...] with cell_m |
| `terrain` | object | {"base": {"type": "plane", "z": 0.0}} |  | {base: plane|heightfield, boxes: [{min, max, id}]} |
| `cell_m` | number | null |  | set when path holds grid cells |
| `origin` | list | [0.0, 0.0] |  |  |
| `params` | object | null |  |  |
| `dt` | number | 0.016666666666666666 | [0.0001, 0.1] |  |
| `max_steps` | integer | 6000 | [1, 200000] |  |
| `arrive_radius` | number | 0.3 | [0.05, ] |  |
| `lookahead` | number | 0.8 | [0.1, ] |  |

Returns: object: {reached, steps, time_s, trajectory, final}

Failure modes: `E_PARAM` (an argument violates the parameter contract); `E_PATH` (fewer than two points)

```json
{"op": "gameplay.npc_follow_path", "args": {"path": [[0, 0], [1, 1], [2, 1], [3, 2], [4, 2]], "cell_m": 1.0}}
```

### `gameplay.target_select`

Target selection for third-person / action games: candidates within distance and a facing cone, optional line of sight against terrain boxes, scored by angle and distance (plus priority), with deterministic cycling from the current target.

| param | type | default | range / values | description |
|---|---|---|---|---|
| `origin` | list | required |  |  |
| `yaw` | number | required |  |  |
| `candidates` | list | required |  | [{id, position, height?, priority?, enabled?}] |
| `max_distance` | number | 15.0 | [0.1, ] |  |
| `fov_deg` | number | 90.0 | [1.0, 360.0] |  |
| `terrain` | object | null |  |  |
| `current` | string | null |  |  |
| `cycle` | integer | 0 |  |  |

Returns: object: {selected, candidates: [{id, distance, angle_deg, score}]}

Failure modes: `E_PARAM` (an argument violates the parameter contract)

```json
{"op": "gameplay.target_select", "args": {"origin": [0, 0, 0], "yaw": 0.0, "terrain": {"base": {"type": "plane", "z": 0.0}, "boxes": [{"id": "wall_n", "min": [-12, -12.5, 0], "max": [12, -12, 3]}, {"id": "wall_s", "min": [-12, 12, 0], "max": [12, 12.5, 3]}, {"id": "wall_w", "min": [-12.5, -12, 0], "max": [-12, 12, 3]}, {"id": "wall_e", "min": [12, -12, 0], "max": [12.5, 12, 3]}, {"id": "step1", "min": [3, -6, 0], "max": [6, -3, 0.25]}, {"id": "step2", "min": [3.6, -5.4, 0.25], "max": [5.4, -3.6, 0.5]}, {"id": "crate", "min": [-5, -5, 0], "max": [-3.5, -3.5, 1.2]}, {"id": "pillar", "min": [-1, 4, 0], "max": [0, 5, 3]}]}, "candidates": [{"id": "a", "position": [0.5, -4, 0]}, {"id": "b", "position": [-2, -6, 0]}, {"id": "c", "position": [0, 6, 0]}]}}
```
