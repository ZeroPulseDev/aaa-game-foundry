"""Executable pieces of the ``hybrid-surface-modeling`` skill: method selection, recipe execution
with repair hints, render inspection and a run report. The CLI lives in
``skills/hybrid-surface-modeling/scripts/run_recipe.py``.

Method selection encodes the Phase 2B.2.2 benchmark findings (see docs/phase2b22_report.md); it
returns reasons, not scores, and never claims visual quality."""

from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np

from . import ops  # noqa: F401  (registers every op)
from .registry import contracts
from .recipe import run as run_recipe

ROOT = Path(__file__).resolve().parents[2]
RECIPE_SCHEMA = ROOT / "foundry/schemas/modeling_recipe.schema.json"
REPORT_SCHEMA = ROOT / "foundry/schemas/modeling_run_report.schema.json"

FEATURES = {
    "large_smooth_panel": "broad panel without tight features",
    "lengthwise_crease": "feature line that must stay crisp (tangent break)",
    "rounded_recess": "recess / pocket / intake with rounded outline, drafted walls and floor",
    "through_opening": "vent, slot or hole through a shell",
    "rolled_edge": "edge rolled / returned (wheel arch, panel hem)",
    "split_line": "panel gap between two parts of one surface",
    "shell_thickness": "visible material thickness",
    "local_sculpt": "organic local deformation (dent, swell) with no exact definition",
    "exact_dimension": "must match given dimensions / section curves closely",
    "frequent_edits": "will be edited interactively by moving controls",
    "fixed_library_part": "already provided by the procedural automotive library at default dimensions",
}


def choose_method(features: list[str]) -> dict:
    """Recommend a construction lane per requested feature, with the benchmark evidence behind it."""
    unknown = [f for f in features if f not in FEATURES]
    if unknown:
        return {"ok": False, "error": {"code": "E_PARAM", "message": f"unknown features {unknown}", "hint": f"known: {sorted(FEATURES)}"}}
    rec = []
    for f in features:
        if f in ("exact_dimension", "lengthwise_crease", "rounded_recess", "rolled_edge"):
            rec.append({"feature": f, "lane": "C", "ops": {"exact_dimension": ["nurbs.from_sections", "nurbs.tessellate"],
                                                           "lengthwise_crease": ["nurbs.from_sections (patches split at the line)", "mesh.join"],
                                                           "rounded_recess": ["nurbs.trimmed_recess (trim='conform', trim_max_edge; corner_mode 'mitre' for sharp corners)"],
                                                           "rolled_edge": ["nurbs.trimmed_return"]}[f],
                        "why": "benchmark: lowest reference deviation and curvature noise; exact trims; crisp creases at patch boundaries",
                        "watch": "outlines must be dense 3D curves projected with nurbs.project_uv (or authored in the plane facing the feature); patches need shared samples across seams and four real corners (otherwise trim a design surface with network.fill_loop); closed crowned shells use network.build/enforce_g1 + network.crown_surface/fill_loop (validated on the 2B.2.4 cabin fixture only)"})
        elif f in ("through_opening", "split_line", "shell_thickness", "frequent_edits"):
            rec.append({"feature": f, "lane": "B", "ops": {"through_opening": ["cage.open (depth 0, crease_rim)"],
                                                           "split_line": ["cage.split_panels"],
                                                           "shell_thickness": ["mesh.shell (curvature-limited offset; mode='strict' refuses instead of thinning)", "cage.solidify"],
                                                           "frequent_edits": ["cage.move", "cage.offset_rows", "cage.set_positions"]}[f],
                        "why": "benchmark/generalization: one quad cage carries openings, gaps and thickness; edits are local and stay valid",
                        "watch": "semi-sharp creases soften features (hood creases ~1 mm under intent); cage resolution limits small openings"})
        elif f == "large_smooth_panel":
            rec.append({"feature": f, "lane": "C or B", "ops": ["nurbs.from_sections", "cage.from_rows + cage.fit_surface"],
                        "why": "both measured clean; C is faster (no fit), B is easier to edit", "watch": "avoid displacement sculpting for primary form"})
        elif f == "local_sculpt":
            rec.append({"feature": f, "lane": "D", "ops": ["sculpt.brush", "candidate.gate", "candidate.reconstruct"],
                        "why": "free-form only; must pass validation gates and be reconstructed onto a cage before use",
                        "watch": "never the primary surface; no realism claims"})
        elif f == "fixed_library_part":
            rec.append({"feature": f, "lane": "A", "ops": ["procedural.surfacing_panel", "procedural.wheel_package"],
                        "why": "existing validated library at its default dimensions",
                        "watch": "dimensions are module constants: other sizes need code changes or affine scaling (measured drift)"})
    return {"ok": True, "recommendations": rec, "assembly": "assembly.build with explicit interface contracts (lane E)"}


