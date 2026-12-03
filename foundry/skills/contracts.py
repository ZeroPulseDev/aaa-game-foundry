"""Skill Audit & Production Capability Validator.

Enforces the hard V2 engineering rule:
'Do not count documentation-only skills as completed production capabilities.'
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import py_compile
from typing import Any

from foundry.core.schema_validator import assert_valid_schema, load_json


CONTRACT_SCHEMA_PATH = Path(__file__).resolve().parents[1] / "schemas" / "skill_contract.schema.json"
ROADMAP_PATH = Path(__file__).resolve().with_name("roadmap_36.json")

EXPECTED_V1_SKILLS: tuple[str, ...] = (
    "aaa-game-director",
    "aaa-vfx-foundry",
    "cinematic-atmosphere-and-fx",
    "gameplay-physics-and-audio",
    "parallax-interior-baker",
    "photoreal-kitbash-director",
    "trim-sheet-and-orm-baker",
    "urban-connector-and-dress",
    "world-ground-and-road-architect",
)


def _contract_checklist(repo_root: Path, contract: dict[str, Any], executable_count: int) -> dict[str, bool]:
    """The seven items every production skill must provide (see docs/v2_repository_architecture.md)."""
    def _exists(rel: str | None) -> bool:
        return bool(rel) and (repo_root / str(rel)).is_file()

    tests_ok = False
    listed = contract.get("automated_tests") or []
    if listed:
        tests_ok = True
        for ref in listed:
            path, _, func = str(ref).partition("::")
            fp = repo_root / path
            if not fp.is_file() or (func and f"def {func}(" not in fp.read_text(encoding="utf-8")):
                tests_ok = False
    return {
        "execution_contract": bool(contract.get("execution_contract")),
        "dependency_requirements": bool(contract.get("dependencies")),
        "executable_implementation": executable_count > 0 and all(_exists(e.split(" ")[0]) for e in contract.get("entrypoints", [])) and bool(contract.get("entrypoints")),
        "input_output_schemas": _exists(contract.get("input_schema")) and _exists(contract.get("output_schema")),
        "examples": bool(contract.get("examples")),
        "rejection_criteria": bool(contract.get("rejection_criteria")),
        "automated_tests": tests_ok,
    }


def audit_installed_skills(repo_root: Path) -> dict[str, Any]:
    """Inspect every skill under `skills/` and classify executable vs documentation-only status."""
    skills_root = repo_root.resolve() / "skills"
    roadmap = load_json(ROADMAP_PATH)
    records: list[dict[str, Any]] = []

    for skill_dir in sorted(p for p in skills_root.iterdir() if p.is_dir()):
        skill_md = skill_dir / "SKILL.md"
        contract_json = skill_dir / "contract.json"
        py_files = sorted(
            p for p in skill_dir.rglob("*.py")
            if "__pycache__" not in p.parts
        )
        js_files = sorted(
            p for p in skill_dir.rglob("*.js")
            if "node_modules" not in p.parts
        )
        cpp_files = sorted(
            p for p in skill_dir.rglob("*")
            if p.suffix.lower() in (".cpp", ".h", ".hpp")
        )
        schema_files = sorted(skill_dir.rglob("*.json"))

        syntax_errors: list[str] = []
        for py_file in py_files:
            try:
                py_compile.compile(str(py_file), doraise=True)
            except py_compile.PyCompileError as exc:
                syntax_errors.append(f"{py_file.name}: {exc.msg}")

        executable_count = len(py_files) + len(js_files) + len(cpp_files)
        has_v2_contract = False
        contract_errors: list[str] = []
        payload: dict[str, Any] = {}
        if contract_json.is_file():
            try:
                payload = load_json(contract_json)
                assert_valid_schema(payload, CONTRACT_SCHEMA_PATH)
                has_v2_contract = payload.get("implementation_mode") == "executable_production"
            except Exception as exc:
                contract_errors.append(str(exc))
                payload = {}

        is_doc_only = executable_count == 0
        checklist = _contract_checklist(repo_root.resolve(), payload if has_v2_contract else {}, executable_count)
        production_complete = all(checklist.values()) and not syntax_errors
        records.append({
            "skill_id": skill_dir.name,
            "has_skill_md": skill_md.is_file(),
            "python_files": [str(p.relative_to(repo_root.resolve())).replace("\\", "/") for p in py_files],
            "js_templates": [str(p.relative_to(repo_root.resolve())).replace("\\", "/") for p in js_files],
            "cpp_files": [str(p.relative_to(repo_root.resolve())).replace("\\", "/") for p in cpp_files],
            "json_files": [str(p.relative_to(repo_root.resolve())).replace("\\", "/") for p in schema_files],
            "executable_artifact_count": executable_count,
            "python_syntax_ok": len(syntax_errors) == 0,
            "syntax_errors": syntax_errors,
            "classification": (
                "documentation_only" if is_doc_only
                else "production_complete" if production_complete
                else "executable_contract_incomplete"
            ),
            "v2_contract_verified": has_v2_contract and not is_doc_only and len(syntax_errors) == 0,
            "contract_errors": contract_errors,
            "contract_checklist": checklist,
            "missing_contract_items": [k for k, ok in checklist.items() if not ok],
            # Only skills meeting every contract item count as production capabilities.
            "counted_as_production_capability": production_complete,
        })

    present_ids = {r["skill_id"] for r in records}
    missing_v1 = [s for s in EXPECTED_V1_SKILLS if s not in present_ids]
    executable_skills = [r for r in records if r["counted_as_production_capability"]]
    doc_only_skills = [r for r in records if r["classification"] == "documentation_only"]
    incomplete = [r for r in records if r["classification"] == "executable_contract_incomplete"]

    return {
        "total_skill_directories": len(records),
        "v1_preservation_intact": len(missing_v1) == 0 and all(
            r["has_skill_md"] and r["python_syntax_ok"]
            for r in records if r["skill_id"] in EXPECTED_V1_SKILLS
        ),
        "missing_v1_skills": missing_v1,
        "executable_production_skills_count": len(executable_skills),
        "production_complete_skill_ids": [r["skill_id"] for r in executable_skills],
        "executable_contract_incomplete_skill_ids": [r["skill_id"] for r in incomplete],
        "documentation_only_skills_count": len(doc_only_skills),
        "documentation_only_skill_ids": [r["skill_id"] for r in doc_only_skills],
        "v2_target_skill_count": roadmap["total_target_skills"],
        "skills": records,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=Path("."))
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    report = audit_installed_skills(args.repo_root)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print("[SKILL_AUDIT_OK]", json.dumps({
        "v1_preservation_intact": report["v1_preservation_intact"],
        "installed_dirs": report["total_skill_directories"],
        "production_complete": report["production_complete_skill_ids"],
        "contract_incomplete": report["executable_contract_incomplete_skill_ids"],
        "documentation_only_not_counted": report["documentation_only_skill_ids"],
        "v2_roadmap_total": report["v2_target_skill_count"],
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
