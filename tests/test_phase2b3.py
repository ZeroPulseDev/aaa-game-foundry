"""Phase 2B.3: the Kestrel GT V3 design spec is authored independently of any modeling lane, is
reproducible, records every revision with its reason, and declares its contracts prospectively."""
import ast
import importlib.util
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
GEN = ROOT / "references/phase2b3/kestrel_gt_v3/make_v3_spec.py"
SPEC = ROOT / "references/phase2b3/kestrel_gt_v3/design_spec.json"


def _gen():
    sp = importlib.util.spec_from_file_location("mv3", GEN)
    mod = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(mod)
    return mod


def test_v3_spec_generator_uses_no_modeling_lane():
    mods = set()
    for n in ast.walk(ast.parse(GEN.read_text(encoding="utf-8"))):
        if isinstance(n, ast.Import):
            mods |= {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom):
            mods.add((n.module or "").split(".")[0])
    assert mods <= {"__future__", "functools", "json", "math", "pathlib", "numpy"}  # no foundry import: not derived from a lane


def test_v3_spec_is_reproducible(tmp_path):
    mod = _gen()
    mod.OUT = tmp_path / "spec.json"
    mod.main()
    assert json.loads(mod.OUT.read_text(encoding="utf-8")) == json.loads(SPEC.read_text(encoding="utf-8"))


def test_v3_spec_contracts_revisions_and_interfaces_are_declared():
    s = json.loads(SPEC.read_text(encoding="utf-8"))
    assert {c["id"] for c in s["contracts"]} == {f"V3_C{i}_{n}" for i, n in enumerate(
        ["shut_lines", "cabin_seat", "wheel_coverage", "steer_bump", "ground", "glazing", "handle", "lamps", "quality"], 1)}
    for r in s["revisions"]:
        assert r["what"] and r["why"]  # every change after first authoring states its reason
    for c in s["interfaces"]:
        assert c["derivation"].startswith("prospective")  # not derived from the V3 build's own hits
    assert s["contracts"][6]["min_floor_width_m"] == 0.025  # the 25 mm flat-floor requirement is kept


def test_trimmed_panels_have_real_corner_counts_and_no_sliver_tips():
    s = json.loads(SPEC.read_text(encoding="utf-8"))
    for name in ("hood", "decklid"):
        P = np.asarray(s["panels"][name]["outline_3d"])[:, :2]
        a, b = P - np.roll(P, 1, 0), np.roll(P, -1, 0) - P
        turn = np.degrees(np.abs(np.arctan2(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0], (a * b).sum(1))))
        # two real corners (pillar bases); interior angle >= 45 deg everywhere (no flange-less tip)
        assert (turn > 60).sum() == 2 and turn.max() <= 135, (name, sorted(turn)[-3:])


def test_projected_lamp_outlines_keep_their_corner_radius():
    s = json.loads(SPEC.read_text(encoding="utf-8"))
    for name in ("headlamp_L", "taillamp_L"):
        f = s["features"][name]
        P = np.asarray(f["outline_3d"])
        A, B, C = np.roll(P, 1, 0), P, np.roll(P, -1, 0)
        a, b, c = np.linalg.norm(B - C, axis=1), np.linalg.norm(A - C, axis=1), np.linalg.norm(A - B, axis=1)
        R = a * b * c / np.maximum(2 * np.linalg.norm(np.cross(B - A, C - A), axis=1), 1e-30)
        # >= 0.4 x the drafted wall offset (about 20 mm for the headlamp recess), with margin
        assert R.min() >= 0.010, (name, R.min())
        assert f["outline_authoring"]["corner_radius_m"] >= 0.024
