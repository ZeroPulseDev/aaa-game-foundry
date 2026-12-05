"""Agent-facing CLI commands (registered in foundry/__main__.py). Output is compact JSON on stdout."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from . import discovery as D

# test files per validation tier (unlisted files are 'unclassified': run them with --all or by path)
TIER_FILES = {
    1: ["tests/test_production_layer.py", "tests/test_seam_metrics.py", "tests/test_v3_ops.py", "tests/test_phase2b3.py", "tests/test_modeling_core.py"],
    2: ["tests/test_trim_conform.py"],
    3: [],
    4: [],
}


def _emit(obj) -> int:
    print(json.dumps(obj, indent=1, default=str))
    return 1 if isinstance(obj, dict) and ("error" in obj and len(obj) == 1) else 0


def departments() -> int:
    return _emit(D.departments())


def department() -> int:
    a = argparse.ArgumentParser(prog="foundry department").parse_known_args()
    return _emit(D.department(a[1][0] if a[1] else ""))


def ops() -> int:
    ap = argparse.ArgumentParser(prog="foundry ops")
    ap.add_argument("--lane")
    ap.add_argument("--department")
    ap.add_argument("--query")
    a = ap.parse_args()
    return _emit(D.ops(a.lane, a.department, a.query))


def op() -> int:
    ap = argparse.ArgumentParser(prog="foundry op")
    ap.add_argument("name")
    return _emit(D.op_contract(ap.parse_args().name))


def capabilities() -> int:
    ap = argparse.ArgumentParser(prog="foundry capabilities")
    ap.add_argument("--state")
    ap.add_argument("--department")
    ap.add_argument("--kind")
    ap.add_argument("--check", action="store_true", help="verify the inventory against the repository")
    ap.add_argument("--markdown", action="store_true", help="regenerate docs/agents/capability_inventory.md")
    a = ap.parse_args()
    if a.markdown:
        p = D.ROOT / "docs/agents/capability_inventory.md"
        p.write_text(D.inventory_markdown(), encoding="utf-8")
        return _emit({"written": p.relative_to(D.ROOT).as_posix()})
    return _emit(D.check_inventory() if a.check else D.capabilities(a.state, a.department, a.kind))


def skills() -> int:
    return _emit(D.skills())


def recipes() -> int:
    return _emit(D.recipes())


def recipe() -> int:
    ap = argparse.ArgumentParser(prog="foundry recipe")
    ap.add_argument("action", choices=["validate", "run"])
    ap.add_argument("path")
    ap.add_argument("--report", help="write the execution report here (default workspace/runs/<recipe>.report.json)")
    a = ap.parse_args()
    r = json.loads(Path(a.path).read_text(encoding="utf-8"))
    if a.action == "validate":
        return _emit(D.recipe_validate(r))
    rep = D.recipe_run(r, a.report or D.RUNS / f"{r.get('recipe', 'recipe')}.report.json")
    _emit(rep)
    return 0 if rep["ok"] else 1


def plan() -> int:
    from . import planner
    ap = argparse.ArgumentParser(prog="foundry plan")
    ap.add_argument("brief")
    ap.add_argument("--quality", choices=["prototype", "production"], default="prototype")
    ap.add_argument("--compact", action="store_true", help="only order, readiness and missing capabilities")
    a = ap.parse_args()
    p = planner.plan(a.brief, a.quality)
    if a.compact and "nodes" in p:
        p = {k: p[k] for k in ("quality", "order", "executable", "missing", "placeholder_policy")} | {
            "ready": [n["node"] for n in p["nodes"] if n["ready"]]}
    return _emit(p)


def workflow() -> int:
    from . import workflow as W
    ap = argparse.ArgumentParser(prog="foundry workflow")
    ap.add_argument("action", choices=["run", "resume", "status"])
    ap.add_argument("path")
    ap.add_argument("--restart", action="store_true")
    a = ap.parse_args()
    wf = json.loads(Path(a.path).read_text(encoding="utf-8"))
    if a.action == "status":
        sp = W.state_path(wf.get("workflow", "workflow"))
        return _emit(json.loads(sp.read_text(encoding="utf-8")) if sp.is_file() else {"workflow": wf.get("workflow"), "stages": {}, "note": "not started"})
    r = W.run(wf, restart=a.restart)
    _emit(r)
    return 0 if r["ok"] else 1


def summary() -> int:
    ap = argparse.ArgumentParser(prog="foundry summary")
    ap.add_argument("path")
    return _emit(D.summarize(ap.parse_args().path))


def doctor() -> int:
    return _emit(D.doctor())


def handoff() -> int:
    ap = argparse.ArgumentParser(prog="foundry handoff")
    ap.add_argument("action", choices=["show", "update"], nargs="?", default="show")
    ap.add_argument("--agent")
    ap.add_argument("--summary")
    ap.add_argument("--next", action="append", default=[])
    ap.add_argument("--blocker", action="append", default=[])
    ap.add_argument("--commit")
    a = ap.parse_args()
    if a.action == "show":
        h = D.handoff_read()
        return _emit(h.get("current", h))
    if not (a.agent and a.summary):
        return _emit({"error": {"code": "E_PARAM", "message": "--agent and --summary are required", "hint": "foundry handoff update --agent codex --summary '...'"}})
    return _emit(D.handoff_update(a.agent, a.summary, a.next, a.blocker, a.commit))


def mcp() -> int:
    from .mcp_server import serve
    return serve()


def test() -> int:
    ap = argparse.ArgumentParser(prog="foundry test")
    ap.add_argument("--tier", type=int, choices=[1, 2, 3, 4], default=1)
    ap.add_argument("--all", action="store_true", help="the complete suite (run once at checkpoints, under the resource guard)")
    a = ap.parse_args()
    if a.all:
        from foundry.resources import KNOWN_PEAKS_GB, guard
        g = guard("full test suite", KNOWN_PEAKS_GB["full_test_suite"], wait_s=600)
        if not g["ok"]:
            return _emit({"blocked": True, "reason": g["reason"]})
        files = ["tests"]
    else:
        files = [f for t in range(1, a.tier + 1) for f in TIER_FILES[t]]
        if not files:
            return _emit({"tier": a.tier, "note": "no test files registered for this tier yet (deferred validation is not a pass)"})
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", *files], cwd=D.ROOT, capture_output=True, text=True)
    tail = (r.stdout or "").strip().splitlines()[-1:] or [""]
    _emit({"tier": "all" if a.all else a.tier, "files": files, "returncode": r.returncode, "result": tail[0],
           "failures": [l for l in (r.stdout or "").splitlines() if l.startswith("FAILED")][:30]})
    return r.returncode


COMMANDS = {"departments": departments, "department": department, "ops": ops, "op": op, "capabilities": capabilities, "skills": skills,
            "recipes": recipes, "recipe": recipe, "plan": plan, "workflow": workflow, "summary": summary, "doctor": doctor, "handoff": handoff,
            "mcp": mcp, "test": test}
