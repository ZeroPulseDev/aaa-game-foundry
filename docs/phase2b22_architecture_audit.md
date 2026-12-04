# Phase 2B.2.2: geometry architecture audit

Scope: the V2 exterior pipeline as of commit `0fd6a1f` (Phase 2B.2.1). That is
`foundry/automotive/` (6,232 lines) plus `foundry/geometry/` (3,766 lines). The question here is
why passing technical validators did not turn into a visible step towards the owner's references,
and which parts of the construction method cap the result.

Owner verdict on 2B.2.1, which this audit accepts as its starting point: the work is a technical
checkpoint only. V1 and V2 differ only slightly; shape, sculpting, silhouette and complexity stay
far below the references.

Labels: **measured** (computed from the code or its output), **code fact** (read from the
source, with file and function), **judgement** (an engineering assessment, with its basis).

## 1. How the body is built today

| Stage | Where | What it does |
| --- | --- | --- |
| Section field | `spec.main_field`, `curves.SectionField` | The body is one function S(x, t). At each station x, a cross-section is interpolated through 7 landmark curves (rocker, sill, belt, shoulder, DLO, roof and so on) at fixed t = [0, .09, .24, .38, .46, .64, 1], using Catmull-Rom with crease stencils. |
| Patch layout | `layout.Layout`, `coupe.main_layout` | Coons patches are filled between hand-placed layout nodes in the (x, t) parameter plane. Each edge is a polyline in parameter space, evaluated on S. |
| End regions | `coupe.end_region`, `GordonRegion` | The nose and tail are Gordon surfaces over (s, w), blended to the main field at its end sections, with a Hermite G1 band at the mirror plane. |
| Sculpting | `surfacing/fields.SculptField` | A scalar displacement d(u, v) built from Bump, Ridge and Crease, applied along a smoothed normal: S' = S + d·n. |
| Openings | `surfacing/openings.recessed_opening` | A recessed ring at offset d, with a Laplace fill layer. |
| Panels | `layout.finish_panel` | Shut-line gap, edge roll and flange are built by offsetting each panel's boundary rows. |
| Separate parts | `assemble.py`, `fascia.py`, `parts.py` | Lamps, intakes, aero, mirrors, liners and trim are built per part, mostly as strips and boxes placed against the body. |

## 2. Findings

### F1. One section field caps the silhouette (code fact plus judgement)

S(x, t) gives each station x one closed cross-section curve. Consequences:

- **No surface can fold back along x.** A wheel-arch lip returning inward, the rear wall of an
  intake, a spoiler undercut, or a fender that overhangs its own arch cannot be part of the main
  body. Each becomes a separate part (liners, fascia strips, aero) placed against the body. That is
  where most of the 21 unintended intersection pairs come from (flanges and trims meeting body
  panels at offsets that were never solved together).
- **Every landmark runs the whole length.** A shoulder that starts at the door and dies into the
  quarter, or a scoop that exists only on the door, has to be faked: either a landmark is pushed
  towards a neighbour (the Kr and belt-crease clash behind the 4 rear-bumper defect candidates),
  or a displacement is laid on top (F3).
- **The silhouette comes out as the interpolation of a few section curves.** That is why V1 and V2
  look alike. 2B.2.1 changed the inputs (tracks, landmarks, sculpt features) but not the
  representation, so the space of reachable shapes barely changed.

### F2. The patch layout is hand-coded for one vehicle (code fact)

`coupe.py` (550 lines) holds about 60 named layout nodes and labels (`HC`, `DC`, `K`, `Kr`,
`CAF`, `XF0..XF4`, `BL1`, `RR5`, and so on), with their parameter positions computed in code from
spec values. The topology is fixed in Python. A different vehicle layout, such as a mid-engine
side intake, a shooting-brake roof or an open wheel, needs new code, not new data. The spec has 63
distinct keys, and many are vehicle-specific (`rail.tangent_foot`,
`side_skirt_respect_ground_clearance`, `liner_inboard_gap`). The approach does not generalize
beyond this coupe family.

### F3. Sculpting is displacement on a finished surface (code fact plus judgement)

`SculptField.apply` moves points along a smoothed normal by a sum of compact bumps, ridges and
creases. The features are C2 at their edges, but:

- A displacement adds curvature on top of the base surface's curvature. In zebra, V2 bumps read as
  lumps: stripes bend around each feature instead of flowing through it (manually reviewed on the
  2B.2.1 zebra renders of the nose and cheeks).
- A displacement cannot change the panel's flow lines. A designer who wants a concave door would
  shape the cage so isophotes run along the door. A displacement leaves the base surface's
  isophotes and adds a local disturbance.
- Feature edges have no topology. The mesh lines do not follow a crease, so the dihedral jumps
  are smeared over whatever triangles happen to straddle it. The Crease feature declares its path
  to the sharp-edge classifier, but the mesh is not aligned to that path.

### F4. No control representation (code fact)

There is no control cage, no subdivision surface and no B-spline or NURBS control net. Each
surface is a closed-form evaluation of an analytic field. That means:

- **No local edit with bounded influence.** Changing a landmark affects the whole length;
  changing a sculpt feature changes only a displacement.
- **No editable artifact for an artist or an LLM.** Nothing exists in the output that someone
  could move a vertex on and re-evaluate.
- **No intrinsic mesh hierarchy for LOD.** Subdivision levels of a cage would give that for free.
  The current LODs need decimation or retopology, and the retopology test is the intermittent one.

### F5. Seams are sampled, not shared (code fact)

