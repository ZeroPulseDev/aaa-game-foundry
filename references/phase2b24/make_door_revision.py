"""Phase 2B.2.4 item D: door handle design revision (spec authoring, before any build).

The 2B.2.3 door handle (150 x 45 mm outline, 32 mm deep, 4 deg draft, 4 mm entry radius, 6 mm floor
radius) cannot meet contract C2 (>= 25 mm flat floor behind the outline): the section geometry
alone consumes 2 x 11.56 mm of the 45 mm height (entry roll + drafted wall + floor fillet), leaving
21.9 mm analytically (21.54 mm measured in Lane C). The contract and its measurement are kept
unchanged; the design is revised: the outline grows to 52 mm high (same length, centre, corner
radius, depth, draft and both fillets), giving 28.9 mm analytically.

This script imports the 2B.2.3 spec generator (analytic design functions, numpy + math only) and
writes the revised door component plus the prospective calculation. No lane geometry is consulted.

    python references/phase2b24/make_door_revision.py
"""
from __future__ import annotations

import importlib.util
import json
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "door_handle_revision.json"
GEN = HERE.parent / "phase2b23" / "make_independent_spec.py"

NEW_HEIGHT_M = 0.052  # was 0.045


def flat_floor_width(height, depth, draft_deg, r_entry, r_floor):
    """Analytic flat-floor width of the recess section (same profile definition as the trim op's
    section: entry arc tangent to the panel, straight drafted wall, floor fillet tangent to wall and
    floor). Inward offset of the floor ring = r_e sin(aw) + wall run + r_f sin(aw)."""
    d = math.radians(draft_deg)
    aw = math.pi / 2 - d
    c = 1 - math.cos(aw)
    wall = (depth - r_floor * c - r_entry * c) / math.cos(d)
    inset = r_entry * math.sin(aw) + wall * math.sin(d) + r_floor * math.sin(aw)
    return height - 2 * inset, inset


def main():
    spec = importlib.util.spec_from_file_location("p2b23_gen", GEN)
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)
    old = json.loads(json.dumps(gen.DOOR))
    new = json.loads(json.dumps(gen.DOOR))
    h_old = old["handles"][0]
    new["handles"][0]["size"] = [h_old["size"][0], NEW_HEIGHT_M]
    calc = {}
    for tag, h in (("2b23", h_old), ("2b24", new["handles"][0])):
        w, inset = flat_floor_width(h["size"][1], h["depth"], h["draft_deg"], h["entry_radius"], h["floor_radius"])
        calc[tag] = {"outline_mm": [round(h["size"][0] * 1000, 1), round(h["size"][1] * 1000, 1)], "depth_mm": h["depth"] * 1000,
                     "draft_deg": h["draft_deg"], "entry_radius_mm": h["entry_radius"] * 1000, "floor_radius_mm": h["floor_radius"] * 1000,
                     "corner_radius_mm": h["radii"] * 1000 if not isinstance(h["radii"], list) else [r * 1000 for r in h["radii"]],
                     "section_inset_per_side_mm": round(inset * 1000, 3), "analytic_flat_floor_mm": round(w * 1000, 3)}
    out = {"schema": "aaa-foundry/phase2b24-door-handle-revision/1",
           "provenance": "Design revision authored before any build: the 2B.2.3 analytic door generator with one changed dimension "
                         "(handle outline height 45 -> 52 mm). The C2 contract (>= 28 mm depth, >= 25 mm flat floor) and its measurement "
                         "are unchanged; draft, entry radius, floor radius, depth, corner radius, length and centre are unchanged.",
           "changed": {"handles[0].size[1]": [h_old["size"][1], NEW_HEIGHT_M]},
           "prospective_calculation": calc,
           "contract": next(c for c in json.loads((GEN.parent / "independent_benchmark_spec.json").read_text(encoding="utf-8"))["contracts"]
                            if c["id"].startswith("C2")),
           "component": gen.door(new)}
    OUT.write_text(json.dumps(out, indent=None, separators=(",", ":")) + "\n", encoding="utf-8")
    print("wrote", OUT.name, json.dumps(calc))


if __name__ == "__main__":
    main()
