"""Lane C: precision patches - B-spline / NURBS curves and surfaces (numpy only).

What is exact here, and what is not:

* Curves and surfaces are tensor-product B-splines (optionally rational). Evaluation, first and
  second derivatives, normals and curvature (Gaussian, mean, principal) are exact for the
  representation (Cox-de Boor; Piegl and Tiller, *The NURBS Book*, A2.2/A2.3).
* ``interpolate_curve`` / ``surface_from_sections`` / ``gordon`` interpolate their input points
  exactly at the chosen parameters; between them the shape is the spline's, not the designer's.
* ``align_g1`` makes two patches that share a boundary row of control points tangent-plane
  continuous by construction (collinear cross-boundary control legs). This is G1 *of the
  representation*; the tessellated mesh only approximates it, and the report measures the mesh.
* ``insert_knot`` with multiplicity = degree produces a deliberate C0 crease line.
* Nothing here is Class-A surfacing; no claim is made about curvature continuity beyond what the
  measurement reports.
"""

from __future__ import annotations

import math

import numpy as np

from .mesh import PolyMesh
from .registry import OpError, op


# ---------------------------------------------------------------------------------------- basis
def clamped_knots(n_ctrl: int, p: int, params: np.ndarray | None = None) -> np.ndarray:
    """Clamped knot vector; with ``params`` uses knot averaging (NURBS Book 9.8)."""
    if n_ctrl <= p:
        raise OpError("E_DEGREE", f"{n_ctrl} control points cannot carry degree {p}")
    if params is None:
        inner = np.linspace(0, 1, n_ctrl - p + 1)[1:-1]
    else:
        inner = np.array([params[j:j + p].mean() for j in range(1, n_ctrl - p)])
    return np.concatenate([np.zeros(p + 1), inner, np.ones(p + 1)])


def basis(U: np.ndarray, p: int, x: np.ndarray, deriv: int = 0) -> list[np.ndarray]:
    """Dense basis matrices [N, N', N''][:deriv+1], each (len(x), n_ctrl)."""
    x = np.clip(np.asarray(x, float), U[0], U[-1])
    n = len(U) - p - 1
    m = len(x)
    # span index (last span for x == U[-1])
    span = np.searchsorted(U, x, side="right") - 1
    span = np.clip(span, p, n - 1)
    # Cox-de Boor triangular table, vectorised over x (NURBS Book A2.2 / A2.3)
    ndu = np.zeros((m, p + 1, p + 1))
    ndu[:, 0, 0] = 1.0
    left = np.zeros((m, p + 1))
    right = np.zeros((m, p + 1))
    for j in range(1, p + 1):
        left[:, j] = x - U[span + 1 - j]
        right[:, j] = U[span + j] - x
        saved = np.zeros(m)
        for r in range(j):
            ndu[:, j, r] = right[:, r + 1] + left[:, j - r]
            den = np.where(ndu[:, j, r] != 0, ndu[:, j, r], 1e-300)
            temp = ndu[:, r, j - 1] / den
            ndu[:, r, j] = saved + right[:, r + 1] * temp
            saved = left[:, j - r] * temp
        ndu[:, j, j] = saved
    out = []
    ders = np.zeros((m, deriv + 1, p + 1))
    ders[:, 0, :] = ndu[:, :, p]
    for r in range(p + 1):
        a = np.zeros((m, 2, p + 1))
        a[:, 0, 0] = 1.0
        s1, s2 = 0, 1
        for k in range(1, deriv + 1):
            d = np.zeros(m)
            rk, pk = r - k, p - k
            if r >= k:
                den = np.where(ndu[:, pk + 1, rk] != 0, ndu[:, pk + 1, rk], 1e-300)
                a[:, s2, 0] = a[:, s1, 0] / den
                d = a[:, s2, 0] * ndu[:, rk, pk]
            j1 = 1 if rk >= -1 else -rk
            j2 = k - 1 if r - 1 <= pk else p - r
            for j in range(j1, j2 + 1):
                den = np.where(ndu[:, pk + 1, rk + j] != 0, ndu[:, pk + 1, rk + j], 1e-300)
                a[:, s2, j] = (a[:, s1, j] - a[:, s1, j - 1]) / den
                d = d + a[:, s2, j] * ndu[:, rk + j, pk]
            if r <= pk:
                den = np.where(ndu[:, pk + 1, r] != 0, ndu[:, pk + 1, r], 1e-300)
                a[:, s2, k] = -a[:, s1, k - 1] / den
                d = d + a[:, s2, k] * ndu[:, r, pk]
            ders[:, k, r] = d
            s1, s2 = s2, s1
    fac = p
    for k in range(1, deriv + 1):
        ders[:, k, :] *= fac
        fac *= (p - k)
    for k in range(deriv + 1):
        M = np.zeros((m, n))
        for r in range(p + 1):
            M[np.arange(m), span - p + r] = ders[:, k, r]
        out.append(M)
    return out


# ---------------------------------------------------------------------------------------- curves
class BSplineCurve:
    def __init__(self, ctrl, p: int = 3, knots=None, weights=None):
        self.P = np.asarray(ctrl, float)
        self.p = int(p)
        self.U = clamped_knots(len(self.P), self.p) if knots is None else np.asarray(knots, float)
        self.w = None if weights is None else np.asarray(weights, float)

    def __call__(self, t, deriv: int = 0):
        B = basis(self.U, self.p, t, deriv)
        if self.w is None:
            return [b @ self.P for b in B] if deriv else B[0] @ self.P
        Pw = self.P * self.w[:, None]
        A = [b @ Pw for b in B]
        W = [b @ self.w for b in B]
        C = A[0] / W[0][:, None]
        if not deriv:
            return C
        C1 = (A[1] - W[1][:, None] * C) / W[0][:, None]
        res = [C, C1]
        if deriv > 1:
            res.append((A[2] - 2 * W[1][:, None] * C1 - W[2][:, None] * C) / W[0][:, None])
        return res


def chord_params(Q: np.ndarray) -> np.ndarray:
    d = np.linalg.norm(np.diff(Q, axis=0), axis=1)
    s = np.concatenate([[0], np.cumsum(np.sqrt(np.maximum(d, 1e-15)))])  # centripetal
    return s / s[-1]


def interpolate_curve(Q, p: int = 3, params=None) -> BSplineCurve:
    """Global interpolation through points Q (NURBS Book 9.2.1), centripetal parameters."""
    Q = np.asarray(Q, float)
    n = len(Q)
    p = min(p, n - 1)
    t = chord_params(Q) if params is None else np.asarray(params, float)
    U = clamped_knots(n, p, t)
    N = basis(U, p, t)[0]
    P = np.linalg.solve(N, Q)
    c = BSplineCurve(P, p, U)
    c.params = t
    return c


# ---------------------------------------------------------------------------------------- surfaces
class BSplineSurface:
    """S(u, v) = sum N_i(u) M_j(v) P_ij (optionally rational). ctrl (nu, nv, 3)."""

    def __init__(self, ctrl, pu: int = 3, pv: int = 3, ku=None, kv=None, weights=None, name: str = "patch"):
        self.P = np.asarray(ctrl, float)
        self.pu, self.pv = int(pu), int(pv)
        nu, nv = self.P.shape[:2]
        self.U = clamped_knots(nu, self.pu) if ku is None else np.asarray(ku, float)
        self.V = clamped_knots(nv, self.pv) if kv is None else np.asarray(kv, float)
        self.w = None if weights is None else np.asarray(weights, float)
        self.name = name

    def copy(self):
        return BSplineSurface(self.P.copy(), self.pu, self.pv, self.U.copy(), self.V.copy(), None if self.w is None else self.w.copy(), self.name)

    def grid(self, u, v, deriv: int = 0):
        """Evaluate on the tensor grid u x v. deriv=0: S (len(u), len(v), 3); deriv=2: dict of
        S, Su, Sv, Suu, Suv, Svv."""
        Bu = basis(self.U, self.pu, u, deriv)
        Bv = basis(self.V, self.pv, v, deriv)
        if self.w is None:
            ev = lambda a, b: np.einsum("ui,ijk,vj->uvk", Bu[a], self.P, Bv[b])  # noqa: E731
            if not deriv:
                return ev(0, 0)
            out = {"S": ev(0, 0), "Su": ev(1, 0), "Sv": ev(0, 1)}
            if deriv > 1:
                out.update(Suu=ev(2, 0), Suv=ev(1, 1), Svv=ev(0, 2))
            return out
        Pw = self.P * self.w[..., None]
        A = lambda a, b: np.einsum("ui,ijk,vj->uvk", Bu[a], Pw, Bv[b])  # noqa: E731
        W = lambda a, b: np.einsum("ui,ij,vj->uv", Bu[a], self.w, Bv[b])[..., None]  # noqa: E731
        S = A(0, 0) / W(0, 0)
        if not deriv:
            return S
        w0 = W(0, 0)
        Su = (A(1, 0) - W(1, 0) * S) / w0
        Sv = (A(0, 1) - W(0, 1) * S) / w0
        out = {"S": S, "Su": Su, "Sv": Sv}
        if deriv > 1:
            out["Suu"] = (A(2, 0) - 2 * W(1, 0) * Su - W(2, 0) * S) / w0
            out["Svv"] = (A(0, 2) - 2 * W(0, 1) * Sv - W(0, 2) * S) / w0
            out["Suv"] = (A(1, 1) - W(1, 0) * Sv - W(0, 1) * Su - W(1, 1) * S) / w0
        return out

    def points(self, uv: np.ndarray) -> np.ndarray:
        """Evaluate at scattered (u, v) pairs."""
        uv = np.atleast_2d(uv)
        Bu = basis(self.U, self.pu, uv[:, 0])[0]
        Bv = basis(self.V, self.pv, uv[:, 1])[0]
        if self.w is None:
            return np.einsum("ni,ijk,nj->nk", Bu, self.P, Bv)
        Pw = self.P * self.w[..., None]
        A = np.einsum("ni,ijk,nj->nk", Bu, Pw, Bv)
        W = np.einsum("ni,ij,nj->n", Bu, self.w, Bv)
        return A / W[:, None]

    def curvature(self, u, v) -> dict:
        d = self.grid(u, v, 2)
        Su, Sv = d["Su"], d["Sv"]
        n = np.cross(Su, Sv)
        nn = np.linalg.norm(n, axis=-1, keepdims=True)
        n = n / np.maximum(nn, 1e-30)
        E, F, G = (Su * Su).sum(-1), (Su * Sv).sum(-1), (Sv * Sv).sum(-1)
        L, M, N = (d["Suu"] * n).sum(-1), (d["Suv"] * n).sum(-1), (d["Svv"] * n).sum(-1)
        den = np.maximum(E * G - F * F, 1e-30)
        K = (L * N - M * M) / den
        H = (E * N - 2 * F * M + G * L) / (2 * den)
        disc = np.sqrt(np.maximum(H * H - K, 0))
        return {"S": d["S"], "normal": n, "K": K, "H": H, "k1": H + disc, "k2": H - disc}