Neighbouring regions (main, front, rear) are evaluated from different functions. Continuity
across a seam is whatever the blending band achieves. It is checked after the fact
(`validate.seam_continuity`); it is not built in by sharing control points. The 4 rear-bumper
candidates and the fender/cowl candidate sit on such seams.

### F6. The mesh density is uniform-adaptive, not feature-aligned (code fact)

Patch counts are balanced per edge class (`Layout` union-find) and sampled by arc length or by
curvature (`Edge.adapt`). Density follows curvature magnitude, not feature direction: there are no
support loops along creases, no edge flow around openings, and no loops terminating into poles at
deliberate places. The result is 303,916 faces for V2, more than V1's 279,074, with no gain in
reflection quality. That violates the spirit of "avoid increasing global mesh density to conceal
poor surface construction" (measured: 2B.2.1 summary).

### F7. Flanges and returns come from offsets, which causes folds (code fact)

`finish_panel` offsets the boundary rows of a panel along its normal and the boundary bisector.
Where rows converge, as at the fender tip into the hood corner HC (x ≈ 1.92), the offset rows
fold. Where three panels meet, the bisector scale is clamped to `clip(d/0.03, 0.2, 1)`. The 10
zero-width folded faces that the 2B.2.1 export sliver pass dropped come from this: 4 at the fender
tip, 2 at the quarter, 2 at the plate recess, 2 at the plate. So do the flange-corner intersection
pairs (pillars and windshield, door and pillars, door and belt trim).

### F8. Assembly has no interface contracts (code fact)

`intersect.INTENDED_CONTACT` is a list of name patterns. A pair either matches a pattern and is
excused completely, or it does not match and counts as unintended. Nothing states where two parts
are allowed to meet or how deep. A mounting pattern would hide a real penetration elsewhere on the
same pair. This is the whitelist approach the owner rejected.

### F9. The validators measure defects, not quality (judgement)

The 2B.2.1 checks (needles, mirror crease, width, clearance, coverage, intersections, sharp-edge
classification) all detect errors. None of them measures what the owner sees: silhouette
character, how deliberate the panel flow is, or reflection behaviour. A pipeline can pass every
check and still look like V1. The checks are kept, since they caught real errors. New checks added
here, also error-type: curvature-sign maps, zebra continuity across seams and cage complexity. No
realism score is introduced.

### F10. Lofting dependence (code fact)

`surfacing/loft.py`, `geometry/loft.py`, the section field and the `fascia._surf_strip` strips are
all lofts: curves swept or skinned in one parameter direction. Lofts are the right tool for
extrusions, rails and trim. For a doubly-curved designed panel they cannot express interior
control (a hood bulge that is not a section), and they inherit every waviness of their guide
curves.

### F11. Uniform subdivision and deformation (code fact)

No uniform-subdivision step exists, so that risk is absent. Deformation (the displacement in F3)
is the main sculpting tool, and it is overused.

### F12. Generalization (code fact)

The surfacing library (`surfacing/`) works in a parameter domain and is reusable, as shown by the
door, fender and hood examples. The vehicle builder (`coupe.py`, `assemble.py`) is not reusable.
No non-automotive object has been built with it.

## 3. What the existing approach does well (keep)

- Precise package control: wheelbase, tracks, overall width within +0.2 mm, ground clearance,
  tyre envelope and coverage. **Lane A** keeps all of this.
- The procedural wheel, brake, rim and tyre generators, and the road and architecture tools.
  These are repetitive mechanical parts, where procedural is optimal.
- The validators themselves (`validate.py`, `intersect.py`, `stance.py`) and the drawing
  generator, reused by every lane.
- Exact openings with a measured depth (`recessed_opening`).

## 4. Architecture decision

| Lane | Use for | Representation | New code |
| --- | --- | --- | --- |
| A, procedural | Wheels, brakes, tyres, rails, trims, roads, architecture, package-driven parts | Existing generators | none (wrapped as ops) |
| B, feature-driven subdivision | Designed body panels with deliberate flow: fenders, doors, hood sections, intakes | A low-poly quad control cage with landmark vertices, routed edge loops, semi-sharp creases and support loops, evaluated by Catmull-Clark (numpy reference, cross-checked against Blender/OpenSubdiv) | `foundry/modeling/subd.py`, `cage.py` |
| C, precision patches | Surfaces defined by boundaries and tangency: blends, transitions, recesses, trimmed openings | Tensor-product B-spline / NURBS with boundary interpolation, G1 cross-boundary alignment, knot-multiplicity creases, trims and curvature-adaptive tessellation | `foundry/modeling/nurbs.py` |
| D, sculpt / AI (optional) | Local organic detail; candidate meshes from a local model, if one is installed | Brushes on evaluated meshes; an external candidate interface behind a validation gate | `foundry/modeling/sculpt.py`, `candidates.py` |
| E, assembly | Mixing lanes into one asset | Component graph with transforms, pivots, material slots, provenance and **interface contracts** (F8) | `foundry/modeling/assembly.py`, `interfaces.py` |

All operations are registered with machine-readable contracts (`foundry/modeling/registry.py`)
and composed through JSON recipes (`foundry/modeling/recipe.py`). An agent then writes a short
recipe instead of thousands of lines of Blender code.

**Benchmark before any new vehicle.** Four components from one spec (fender with arch, hood
section, concave door with shoulder, recessed aero intake), each built with Lane A (current
method), Lane B and Lane B+C, and compared on measured metrics and matched renders.

**Not done in this phase (owner instruction):** no Kestrel GT V3 and no new full vehicle.
