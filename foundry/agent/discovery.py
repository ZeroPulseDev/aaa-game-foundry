"""Progressive capability discovery shared by the CLI (``python -m foundry ...``) and the MCP adapter.

Every function returns JSON-safe, compact data. Agents start small (departments -> one department -> op names ->
one contract) instead of loading the whole registry. Nothing here runs expensive jobs.
"""
from __future__ import annotations

import importlib
import importlib.util
import json
import platform
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HANDOFF = ROOT / "docs/agents/handoff.json"
RUNS = ROOT / "workspace/runs"


def _registry():
    from foundry.modeling import ops  # noqa: F401  (registers every op, including foundry.production)
    from foundry.modeling.registry import LANES, REGISTRY
    return REGISTRY, LANES


def _dept():
    from foundry.production import departments as D
    return D


def _lane_dept():
    D = _dept()
    return {lane: k for k, d in D.DEPARTMENTS.items() for lane in d["lanes"]}


def departments() -> dict:
    D = _dept()
    REG, _ = _registry()
    ld = _lane_dept()
    out = []
    for k, d in D.DEPARTMENTS.items():
        caps = [c for c in D.CAPABILITIES if c["department"] == k and c["kind"] != "infrastructure"]
        out.append({"id": k, "title": d["title"], "ops": sum(1 for s in REG.values() if ld.get(s.lane) == k),
                    "capabilities": {st: sum(1 for c in caps if c["state"] == st) for st in D.STATES}})
    return {"departments": out, "states": list(D.STATES), "tiers": D.TIERS,
            "next": "python -m foundry department <id> | python -m foundry ops --department <id>"}


def department(dept_id: str) -> dict:
    D = _dept()
    if dept_id not in D.DEPARTMENTS:
        return {"error": {"code": "E_UNKNOWN_DEPARTMENT", "message": dept_id, "hint": "valid: " + ", ".join(D.DEPARTMENTS)}}
    d = dict(D.DEPARTMENTS[dept_id])
    caps = [c for c in D.CAPABILITIES if c["department"] == dept_id]
    d["capabilities"] = caps
    d["missing"] = [c["id"] for c in caps if c["state"] == "planned"]
    d["ops"] = [o["name"] for o in ops(department=dept_id)["ops"]]
    return d


def ops(lane: str | None = None, department: str | None = None, query: str | None = None) -> dict:
    REG, LANES = _registry()
    ld = _lane_dept()
    sel = []
    for n in sorted(REG):
        s = REG[n]
        if lane and s.lane != lane:
            continue
        if department and ld.get(s.lane) != department:
            continue
        if query and query.lower() not in (n + " " + s.summary).lower():
            continue
        sel.append({"name": n, "lane": s.lane, "summary": s.summary[:140]})
    return {"count": len(sel), "ops": sel, "next": "python -m foundry op <name>"}


def op_contract(name: str) -> dict:
    REG, _ = _registry()
    if name not in REG:
        close = [n for n in REG if name.split(".")[-1] in n][:8]
        return {"error": {"code": "E_UNKNOWN_OP", "message": name, "hint": f"similar: {close}" if close else "python -m foundry ops --query <word>"}}
    from foundry.modeling.registry import _jsonable
    return json.loads(json.dumps(REG[name].contract(), default=_jsonable))


def capabilities(state: str | None = None, department: str | None = None, kind: str | None = None) -> dict:
    D = _dept()
    cs = [c for c in D.CAPABILITIES if (not state or c["state"] == state) and (not department or c["department"] == department)
          and (not kind or c["kind"] == kind)]
    return {"count": len(cs), "capabilities": cs}


def skills() -> dict:
    from foundry.skills.contracts import audit_installed_skills
    a = audit_installed_skills(ROOT)
    rows = []
    for r in a["skills"]:
        deps = []
        cj = ROOT / "skills" / r["skill_id"] / "contract.json"
        if cj.is_file():
            try:
                c = json.loads(cj.read_text(encoding="utf-8"))
                deps = c.get("dependency_requirements") or c.get("dependencies") or []
            except Exception:  # an unreadable contract is reported by the audit itself
                deps = []
        rows.append({"id": r["skill_id"], "classification": r["classification"], "counted_as_production_capability": r["counted_as_production_capability"],
                     "executables": r["executable_artifact_count"], "dependencies": deps, "missing_contract_items": r["missing_contract_items"]})
    return {"count": len(rows), "production_complete": a["production_complete_skill_ids"], "skills": rows,
            "note": "documentation-only and contract-incomplete skills are not counted as production capabilities"}


