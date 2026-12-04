"""hybrid-surface-modeling skill: contract completeness, execution, rejection with repair hints,
method choice and render inspection."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import numpy as np

from foundry.modeling import skill_tools as T
from foundry.skills.contracts import audit_installed_skills

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills/hybrid-surface-modeling/scripts/run_recipe.py"


def test_skill_contract_is_production_complete():
    rep = audit_installed_skills(ROOT)
    rec = [r for r in rep["skills"] if r["skill_id"] == "hybrid-surface-modeling"][0]
    assert rec["counted_as_production_capability"], rec["missing_contract_items"]
    assert rep["v1_preservation_intact"]


def test_skill_runs_armor_recipe_and_passes(tmp_path):
    p = subprocess.run([sys.executable, str(SCRIPT), "--recipe", "references/phase2b22/armor_panel_recipe.json", "--out", str(tmp_path)],
                       cwd=ROOT, capture_output=True, text=True, timeout=600)
    assert p.returncode == 0, p.stdout[-2000:] + p.stderr[-2000:]
    rep = json.loads((tmp_path / "run_report.json").read_text())
    assert rep["passed"] and rep["report_schema_errors"] == []
    assert rep["interfaces"]["violations"] == 0


def test_skill_rejects_bad_recipes_with_repair_hints(tmp_path):
    bad_schema = tmp_path / "bad.json"
    bad_schema.write_text(json.dumps({"recipe": "x", "steps": [{"id": "a", "op": "no.such_op", "args": {}}], "outputs": {}}))
    p = subprocess.run([sys.executable, str(SCRIPT), "--recipe", str(bad_schema), "--out", str(tmp_path / "o1")], cwd=ROOT,
                       capture_output=True, text=True, timeout=120)
    assert p.returncode == 2
    assert json.loads((tmp_path / "o1/run_report.json").read_text())["error"]["code"] == "E_SCHEMA"
    sharp = tmp_path / "sharp.json"
    sharp.write_text(json.dumps({"recipe": "sharp_pocket", "steps": [
        {"id": "p", "op": "nurbs.from_sections", "args": {"sections": [[[x, y, 0] for y in (0, 0.15, 0.3)] for x in (0, 0.5, 1)], "samples": 4, "degree": 2}},
        {"id": "r", "op": "nurbs.trimmed_recess", "args": {"surface": "$p", "outline_uv": [[0.2, 0.4], [0.8, 0.4], [0.8, 0.6], [0.2, 0.6]], "depth": 0.02,
                                                          "max_edge": 0.02, "trim_max_edge": 0.008}}], "outputs": {"r": "$r"}}))
    p = subprocess.run([sys.executable, str(SCRIPT), "--recipe", str(sharp), "--out", str(tmp_path / "o2")], cwd=ROOT,
                       capture_output=True, text=True, timeout=300)
    assert p.returncode == 2
    rep = json.loads((tmp_path / "o2/run_report.json").read_text())
    assert rep["failed_step"] == "r" and rep["error"]["code"] == "E_GEOMETRY"
    assert rep["repair"] and "round the outline" in rep["repair"][0]["hint"]


def test_choose_method_and_render_inspection(tmp_path):
    r = T.choose_method(["rounded_recess", "split_line", "fixed_library_part"])
    lanes = {x["feature"]: x["lane"] for x in r["recommendations"]}
    assert lanes == {"rounded_recess": "C", "split_line": "B", "fixed_library_part": "A"}
    assert not T.choose_method(["teleport"])["ok"]
    from PIL import Image
    yy = np.linspace(0.6, 0.3, 300)[:, None] * np.ones((1, 400))
    bg = np.stack([yy] * 3, -1)
    lit = bg.copy()
    lit[100:200, 120:280] = 0.8
    dark = bg.copy()
    dark[100:200, 120:280] = 0.05
    Image.fromarray((lit * 255).astype(np.uint8)).save(tmp_path / "lit.png")
    Image.fromarray((dark * 255).astype(np.uint8)).save(tmp_path / "dark.png")
    assert T.inspect_render(tmp_path / "lit.png")["passed"]
    d = T.inspect_render(tmp_path / "dark.png")
    assert not d["passed"] and any("darkness" in i for i in d["issues"])