def validate_recipe(recipe: dict) -> list[str]:
    from foundry.core.schema_validator import load_json, validate_against_schema
    errs = list(validate_against_schema(recipe, load_json(RECIPE_SCHEMA)))
    known = {c["name"] for c in contracts()}
    for st in recipe.get("steps", []):
        if isinstance(st, dict) and st.get("op") not in known:
            errs.append(f"step {st.get('id')}: unknown op {st.get('op')!r}")
    return errs


def repair_hints(op: str | None, code: str | None) -> list[dict]:
    """The op contract's own failure modes matching the error code (machine-readable repair)."""
    out = []
    for c in contracts():
        if c["name"] == op:
            for fm in c.get("failure_modes", []):
                if fm.get("code") == code:
                    out.append({"op": op, "code": code, "when": fm.get("when"), "hint": fm.get("hint")})
    if not out and code:
        out.append({"op": op, "code": code, "hint": {"E_PARAM": "check the argument against the op contract (python -m foundry.modeling contracts)",
                                                     "E_REF": "reference an earlier step id with $id",
                                                     "E_INTERNAL": "op bug: report with the failing step; try different parameters"}.get(code, "see the error message")})
    return out


def inspect_render(path: Path, background_tol: float = 0.06) -> dict:
    """Objective sanity checks of a render (not a quality score): the object must fill a usable part
    of the frame and must not be hidden by darkness or blown out by light."""
    from PIL import Image
    im = np.asarray(Image.open(path).convert("RGB"), float) / 255.0
    lum = im @ np.array([0.2126, 0.7152, 0.0722])
    # background estimate: the median of the four border strips
    border = np.concatenate([lum[:4].ravel(), lum[-4:].ravel(), lum[:, :4].ravel(), lum[:, -4:].ravel()])
    bg_rows = np.median(lum[:, :8], axis=1)[:, None]  # vertical gradient backdrop
    obj = np.abs(lum - bg_rows) > background_tol
    cov = float(obj.mean())
    mean_obj = float(lum[obj].mean()) if obj.any() else 0.0
    clipped = float(((im > 0.995).all(2) & obj).sum() / max(obj.sum(), 1))
    issues = []
    if cov < 0.02:
        issues.append("object covers < 2 % of the frame (framing)")
    if obj.any() and mean_obj < 0.2:
        issues.append("object mean luminance < 0.2 (darkness can conceal geometry)")
    if clipped > 0.25:
        issues.append("> 25 % of object pixels clipped white (overexposure can conceal geometry)")
    return {"file": Path(path).name, "coverage": round(cov, 4), "object_mean_luminance": round(mean_obj, 3),
            "clipped_fraction": round(clipped, 4), "border_luminance": round(float(np.median(border)), 3), "issues": issues,
            "passed": not issues, "label": "measured image statistics, not a realism score"}