def recipes() -> dict:
    out = []
    for p in sorted((ROOT / "foundry/production/recipes").glob("*.json")):
        r = json.loads(p.read_text(encoding="utf-8"))
        out.append({"path": str(p.relative_to(ROOT)).replace("\\", "/"), "recipe": r.get("recipe"), "description": r.get("description", ""),
                    "ops": sorted({s["op"] for s in r.get("steps", [])}), "tier": r.get("tier", 2)})
    return {"count": len(out), "recipes": out}


def _refs(x, out):
    if isinstance(x, str) and x.startswith("$") and not x.startswith("${"):
        out.append(x[1:].split(".")[0])
    elif isinstance(x, dict):
        for v in x.values():
            _refs(v, out)
    elif isinstance(x, list):
        for v in x:
            _refs(v, out)
    return out


def _has_expr(x):
    if isinstance(x, str):
        return x.startswith("$") or x.startswith("=")
    if isinstance(x, dict):
        return any(_has_expr(v) for v in x.values())
    if isinstance(x, list):
        return any(_has_expr(v) for v in x)
    return False


def recipe_validate(recipe: dict) -> dict:
    """Static check without executing: structure, op names, arguments against each contract (literal values are
    range / type checked; references must point to earlier steps)."""
    REG, _ = _registry()
    from foundry.modeling.registry import OpError, _check
    errs = []
    for k in ("recipe", "steps", "outputs"):
        if k not in recipe:
            errs.append({"code": "E_SCHEMA", "message": f"missing '{k}'", "hint": "a recipe needs recipe, steps, outputs"})
    seen = set(recipe.get("context", {}))
    for i, st in enumerate(recipe.get("steps", [])):
        sid, name = st.get("id", f"step{i}"), st.get("op")
        if sid in seen:
            errs.append({"code": "E_SCHEMA", "step": sid, "message": "duplicate step id", "hint": "make step ids unique"})
        if name not in REG:
            errs.append({"code": "E_UNKNOWN_OP", "step": sid, "message": str(name), "hint": "python -m foundry ops --query <word>"})
            seen.add(sid)
            continue
        spec, args = REG[name], st.get("args", {})
        for r in _refs(args, []):
            if r not in seen:
                errs.append({"code": "E_REF", "step": sid, "message": f"${r} is not an earlier step", "hint": "steps run in order"})
        for p, ps in spec.params.items():
            if p in args:
                if not _has_expr(args[p]) and ps.get("type") not in ("mesh", "surface"):
                    try:
                        _check(p, ps, args[p])
                    except OpError as e:
                        errs.append({"code": e.code, "step": sid, "message": e.message, "hint": e.hint})
            elif ps.get("required", "default" not in ps):
                errs.append({"code": "E_PARAM", "step": sid, "message": f"{p}: required", "hint": ps.get("doc", "")})
        for extra in sorted(set(args) - set(spec.params)):
            errs.append({"code": "E_PARAM", "step": sid, "message": f"unknown argument {extra}", "hint": f"valid: {sorted(spec.params)}"})
        seen.add(sid)
    return {"valid": not errs, "steps": len(recipe.get("steps", [])), "errors": errs}


def _compact(v, depth=0):
    """Small structural summary of a result value (no large arrays in agent context)."""
    from foundry.modeling.mesh import PolyMesh
    if isinstance(v, PolyMesh):
        return {"type": "mesh", "vertices": len(v.verts), "faces": len(v.faces)}
    if isinstance(v, dict):
        if depth > 2:
            return {"type": "object", "keys": len(v)}
        return {k: _compact(x, depth + 1) for k, x in list(v.items())[:40]}
    if isinstance(v, (list, tuple)):
        if len(v) > 12 or depth > 2:
            return {"type": "list", "len": len(v)}
        return [_compact(x, depth + 1) for x in v]
    if isinstance(v, (str, int, float, bool)) or v is None:
        return v
    return {"type": type(v).__name__}


def op_run(name: str, args: dict | None = None, full: bool = False) -> dict:
    """Execute one registered operation with JSON arguments; structured errors, compact result unless full."""
    REG, _ = _registry()
    if name not in REG:
        return op_contract(name)
    from foundry.modeling.registry import OpError, _jsonable, call
    t0 = time.time()
    try:
        r = call(name, **(args or {}))
    except OpError as e:
        return {"ok": False, "op": name, "error": e.as_dict()}
    except TypeError as e:
        return {"ok": False, "op": name, "error": {"code": "E_PARAM", "message": str(e)[:300], "hint": f"python -m foundry op {name}"}}
    out = json.loads(json.dumps(r, default=_jsonable))
    text = json.dumps(out)
    big = len(text) > 200_000
    return {"ok": True, "op": name, "seconds": round(time.time() - t0, 3), "result": _compact(out) if (big or not full) else out,
            **({"note": "result compacted (> 200 kB)"} if big and full else {})}


