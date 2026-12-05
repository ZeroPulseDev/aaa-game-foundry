"""Resumable workflows: ordered recipe stages with dependencies and a persistent state file.

Workflow JSON: {"workflow": "name", "stages": [{"id": "materials", "recipe": "foundry/production/recipes/x.json" | {...inline},
"depends_on": []}]}. State is written to workspace/runs/<workflow>.state.json after every stage, so an interrupted or
failed run resumes at the first stage that is not done (completed stages are not re-run unless --restart).
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from .discovery import ROOT, RUNS, recipe_run


def _load_recipe(ref):
    if isinstance(ref, dict):
        return ref
    p = Path(ref)
    return json.loads((p if p.is_absolute() else ROOT / p).read_text(encoding="utf-8"))


def state_path(name):
    return RUNS / f"{name}.state.json"


def run(workflow: dict, restart: bool = False, runs_dir: Path | None = None) -> dict:
    name = workflow.get("workflow", "workflow")
    sp = (Path(runs_dir) / f"{name}.state.json") if runs_dir else state_path(name)
    st = {"schema": "aaa-foundry/workflow-state/1", "workflow": name, "stages": {}}
    if sp.is_file() and not restart:
        st = json.loads(sp.read_text(encoding="utf-8"))
    ids = [s["id"] for s in workflow["stages"]]
    for s in workflow["stages"]:
        for d in s.get("depends_on", []):
            if d not in ids or ids.index(d) >= ids.index(s["id"]):
                return {"ok": False, "error": {"code": "E_WORKFLOW", "message": f"stage {s['id']}: dependency {d} unknown or later", "hint": "order stages topologically"}}
    ran = []
    for s in workflow["stages"]:
        rec = st["stages"].get(s["id"], {})
        if rec.get("status") == "done":
            continue
        if any(st["stages"].get(d, {}).get("status") != "done" for d in s.get("depends_on", [])):
            st["stages"][s["id"]] = {"status": "waiting"}
            continue
        rep_path = sp.parent / f"{name}.{s['id']}.report.json"
        rep = recipe_run(_load_recipe(s["recipe"]), rep_path)
        st["stages"][s["id"]] = {"status": "done" if rep["ok"] else "failed", "report": str(rep_path), "time": time.strftime("%Y-%m-%dT%H:%M:%S"),
                                 **({} if rep["ok"] else {"error": rep.get("error") or rep.get("errors")})}
        ran.append(s["id"])
        sp.parent.mkdir(parents=True, exist_ok=True)
        sp.write_text(json.dumps(st, indent=1) + "\n", encoding="utf-8")
        if not rep["ok"]:
            break
    sp.parent.mkdir(parents=True, exist_ok=True)
    sp.write_text(json.dumps(st, indent=1) + "\n", encoding="utf-8")
    done = [k for k, v in st["stages"].items() if v.get("status") == "done"]
    return {"ok": len(done) == len(ids), "ran": ran, "done": done, "pending": [i for i in ids if i not in done], "state": str(sp)}