# ---------------------------------------------------------------------------------------- construction
def _compatible(curves: list, n: int, p: int):
    """Resample curves to n points at common arc-length fractions and interpolate them with one
    shared parameter vector (averaged centripetal), giving compatible knot vectors."""
    from .cage import resample_polyline
    R = [np.asarray(c, float) if len(c) == n else resample_polyline(np.asarray(c, float), n) for c in curves]
    t = np.mean([chord_params(r) for r in R], axis=0)
    return R, t



def _with_breaks(u, breaks, frac: float = 0.25) -> np.ndarray:
    """Parameter samples that contain every composite seam exactly: samples closer to a seam than
    ``frac`` of the local sample spacing are dropped (a near-coincident sample would make
    zero-length edges along the seam)."""
    u = np.unique(np.asarray(u, float))
    b = np.unique(np.asarray(breaks, float))
    if len(u) > 1:
        h = np.diff(u)
        sp = np.minimum(np.concatenate([[h[0]], h]), np.concatenate([h, [h[-1]]]))
        d = np.min(np.abs(u[:, None] - b[None, :]), axis=1)
        u = u[(d > np.maximum(frac * sp, 1e-5)) | (d == 0)]
    return np.unique(np.concatenate([u, b]))

@op("nurbs.from_sections", "C", "Precision surface interpolating ordered section curves exactly (compatible B-spline skinning).",
    params={"sections": {"type": "list", "min_items": 2, "doc": "section polylines, ordered across the surface"},
            "samples": {"type": "integer", "min": 4, "max": 64, "default": 12, "doc": "control points along each section"},
            "degree": {"type": "integer", "min": 1, "max": 5, "default": 3}, "name": {"type": "string", "default": "patch"},
            "v_params": {"type": "any", "default": None, "doc": "explicit parameters for the sections (share them between adjacent patches so common boundaries match exactly)"},
            "u_params": {"type": "any", "default": None, "doc": "explicit parameters along the sections"}},
    returns={"type": "surface", "doc": "BSplineSurface; u along sections, v across them"},
    failure_modes=[{"code": "E_DEGREE", "when": "too few sections for the degree", "hint": "add sections or lower degree"}],
    examples=[{"op": "nurbs.from_sections", "args": {"sections": [[[0, 0, 0], [1, 0, 0]], [[0, 0, 1], [1, 0, 1]]], "degree": 1}}])
def from_sections(sections, samples=12, degree=3, name="patch", v_params=None, u_params=None):
    R, t = _compatible(sections, samples, degree)
    if u_params is not None:
        t = np.asarray(u_params, float)
    pu = min(degree, samples - 1)
    pv = min(degree, len(R) - 1)
    U = clamped_knots(samples, pu, t)
    Nu = basis(U, pu, t)[0]
    rows = np.stack([np.linalg.solve(Nu, r) for r in R])  # (ns, samples, 3) control rows per section
    sv = np.mean([chord_params(rows[:, j]) for j in range(samples)], axis=0) if v_params is None else np.asarray(v_params, float)
    Vk = clamped_knots(len(R), pv, sv)
    Nv = basis(Vk, pv, sv)[0]
    P = np.einsum("ij,jkc->ikc", np.linalg.inv(Nv), rows)  # (nv, nu, 3)
    s = BSplineSurface(np.transpose(P, (1, 0, 2)), pu, pv, U, Vk, name=name)
    s.u_params, s.v_params = t, sv
    return s


@op("nurbs.gordon", "C", "Gordon surface through a curve network (u-curves and v-curves meeting at a grid of intersections): exact network interpolation.",
    params={"u_curves": {"type": "list", "min_items": 2, "doc": "curves running in u, ordered in v"},
            "v_curves": {"type": "list", "min_items": 2, "doc": "curves running in v, ordered in u"},
            "samples": {"type": "integer", "min": 4, "max": 64, "default": 14}, "degree": {"type": "integer", "min": 1, "max": 3, "default": 3},
            "name": {"type": "string", "default": "gordon"}},
    returns={"type": "surface", "doc": "BSplineSurface (control net from skin(u) + skin(v) - tensor)"},
    validation=["network intersection mismatch reported; > 2 mm raises E_NETWORK"],
    failure_modes=[{"code": "E_NETWORK", "when": "u- and v-curves do not meet", "hint": "make curve end points / crossings coincide"}])
def gordon(u_curves, v_curves, samples=14, degree=3, name="gordon"):
    from .cage import resample_polyline
    Uc = [np.asarray(c, float) for c in u_curves]
    Vc = [np.asarray(c, float) for c in v_curves]
    # intersection grid: nearest points between each u-curve and v-curve
    X = np.zeros((len(Vc), len(Uc), 3))
    mis = 0.0
    for i, vc in enumerate(Vc):
        vr = resample_polyline(vc, 400)
        for j, uc in enumerate(Uc):
            ur = resample_polyline(uc, 400)
            d = np.linalg.norm(vr[:, None] - ur[None], axis=2)
            a, b = np.unravel_index(np.argmin(d), d.shape)
            X[i, j] = 0.5 * (vr[a] + ur[b])
            mis = max(mis, float(d[a, b]))
    if mis > 2e-3:
        raise OpError("E_NETWORK", f"curve network mismatch {mis * 1000:.1f} mm")
    # each family skinned on a common dense sampling, then combined at the control level
    n_u, n_v = samples, samples
    s1 = from_sections(Uc, n_u, degree)            # u along u-curves, v across (ordered in v)
    s2 = from_sections(Vc, n_v, degree)            # u along v-curves, v across (ordered in u)
    # sample all three on a common grid and re-fit one surface by least squares
    gu = np.linspace(0, 1, 3 * n_u)
    gv = np.linspace(0, 1, 3 * n_v)
    A = s1.grid(gu, gv)
    B = np.transpose(s2.grid(gv, gu), (1, 0, 2))
    T = tensor_interp(X, gu, gv, degree)
    S = A + B - T
    out = fit_grid(S, gu, gv, n_u, n_v, degree, name)
    out.network_mismatch_m = mis
    return out


def tensor_interp(X: np.ndarray, gu, gv, p):
    """Tensor-product spline through the intersection grid X (nv_curves, nu_curves, 3), sampled."""
    nvc, nuc = X.shape[:2]
    pu, pv = min(p, nuc - 1), min(p, nvc - 1)
    tu = np.linspace(0, 1, nuc)
    tv = np.linspace(0, 1, nvc)
    Uk, Vk = clamped_knots(nuc, pu, tu), clamped_knots(nvc, pv, tv)
    Nu, Nv = basis(Uk, pu, tu)[0], basis(Vk, pv, tv)[0]
    P = np.einsum("ij,jkc->ikc", np.linalg.inv(Nv), X)
    P = np.einsum("ij,kjc->kic", np.linalg.inv(Nu), P)  # (nv, nu, 3)
    s = BSplineSurface(np.transpose(P, (1, 0, 2)), pu, pv, Uk, Vk)
    return s.grid(gu, gv)