def recipe_with_params(recipe: dict, overrides: dict | None = None) -> dict:
    if overrides is None:
        return recipe
    from foundry.modeling.registry import OpError
    defaults=recipe.get("params",{})
    if not isinstance(overrides,dict) or not overrides.keys()<=defaults.keys():
        raise OpError("E_PARAM","overrides must name declared recipe parameters","inspect the recipe params field")
    return {**recipe,"params":{**defaults,**overrides}}


def recipe_run(recipe: dict, report: str | Path | None = None, overrides: dict | None = None) -> dict:
    from foundry.modeling.registry import OpError
    try:
        recipe=recipe_with_params(recipe,overrides)
    except OpError as exc:
        return {"ok":False,"stage":"parameters","error":exc.as_dict()}
    v = recipe_validate(recipe)
    t0 = time.time()
    if not v["valid"]:
        rep = {"ok": False, "stage": "validate", "errors": v["errors"]}
    else:
        from foundry.modeling.recipe import run
        r = run(recipe)
        rep = {"ok": r["ok"], "recipe": recipe.get("recipe"), "log": r.get("log", []), "seconds": round(time.time() - t0, 3)}
        if r["ok"]:
            rep["outputs"] = _compact(r["outputs"])
        else:
            rep.update(failed_step=r.get("failed_step"), op=r.get("op"), error=r.get("error"))
    rep["schema"] = "aaa-foundry/execution-report/1"
    if report:
        Path(report).parent.mkdir(parents=True, exist_ok=True)
        Path(report).write_text(json.dumps(rep, indent=1, default=str) + "\n", encoding="utf-8")
        rep["report"] = str(report)
    return rep


def summarize(path: str | Path) -> dict:
    """Compact summary of a Foundry JSON report (validation, execution, workflow state)."""
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    out = {"file": str(path), "keys": sorted(d)[:30] if isinstance(d, dict) else None}
    if isinstance(d, dict):
        if "checks" in d:
            out["checks"] = [{"contract": c.get("contract"), "pass": c.get("pass")} for c in d["checks"]]
        for k in ("failed", "ok", "valid", "passed", "errors", "stage", "failed_step", "error", "stages"):
            if k in d:
                v = d[k]
                out[k] = v if len(json.dumps(v, default=str)) < 2000 else {"type": type(v).__name__, "len": len(v)}
    return out


def doctor() -> dict:
    """Fast dependency / hardware capability check (no subprocesses except an optional Blender path lookup)."""
    mods = {}
    for m in ("numpy", "PIL", "psutil", "jsonschema", "pytest"):
        mods[m] = importlib.util.find_spec(m) is not None
    mem = None
    try:
        import psutil
        vm = psutil.virtual_memory()
        mem = {"available_gb": round(vm.available / 2 ** 30, 2), "total_gb": round(vm.total / 2 ** 30, 2)}
    except Exception:  # psutil missing: reported in modules
        pass
    import glob
    import os
    import shutil
    blender = os.environ.get("BLENDER_EXECUTABLE") or shutil.which("blender") or next(
        iter(sorted(glob.glob(r"C:\Program Files\Blender Foundation\Blender *\blender.exe"), reverse=True)), None)
    from foundry.resources import KNOWN_PEAKS_GB
    jobs = {}
    if mem:
        for j, need in KNOWN_PEAKS_GB.items():
            jobs[j] = "can_start" if mem["available_gb"] >= need + 1.5 else f"would_wait (needs {need + 1.5:.1f} GB)"
    return {"python": sys.version.split()[0], "platform": platform.platform(), "modules": mods, "memory": mem,
            "blender": blender, "node": shutil.which("node"), "cmake": shutil.which("cmake"),
            "guarded_jobs": jobs, "paid_services_required": False,
            "full_probe": "python -m foundry probe (slower; GPU, Unreal, C++ toolchains)"}


def handoff_read() -> dict:
    return json.loads(HANDOFF.read_text(encoding="utf-8")) if HANDOFF.is_file() else {"error": {"code": "E_NO_HANDOFF", "message": str(HANDOFF)}}


def handoff_update(agent: str, summary: str, next_steps: list | None = None, blockers: list | None = None, commit: str | None = None) -> dict:
    h = handoff_read() if HANDOFF.is_file() else {"schema": "aaa-foundry/handoff/1", "entries": []}
    h.setdefault("entries", []).append({"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "agent": agent, "summary": summary,
                                        "next_steps": next_steps or [], "blockers": blockers or [], "commit": commit})
    h["current"] = h["entries"][-1]
    HANDOFF.parent.mkdir(parents=True, exist_ok=True)
    HANDOFF.write_text(json.dumps(h, indent=1) + "\n", encoding="utf-8")
    return h["current"]


