"""Synthetic shut-line fixtures for interface.seam_metrics, built independently of any vehicle.

Two panel edges are set back `inset` from a straight design line (the x axis) inside their own surfaces. On a
crease the original flush (step along A's normal) also contains the set-backs - inset * sin(theta) - which is the
measurement defect seen on the V3 belt and nose seams; the section flush must read 0 for an exact seam and the true
step for a stepped one, on tangent and crease seams alike."""
import math

import numpy as np
import pytest

from foundry.modeling.interface import seam_metrics

INSET, R_EDGE = 0.00355, 0.0018
X = np.linspace(-0.2, 0.2, 81)


def _crease(theta_deg, step=0.0):
    th = math.radians(theta_deg)
    S = np.stack([X, 0 * X, 0 * X], 1)
    ua = np.array([0.0, 1.0, 0.0])                       # A lies at y < 0 in z = 0, its edge faces +y
    w = np.array([0.0, math.cos(th), -math.sin(th)])     # B runs away from the line along w (folded down by theta)
    na, nb = np.array([0.0, 0.0, 1.0]), np.array([0.0, math.sin(th), math.cos(th)])
    EA = S - INSET * ua
    EB = S + INSET * w + step * nb
    return EA, np.tile(na, (len(X), 1)), EB, np.tile(nb, (len(X), 1))


def _cylinder(R=0.10):
    a = INSET / R
    def pt(al):
        return np.stack([X, np.full_like(X, R * math.sin(al)), np.full_like(X, -R + R * math.cos(al))], 1)
    def nr(al):
        return np.tile([0.0, math.sin(al), math.cos(al)], (len(X), 1))
    return pt(-a), nr(-a), pt(a), nr(a)


def _m(fix):
    r = seam_metrics(*fix, R_EDGE, INSET, closed_a=False)
    i = slice(5, -5)  # away from the open ends
    return {k: float(np.median(r[k][i])) for k in ("visible_gap", "flush_normal", "flush_section", "normal_angle_deg")}


@pytest.mark.parametrize("theta", [0.0, 40.0, 90.0])
def test_exact_seam_has_zero_section_flush(theta):
    m = _m(_crease(theta))
    assert m["flush_section"] < 1e-6
    # the original measurement reports the set-backs on a crease (the defect being corrected)
    assert m["flush_normal"] == pytest.approx(INSET * math.sin(math.radians(theta)), abs=1e-6)
    assert m["normal_angle_deg"] == pytest.approx(theta, abs=1e-6)


@pytest.mark.parametrize("theta", [0.0, 40.0, 90.0])
def test_stepped_seam_reads_the_step(theta):
    m = _m(_crease(theta, step=0.0005))
    assert m["flush_section"] == pytest.approx(0.0005, abs=1e-6)


def test_coplanar_gap_and_both_flush_definitions_agree():
    m = _m(_crease(0.0, step=0.0003))
    assert m["visible_gap"] == pytest.approx(2 * INSET - 2 * R_EDGE, abs=1e-5)
    assert m["flush_normal"] == pytest.approx(m["flush_section"], abs=1e-6)


def test_tangent_curved_seam():
    m = _m(_cylinder(0.10))
    assert m["normal_angle_deg"] < 4.1
    assert m["flush_section"] < 1e-5                       # symmetric curvature: no step
    assert m["flush_normal"] == pytest.approx(2 * INSET ** 2 / 0.10, rel=0.02)  # chord sag only


def test_seam_metrics_op_contract():
    from foundry.modeling import ops  # noqa: F401  (registers every op)
    from foundry.modeling.registry import call as run
    EA, NA, EB, NB = _crease(90.0)
    out = run("interface.seam_metrics", edge_a=EA.tolist(), normals_a=NA.tolist(), edge_b=EB.tolist(), normals_b=NB.tolist())
    assert out["flush_section_m"]["p95"] < 1e-6 and out["flush_normal_m"]["median"] == pytest.approx(INSET, abs=1e-6)