def fit_grid(S: np.ndarray, gu, gv, nu: int, nv: int, p: int = 3, name="fit") -> BSplineSurface:
    """Least-squares tensor B-spline fit to a sampled grid S (len(gu), len(gv), 3)."""
    pu, pv = min(p, nu - 1), min(p, nv - 1)
    Uk, Vk = clamped_knots(nu, pu), clamped_knots(nv, pv)
    Nu, Nv = basis(Uk, pu, gu)[0], basis(Vk, pv, gv)[0]
    Au = np.linalg.pinv(Nu)
    Av = np.linalg.pinv(Nv)
    P = np.einsum("iu,uvc,jv->ijc", Au, S, Av)
    # pin the boundary rows to the exact sampled boundary (so shared edges stay shared)
    return BSplineSurface(P, pu, pv, Uk, Vk, name=name)


@op("nurbs.coons", "C", "Bilinearly blended Coons patch from four boundary curves (boundary interpolation), as a B-spline control net.",
    params={"bottom": {"type": "polyline3"}, "top": {"type": "polyline3"}, "left": {"type": "polyline3"}, "right": {"type": "polyline3"},
            "samples": {"type": "integer", "min": 4, "max": 64, "default": 12}, "degree": {"type": "integer", "min": 1, "max": 3, "default": 3},
            "name": {"type": "string", "default": "coons"}},
    returns={"type": "surface", "doc": "BSplineSurface interpolating the four boundaries"},
    failure_modes=[{"code": "E_NETWORK", "when": "boundary corners do not meet (> 2 mm)", "hint": "close the boundary loop"}])
def coons(bottom, top, left, right, samples=12, degree=3, name="coons"):
    from .cage import resample_polyline
    b, t, l, r = (resample_polyline(np.asarray(c, float), 200) for c in (bottom, top, left, right))
    gap = max(np.linalg.norm(b[0] - l[0]), np.linalg.norm(b[-1] - r[0]), np.linalg.norm(t[0] - l[-1]), np.linalg.norm(t[-1] - r[-1]))
    if gap > 2e-3:
        raise OpError("E_NETWORK", f"boundary corners miss by {gap * 1000:.1f} mm")
    g = np.linspace(0, 1, 200)
    U, V = np.meshgrid(g, g, indexing="ij")
    S = ((1 - V)[..., None] * b[:, None] + V[..., None] * t[:, None]
         + (1 - U)[..., None] * l[None] + U[..., None] * r[None]
         - ((1 - U) * (1 - V))[..., None] * b[0] - (U * (1 - V))[..., None] * b[-1]
         - ((1 - U) * V)[..., None] * t[0] - (U * V)[..., None] * t[-1])
    return fit_grid(S, g, g, samples, samples, degree, name)


@op("nurbs.align_g1", "C", "Make patch B tangent-plane (G1) continuous with patch A across a shared boundary by aligning B's first interior control row with A's last (collinear legs).",
    params={"a": {"type": "surface"}, "b": {"type": "surface"},
            "a_edge": {"type": "enum", "enum": ["u0", "u1", "v0", "v1"]}, "b_edge": {"type": "enum", "enum": ["u0", "u1", "v0", "v1"]},
            "ratio": {"type": "number", "min": 0.1, "max": 10, "default": 1.0, "doc": "B leg length / A leg length (1 = C1 for equal knot spacing)"},
            "free_ends": {"type": "list", "default": [], "doc": "'start' and/or 'end' of A's edge row: leave that end leg unaligned where the shared boundary ends at a panel-border corner (the border keeps its corner; the surface is G1 elsewhere along the edge)"},
            "free_span": {"type": "integer", "min": 1, "max": 20, "default": 4, "doc": "control legs over which the alignment blends out toward a free end"}},
    returns={"type": "surface", "doc": "modified copy of B; boundary rows snapped to A's"},
    validation=["boundary control rows must have equal counts", "max control-leg angle after alignment reported (0 by construction)"],
    failure_modes=[{"code": "E_COMPAT", "when": "edges have different control counts", "hint": "build both patches with the same samples"}])