def check_inventory() -> dict:
    """Consistency of the capability inventory with the repository (used by tests and ``foundry capabilities --check``)."""
    D = _dept()
    REG, _ = _registry()
    problems = []
    from foundry.skills.contracts import audit_installed_skills
    skill_rec = {r["skill_id"]: r for r in audit_installed_skills(ROOT)["skills"]}
    for c in D.CAPABILITIES:
        if c["state"] not in D.STATES:
            problems.append((c["id"], "unknown state"))
        refs = c.get("refs") or {}
        if c["state"] == "planned":
            if any(refs.values()):
                problems.append((c["id"], "planned capability lists implementation refs"))
            continue
        for o in refs.get("ops", []):
            if o not in REG:
                problems.append((c["id"], f"op {o} not registered"))
        for lane in refs.get("lanes", []):
            if not any(s.lane == lane for s in REG.values()):
                problems.append((c["id"], f"no ops in lane {lane}"))
        for m in refs.get("modules", []):
            if importlib.util.find_spec(m) is None:
                problems.append((c["id"], f"module {m} missing"))
        for f in refs.get("files", []):
            if not (ROOT / f).exists():
                problems.append((c["id"], f"file {f} missing"))
        for s in refs.get("skills", []):
            if s not in skill_rec or skill_rec[s]["executable_artifact_count"] == 0:
                problems.append((c["id"], f"skill {s} missing or documentation-only"))
        if not any(refs.values()):
            problems.append((c["id"], "non-planned capability without refs"))
        if c["state"] in ("verified", "accepted"):
            if not c.get("tier") or not c.get("evidence") or not (ROOT / c["evidence"]).exists():
                problems.append((c["id"], "verified without an existing tier evidence file"))
        if c["state"] == "accepted" and not c.get("owner_acceptance"):
            problems.append((c["id"], "accepted without an owner decision"))
        if c["state"] == "blocked" and not c.get("blocker"):
            problems.append((c["id"], "blocked without a blocker"))
    return {"ok": not problems, "problems": problems, "capabilities": len(D.CAPABILITIES)}


def inventory_markdown() -> str:
    """docs/agents/capability_inventory.md, generated from foundry/production/departments.py (do not edit by hand)."""
    D = _dept()
    REG, _ = _registry()
    ld = _lane_dept()
    out = ["# Capability inventory (generated)", "", "Generated by `python -m foundry capabilities --markdown` from `foundry/production/departments.py`. "
           "States: planned / implemented / verified (tier test exists and passes in the suite) / blocked / accepted (owner only). "
           "Infrastructure is listed separately and is not a production system.", ""]
    for k, d in D.DEPARTMENTS.items():
        n_ops = sum(1 for s in REG.values() if ld.get(s.lane) == k)
        out += [f"## {d['title']} (`{k}`)", "", "Responsibilities: " + "; ".join(d["responsibilities"]) + ".", "",
                f"Engines: {', '.join(d['engines'])}. Dependencies: required {', '.join(d['dependencies'].get('required', []))}"
                + (f"; optional {', '.join(d['dependencies']['optional'])}" if d["dependencies"].get("optional") else "") + ".", "",
                f"Boundary: {d['boundaries']}. Validation tiers: {d['validation_tiers']}. Registry ops: {n_ops}. "
                f"Recipes: {', '.join(d['recipes']) or 'none yet'}.", "", "| capability | state | kind | tier | refs | note |", "|---|---|---|---|---|---|"]
        for c in D.CAPABILITIES:
            if c["department"] != k or c["kind"] == "infrastructure":
                continue
            refs = "; ".join(f"{a}: {', '.join(v)}" for a, v in (c.get("refs") or {}).items() if v)
            note = c.get("blocker") or c.get("note", "")
            if c.get("evidence_maturity"):
                note = f"Evidence {c['evidence_maturity']}. {note}"
            out.append(f"| `{c['id']}` | {c['state']} | {c['kind']} | {c.get('tier') or ''} | {refs} | {note} |")
        out.append("")
    out += ["## Infrastructure", "", "| capability | state | tier | refs | note |", "|---|---|---|---|---|"]
    for c in D.CAPABILITIES:
        if c["kind"] == "infrastructure":
            refs = "; ".join(f"{a}: {', '.join(v)}" for a, v in (c.get("refs") or {}).items() if v)
            note = c.get("note", "")
            if c.get("evidence_maturity"):
                note = f"Evidence {c['evidence_maturity']}. {note}"
            out.append(f"| `{c['id']}` | {c['state']} | {c.get('tier') or ''} | {refs} | {note} |")
    return "\n".join(out) + "\n"
