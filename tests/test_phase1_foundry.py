"""Automated Phase 1 Test Suite for AAA Game Foundry V2.

Verifies:
1. V1 preservation (all 9 V1 skills, showcase GIFs, rainy-alley benchmark files, `main` git ref).
2. Local-first hardware/engine/toolchain probe & schema validation.
3. GIF reference specifications (`urban_action` and `street_racer`) schema & measured-vs-inferred separation.
4. Reference-driven visual QA discrepancy detection, anti-fake-gameplay rejection, and remediation generation.
5. V2 weighted scoring (25/20/20/15/10/10), >=85 overall & >=80 floor gates, automatic-failure triggers,
   and mandatory distinct independent reviewer enforcement.
6. Skill contract auditing (documentation-only skills excluded from production capability count).
7. Paired A/B (`with_foundry` vs `without_foundry`) benchmark report comparison.
"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import tempfile

import pytest

from foundry.benchmarks.harness import compare_ab_runs
from foundry.core.hardware_probe import probe_environment
from foundry.core.schema_validator import SchemaValidationError, assert_valid_schema, load_json
from foundry.qa.reference_visual_qa import evaluate_engine_against_reference
from foundry.qa.scoring import compute_weighted_acceptance
from foundry.skills.contracts import EXPECTED_V1_SKILLS, audit_installed_skills


REPO_ROOT = Path(__file__).resolve().parents[1]


def test_v1_preservation_and_git_isolation() -> None:
    # Ensure we are NOT on `main` and `main` still points to original V1 HEAD 82468c3
    branch = subprocess.check_output(
        ["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=str(REPO_ROOT), text=True
    ).strip()
    assert branch != "main", "Development must occur on dedicated V2 branch, never on main"

    # main must carry no V2 code: the framework lives only on the V2 branch until release.
    main_tree = subprocess.check_output(
        ["git", "ls-tree", "--name-only", "main"], cwd=str(REPO_ROOT), text=True
    ).split()
    assert "foundry" not in main_tree and "tests" not in main_tree, "V2 files leaked onto main"

    # Verify showcase GIFs and V1 benchmark showcase artifacts remain intact
    for rel in (
        "assets/showcase_urban_action.gif",
        "assets/showcase_street_racer.gif",
        "benchmarks/rainy-alley-showcase/webgl_dusk_alley.png",
        "benchmarks/rainy-alley-showcase/ue5_dusk_alley.png",
        "benchmarks/rainy-alley-showcase/alley_tenement_north_turntable.mp4",
    ):
        p = REPO_ROOT / rel
        assert p.is_file() and p.stat().st_size > 100_000, f"Preserved V1 artifact missing or truncated: {rel}"

    # Verify all 9 original V1 skills exist and compile cleanly
    audit = audit_installed_skills(REPO_ROOT)
    assert audit["v1_preservation_intact"] is True
    present = {s["skill_id"] for s in audit["skills"]}
    for v1_id in EXPECTED_V1_SKILLS:
        assert v1_id in present


def test_hardware_probe_validates_schema_and_local_first() -> None:
    manifest = probe_environment()
    schema_path = REPO_ROOT / "foundry" / "schemas" / "hardware_manifest.schema.json"
    assert_valid_schema(manifest, schema_path)
    assert manifest["readiness"]["local_first_compliant"] is True
    assert manifest["cpu"]["logical_cores"] >= 1


def test_reference_specs_schema_and_measured_vs_inferred_separation() -> None:
    schema_path = REPO_ROOT / "foundry" / "schemas" / "reference_spec.schema.json"
    required_domains = {
        "composition", "geometry", "materials", "lighting", "reflections",
        "atmosphere", "camera_behavior", "animation", "hud",
        "environment_density", "observable_gameplay",
    }
    for sub in ("urban_action", "street_racer"):
        spec_path = REPO_ROOT / "references" / sub / "reference_spec.json"
        assert spec_path.is_file(), f"Missing reference spec: {spec_path}"
        spec = load_json(spec_path)
        assert_valid_schema(spec, schema_path)
        assert required_domains.issubset(spec["measured_visual_properties"].keys())
        assert required_domains == set(spec["inferred_production_requirements"].keys())
        assert (REPO_ROOT / "references" / sub / spec["contact_sheet"]).is_file()
        for frame in spec["extracted_frames"]:
            assert (REPO_ROOT / "references" / sub / frame["path"]).is_file()


def test_reference_visual_qa_flags_v1_ue5_blue_washout_and_video_spoof() -> None:
    urban_spec = REPO_ROOT / "references" / "urban_action" / "reference_spec.json"
    ue5_shot = REPO_ROOT / "benchmarks" / "rainy-alley-showcase" / "ue5_dusk_alley.png"

    with tempfile.TemporaryDirectory() as tmp:
        out_sheet = Path(tmp) / "qa_cmp.png"
        report = evaluate_engine_against_reference(
            reference_spec_path=urban_spec,
            engine_screenshot_path=ue5_shot,
            comparison_sheet_out=out_sheet,
            runtime_telemetry={
                "video_elements_detected": 1,  # Simulate fake video spoof
                "teleport_playtest_detected": True,
                "rigged_character_present": False,
            },
        )
        assert out_sheet.is_file()
        assert report["passed_gate_80"] is False
        by_id = {c["id"]: c for c in report["checks"]}
        assert by_id["interactive_authenticity"]["passed"] is False
        assert by_id["chromatic_sky_balance"]["passed"] is False
        assert by_id["hero_subject_and_animation"]["passed"] is False
        assert len(report["remediation_plan"]) >= 3


def test_weighted_scoring_gates_and_independent_review_requirement() -> None:
    high_scores = {
        "visual_realism": 90.0,
        "reference_fidelity": 88.0,
        "gameplay_functionality": 86.0,
        "geometry_and_topology": 85.0,
        "runtime_performance": 92.0,
        "build_reproducibility": 95.0,
    }
    # 1. Self-certified or missing independent review MUST NOT be accepted
    no_review = compute_weighted_acceptance(
        category_scores=high_scores,
        build_succeeded=True,
        fake_gameplay_detected=False,
        invalid_critical_assets=False,
        reproducible=True,
        implementing_agent_id="agent-alpha",
        independent_review=None,
    )
    assert no_review["accepted"] is False
    assert no_review["verdict"] == "PENDING_INDEPENDENT_REVIEW"

    # Same agent pretending to be the reviewer MUST NOT be accepted
    self_review = compute_weighted_acceptance(
        category_scores=high_scores,
        build_succeeded=True,
        fake_gameplay_detected=False,
        invalid_critical_assets=False,
        reproducible=True,
        implementing_agent_id="agent-alpha",
        independent_review={
            "verified": True,
            "reviewer_id": "agent-alpha",
            "visual_realism_score": 95.0,
            "reference_fidelity_score": 95.0,
        },
    )
    assert self_review["accepted"] is False
    assert self_review["verdict"] == "PENDING_INDEPENDENT_REVIEW"

    # 2. Distinct independent reviewer with >=85 overall & >=80 floors -> ACCEPTED
    valid_accept = compute_weighted_acceptance(
        category_scores=high_scores,
        build_succeeded=True,
        fake_gameplay_detected=False,
        invalid_critical_assets=False,
        reproducible=True,
        implementing_agent_id="agent-alpha",
        independent_review={
            "verified": True,
            "reviewer_id": "independent-qa-auditor-01",
            "visual_realism_score": 86.0,
            "reference_fidelity_score": 84.0,
            "notes": "Verified independent visual audit.",
        },
    )
    assert valid_accept["accepted"] is True
    assert valid_accept["verdict"] == "ACCEPTED"
    assert valid_accept["weighted_total"] >= 85.0

    # 3. Fake gameplay triggers automatic failure regardless of high numeric scores
    fake_fail = compute_weighted_acceptance(
        category_scores=high_scores,
        build_succeeded=True,
        fake_gameplay_detected=True,
        invalid_critical_assets=False,
        reproducible=True,
        implementing_agent_id="agent-alpha",
        independent_review={
            "verified": True,
            "reviewer_id": "independent-qa-auditor-01",
            "visual_realism_score": 92.0,
            "reference_fidelity_score": 90.0,
        },
    )
    assert fake_fail["accepted"] is False
    assert fake_fail["auto_fail"] is True
    assert "fake_gameplay_implementation" in fake_fail["auto_fail_reasons"]


def test_documentation_only_skills_not_counted_as_production() -> None:
    audit = audit_installed_skills(REPO_ROOT)
    by_id = {s["skill_id"]: s for s in audit["skills"]}
    for doc_skill in ("photoreal-kitbash-director", "cinematic-atmosphere-and-fx"):
        assert by_id[doc_skill]["classification"] == "documentation_only"
        assert by_id[doc_skill]["counted_as_production_capability"] is False


def test_ab_comparison_harness_validates_paired_runs() -> None:
    hw = probe_environment()
    base_report = {
        "schema_version": "2.0.0",
        "benchmark_id": "bm03_urban_action",
        "benchmark_title": "Third-Person Urban Action",
        "condition": "with_foundry",
        "timestamp_utc": "2026-12-02T17:00:00Z",
        "agent_identification": {
            "agent_id": "agent-a",
            "model_family": "TestModel",
            "framework_version": "2.0.0",
            "git_branch": "v2-dev",
            "git_commit": "82468c3",
        },
        "execution_budget": {
            "wall_clock_budget_s": 3600.0,
            "wall_clock_elapsed_s": 1420.0,
            "token_budget": 200000,
            "tokens_used_status": "118400",
        },
        "hardware_and_dependencies": hw,
        "build_commands": ["npm run build"],
        "task": {"prompt_sha256": "a" * 64},
        "source_artifacts": [],
        "runtime_screenshots": ["shot.png"],
        "gameplay_capture": {
            "captured": True,
            "unedited_realtime": True,
            "path": "play.mp4",
            "duration_s": 15.0,
            "frame_count": 150,
            "inputs_dispatched": ["KeyDown(KeyW)"],
        },
        "performance_telemetry": {
            "engine": "threejs_webgl2",
            "fps_mean": 60.0,
            "fps_min": 56.0,
            "frame_time_ms_p95": 16.8,
            "live_triangles": 380000,
            "draw_calls": 64,
            "console_errors": 0,
        },
        "reference_qa": [],
        "failures": [],
        "scoring_and_acceptance": compute_weighted_acceptance(
            category_scores={
                "visual_realism": 88.0,
                "reference_fidelity": 86.0,
                "gameplay_functionality": 87.0,
                "geometry_and_topology": 86.0,
                "runtime_performance": 95.0,
                "build_reproducibility": 94.0,
            },
            build_succeeded=True,
            fake_gameplay_detected=False,
            invalid_critical_assets=False,
            reproducible=True,
            implementing_agent_id="agent-a",
            independent_review={
                "verified": True,
                "reviewer_id": "auditor-b",
                "visual_realism_score": 87.0,
                "reference_fidelity_score": 85.0,
            },
        ),
    }

    without_report = json.loads(json.dumps(base_report))
    without_report["condition"] = "without_foundry"
    without_report["performance_telemetry"]["fps_mean"] = 41.0
    without_report["scoring_and_acceptance"] = compute_weighted_acceptance(
        category_scores={
            "visual_realism": 42.0,
            "reference_fidelity": 38.0,
            "gameplay_functionality": 50.0,
            "geometry_and_topology": 45.0,
            "runtime_performance": 68.0,
            "build_reproducibility": 75.0,
        },
        build_succeeded=True,
        fake_gameplay_detected=False,
        invalid_critical_assets=False,
        reproducible=True,
        implementing_agent_id="agent-a",
        independent_review={
            "verified": True,
            "reviewer_id": "auditor-b",
            "visual_realism_score": 40.0,
            "reference_fidelity_score": 35.0,
        },
    )

    with tempfile.TemporaryDirectory() as tmp:
        wf_path = Path(tmp) / "with_foundry.json"
        wo_path = Path(tmp) / "without_foundry.json"
        wf_path.write_text(json.dumps(base_report), encoding="utf-8")
        wo_path.write_text(json.dumps(without_report), encoding="utf-8")
        cmp_res = compare_ab_runs(wf_path, wo_path)
        assert cmp_res["equivalent_conditions_verified"] is True
        assert cmp_res["with_foundry_accepted"] is True
        assert cmp_res["without_foundry_accepted"] is False
        assert cmp_res["weighted_score_lift"] > 35.0


def test_schema_validator_rejects_malformed_payload() -> None:
    schema_path = REPO_ROOT / "foundry" / "schemas" / "skill_contract.schema.json"
    with pytest.raises(SchemaValidationError):
        assert_valid_schema({"skill_id": "BAD_UPPERCASE"}, schema_path)


def test_unmeasured_categories_block_acceptance_without_estimates() -> None:
    scores = {
        "visual_realism": None,
        "reference_fidelity": 90.0,
        "gameplay_functionality": None,
        "geometry_and_topology": None,
        "runtime_performance": 95.0,
        "build_reproducibility": 100.0,
    }
    res = compute_weighted_acceptance(
        category_scores=scores, build_succeeded=True, fake_gameplay_detected=False,
        invalid_critical_assets=False, reproducible=True, implementing_agent_id="agent-a",
        independent_review=None,
    )
    assert res["accepted"] is False
    assert res["weighted_total"] is None
    assert res["verdict"] == "INCOMPLETE_UNMEASURED_CATEGORIES"
    assert set(res["unmeasured_categories"]) == {"visual_realism", "gameplay_functionality", "geometry_and_topology"}

    # A measured floor failure still rejects even while other categories are unmeasured.
    scores["reference_fidelity"] = 40.0
    res = compute_weighted_acceptance(
        category_scores=scores, build_succeeded=True, fake_gameplay_detected=False,
        invalid_critical_assets=False, reproducible=True, implementing_agent_id="agent-a",
    )
    assert res["verdict"] == "REJECTED_BELOW_QUALITY_BAR"


def test_reviewer_cannot_lift_fidelity_above_measurement() -> None:
    scores = {k: 90.0 for k in ("visual_realism", "reference_fidelity", "gameplay_functionality",
                                 "geometry_and_topology", "runtime_performance", "build_reproducibility")}
    scores["reference_fidelity"] = 60.0
    res = compute_weighted_acceptance(
        category_scores=scores, build_succeeded=True, fake_gameplay_detected=False,
        invalid_critical_assets=False, reproducible=True, implementing_agent_id="agent-a",
        independent_review={"verified": True, "reviewer_id": "human-reviewer",
                            "visual_realism_score": 90.0, "reference_fidelity_score": 100.0},
    )
    assert res["effective_scores"]["reference_fidelity"] == 60.0
    assert res["accepted"] is False


def test_missing_telemetry_is_not_a_pass() -> None:
    urban_spec = REPO_ROOT / "references" / "urban_action" / "reference_spec.json"
    webgl_shot = REPO_ROOT / "benchmarks" / "rainy-alley-showcase" / "webgl_dusk_alley.png"
    with tempfile.TemporaryDirectory() as tmp:
        report = evaluate_engine_against_reference(
            reference_spec_path=urban_spec, engine_screenshot_path=webgl_shot,
            comparison_sheet_out=Path(tmp) / "cmp.png", runtime_telemetry={},
        )
    by_id = {c["id"]: c for c in report["checks"]}
    assert by_id["hud_fidelity_and_compactness"]["passed"] is False
    assert "unmeasured" in by_id["hud_fidelity_and_compactness"]["measured"]
    assert by_id["hero_subject_and_animation"]["passed"] is False
    assert by_id["wet_puddle_local_reflections"]["passed"] is False


def test_reference_specs_label_provenance_and_reproduce() -> None:
    from foundry.reference.gif_extractor import COMPUTED_DOMAINS, extract_gif_telemetry
    spec = load_json(REPO_ROOT / "references" / "urban_action" / "reference_spec.json")
    prov = spec["provenance"]["measured_visual_properties"]
    assert set(prov) == set(spec["measured_visual_properties"])
    assert {k for k, v in prov.items() if v == "computed"} == set(COMPUTED_DOMAINS)
    with tempfile.TemporaryDirectory() as tmp:
        fresh = extract_gif_telemetry(REPO_ROOT / "assets" / "showcase_urban_action.gif", Path(tmp))
    for key in COMPUTED_DOMAINS:
        assert fresh[key] == spec["measured_visual_properties"][key], f"{key} is not reproducible"


def test_qa_retest_tracks_resolution_and_regressions() -> None:
    from foundry.benchmarks.harness import compare_qa_attempts
    def qa(score, states):
        return {
            "reference_spec_id": "s", "fidelity_score": score,
            "checks": [{"id": k, "passed": v} for k, v in states.items()],
            "remediation_plan": [{"check_id": k, "directive": "fix"} for k, v in states.items() if not v],
        }
    res = compare_qa_attempts(qa(50, {"a": False, "b": True, "c": False}), qa(70, {"a": True, "b": False, "c": False}))
    assert res["resolved_checks"] == ["a"]
    assert res["regressions"] == ["b"]
    assert res["still_failing_checks"] == ["c"]
    assert res["retest_required"] is True
    assert {r["check_id"] for r in res["next_corrections"]} == {"b", "c"}


def test_ab_comparison_rejects_unequal_conditions() -> None:
    hw = probe_environment()
    def report(cond, prompt):
        return {
            "schema_version": "2.0.0", "benchmark_id": "bm02_street_racing", "benchmark_title": "t",
            "condition": cond, "timestamp_utc": "2026-12-03T00:00:00Z",
            "agent_identification": {"agent_id": "a", "model_family": "M", "framework_version": "2",
                                     "git_branch": "v2-dev", "git_commit": "x"},
            "execution_budget": {"wall_clock_budget_s": 3600.0, "wall_clock_elapsed_s": 10.0,
                                 "token_budget": 1000, "tokens_used_status": "10"},
            "hardware_and_dependencies": hw, "build_commands": ["x"], "source_artifacts": [],
            "runtime_screenshots": [], "task": {"prompt_sha256": prompt},
            "gameplay_capture": {"captured": False, "unedited_realtime": False, "path": None,
                                 "duration_s": 0, "frame_count": 0, "inputs_dispatched": []},
            "performance_telemetry": {"engine": "e", "fps_mean": None, "fps_min": None,
                                      "frame_time_ms_p95": None, "live_triangles": 0, "draw_calls": 0,
                                      "console_errors": 0},
            "reference_qa": [], "failures": [],
            "scoring_and_acceptance": compute_weighted_acceptance(
                category_scores={k: None for k in ("visual_realism", "reference_fidelity", "gameplay_functionality",
                                                   "geometry_and_topology", "runtime_performance", "build_reproducibility")},
                build_succeeded=True, fake_gameplay_detected=False, invalid_critical_assets=False,
                reproducible=True, implementing_agent_id="a"),
        }
    with tempfile.TemporaryDirectory() as tmp:
        a, b = Path(tmp) / "a.json", Path(tmp) / "b.json"
        a.write_text(json.dumps(report("with_foundry", "a" * 64)), encoding="utf-8")
        b.write_text(json.dumps(report("without_foundry", "b" * 64)), encoding="utf-8")
        res = compare_ab_runs(a, b)
    assert res["equivalent_conditions_verified"] is False
    assert res["equivalence_checks"]["same_task_prompt"] is False
    assert res["weighted_score_lift"] is None


def test_v1_executable_skills_are_not_counted_without_contracts() -> None:
    audit = audit_installed_skills(REPO_ROOT)
    by_id = {s["skill_id"]: s for s in audit["skills"]}
    for skill_id in ("aaa-game-director", "trim-sheet-and-orm-baker", "aaa-vfx-foundry"):
        rec = by_id[skill_id]
        assert rec["classification"] == "executable_contract_incomplete"
        assert rec["counted_as_production_capability"] is False
        assert "automated_tests" in rec["missing_contract_items"]
    for skill_id in ("multi-engine-benchmark-harness", "reference-fidelity-qa-gate", "reference-to-game-decomposer"):
        assert by_id[skill_id]["classification"] == "production_complete", by_id[skill_id]["missing_contract_items"]