def run(recipe_path: Path, overrides: dict | None, out: Path, render: bool = False, export: bool = False, blender: str | None = None) -> dict:
    from .mesh import PolyMesh
    from .validate import report as mesh_report
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    recipe = json.loads(Path(recipe_path).read_text(encoding="utf-8"))
    rep = {"skill": "hybrid-surface-modeling", "recipe": str(recipe.get("recipe", Path(recipe_path).stem)), "ok": False,
           "params": dict(recipe.get("params", {}), **(overrides or {})), "steps": [], "outputs": {}, "passed": False}
    errs = validate_recipe(recipe)
    if errs:
        rep["error"] = {"code": "E_SCHEMA", "message": "; ".join(errs)[:2000], "hint": "fix the recipe structure / op names"}
        return _finish(rep, out)
    t = time.perf_counter()
    r = run_recipe(recipe, overrides)
    rep["steps"] = r.get("log", [])
    if not r["ok"]:
        rep["failed_step"] = r["failed_step"]
        rep["error"] = {k: str(v) for k, v in r["error"].items()}
        rep["repair"] = repair_hints(r.get("op"), r["error"].get("code"))
        return _finish(rep, out)
    rep["ok"] = True
    rep["params"] = r["params"]
    rep["build_s"] = round(time.perf_counter() - t, 3)
    meshes = {}
    for k, v in r["outputs"].items():
        if isinstance(v, PolyMesh):
            meshes[k] = v
            rep["outputs"][k] = {"type": "mesh", "vertices": len(v.verts), "faces": len(v.faces)}
        elif hasattr(v, "report") and hasattr(v, "manifest"):
            rep["interfaces"] = v.report
            rep["outputs"][k] = {"type": "assembly", "manifest": v.manifest()}
        elif isinstance(v, dict):
            rep["outputs"][k] = {"type": "object", "keys": sorted(v)[:20]}
        else:
            rep["outputs"][k] = {"type": type(v).__name__}
    rep["validation"] = {k: _short(mesh_report(m, 8.0, True)) for k, m in meshes.items() if len(m.faces) <= 400000}
    ok_geom = all(v["passed"] for v in rep["validation"].values())
    ok_if = not rep.get("interfaces") or rep["interfaces"].get("violations", 0) == 0
    ok_img = True
    if (render or export) and meshes:
        from .blender_adapter import Bundle, run as run_blender
        b = Bundle()
        keys = []
        lo = np.min([m.verts.min(0) for m in meshes.values()], axis=0)
        hi = np.max([m.verts.max(0) for m in meshes.values()], axis=0)
        c, size = (lo + hi) / 2, float(np.linalg.norm(hi - lo))
        cams = [[(c + np.array([0.9, 1.1, 0.8]) * size).tolist(), c.tolist(), 50], [(c + np.array([-0.9, -1.1, 0.7]) * size).tolist(), c.tolist(), 50]]
        for k, m in meshes.items():
            b.add_mesh(k, m, creases=False)
            keys.append({"key": k})
        if render:
            b.tasks.append({"type": "render", "name": rep["recipe"], "items": keys, "cages": [], "camera": cams,
                            "kinds": ["clay", "zebra", "wire"], "res": [960, 720], "wire": max(size * 0.0015, 0.0002)})
        if export:
            b.tasks.append({"type": "export", "name": rep["recipe"], "items": keys})
        br = run_blender(b, out, blender)
        if not br["ok"]:
            rep["renders"] = {"ok": False, "detail": "Blender unavailable or failed (see blender_job.log)"}
            ok_img = False
        else:
            res = br["result"]
            if render:
                rep["renders"] = res["renders"].get(rep["recipe"], {})
                rep["render_inspection"] = {k: inspect_render(out / p) for k, p in rep["renders"].items()}
                ok_img = all(v["passed"] for v in rep["render_inspection"].values())
            if export:
                rep["exports"] = res["exports"]
    rep["passed"] = bool(ok_geom and ok_if and ok_img)
    return _finish(rep, out)


def _short(r: dict) -> dict:
    return {"passed": r["passed"], "faces": r["topology"]["faces"], "quad_ratio": r["topology"]["quad_ratio"],
            "non_manifold_edges": r["topology"]["non_manifold_edges"], "needles": r["quality"]["needles"],
            "degenerate": r["quality"]["degenerate"], "self_intersections": r["self_intersections"]["hits"],
            "max_dihedral_deg": r["dihedral"]["max_dihedral_deg"]}


def _finish(rep: dict, out: Path) -> dict:
    from foundry.core.schema_validator import load_json, validate_against_schema
    errs = list(validate_against_schema(json.loads(json.dumps(rep, default=str)), load_json(REPORT_SCHEMA)))
    rep["report_schema_errors"] = errs
    (out / "run_report.json").write_text(json.dumps(rep, indent=1, default=str) + "\n", encoding="utf-8")
    return rep