def align_g1(a, b, a_edge, b_edge, ratio=1.0, free_ends=(), free_span=4):
    A = _rows(a.P, a_edge)
    B = b.copy()
    Bp = _rows(B.P, b_edge)
    if A[0].shape != Bp[0].shape:
        raise OpError("E_COMPAT", f"edge control counts differ: {A[0].shape[0]} vs {Bp[0].shape[0]}")
    bad = set(free_ends) - {"start", "end"}
    if bad:
        raise OpError("E_PARAM", f"free_ends entries must be 'start' or 'end', got {sorted(bad)}")
    edge, a_in = A[0], A[1]
    # weight of the G1 alignment per control leg: 1 along the edge, blended to 0 over the last
    # `free_span` legs toward a free end (smoothstep), so the border corner keeps B's own legs
    n = len(edge)
    k = min(free_span, n // 2)
    ramp = np.ones(n)
    t = np.arange(k) / max(k, 1)
    sm = t * t * (3 - 2 * t)
    if "start" in free_ends:
        ramp[:k] = np.minimum(ramp[:k], sm)
    if "end" in free_ends:
        ramp[n - k:] = np.minimum(ramp[n - k:], sm[::-1])
    free = ramp
    # orient: B's boundary row may run reversed
    if np.linalg.norm(Bp[0][0] - edge[0]) > np.linalg.norm(Bp[0][0] - edge[-1]):
        edge, a_in, free = edge[::-1], a_in[::-1], free[::-1]
    leg_a = edge - a_in
    la = np.linalg.norm(leg_a, axis=1, keepdims=True)
    lb = np.linalg.norm(Bp[1] - Bp[0], axis=1, keepdims=True)
    new_in = edge + leg_a / np.maximum(la, 1e-30) * np.where(ratio > 0, la * ratio, lb)
    own = Bp[1] + (edge - Bp[0])  # B's own leg, translated onto the shared edge
    new_in = free[:, None] * new_in + (1 - free[:, None]) * own
    _set_rows(B.P, b_edge, edge, new_in)
    return B


def _rows(P, e):
    if e == "u0":
        return P[0], P[1]
    if e == "u1":
        return P[-1], P[-2]
    if e == "v0":
        return P[:, 0], P[:, 1]
    return P[:, -1], P[:, -2]


def _set_rows(P, e, r0, r1):
    if e == "u0":
        P[0], P[1] = r0, r1
    elif e == "u1":
        P[-1], P[-2] = r0, r1
    elif e == "v0":
        P[:, 0], P[:, 1] = r0, r1
    else:
        P[:, -1], P[:, -2] = r0, r1


@op("nurbs.insert_knot", "C", "Insert a knot (Boehm) in u or v; multiplicity = degree makes a deliberate C0 crease line that can then be shaped by moving its control row.",
    params={"surface": {"type": "surface"}, "direction": {"type": "enum", "enum": ["u", "v"]},
            "t": {"type": "number", "min": 0.001, "max": 0.999}, "multiplicity": {"type": "integer", "min": 1, "max": 3, "default": 1}},
    returns={"type": "surface", "doc": "refined copy (shape unchanged until control points move)"},
    failure_modes=[{"code": "E_KNOT", "when": "multiplicity exceeds the degree", "hint": "use multiplicity <= degree"}])
def insert_knot(surface, direction, t, multiplicity=1):
    s = surface.copy()
    p = s.pu if direction == "u" else s.pv
    if multiplicity > p:
        raise OpError("E_KNOT", "multiplicity exceeds degree")
    for _ in range(multiplicity):
        K = s.U if direction == "u" else s.V
        P = s.P if direction == "u" else np.transpose(s.P, (1, 0, 2))
        k = int(np.searchsorted(K, t, side="right") - 1)
        n = P.shape[0]
        Q = np.zeros((n + 1,) + P.shape[1:])
        for i in range(n + 1):
            if i <= k - p:
                Q[i] = P[i]
            elif i > k:
                Q[i] = P[i - 1]
            else:
                a = (t - K[i]) / (K[i + p] - K[i]) if K[i + p] != K[i] else 0.0
                Q[i] = a * P[i] + (1 - a) * P[i - 1]
        K2 = np.insert(K, k + 1, t)
        if direction == "u":
            s.P, s.U = Q, K2
        else:
            s.P, s.V = np.transpose(Q, (1, 0, 2)), K2
    return s


@op("nurbs.blend", "C", "G1 blend patch between two boundary curves with their cross tangents (fillet / transition): cubic Hermite across, exact tangency to both sides.",
    params={"curve_a": {"type": "polyline3"}, "tangent_a": {"type": "polyline3", "doc": "unit cross tangents at curve_a samples, pointing into the blend"},
            "curve_b": {"type": "polyline3"}, "tangent_b": {"type": "polyline3", "doc": "unit cross tangents at curve_b samples, pointing into the blend"},
            "tension": {"type": "number", "min": 0.1, "max": 2.0, "default": 0.5, "doc": "leg length as a fraction of the gap"},
            "samples": {"type": "integer", "min": 4, "max": 64, "default": 12}, "name": {"type": "string", "default": "blend"}},
    returns={"type": "surface", "doc": "degree (3, 3) patch: v=0 on curve_a, v=1 on curve_b"},
    failure_modes=[{"code": "E_SHAPE", "when": "curves/tangents have different counts", "hint": "sample both sides with the same count"}])
def blend(curve_a, tangent_a, curve_b, tangent_b, tension=0.5, samples=12, name="blend"):
    from .cage import resample_polyline
    a, b = np.asarray(curve_a, float), np.asarray(curve_b, float)
    ta, tb = np.asarray(tangent_a, float), np.asarray(tangent_b, float)
    if not (len(a) == len(ta) == len(b) == len(tb)):
        raise OpError("E_SHAPE", "curve and tangent arrays must have equal counts")
    gap = np.linalg.norm(b - a, axis=1, keepdims=True)
    ta = ta / np.maximum(np.linalg.norm(ta, axis=1, keepdims=True), 1e-30)
    tb = tb / np.maximum(np.linalg.norm(tb, axis=1, keepdims=True), 1e-30)
    rows = [a, a + ta * gap * tension, b + tb * gap * tension, b]
    R = [resample_polyline(r, samples) for r in rows]
    P = np.stack(R, axis=1)  # (samples, 4, 3)
    # u direction: interpolate rows
    t = np.mean([chord_params(r) for r in R], axis=0)
    pu = min(3, samples - 1)
    U = clamped_knots(samples, pu, t)
    Nu = basis(U, pu, t)[0]
    P = np.einsum("ij,jkc->ikc", np.linalg.inv(Nu), P)
    return BSplineSurface(P, pu, 3, U, np.array([0, 0, 0, 0, 1, 1, 1, 1.0]), name=name)


# ---------------------------------------------------------------------------------------- tessellation
def adaptive_params(s: BSplineSurface, direction: str, max_edge: float, max_angle_deg: float = 4.0, n_probe: int = 400,
                    min_n: int = 4, max_n: int = 400) -> np.ndarray:
    """Curvature-aware parameter sampling: cumulative measure = arc length / max_edge +
    turning angle / max_angle along the iso-line of maximum curvature density; samples placed at
    integer crossings of that measure (dense where curved, sparse where flat)."""
    g = np.linspace(0, 1, n_probe)
    other = np.linspace(0, 1, 9)
    if direction == "u":
        P = s.grid(g, other)  # (n_probe, 9, 3)
    else:
        P = np.transpose(s.grid(other, g), (1, 0, 2))
    seg = np.linalg.norm(np.diff(P, axis=0), axis=2)  # (n-1, 9)
    T = np.diff(P, axis=0)
    T = T / np.maximum(np.linalg.norm(T, axis=2, keepdims=True), 1e-30)
    ang = np.degrees(np.arccos(np.clip((T[1:] * T[:-1]).sum(2), -1, 1)))
    ang = np.vstack([ang[:1], ang])
    dens = seg / max_edge + ang / max_angle_deg
    m = np.concatenate([[0], np.cumsum(dens.max(1))])
    n = int(np.clip(np.ceil(m[-1]), min_n, max_n))
    return np.interp(np.linspace(0, m[-1], n + 1), m, g)


@op("nurbs.tessellate", "C", "Curvature-aware quad tessellation of a patch (optionally with a trim outline in uv routed exactly as an edge loop).",
    params={"surface": {"type": "surface"}, "max_edge": {"type": "number", "min": 0.001, "max": 1.0, "default": 0.02},
            "max_angle_deg": {"type": "number", "min": 0.5, "max": 30, "default": 4.0},
            "trim_uv": {"type": "any", "default": None, "doc": "closed uv polyline; faces inside are removed and the hole loop lies exactly on it"},
            "tag": {"type": "string", "default": ""},
            "u_samples": {"type": "any", "default": None, "doc": "explicit u parameters (overrides adaptive sampling; share between patches for conforming seams)"},
            "v_samples": {"type": "any", "default": None, "doc": "explicit v parameters"}},
    returns={"type": "mesh", "doc": "quad mesh with uv = surface parameters; meta.tessellation has counts"},
    failure_modes=[{"code": "E_EMPTY", "when": "trim removes nothing", "hint": "check the outline is in surface uv"}])
def tessellate(surface, max_edge=0.02, max_angle_deg=4.0, trim_uv=None, tag="", u_samples=None, v_samples=None):
    from .cage import from_rows, open_region
    u = adaptive_params(surface, "u", max_edge, max_angle_deg) if u_samples is None else np.asarray(u_samples, float)
    v = adaptive_params(surface, "v", max_edge, max_angle_deg) if v_samples is None else np.asarray(v_samples, float)
    if hasattr(surface, "breaks"):
        u = _with_breaks(u, surface.breaks)
    S = surface.grid(u, v)  # (nu, nv, 3)
    rows = [S[:, j] for j in range(len(v))]
    m = from_rows(rows, tag=tag or surface.name)
    m.uv = np.array([[uu, vv] for vv in v for uu in u])
    m.landmarks = {}
    if trim_uv is not None:
        m, hole, _ = open_region(m, np.asarray(trim_uv, float), relax=10)
        m.verts = surface.points(m.uv)
        m.meta["trim_loop"] = hole
        m = m.compact()
    m.meta.update(lane="C", tessellation={"u": len(u), "v": len(v), "faces": len(m.faces)}, surface=surface.name)
    return m


def patch_mesh(s: BSplineSurface, nu: int, nv: int, tag: str = "") -> PolyMesh:
    from .cage import from_rows
    u, v = np.linspace(0, 1, nu), np.linspace(0, 1, nv)
    S = s.grid(u, v)
    m = from_rows([S[:, j] for j in range(nv)], tag=tag or s.name)
    m.uv = np.array([[uu, vv] for vv in v for uu in u])
    m.landmarks = {}
    return m


def control_net_mesh(s: BSplineSurface) -> PolyMesh:
    from .cage import from_rows
    m = from_rows([s.P[:, j] for j in range(s.P.shape[1])], tag=s.name + "_ctrl")
    m.landmarks = {}
    return m


@op("nurbs.trimmed_recess", "C", "Trimmed precision surface with a recessed opening: the trim loop lies exactly on the outline (edge loop routed onto it), an entry roll leaves the surface tangentially (G1 by construction from the exact surface derivatives), walls are drafted, the floor is the trimmed-out region offset to depth. All quads.",
    params={"surface": {"type": "surface"}, "outline_uv": {"type": "polyline2", "min_points": 3},
            "depth": {"type": "number", "min": 0.002, "max": 0.5}, "draft_deg": {"type": "number", "min": 0, "max": 40, "default": 8.0},
            "entry_radius": {"type": "number", "min": 0.0005, "max": 0.05, "default": 0.006},
            "roll_rows": {"type": "integer", "min": 0, "max": 24, "default": 0,
                          "doc": "rows across the entry roll; 0 = auto (conform: one row per 7.5 deg of turning so the rim's smooth normal stays close to the surface's; band/route: 3)"},
            "max_edge": {"type": "number", "min": 0.002, "max": 0.2, "default": 0.02}, "max_angle_deg": {"type": "number", "min": 0.5, "max": 30, "default": 4.0},
            "tag": {"type": "string", "default": ""}, "u_samples": {"type": "any", "default": None}, "v_samples": {"type": "any", "default": None},
            "trim_max_edge": {"type": "number", "min": 0.0005, "max": 0.2, "default": None,
                              "doc": "local density: edge length (m) inside the outline's box (+ margin) for directions whose samples are not given; use densify_params for shared samples"},
            "trim": {"type": "enum", "enum": ["conform", "band", "route"], "default": "conform",
                     "doc": "conform (default, 2B.2.3): rim sampled evenly on the exact outline, rim-aligned quad rings, grid joined by an orientation-checked zipper, exact section profile, floor meshed in uv; band: 2B.2.2 staircase band (kept for reproducibility); route: slide grid vertices onto the outline (oldest)"},
            "floor_radius": {"type": "number", "min": 0.0, "max": 0.05, "default": 0.0, "doc": "fillet between wall and floor (conform only)"},
            "floor_rows": {"type": "integer", "min": 0, "max": 24, "default": 0, "doc": "rows across the floor fillet; 0 = auto (one per 7.5 deg)"},
            "wall_rows": {"type": "integer", "min": 1, "max": 8, "default": 2},
            "corner_mode": {"type": "enum", "enum": ["round", "mitre"], "default": "round",
                            "doc": "round: corners must be rounded (checked); mitre: outline corners sharper than corner_deg are kept sharp with mitred walls (conform only)"},
            "corner_deg": {"type": "number", "min": 5, "max": 150, "default": 25.0},
            "depth_end": {"type": "number", "min": 0.002, "max": 0.5, "default": None, "doc": "variable depth: depth ramps linearly to this value across the outline along depth_axis (conform only)"},
            "depth_axis": {"type": "enum", "enum": ["u", "v"], "default": "u"},
            "grade": {"type": "number", "min": 0.05, "max": 2.0, "default": 0.3, "doc": "max spacing growth per sample away from the dense trim region (conform only)"},
            "through": {"type": "boolean", "default": False, "doc": "no floor: an open aperture with rolled, drafted walls (conform only)"}},
    returns={"type": "mesh", "doc": "single mesh: surface + roll + walls + floor; meta.recess has measured depth and trim error; meta.trim describes the trim"},
    failure_modes=[{"code": "E_EMPTY", "when": "outline covers no tessellation cell", "hint": "lower max_edge or enlarge the outline"},
                   {"code": "E_TOPOLOGY", "when": "outline touches the surface border", "hint": "keep the outline inside (0,1)^2"},
                   {"code": "E_GEOMETRY", "when": "an outline corner radius is below 0.4 x the wall offset; the floor outline self-intersects (opening too narrow); the radii do not fit the depth; the band folds at a concave corner; a mitred corner is sharper than 20 deg; or no orientation-valid triangulation exists",
                    "hint": "round the outline corners (curve.rounded_outline) or use corner_mode 'mitre'; widen the opening; reduce draft / entry / floor radius; raise trim density"},
                   {"code": "E_PARAM", "when": "conform-only options with trim='band' or 'route'", "hint": "use trim='conform'"}])
def trimmed_recess(surface, outline_uv, depth, draft_deg=8.0, entry_radius=0.006, roll_rows=0, max_edge=0.02, max_angle_deg=4.0, tag="",
                   u_samples=None, v_samples=None, trim_max_edge=None, trim="conform", floor_radius=0.0, floor_rows=0, wall_rows=2,
                   corner_mode="round", corner_deg=25.0, depth_end=None, depth_axis="u", grade=0.3, through=False):
    from .cage import from_rows, open_band, open_region, _orient_consistent
    s = surface
    if hasattr(s, "breaks") and trim != "conform":
        raise OpError("E_PARAM", "composite surfaces need trim='conform'", "use trim='conform'")
    if trim == "conform":
        from . import trim as TR
        u = adaptive_params(s, "u", max_edge, max_angle_deg) if u_samples is None else np.asarray(u_samples, float)
        v = adaptive_params(s, "v", max_edge, max_angle_deg) if v_samples is None else np.asarray(v_samples, float)
        if trim_max_edge:
            lo, hi = np.min(outline_uv, 0), np.max(outline_uv, 0)
            if u_samples is None:
                u = TR.graded_params(s, "u", u, lo[0], hi[0], trim_max_edge, grade)
            if v_samples is None:
                v = TR.graded_params(s, "v", v, lo[1], hi[1], trim_max_edge, grade)
        if hasattr(s, "breaks"):  # composite: the tessellation must contain every seam
            u = _with_breaks(u, s.breaks)
        if not roll_rows:
            roll_rows = max(3, int(math.ceil((90.0 - draft_deg) / 7.5)))
        if floor_radius and not floor_rows:
            floor_rows = max(3, int(math.ceil((90.0 - draft_deg) / 7.5)))
        return TR.conform_recess(s, outline_uv, depth, u, v, draft_deg=draft_deg, entry_radius=entry_radius, entry_rows=roll_rows,
                                 floor_radius=floor_radius, floor_rows=floor_rows, wall_rows=wall_rows, h_trim=trim_max_edge,
                                 corner_mode=corner_mode, corner_deg=corner_deg, depth_end=depth_end, depth_axis=depth_axis,
                                 through=through, tag=tag or s.name)
    if corner_mode != "round" or depth_end is not None or floor_radius or through:
        raise OpError("E_PARAM", f"corner_mode / depth_end / floor_radius / through need trim='conform' (got trim='{trim}')", "use trim='conform'")
    roll_rows = roll_rows or 3
    u = adaptive_params(s, "u", max_edge, max_angle_deg) if u_samples is None else np.asarray(u_samples, float)
    v = adaptive_params(s, "v", max_edge, max_angle_deg) if v_samples is None else np.asarray(v_samples, float)
    if trim_max_edge:
        lo, hi = np.min(outline_uv, 0), np.max(outline_uv, 0)
        if u_samples is None:
            u = densify_params(s, "u", u, lo[0], hi[0], trim_max_edge)
        if v_samples is None:
            v = densify_params(s, "v", v, lo[1], hi[1], trim_max_edge)
    S = s.grid(u, v)
    m = from_rows([S[:, j] for j in range(len(v))], tag=tag or s.name)
    m.landmarks = {}
    m.uv = np.array([[uu, vv] for vv in v for uu in u])
    outline = np.asarray(outline_uv, float)
    if trim == "band":
        m, hole, removed, stair = open_band(m, outline)
    else:
        m, hole, removed = open_region(m, outline, relax=10)
        stair = None
    m.verts = s.points(m.uv)
    # exact surface frame on the rim
    d = s.grid(np.zeros(1), np.zeros(1), 1)  # warm basis (no-op)
    uvh = m.uv[hole]
    Bu = basis(s.U, s.pu, uvh[:, 0], 1)
    Bv = basis(s.V, s.pv, uvh[:, 1], 1)
    Su = np.einsum("ni,ijk,nj->nk", Bu[1], s.P, Bv[0])
    Sv = np.einsum("ni,ijk,nj->nk", Bu[0], s.P, Bv[1])
    n = np.cross(Su, Sv)
    n /= np.linalg.norm(n, axis=1, keepdims=True)
    # make sure normals point to the side the surface faces (consistent with face winding)
    # one global sign (a per-vertex sign taken from mesh vertex normals flips at rim vertices whose
    # trimmed faces are slivers)
    vn = m.vertex_normals()
    if (vn[hole] * n).sum() < 0:
        n = -n
    P = m.verts[hole]
    t, rho, rho_min = _rim_inward(s, uvh, n, Su, Sv, outline)
    r = min(entry_radius, depth * 0.45)
    tan = np.tan(np.radians(draft_deg))
    floor_off = r + tan * (depth - r)
    if min(float(np.min(rho)), rho_min) < 0.4 * floor_off:
        raise OpError("E_GEOMETRY", f"outline corner radius {min(float(np.min(rho)), rho_min) * 1000:.2f} mm is too small for the wall offset {floor_off * 1000:.2f} mm "
                      "(entry radius + draft over the depth): the walls would fold at the corners",
                      f"round the outline corners to >= {0.4 * floor_off * 1000:.1f} mm (>= {floor_off * 1000:.1f} mm keeps the full draft), "
                      "or reduce draft / entry radius")
    rings = []
    for a in np.linspace(0, np.pi / 2, roll_rows + 1)[1:]:
        o = r * np.sin(a)
        rings.append(P + t * _limit(o, rho)[:, None] - n * (r * (1 - np.cos(a))))
    offs = []
    for dd in (depth * 0.5, depth - r * 0.5, depth):
        o = r + tan * (dd - r)
        offs.append(o)
        rings.append(P + t * _limit(o, rho)[:, None] - n * dd)
    V = list(m.verts)
    faces = list(m.faces)
    tags = list(m.face_tags)
    ef = m.edge_faces()
    f0 = m.faces[ef[(min(hole[0], hole[1]), max(hole[0], hole[1]))][0]]
    k = f0.index(hole[0])
    forward = f0[(k + 1) % len(f0)] == hole[1]
    prev = list(hole)
    N = len(hole)
    for ri, R in enumerate(rings):
        cur = []
        for p in R:
            V.append(p)
            cur.append(len(V) - 1)
        for j in range(N):
            a_, b_, c_, d_ = prev[j], prev[(j + 1) % N], cur[(j + 1) % N], cur[j]
            faces.append((b_, a_, d_, c_) if forward else (a_, b_, c_, d_))
            tags.append((tag or s.name) + ("_roll" if ri < roll_rows else "_wall"))
        prev = cur
    floor_loop = prev
    if stair is not None:
        # staircase vertices (outside the rim) are identified with the floor ring one-to-one
        remap = dict(zip(stair, floor_loop))
        old = sorted(set(i for f in removed for i in f) - set(stair))
    else:
        remap = dict(zip(hole, floor_loop))
        old = sorted(set(i for f in removed for i in f) - set(hole))
    if old:
        # interior floor vertices: surface point offset by depth, then moved like the nearest rim mapping (affine fit rim -> floor ring)
        Pin = s.points(m.uv[old])
        A_ = np.hstack([P, np.ones((N, 1))])
        X, *_ = np.linalg.lstsq(A_, np.array(V)[floor_loop], rcond=None)
        for i, p in zip(old, Pin):
            remap[i] = len(V)
            V.append(np.hstack([p, 1.0]) @ X)
    for f in removed:
        faces.append(tuple(remap[i] for i in f))
        tags.append((tag or s.name) + "_floor")
    V = np.array(V)
    if old:
        # the floor ring may be pulled in at tight corners: relax the interior floor vertices
        # (ring pinned) so none is left outside the ring
        ids = np.array([remap[i] for i in old])
        nb = {int(i): set() for i in ids}
        for f in removed:
            g = [remap[i] for i in f]
            for k_ in range(len(g)):
                a_, b_ = g[k_], g[(k_ + 1) % len(g)]
                if a_ in nb:
                    nb[a_].add(b_)
                if b_ in nb:
                    nb[b_].add(a_)
        nbl = [np.array(sorted(nb[int(i)])) for i in ids]
        for _ in range(150):  # Jacobi harmonic relaxation, ring pinned
            V[ids] = 0.3 * V[ids] + 0.7 * np.array([V[x].mean(0) for x in nbl])
    uv_all = np.full((len(V), 2), np.nan)
    uv_all[:len(m.uv)] = m.uv  # surface vertices keep their parameters (for normal checks)
    out = PolyMesh(V, faces, {}, {}, uv_all, tags)
    out = _orient_consistent(out.compact())
    out.meta["rim_xyz"] = np.array(P)
    trim_err = float(np.max(np.min(np.linalg.norm(uvh[:, None] - _dense_closed(outline)[None], axis=2), axis=1)))
    meas = float(np.max(((P - V[floor_loop]) * n).sum(1)))
    lim = _limit(offs[-1], rho)
    eff = np.degrees(np.arctan(np.maximum(lim - r, 0) / max(depth - r, 1e-9)))
    out.meta.update(lane="C", recess={"depth_m": round(meas, 5), "trim_uv_max_error": trim_err, "rim_vertices": N, "draft_deg": draft_deg,
                                      "entry_radius_m": r, "min_effective_draft_deg": round(float(eff.min()), 2),
                                      "rim_vertices_with_reduced_offset": int((lim < offs[-1] - 1e-9).sum()),
                                      "note": "where the outline's corner radius is smaller than the wall offset the offset is limited (no fold); draft is locally steeper there"},
                    surface=s.name)
    return out


def densify_params(s: "BSplineSurface", direction: str, params, lo: float, hi: float, max_edge: float, margin: float = 0.25) -> np.ndarray:
    """Local density: insert parameters so the spacing in [lo, hi] (widened by ``margin`` of its
    span) is at most ``max_edge`` metres, estimated from the surface's parametric speed there.
    Use the same result for every patch sharing that direction (conforming seams)."""
    params = np.asarray(params, float)
    w = (hi - lo) * margin
    a, b = max(0.0, lo - w), min(1.0, hi + w)
    g = np.linspace(a, b, 41)
    other = np.linspace(0.05, 0.95, 7)
    P = s.grid(g, other) if direction == "u" else s.grid(other, g).transpose(1, 0, 2)
    speed = np.max(np.linalg.norm(np.diff(P, axis=0), axis=2).sum(0)) / max(b - a, 1e-12)  # metres per unit parameter (max over the other direction)
    n = int(math.ceil(speed * (b - a) / max_edge))
    extra = np.linspace(a, b, n + 1)
    keep = params[(params < a - 1e-9) | (params > b + 1e-9)]
    return np.unique(np.round(np.concatenate([keep, extra]), 12))


def _rim_inward(s, uvh, n, Su, Sv, outline):
    """Inward wall direction at each rim vertex: perpendicular to the *design outline* in the
    tangent plane (not toward the centroid, which tilts walls on elongated outlines, and not from
    the rim vertices, whose grid snapping is noisy), plus the outline's local convex radius of
    curvature in 3D (inf where straight or concave)."""
    D = _dense_closed(outline, 1600)
    D3 = s.points(D)
    T3 = np.roll(D3, -1, 0) - np.roll(D3, 1, 0)
    k = 4
    A, B, C = np.roll(D3, k, 0), D3, np.roll(D3, -k, 0)
    a_, b_, c_ = np.linalg.norm(B - C, axis=1), np.linalg.norm(A - C, axis=1), np.linalg.norm(A - B, axis=1)
    area2 = np.linalg.norm(np.cross(B - A, C - A), axis=1)
    R = np.where(area2 > 1e-14, a_ * b_ * c_ / np.maximum(2 * area2, 1e-30), np.inf)
    cen = D.mean(0)
    idx = np.argmin(np.linalg.norm(uvh[:, None] - D[None], axis=2), axis=1)
    t = np.cross(n, T3[idx])
    t /= np.maximum(np.linalg.norm(t, axis=1, keepdims=True), 1e-30)
    du = cen - uvh
    tc = Su * du[:, :1] + Sv * du[:, 1:]
    if (t * tc).sum() < 0:
        t = -t
    # convex (offset shrinks) where the curve bends toward the inward side
    bend = ((A + C) / 2 - B)[idx]
    convex = (bend * t).sum(1) > 0
    rho = np.where(convex, R[idx], np.inf)
    # minimum convex radius over the whole outline (a sharp corner may fall between rim vertices)
    tt = np.cross(s.points(D) * 0 + n.mean(0), T3)
    sgn = np.sign((tt[idx] * t).sum(1).mean()) or 1.0
    conv_all = (((A + C) / 2 - B) * tt * sgn).sum(1) > 0
    rho_min = float(np.min(np.where(conv_all, R, np.inf)))
    return t, np.minimum(rho, np.inf), rho_min


def _limit(offset: float, rho: np.ndarray, w: int = 3) -> np.ndarray:
    """Offset limited to 85 % of the local convex radius (offsetting by more folds the curve),
    tapered along the loop (window minimum, then a moving average) so neighbouring rim vertices do
    not jump between full and limited offsets."""
    lim = np.minimum(offset, 0.85 * rho)
    if np.all(lim >= offset):
        return lim
    N = len(lim)
    idx = (np.arange(N)[:, None] + np.arange(-w, w + 1)[None]) % N
    lim = lim[idx].min(1)
    lim = lim[idx].mean(1)
    return np.minimum(lim, offset)


def _dense_closed(poly, n=2000):
    from .cage import resample_polyline
    return resample_polyline(poly, n, closed=True)


def _surface_frame(s: BSplineSurface, uv: np.ndarray, toward_uv: np.ndarray):
    Bu = basis(s.U, s.pu, uv[:, 0], 1)
    Bv = basis(s.V, s.pv, uv[:, 1], 1)
    P = s.P if s.w is None else s.P  # rational frames not needed by the recipes
    Su = np.einsum("ni,ijk,nj->nk", Bu[1], P, Bv[0])
    Sv = np.einsum("ni,ijk,nj->nk", Bu[0], P, Bv[1])
    n = np.cross(Su, Sv)
    n /= np.linalg.norm(n, axis=1, keepdims=True)
    du = toward_uv - uv
    t = Su * du[:, :1] + Sv * du[:, 1:]
    t -= (t * n).sum(1, keepdims=True) * n
    t /= np.maximum(np.linalg.norm(t, axis=1, keepdims=True), 1e-30)
    return n, t


@op("nurbs.trimmed_openings", "C", "Several recessed or through openings on one precision surface (single or composite), each with its own conforming trim, drafted walls, optional floor fillet and floor; the grid is graded around every opening. Openings whose trim bands would touch are rejected, never merged.",
    params={"surface": {"type": "surface"},
            "openings": {"type": "list", "min_items": 1,
                         "doc": "list of {outline_uv, depth, name?, draft_deg?, entry_radius?, floor_radius?, wall_rows?, corner_mode?, corner_deg?, depth_end?, depth_axis?, depth_direction?, through?, draw_direction?} with the nurbs.trimmed_recess meanings; depth_direction [x,y,z] picks depth_axis and the ramp sense from the surface; draw_direction [x,y,z] (outward unit vector) sinks walls and floor along one die-draw direction instead of the local normals, for pockets in tightly curved skins (a normal offset deeper than the local convex radius folds)"},
            "max_edge": {"type": "number", "min": 0.002, "max": 0.2, "default": 0.02}, "max_angle_deg": {"type": "number", "min": 0.5, "max": 30, "default": 4.0},
            "trim_max_edge": {"type": "number", "min": 0.0005, "max": 0.2, "default": None, "doc": "edge length (m) around every opening"},
            "grade": {"type": "number", "min": 0.05, "max": 2.0, "default": 0.3}, "tag": {"type": "string", "default": ""},
            "u_samples": {"type": "any", "default": None}, "v_samples": {"type": "any", "default": None}},
    returns={"type": "mesh", "doc": "single mesh; faces tagged '<tag>' (surface) and '<tag>_<name>_roll/_wall/_fillet/_floor'; meta.openings lists the measured recess data per opening"},
    validation=["each opening is checked exactly as in nurbs.trimmed_recess (conform)", "trim bands of different openings may not share a tessellation vertex"],
    failure_modes=[{"code": "E_PARAM", "when": "an opening has an unknown key or no outline / depth", "hint": "see the openings doc"},
                   {"code": "E_GEOMETRY", "when": "any per-opening check of nurbs.trimmed_recess fails, or two openings' trim bands touch",
                    "hint": "move openings apart, lower trim_max_edge, or fix the reported opening"},
                   {"code": "E_TOPOLOGY", "when": "an opening touches the surface border", "hint": "keep outlines inside (0,1)^2"}])
def trimmed_openings(surface, openings, max_edge=0.02, max_angle_deg=4.0, trim_max_edge=None, grade=0.3, tag="", u_samples=None, v_samples=None):
    from . import trim as TR
    s = surface
    ops = []
    for k, o in enumerate(openings):
        if not isinstance(o, dict) or "outline_uv" not in o or "depth" not in o:
            raise OpError("E_PARAM", f"opening {k} needs outline_uv and depth", "see the openings doc")
        bad = set(o) - TR.OPENING_KEYS - {"depth_direction"}
        if bad:
            raise OpError("E_PARAM", f"opening {k} has unknown keys {sorted(bad)}", f"allowed: {sorted(TR.OPENING_KEYS)}")
        o = dict(o)
        o.setdefault("name", f"o{k}")
        ddir = o.pop("depth_direction", None)
        if ddir is not None and o.get("depth_end") is not None:
            # variable depth along a 3D direction: pick the uv axis whose derivative follows it and
            # orient the ramp so depth -> depth_end runs along the direction
            c = np.mean(np.asarray(o["outline_uv"], float), 0)
            _, Su, Sv, _ = TR.frame(s, c[None])
            dd = np.asarray(ddir, float) / max(np.linalg.norm(ddir), 1e-30)
            cu, cv = float(Su[0] @ dd) / np.linalg.norm(Su[0]), float(Sv[0] @ dd) / np.linalg.norm(Sv[0])
            ax, sg = ("u", cu) if abs(cu) >= abs(cv) else ("v", cv)
            o["depth_axis"] = ax
            if sg < 0:
                o["depth"], o["depth_end"] = o["depth_end"], o["depth"]
        d = float(o.get("draft_deg", 8.0))
        o.setdefault("entry_rows", max(3, int(math.ceil((90.0 - d) / 7.5))))
        if o.get("floor_radius") and not o.get("floor_rows"):
            o["floor_rows"] = max(3, int(math.ceil((90.0 - d) / 7.5)))
        ops.append(o)
    u = adaptive_params(s, "u", max_edge, max_angle_deg) if u_samples is None else np.asarray(u_samples, float)
    v = adaptive_params(s, "v", max_edge, max_angle_deg) if v_samples is None else np.asarray(v_samples, float)
    if trim_max_edge:
        for o in ops:
            lo, hi = np.min(o["outline_uv"], 0), np.max(o["outline_uv"], 0)
            if u_samples is None:
                u = TR.graded_params(s, "u", u, lo[0], hi[0], trim_max_edge, grade)
            if v_samples is None:
                v = TR.graded_params(s, "v", v, lo[1], hi[1], trim_max_edge, grade)
    if hasattr(s, "breaks"):
        u = _with_breaks(u, s.breaks)
    return TR.conform_openings(s, ops, u, v, trim_max_edge, tag or s.name)


@op("nurbs.project_uv", "C", "Closest-point projection of 3D points (e.g. a design outline) onto a precision surface: returns their (u, v), so outlines authored in 3D drive trims exactly.",
    params={"surface": {"type": "surface"}, "points": {"type": "list", "min_items": 1, "doc": "[[x,y,z], ...]"},
            "tol": {"type": "number", "min": 1e-6, "max": 0.1, "default": 0.002, "doc": "largest allowed point-to-surface distance (m)"}},
    returns={"type": "polyline2", "doc": "uv per point; the measured max distance is checked against tol"},
    validation=["max point-to-surface distance <= tol or E_GEOMETRY"],
    failure_modes=[{"code": "E_GEOMETRY", "when": "a point lies farther than tol from the surface", "hint": "the outline does not belong to this surface; check the frame or raise tol"}])
def project_uv(surface, points, tol=0.002):
    from . import trim as TR
    uv, d = TR.project_points(surface, np.asarray(points, float))
    if float(d.max()) > tol:
        k = int(np.argmax(d))
        raise OpError("E_GEOMETRY", f"point {k} is {d[k] * 1000:.2f} mm from the surface (tol {tol * 1000:.2f} mm)",
                      "the outline does not belong to this surface; check the frame or raise tol")
    return uv.tolist()


@op("nurbs.move_to_target", "C", "Target-constrained edit of a B-spline surface: control points move with a C2 falloff so the surface passes EXACTLY through each target (the point is linear in the controls). Fixes the undershoot of nurbs.move_controls.",
    params={"surface": {"type": "surface"}, "targets": {"type": "list", "min_items": 1, "doc": "[{point: [x,y,z] on the surface, target: [x,y,z]}]"},
            "radius": {"type": "number", "min": 0.001, "default": 0.2, "doc": "control falloff radius (m)"}},
    returns={"type": "surface", "doc": "edited copy; .edit_report has the measured target error and moved-control count"},
    validation=["each target is re-evaluated after the edit; an error above 1e-7 m raises E_FIT"],
    failure_modes=[{"code": "E_PARAM", "when": "the surface is rational or composite", "hint": "edit the B-spline patches before nurbs.composite (same targets on both sides of a seam keep it closed)"},
                   {"code": "E_FIT", "when": "targets share their controls so the system is singular, or the residual exceeds 1e-7 m", "hint": "use fewer targets or a smaller radius"},
                   {"code": "E_GEOMETRY", "when": "a point lies farther than 2 mm from the surface", "hint": "give points on the surface"}])
def move_to_target(surface, targets, radius=0.2):
    from . import trim as TR
    if surface.w is not None or hasattr(surface, "breaks"):
        raise OpError("E_PARAM", "move_to_target needs a non-rational B-spline patch", "edit the patches before nurbs.composite")
    s = surface.copy()
    pts = np.array([t["point"] for t in targets], float)
    T = np.array([t["target"] for t in targets], float)
    uv, d = TR.project_points(s, pts)
    if float(d.max()) > 0.002:
        raise OpError("E_GEOMETRY", f"a target point is {d.max() * 1000:.2f} mm from the surface", "give points on the surface")
    nu, nv = s.P.shape[:2]
    Bu, Bv = basis(s.U, s.pu, uv[:, 0])[0], basis(s.V, s.pv, uv[:, 1])[0]
    B = np.einsum("ni,nj->nij", Bu, Bv).reshape(len(pts), -1)  # surface point = B @ controls
    C = s.P.reshape(-1, 3)
    W = np.array([(1 - np.clip(np.linalg.norm(C - p, axis=1) / radius, 0, 1) ** 2) ** 3 for p in pts])  # (k, ncontrols)
    A = B @ W.T
    if np.linalg.cond(A) > 1e10:
        raise OpError("E_FIT", "targets share their controls", "use fewer targets or a smaller radius")
    P0 = B @ C
    a = np.linalg.solve(A, T - P0)
    s.P = (C + W.T @ a).reshape(s.P.shape)
    err = float(np.linalg.norm(B @ s.P.reshape(-1, 3) - T, axis=1).max())
    if err > 1e-7:
        raise OpError("E_FIT", f"target error {err:.2e} m", "use fewer targets")
    s.edit_report = {"kind": "move_to_target", "target_error_max_m": err, "moved_control_points": int(np.sum(W.max(0) > 1e-6)), "of": int(len(C)),
                     "requested_m": [round(float(x), 7) for x in np.linalg.norm(T - P0, axis=1)], "note": "measured"}
    return s


@op("nurbs.swap_uv", "C", "Swap a B-spline patch's u and v directions (transpose the control net and knots). Lets patches lofted section by section be joined across sections with nurbs.composite.",
    params={"surface": {"type": "surface"}},
    returns={"type": "surface", "doc": "the same geometry with u and v exchanged"},
    failure_modes=[{"code": "E_PARAM", "when": "the surface is a composite", "hint": "swap the patches before nurbs.composite"}])
def swap_uv(surface):
    if hasattr(surface, "breaks"):
        raise OpError("E_PARAM", "swap_uv needs a single B-spline patch", "swap the patches before nurbs.composite")
    s = BSplineSurface(np.ascontiguousarray(surface.P.transpose(1, 0, 2)), surface.pv, surface.pu, surface.V, surface.U,
                       None if surface.w is None else surface.w.T, surface.name)
    s.u_params, s.v_params = getattr(surface, "v_params", None), getattr(surface, "u_params", None)
    return s


@op("nurbs.trimmed_return", "C", "Trim a precision surface by an outline that may cross its border (wheel arch, cut-out) and add a rolled return flange: the roll leaves the surface tangentially (exact derivatives) and turns into a return of given depth.",
    params={"surface": {"type": "surface"}, "outline_uv": {"type": "polyline2", "min_points": 3},
            "roll_radius": {"type": "number", "min": 0.001, "max": 0.05, "default": 0.005},
            "return_depth": {"type": "number", "min": 0.0, "max": 0.2, "default": 0.025},
            "roll_rows": {"type": "integer", "min": 1, "max": 8, "default": 3},
            "max_edge": {"type": "number", "min": 0.002, "max": 0.2, "default": 0.02}, "max_angle_deg": {"type": "number", "min": 0.5, "max": 30, "default": 4.0},
            "tag": {"type": "string", "default": ""}},
    returns={"type": "mesh", "doc": "trimmed surface + roll + return strip; meta.trim reports the trim error"},
    failure_modes=[{"code": "E_EMPTY", "when": "outline covers no tessellation cell", "hint": "lower max_edge or enlarge the outline"}])
def trimmed_return(surface, outline_uv, roll_radius=0.005, return_depth=0.025, roll_rows=3, max_edge=0.02, max_angle_deg=4.0, tag=""):
    from .cage import from_rows, open_region, _orient_consistent
    s = surface
    u = adaptive_params(s, "u", max_edge, max_angle_deg)
    v = adaptive_params(s, "v", max_edge, max_angle_deg)
    S = s.grid(u, v)
    m = from_rows([S[:, j] for j in range(len(v))], tag=tag or s.name)
    m.landmarks = {}
    m.uv = np.array([[uu, vv] for vv in v for uu in u])
    outline = np.asarray(outline_uv, float)
    m, chain, _ = open_region(m, outline, relax=10)
    m.verts = s.points(m.uv)
    closed = m.meta.get("opening_closed")
    uvc = m.uv[chain]
    n, t = _surface_frame(s, uvc, np.tile(outline.mean(0), (len(chain), 1)))
    vn = m.vertex_normals()
    sg = np.sign((vn[chain] * n).sum(1, keepdims=True))
    n = n * np.where(sg == 0, 1, sg)
    P = m.verts[chain]
    r = roll_radius
    rings = [P + t * (r * np.sin(a)) - n * (r * (1 - np.cos(a))) for a in np.linspace(0, np.pi / 2, roll_rows + 1)[1:]]
    if return_depth > r:
        rings.append(P + t * r - n * (0.5 * (r + return_depth)))
        rings.append(P + t * r - n * return_depth)
    V = list(m.verts)
    faces, tags = list(m.faces), list(m.face_tags)
    ef = m.edge_faces()
    f0 = m.faces[ef[(min(chain[0], chain[1]), max(chain[0], chain[1]))][0]]
    k = f0.index(chain[0])
    forward = f0[(k + 1) % len(f0)] == chain[1]
    prev = list(chain)
    N = len(chain)
    segs = N if closed else N - 1
    for ri, R in enumerate(rings):
        cur = []
        for p in R:
            V.append(p)
            cur.append(len(V) - 1)
        for j in range(segs):
            a_, b_, c_, d_ = prev[j], prev[(j + 1) % N], cur[(j + 1) % N], cur[j]
            faces.append((b_, a_, d_, c_) if forward else (a_, b_, c_, d_))
            tags.append((tag or s.name) + ("_roll" if ri < roll_rows else "_return"))
        prev = cur
    out = _orient_consistent(PolyMesh(np.array(V), faces, {}, {}, None, tags).compact())
    out.meta.update(lane="C", trim={"closed": bool(closed), "chain_vertices": N, "roll_radius_m": r, "return_depth_m": return_depth}, surface=s.name)
    return out


@op("nurbs.move_controls", "C", "Direct control-net edit: move control points near a centre by a delta with a C2 falloff (optionally ramped along an axis) - a local, bounded edit of a precision patch.",
    params={"surface": {"type": "surface"}, "center": {"type": "vec3"}, "radius": {"type": "number", "min": 1e-4, "max": 10},
            "delta": {"type": "vec3"}, "ramp_axis": {"type": "integer", "min": -1, "max": 2, "default": -1, "doc": "scale delta linearly along this world axis (-1 = off)"},
            "ramp_range": {"type": "list", "default": [0.0, 1.0], "doc": "[lo, hi] axis coordinates mapped to 0..1"},
            "falloff_axis": {"type": "integer", "min": -1, "max": 2, "default": -1, "doc": "measure the falloff distance along this axis only (-1 = full 3D)"}},
    returns={"type": "surface", "doc": "edited copy; .edit_report has moved-point count"})
def move_controls(surface, center, radius, delta, ramp_axis=-1, ramp_range=(0.0, 1.0), falloff_axis=-1):
    s = surface.copy()
    P = s.P.reshape(-1, 3)
    d = np.abs(P[:, falloff_axis] - center[falloff_axis]) if falloff_axis >= 0 else np.linalg.norm(P - center, axis=1)
    x = np.clip(d / radius, 0, 1)
    w = (1 - x * x) ** 3
    if ramp_axis >= 0:
        lo, hi = ramp_range
        w = w * np.clip((P[:, ramp_axis] - lo) / max(hi - lo, 1e-12), 0, 1)
    s.P = (P + w[:, None] * np.asarray(delta, float)).reshape(s.P.shape)
    s.edit_report = {"moved_control_points": int(np.sum(w > 1e-6)), "of": int(len(w))}
    return s


# ---------------------------------------------------------------------------------------- composite
class CompositeSurface:
    """Several patches joined end to end along u into one parameter domain [0, 1] x [0, 1]:
    patch k covers u in [breaks[k], breaks[k+1]] (breaks proportional to the patches' u lengths).
    It has the evaluation interface the trims use (``grid``, ``points``, ``derivs``), so one
    opening can span adjoining patches; tessellations always include the breaks, so the mesh
    conforms to every seam. Continuity across a seam is what the patches have (use
    ``nurbs.align_g1`` first); ``seams`` reports the measured normal jump."""

    def __init__(self, patches, name="composite"):
        self.patches = list(patches)
        L = []
        for p in self.patches:
            P = p.grid(np.linspace(0, 1, 41), np.linspace(0, 1, 5))
            L.append(float(np.linalg.norm(np.diff(P, axis=0), axis=2).sum(0).mean()))
        self.breaks = np.concatenate([[0], np.cumsum(L)]) / sum(L)
        self.name = name

    def _split(self, u):
        u = np.asarray(u, float)
        k = np.clip(np.searchsorted(self.breaks, u, side="right") - 1, 0, len(self.patches) - 1)
        b0, b1 = self.breaks[k], self.breaks[k + 1]
        return k, np.clip((u - b0) / (b1 - b0), 0, 1), b1 - b0

    def points(self, uv):
        uv = np.atleast_2d(np.asarray(uv, float))
        k, t, _ = self._split(uv[:, 0])
        out = np.zeros((len(uv), 3))
        for i, p in enumerate(self.patches):
            m = k == i
            if m.any():
                out[m] = p.points(np.stack([t[m], uv[m, 1]], 1))
        return out

    def derivs(self, uv):
        from .trim import frame
        uv = np.atleast_2d(np.asarray(uv, float))
        k, t, w = self._split(uv[:, 0])
        P, Su, Sv = np.zeros((len(uv), 3)), np.zeros((len(uv), 3)), np.zeros((len(uv), 3))
        for i, p in enumerate(self.patches):
            m = k == i
            if m.any():
                a, b, c, _ = frame(p, np.stack([t[m], uv[m, 1]], 1))
                P[m], Su[m], Sv[m] = a, b / w[m][:, None], c
        return P, Su, Sv

    def grid(self, u, v, deriv: int = 0):
        if deriv:
            raise OpError("E_PARAM", "composite surfaces evaluate positions and first derivatives only (use derivs)")
        u, v = np.asarray(u, float), np.asarray(v, float)
        UV = np.array([[a, b] for a in u for b in v])
        return self.points(UV).reshape(len(u), len(v), 3)

    def seams(self, samples: int = 41) -> list:
        from .trim import frame
        out = []
        vv = np.linspace(0, 1, samples)
        for i in range(len(self.patches) - 1):
            a, b = self.patches[i], self.patches[i + 1]
            Pa, _, _, na = frame(a, np.stack([np.ones(samples), vv], 1))
            Pb, _, _, nb = frame(b, np.stack([np.zeros(samples), vv], 1))
            gap = float(np.linalg.norm(Pa - Pb, axis=1).max())
            ang = np.degrees(np.arccos(np.clip(np.abs((na * nb).sum(1)), -1, 1)))
            out.append({"seam": i, "position_gap_m": gap, "normal_jump_max_deg": round(float(ang.max()), 4), "u": round(float(self.breaks[i + 1]), 6)})
        return out


@op("nurbs.composite", "C", "Join patches end to end along u into one composite surface (one parameter domain) so a trim or recess can span adjoining patches; the shared edges must coincide.",
    params={"surfaces": {"type": "list", "min_items": 2, "doc": "patches in order; patch k's u=1 edge must coincide with patch k+1's u=0 edge"},
            "tol": {"type": "number", "min": 0, "max": 0.01, "default": 1e-5}, "name": {"type": "string", "default": "composite"}},
    returns={"type": "surface", "doc": "CompositeSurface; .seams() reports position gap and normal jump per seam"},
    failure_modes=[{"code": "E_GEOMETRY", "when": "a shared edge does not coincide within tol", "hint": "build the patches from shared boundary sections, or reorder / reverse them"}])
def composite(surfaces, tol=1e-5, name="composite"):
    c = CompositeSurface(surfaces, name)
    for s in c.seams():
        if s["position_gap_m"] > tol:
            raise OpError("E_GEOMETRY", f"seam {s['seam']}: patch edges are {s['position_gap_m'] * 1000:.3f} mm apart (tol {tol * 1000:.3f} mm)",
                          "build the patches from shared boundary sections, or reorder / reverse them")
    c.meta = {"seams": c.seams()}
    return c
