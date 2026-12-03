"""AAA Game Foundry V2 Weighted Quality Scoring & Independent Review Gate.

Weights:
- Visual realism:         25%
- Reference fidelity:     20%
- Gameplay functionality: 20%
- Geometry and topology:  15%
- Runtime performance:    10%
- Build reproducibility:  10%

Acceptance criteria:
- Overall weighted score >= 85.0 / 100.0
- Individual scores >= 80.0 in: visual_realism, reference_fidelity, gameplay_functionality
- Zero automatic failure triggers (broken build, fake gameplay, invalid critical assets,
  unreproducible result)
- Subjective visual realism & reference fidelity scores MUST include verified independent
  review (`independent_review.verified == True` with `reviewer_id != implementing_agent_id`)
  before `accepted` can be True.
"""

from __future__ import annotations

from typing import Any


WEIGHTS: dict[str, float] = {
    "visual_realism": 0.25,
    "reference_fidelity": 0.20,
    "gameplay_functionality": 0.20,
    "geometry_and_topology": 0.15,
    "runtime_performance": 0.10,
    "build_reproducibility": 0.10,
}

OVERALL_MIN_SCORE = 85.0
INDIVIDUAL_FLOORS: dict[str, float] = {
    "visual_realism": 80.0,
    "reference_fidelity": 80.0,
    "gameplay_functionality": 80.0,
}


def compute_weighted_acceptance(
    *,
    category_scores: dict[str, float],
    build_succeeded: bool,
    fake_gameplay_detected: bool,
    invalid_critical_assets: bool,
    reproducible: bool,
    implementing_agent_id: str,
    independent_review: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute weighted V2 score, automatic-failure triggers, and acceptance verdict."""
    missing = [k for k in WEIGHTS if k not in category_scores]
    if missing:
        raise ValueError(f"Missing required scoring categories: {missing}")

    # A category may be None when it has not been measured. Unmeasured categories are never
    # filled in with estimates: they block acceptance and are reported as such.
    unmeasured = [k for k in WEIGHTS if category_scores[k] is None]
    clamped: dict[str, float | None] = {
        key: (None if category_scores[key] is None
              else round(max(0.0, min(100.0, float(category_scores[key]))), 2))
        for key in WEIGHTS
    }

    # Blend independent reviewer visual scores when provided so implementing agents
    # cannot inflate subjective visual scores unilaterally.
    review = independent_review or {
        "verified": False,
        "reviewer_id": None,
        "visual_realism_score": None,
        "reference_fidelity_score": None,
        "notes": "No independent review supplied.",
    }
    reviewer_id = review.get("reviewer_id")
    distinct_reviewer = bool(
        review.get("verified")
        and reviewer_id
        and str(reviewer_id).strip() != str(implementing_agent_id).strip()
    )

    effective_scores = dict(clamped)
    if distinct_reviewer:
        # Visual realism is subjective: the independent reviewer's score replaces any objective proxy.
        if isinstance(review.get("visual_realism_score"), (int, float)):
            ind_vis = max(0.0, min(100.0, float(review["visual_realism_score"])))
            proxy = clamped["visual_realism"]
            effective_scores["visual_realism"] = round(ind_vis if proxy is None else min(ind_vis, 0.65 * ind_vis + 0.35 * proxy), 2)
        # Reference fidelity: a reviewer can lower the measured QA score but never raise it.
        if isinstance(review.get("reference_fidelity_score"), (int, float)):
            ind_ref = max(0.0, min(100.0, float(review["reference_fidelity_score"])))
            proxy = clamped["reference_fidelity"]
            effective_scores["reference_fidelity"] = round(ind_ref if proxy is None else min(ind_ref, proxy), 2)

    still_unmeasured = [k for k in WEIGHTS if effective_scores[k] is None]
    measured_weight = sum(w for k, w in WEIGHTS.items() if effective_scores[k] is not None)
    weighted_total: float | None = (
        None if still_unmeasured else round(sum(effective_scores[k] * w for k, w in WEIGHTS.items()), 2)
    )
    # Upper bound if every unmeasured category scored 100; used only to show a result cannot pass.
    best_case_total = round(
        sum((100.0 if effective_scores[k] is None else effective_scores[k]) * w for k, w in WEIGHTS.items()), 2
    )

    auto_fail_reasons: list[str] = []
    if not build_succeeded:
        auto_fail_reasons.append("broken_build")
    if fake_gameplay_detected:
        auto_fail_reasons.append("fake_gameplay_implementation")
    if invalid_critical_assets:
        auto_fail_reasons.append("invalid_critical_assets")
    if not reproducible:
        auto_fail_reasons.append("unreproducible_result")

    threshold_failures: list[str] = []
    if best_case_total < OVERALL_MIN_SCORE:
        label = "overall_score" if weighted_total is not None else "best_case_overall_score"
        threshold_failures.append(f"{label} {best_case_total:.2f} < {OVERALL_MIN_SCORE:.1f}")
    for cat, floor in INDIVIDUAL_FLOORS.items():
        if effective_scores[cat] is not None and effective_scores[cat] < floor:
            threshold_failures.append(f"{cat} {effective_scores[cat]:.2f} < {floor:.1f}")

    review_gate_failures: list[str] = []
    if not distinct_reviewer:
        review_gate_failures.append("missing_independent_visual_review")

    auto_fail = len(auto_fail_reasons) > 0
    numeric_pass = (not auto_fail) and (len(threshold_failures) == 0)
    accepted = numeric_pass and distinct_reviewer and not still_unmeasured

    if auto_fail:
        verdict = "REJECTED_AUTOMATIC_FAILURE"
    elif not numeric_pass:
        verdict = "REJECTED_BELOW_QUALITY_BAR"
    elif still_unmeasured:
        verdict = "INCOMPLETE_UNMEASURED_CATEGORIES"
    elif not distinct_reviewer:
        verdict = "PENDING_INDEPENDENT_REVIEW"
    else:
        verdict = "ACCEPTED"

    return {
        "weights": WEIGHTS,
        "raw_objective_scores": clamped,
        "effective_scores": effective_scores,
        "weighted_total": weighted_total,
        "best_case_weighted_total": best_case_total,
        "unmeasured_categories": still_unmeasured,
        "measured_weight_fraction": round(measured_weight, 2),
        "overall_minimum_required": OVERALL_MIN_SCORE,
        "individual_minimums_required": INDIVIDUAL_FLOORS,
        "auto_fail": auto_fail,
        "auto_fail_reasons": auto_fail_reasons,
        "threshold_failures": threshold_failures,
        "review_gate_failures": review_gate_failures,
        "independent_review": {
            "verified_distinct_reviewer": distinct_reviewer,
            "reviewer_id": reviewer_id,
            "visual_realism_score": review.get("visual_realism_score"),
            "reference_fidelity_score": review.get("reference_fidelity_score"),
            "notes": review.get("notes", ""),
        },
        "accepted": accepted,
        "verdict": verdict,
    }
