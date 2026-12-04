"""Two-box sports-car body layout: main section field + Gordon-surface nose and tail regions.

All positions come from the design spec, so the same layout drives any car of this body family
(coupe, fastback, sedan with a different greenhouse spec). Regions:

* ``main``  - section field S(x, t): bonnet, wings, doors, sills, quarters, greenhouse, roof,
  boot lid. Wheel arches are cut out with arc edges tagged ``arch``.
* ``front`` - Gordon surface spanned by the nose centre profile, the main region's front boundary
  (bonnet leading edge, wing front edge, bumper seam, front of the arch) and plan-view curves
  with designed corner fullness. Carries grille, intake and headlamp openings.
* ``rear``  - the same construction for the tail: tail-lamp bar, plate recess.
"""

from __future__ import annotations

import math

import numpy as np

from .curves import SplineND, cubic_bezier, resample, smoothstep, unit
from .layout import Layout
from .spec import T_LANDMARKS as T
from .spec import DesignSpec, SectionField, Spline1D
from .surfacing.fields import Crease, SculptField, features_from_spec


def _outward(p: np.ndarray) -> np.ndarray:
    """Away from the car's long axis (used to orient sculpt displacement outward)."""
    c = np.stack([np.clip(p[:, 0], -1.25, 1.25), np.zeros(len(p)), np.full(len(p), 0.55)], 1)
    return p - c


class GordonRegion:
    """Gordon surface from two s-curves (centre C(w), side E(w)) and w-curves W_k at nodes w_k.

    The side curve E has a corner where the wheel arch meets the panel seam. A plain linear
    blend (1 - s) C + s E would carry that corner across the whole region as a crease, so the
    interior blends against a smoothed copy of E and the exact E is restored only in a band
    next to the side boundary (``edge_band``): the corner stays on the boundary where it belongs.
    """

    def __init__(self, C, E, Ws, wnodes, ns: int = 241, nw: int = 241, edge_smooth: float = 0.05, edge_band: float = 0.25,
                 mirror_band: float = 0.0):
        s = np.linspace(0, 1, ns)
        w = np.linspace(0, 1, nw)
        Cw, Ew = C(w), E(w)  # (nw, 3)
        Es = _smooth_rows(Ew, edge_smooth * (nw - 1)) if edge_smooth > 0 else Ew
        h = np.clip((s - (1 - edge_band)) / edge_band, 0, 1) if edge_band > 0 else s * 0
        h = h * h * (3 - 2 * h)
        h[-1] = 1.0
        Wk = [resample(np.asarray(W), ns) for W in Ws]
        basis = []
        for k in range(len(wnodes)):
            e = np.zeros(len(wnodes))
            e[k] = 1.0
            basis.append(Spline1D(np.array(wnodes), e)(w))
        phi = np.stack(basis, 1)  # (nw, K)

        def base(si, row_c, row_e, row_es):
            return ((1 - si)[:, None, None] * row_c[None] + si[:, None, None] * row_es[None]
                    + h[:, None, None] * (row_e - row_es)[None])
        G = base(s, Cw, Ew, Es)
        for k, wk in enumerate(wnodes):
            j = int(round(wk * (nw - 1)))
            bk = base(s, Cw[j:j + 1], Ew[j:j + 1], Es[j:j + 1])[:, 0, :]
            corr = Wk[k][:, None, :] - bk[:, None, :]
            G = G + corr * phi[None, :, k, None]
        if mirror_band > 0:
            G = _mirror_g1(G, s, mirror_band)
        self.table = SectionField(s, w, G)

    def __call__(self, s, w):
        return self.table(s, w)


def _mirror_g1(G: np.ndarray, s: np.ndarray, band: float) -> np.ndarray:
    """Make the region meet the symmetry plane (s = 0) at right angles: inside s < band the x and
    z coordinates are replaced by a cubic Hermite blend with zero slope at s = 0 that matches the
    original value and slope at s = band (C1). y is untouched, so the mirrored halves join G1."""
    k = int(np.searchsorted(s, band))
    if k < 3:
        return G
    G = G.copy()
    d = s[k]
    t = s[:k + 1] / d
    h01 = 3 * t ** 2 - 2 * t ** 3
    h11 = t ** 3 - t ** 2
    for c in (0, 2):
        p0 = G[0, :, c]
        p1 = G[k, :, c]
        m1 = (G[k + 1, :, c] - G[k - 1, :, c]) / (s[k + 1] - s[k - 1]) * d
        G[:k + 1, :, c] = p0[None] + h01[:, None] * (p1 - p0)[None] + h11[:, None] * m1[None]
    return G


def _smooth_rows(P: np.ndarray, sigma_samples: float) -> np.ndarray:
    """Gaussian smoothing along the rows of a polyline, with linear end extension."""
    r = max(1, int(3 * sigma_samples))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma_samples) ** 2)
    k /= k.sum()
    head = P[0] - (P[1:r + 1][::-1] - P[0])
    tail = P[-1] - (P[-r - 1:-1][::-1] - P[-1])
    ext = np.vstack([head, P, tail])
    return np.stack([np.convolve(ext[:, c], k, mode="valid") for c in range(P.shape[1])], 1)


def _curve_fn(pts: np.ndarray, n: int = 400):
    d = resample(np.asarray(pts, float), n)
    u = np.linspace(0, 1, n)

    def f(w):
        w = np.asarray(w, float)
        return np.stack([np.interp(w, u, d[:, k]) for k in range(3)], -1)
    return f


class CoupeBody:
    def __init__(self, spec: DesignSpec, dx: float = 0.004):
        self.spec = spec
        self.d = spec.data
        self.field = spec.main_field(dx=dx, n_per_seg=48)
        gh = self.d["greenhouse"]
        pn = self.d["panels"]
        self.band = gh["pillar_band"]
        self.gi = gh["dlo_bottom_inset"]
        # ---- V2 opt-in: sculpt fields and a feature-aligned side character line.
        sc = spec.sculpt
        self.cl = self.d.get("character_line")
        self.cl_info = self._character_line() if self.cl else None
        feats = features_from_spec(sc.get("main", []))
        if self.cl_info:
            feats.append(self.cl_info["feature"])
        self.sculpt_main = SculptField(feats, step=(0.03, 0.03), outward=_outward) if feats else None
        self.feature_lines = {"main": [], "front": [], "rear": []}
        if self.cl_info:
            self.feature_lines["main"].append({"name": self.cl_info["feature"].name, "path": self.cl_info["uv"]})

    # ------------------------------------------------------------------ helpers (main region)
    def S(self, x, t):
        if self.sculpt_main is None:
            return self.field(x, t)
        return self.sculpt_main.apply(self.field, x, t)

    # ------------------------------------------------------------------ V2 character line
    def _character_line(self) -> dict:
        """Side character line: a C2 curve z = c(x) in side view, converted to the main region's
        (x, t) parameters on the *base* field. It is both a sculpt ``Crease`` (lip above, concave
        scallop below) and a layout edge chain, so the crease is a mesh line."""
        cl = self.cl
        zc = Spline1D(np.array([p[0] for p in cl["z_of_x"]]), np.array([p[1] for p in cl["z_of_x"]]))
        x0, x1 = cl["x_range"]
        xs = np.linspace(x0, x1, 400)  # rear -> front (increasing x): the + side of the path is above
        uv = np.array([[x, self.field.t_at_z(float(x), float(zc(np.array([x]))[0]))] for x in xs])
        shape = {k: cl[k] for k in ("lip", "above_width", "depth", "below_width")}
        feat = Crease(name=cl.get("name", "side_character_line"), path=[tuple(p) for p in uv[::4]] + [tuple(uv[-1])],
                      end_taper=cl.get("end_taper", 0.15), **shape)
        return {"zc": zc, "uv": uv, "feature": feat}

    def _cl_arch_angle(self, front: bool, a_lo: float, a_hi: float) -> float:
        zc = self.cl_info["zc"]
        ds = np.linspace(a_lo, a_hi, 721)
        f = np.array([self.arch_xz(front, d)[1] - float(zc(np.array([self.arch_xz(front, d)[0]]))[0]) for d in ds])
        k = np.flatnonzero(np.sign(f[:-1]) != np.sign(f[1:]))
        if not len(k):
            raise ValueError("character line does not meet the wheel arch in the given angle range")
        k = k[0]
        return float(ds[k] + f[k] / (f[k] - f[k + 1]) * (ds[k + 1] - ds[k]))

    def _cl_cut(self, xcut) -> np.ndarray:
        """Intersection of the character line with a door cut x = xcut(t) (uv)."""
        uv = self.cl_info["uv"]
        g = uv[:, 0] - np.array([xcut(t) for t in uv[:, 1]])
        k = np.flatnonzero(np.sign(g[:-1]) != np.sign(g[1:]))
        if not len(k):
            raise ValueError("character line does not cross the door cut")
        k = k[0]
        f = g[k] / (g[k] - g[k + 1])
        return uv[k] + f * (uv[k + 1] - uv[k])

    def _cl_edge(self, L: Layout, a: str, b: str) -> None:
        """Edge a -> b along the character line (both nodes lie on it)."""
        uv = self.cl_info["uv"]
        pa, pb = L.points[a], L.points[b]
        lo, hi = sorted((pa[0], pb[0]))
        mid = uv[(uv[:, 0] > lo) & (uv[:, 0] < hi)]
        pts = np.vstack([[pa], mid if pa[0] < pb[0] else mid[::-1], [pb]])
        L.edge(a, b, pts)

    def arch_xz(self, front: bool, deg: float):
        cx, cz, r = self.spec.arch(front)
        a = math.radians(deg)
        return cx + r * math.cos(a), cz + r * math.sin(a)

    def arch_uv(self, front: bool, deg: float):
        x, z = self.arch_xz(front, deg)
        return np.array([x, self.field.t_at_z(x, z)])

    def arc(self, front: bool, d0: float, d1: float, n: int = 48):
        return np.array([self.arch_uv(front, d) for d in np.linspace(d0, d1, n)])

    def arch_angle_at_t(self, front: bool, t_level: float, d_lo: float, d_hi: float):
        """Angle on the arch whose point lies on the landmark line t = t_level."""
        ds = np.linspace(d_lo, d_hi, 241)
        diff = []
        for d in ds:
            x, z = self.arch_xz(front, d)
            diff.append(z - float(self.field(x, t_level)[2]))
        diff = np.array(diff)
        k = np.flatnonzero(np.sign(diff[:-1]) != np.sign(diff[1:]))
        if not len(k):
            raise ValueError("arch does not cross the requested landmark line")
        k = k[0]
        f = diff[k] / (diff[k] - diff[k + 1])
        return float(ds[k] + f * (ds[k + 1] - ds[k]))

    def tangent_x(self, x, t, h=0.004):
        return unit(self.S(x + h, t) - self.S(x - h, t))

    # ------------------------------------------------------------------ main region layout
    def main_layout(self) -> Layout:
        d, pn, gh = self.d, self.d["panels"], self.d["greenhouse"]
        L = Layout("main", lambda u, v: self.S(u, v))
        T0, T1, T2, T3, T4, T5, T6 = T
        T4g = T4 + self.gi / 0.35 * (T5 - T4)
        T5b = T5 - self.band / 0.35 * (T5 - T4)
        rake = pn["door_cut_rake"]
        xfd = lambda t: pn["front_door_cut_x"] + rake * (T3 - t) / T3  # noqa: E731
        xrd = lambda t: pn["rear_door_cut_x"] + rake * (T3 - t) / T3  # noqa: E731
        cxF, _, _ = self.spec.arch(True)
        cxR, _, _ = self.spec.arch(False)
        fs, rs = pn["front_seam"], pn["rear_seam"]
        P = L.point
        # Front arch nodes.
        aFT1 = self.arch_angle_at_t(True, T1, 150, 240)
        aFB = self.arch_angle_at_t(True, T0, aFT1, 260)
        for nm, deg in (("F38", fs["arch_angle_deg"]), ("F90", 90), ("F150", 150), ("FT1", aFT1), ("FB", aFB)):
            P(nm, *self.arch_uv(True, deg))
        # Rear arch nodes (front side of the rear arch is near 0 degrees).
        aRT1 = self.arch_angle_at_t(False, T1, 30, -60)
        aRB = self.arch_angle_at_t(False, T0, aRT1, -80)
        cl = self.cl_info is not None
        aR30 = self._cl_arch_angle(False, aRT1, 85) if cl else 30.0  # V2: the line ends on the rear arch here
        for nm, deg in (("R142", rs["arch_angle_deg"]), ("R90", 90), ("R30", aR30), ("RT1", aRT1), ("RB", aRB)):
            P(nm, *self.arch_uv(False, deg))
        L.edge("F150", "F90", self.arc(True, 150, 90)).tag = "arch"
        L.edge("F90", "F38", self.arc(True, 90, fs["arch_angle_deg"])).tag = "arch"
        if cl:
            aCF = self._cl_arch_angle(True, aFT1, 150)
            P("CAF", *self.arch_uv(True, aCF))
            L.edge("FT1", "CAF", self.arc(True, aFT1, aCF)).tag = "arch"
            L.edge("CAF", "F150", self.arc(True, aCF, 150)).tag = "arch"
            aRM = 0.5 * (aR30 + 90)
            P("RM", *self.arch_uv(False, aRM))
            L.edge("RM", "R90", self.arc(False, aRM, 90)).tag = "arch"
            L.edge("R30", "RM", self.arc(False, aR30, aRM)).tag = "arch"
        else:
            L.edge("FT1", "F150", self.arc(True, aFT1, 150)).tag = "arch"
            L.edge("R90", "R30", self.arc(False, 90, 30)).tag = "arch"
        L.edge("FB", "FT1", self.arc(True, aFB, aFT1)).tag = "arch"
        L.edge("R142", "R90", self.arc(False, rs["arch_angle_deg"], 90)).tag = "arch"
        L.edge("RT1", "R30", self.arc(False, aRT1, aR30)).tag = "arch"
        L.edge("RB", "RT1", self.arc(False, aRB, aRT1)).tag = "arch"
        # Seams, door cuts, landmark-line nodes.
        P("K", fs["top_x"], T3)
        hc_x = 2.10 if self.spec.x_front > 2.2 else self.spec.x_front - 0.18
        x_lip = self.field.xs[-1] - 0.04
        x_lip = min(x_lip, float(np.array(d["profile_top"])[0, 0]))
        P("HC", hc_x, T4)
        P("LC", x_lip, 1.0)
        tt = np.linspace(T4, 1.0, 40)
        L.edge("HC", "LC", np.stack([x_lip - (x_lip - hc_x) * ((1 - tt) / (1 - T4)) ** 1.6, tt], 1))
        P("Kr", rs["top_x"], T3)
        x_tail = float(np.array(d["profile_top"])[-1, 0]) + 0.005
        x_tail = max(x_tail, self.field.xs[0] + 0.01)
        dc_x = x_tail + 0.065
        P("DC", dc_x, T4)
        P("DT", x_tail, 1.0)
        L.edge("DC", "DT", np.stack([x_tail + (dc_x - x_tail) * ((1 - tt) / (1 - T4)) ** 1.6, tt], 1))
        for nm, fx, t in (("XF0", xfd, T0), ("XF1", xfd, T1), ("XF3", xfd, T3), ("XF4", xfd, T4),
                          ("XR0", xrd, T0), ("XR1", xrd, T1), ("XR3", xrd, T3), ("XR4", xrd, T4)):
            P(nm, fx(t), t)
        P("CXF3", cxF, T3); P("CXF4", cxF, T4); P("CXR3", cxR, T3); P("CXR4", cxR, T4)  # noqa: E702
        if cl:
            P("CF", *self._cl_cut(xfd))
            P("CR", *self._cl_cut(xrd))
            self._cl_edge(L, "R30", "CR")
            self._cl_edge(L, "CR", "CF")
            self._cl_edge(L, "CF", "CAF")
        for nm in ("XF0", "FB"):
            pass
        # Greenhouse nodes.
        ws, hd, rr, bl = gh["windshield_base_x"], gh["header_x"], gh["roof_rear_x"], gh["backlight_base_x"]
        hood_rear = pn["hood_rear_x"]
        x_g = ws["corner"] - 0.09
        dlo = np.array(gh["dlo_rear"])
        dlo_b, dlo_t = float(dlo[0, 0]), float(rr["corner"])
        bf = gh["b_pillar_x"] + gh["b_pillar_width"] / 2
        br = gh["b_pillar_x"] - gh["b_pillar_width"] / 2
        P("H4", hood_rear, T4); P("H1", hood_rear, 1.0)  # noqa: E702
        P("A4", ws["corner"], T4); P("A5", ws["corner"], T5); P("WB1", ws["center"], 1.0)  # noqa: E702
        P("G4", x_g, T4); P("G4g", x_g, T4g); P("G5b", x_g, T5b); P("G5", x_g, T5)  # noqa: E702
        P("BF4g", bf, T4g); P("BF5b", bf, T5b); P("BR4g", br, T4g); P("BR5b", br, T5b)  # noqa: E702
        P("D4", dlo_b, T4); P("DLB", dlo_b, T4g); P("DLT", dlo_t, T5b)  # noqa: E702
        P("HD5", hd["corner"], T5); P("HD1", hd["center"], 1.0)  # noqa: E702
        P("RR5", rr["corner"], T5); P("RR1", rr["center"], 1.0)  # noqa: E702
        P("BL4", bl["corner"], T4); P("BL5", bl["corner"], T5); P("BL1", bl["center"], 1.0)  # noqa: E702
        uu = np.linspace(0, 1, 40)
        # DLO rear curve (swept C-pillar line), from the belt strip top to the rail band bottom.
        fr = dlo[:, 1]
        xs_d = np.interp(uu, fr, dlo[:, 0])
        xs_d = xs_d + (dlo_t - dlo[-1, 0]) * uu
        L.edge("DLB", "DLT", np.stack([xs_d, T4g + (T5b - T4g) * uu], 1))
        # Windshield base, header, roof rear and backlight base: plan-curved lines in (x, t).
        def bow(a, b, ca, cb):
            t_ = np.linspace(T5, 1.0, 40)
            k = ((1 - t_) / (1 - T5)) ** 2
            return np.stack([cb + (ca - cb) * k, t_], 1)
        L.edge("A5", "WB1", bow("A5", "WB1", ws["corner"], ws["center"]))
        L.edge("HD5", "HD1", bow("HD5", "HD1", hd["corner"], hd["center"]))
        L.edge("RR5", "RR1", bow("RR5", "RR1", rr["corner"], rr["center"]))
        L.edge("BL5", "BL1", bow("BL5", "BL1", bl["corner"], bl["center"]))
        # Edge tags for single-owner boundaries.
        for a, b in (("XF0", "FB"), ("XR0", "XF0"), ("RB", "XR0")):
            L.edge(a, b).tag = "underside"
        # V2 (``panels.tip_split``): the fender and quarter strips end in a pointed tip where the
        # sloping seam K-HC (Kr-DC) meets the hood (decklid) cut. As one Coons patch that tip gives
        # a 169 deg corner at K and an 11 deg corner at HC, so the columns next to the seam run
        # almost parallel to it and the cells there are only ~3 mm wide across it: the panel-gap
        # shrink folds them (zero-width faces). Split each strip into a rectangle and a tip
        # triangle; the triangle is three quads around its centroid.
        #
        # ``panels.tip_seam_power`` p (V2, optional): the seam from K (Kr) to the hood (deck) corner
        # follows x(tau) = xK + (xHC - xK) (1 - (1 - tau)^p) instead of a straight parameter line,
        # so it arrives at the corner square to the hood cut (90 deg in parameter space) and the
        # fender (quarter) tip is blunt rather than an 11 deg sliver narrower than two panel gaps.
        tip = bool(pn.get("tip_split"))
        self._tip_seams = {}
        if tip:
            uvK, uvHC, uvKr, uvDC = (L.points[n].copy() for n in ("K", "HC", "Kr", "DC"))
            pws = pn.get("tip_seam_power", 1.0)
            pws = pws if isinstance(pws, dict) else {"front": pws, "rear": pws}

            def seam(a, b, tau, end="front"):
                tau = np.asarray(tau, float)
                pw = pws[end]
                if pw == "smoothstep":  # leaves K square to the crease and arrives square to the cut
                    f = tau * tau * (3 - 2 * tau)
                else:
                    f = 1 - (1 - tau) ** float(pw)
                return np.stack([a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * tau], -1)
            tau_a, tau_b = np.linspace(0, 0.5, 33), np.linspace(0.5, 1, 33)
            self._tip_seams = {"front": seam(uvK, uvHC, np.linspace(0, 1, 65)), "rear": seam(uvKr, uvDC, np.linspace(0, 1, 65), "rear")}
            P("KH", uvK[0], T4)
            uvKH = L.points["KH"]
            P("MKH", *seam(uvK, uvHC, 0.5)); P("MHK", *(0.5 * (uvHC + uvKH))); P("MKK", *(0.5 * (uvKH + uvK)))  # noqa: E702
            P("CNF", *((L.points["MKH"] + uvHC + uvKH + uvK) / 4))
            L.edge("K", "MKH", seam(uvK, uvHC, tau_a))
            L.edge("MKH", "HC", seam(uvK, uvHC, tau_b))
            uvBL = L.points["BL4"]
            P("MKD", *seam(uvKr, uvDC, 0.5, "rear")); P("MDB", *(0.5 * (uvDC + uvBL))); P("MBK", *(0.5 * (uvBL + uvKr)))  # noqa: E702
            P("CNR", *((L.points["MKD"] + uvDC + uvBL + uvKr) / 4))
            L.edge("Kr", "MKD", seam(uvKr, uvDC, tau_a, "rear"))
            L.edge("MKD", "DC", seam(uvKr, uvDC, tau_b, "rear"))
            panel_edges = (("F38", "K"), ("K", "MKH"), ("MKH", "HC"), ("HC", "LC"), ("R142", "Kr"), ("Kr", "MKD"), ("MKD", "DC"), ("DC", "DT"))
        else:
            panel_edges = (("F38", "K"), ("K", "HC"), ("HC", "LC"), ("R142", "Kr"), ("Kr", "DC"), ("DC", "DT"))
        for a, b in panel_edges:
            L._get(a, b)[0].tag = "panel"
        tb = 0.012  # body target edge length
        tg = 0.020  # glass
        # V2 (``panels.belt_support_strip`` dt): a strip of rows running along the belt crease
        # (t = T3 - dt .. T3) across the rear half of the front fender. Without it the fender's
        # lower-rear patch leaves the crease at the door cut (XF3) along an oblique diagonal, so its
        # rows cross the crease's rounded band at ~22 deg with long cells. A support loop, not a
        # density increase: the rows inside the strip run along the crease.
        bstrip = float(pn.get("belt_support_strip", 0.0)) if cl else 0.0
        if bstrip:
            P("XF3b", xfd(T3 - bstrip), T3 - bstrip)
            P("CXF3b", cxF, T3 - bstrip)
        x3 = "XF3b" if bstrip else "XF3"
        cx3 = ["CXF3b", "CXF3"] if bstrip else ["CXF3"]
        # --- lower body
        L.patch("fF_up_front", ["F90", "F38"], ["F38", "K"], ["CXF3", "K"], ["F90"] + cx3, "fender_front", tb)
        L.patch("fF_up_rear", ["F150", "F90"], ["F90", cx3[0]], [x3, cx3[0]], ["F150", x3], "fender_front", tb)
        if bstrip:
            L.patch("fF_belt_strip", ["XF3b", "CXF3b"], ["CXF3b", "CXF3"], ["XF3", "CXF3"], ["XF3b", "XF3"], "fender_front", tb)
        if cl:
            L.patch("fF_low_a", ["XF1", "FT1"], ["FT1", "CAF"], ["CF", "CAF"], ["XF1", "CF"], "fender_front", tb)
            L.patch("fF_low_b", ["CF", "CAF"], ["CAF", "F150"], [x3, "F150"], ["CF", x3], "fender_front", tb)
        else:
            L.patch("fF_low_rear", ["XF1", "FT1"], ["FT1", "F150"], ["XF3", "F150"], ["XF1", "XF3"], "fender_front", tb)
        L.patch("fF_rocker", ["XF0", "FB"], ["FB", "FT1"], ["XF1", "FT1"], ["XF0", "XF1"], "fender_front", tb)
        if tip:
            L.patch("fF_strip_front", ["CXF3", "K"], ["K", "MKK", "KH"], ["CXF4", "KH"], ["CXF3", "CXF4"], "fender_front", tb)
            L.patch("fF_tip_a", ["K", "MKH"], ["MKH", "CNF"], ["MKK", "CNF"], ["K", "MKK"], "fender_front", tb)
            L.patch("fF_tip_b", ["MKH", "HC"], ["HC", "MHK"], ["CNF", "MHK"], ["MKH", "CNF"], "fender_front", tb)
            L.patch("fF_tip_c", ["CNF", "MHK"], ["MHK", "KH"], ["MKK", "KH"], ["CNF", "MKK"], "fender_front", tb)
        else:
            L.patch("fF_strip_front", ["CXF3", "K"], ["K", "HC"], ["CXF4", "HC"], ["CXF3", "CXF4"], "fender_front", tb)
        L.patch("fF_strip_rear", ["XF3", "CXF3"], ["CXF3", "CXF4"], ["XF4", "H4", "CXF4"], ["XF3", "XF4"], "fender_front", tb)
        if cl:
            L.patch("door_a", ["XR1", "XF1"], ["XF1", "CF"], ["CR", "CF"], ["XR1", "CR"], "door", tb)
            L.patch("door_b", ["CR", "CF"], ["CF", "XF3b", "XF3"] if bstrip else ["CF", "XF3"], ["XR3", "XF3"], ["CR", "XR3"], "door", tb)
        else:
            L.patch("door_low", ["XR1", "XF1"], ["XF1", "XF3"], ["XR3", "XF3"], ["XR1", "XR3"], "door", tb)
        L.patch("door_strip", ["XR3", "XF3"], ["XF3", "XF4"], ["XR4", "G4", "A4", "XF4"], ["XR3", "XR4"], "door", tb)
        L.patch("sill", ["XR0", "XF0"], ["XF0", "XF1"], ["XR1", "XF1"], ["XR0", "XR1"], "sill", tb)
        L.patch("q_up_rear", ["R142", "R90"], ["R90", "CXR3"], ["Kr", "CXR3"], ["R142", "Kr"], "quarter", tb)
        if cl:
            L.patch("q_up_front", ["R90", "RM"], ["RM", "XR3"], ["CXR3", "XR3"], ["R90", "CXR3"], "quarter", tb)
            L.patch("q_mid_front", ["R30", "CR"], ["CR", "XR3"], ["RM", "XR3"], ["R30", "RM"], "quarter", tb)
            L.patch("q_low_front", ["RT1", "XR1"], ["XR1", "CR"], ["R30", "CR"], ["RT1", "R30"], "quarter", tb)
        else:
            L.patch("q_up_front", ["R90", "R30"], ["R30", "XR3"], ["CXR3", "XR3"], ["R90", "CXR3"], "quarter", tb)
            L.patch("q_low_front", ["RT1", "XR1"], ["XR1", "XR3"], ["R30", "XR3"], ["RT1", "R30"], "quarter", tb)
        L.patch("q_rocker", ["RB", "XR0"], ["XR0", "XR1"], ["RT1", "XR1"], ["RB", "RT1"], "quarter", tb)
        if tip:
            L.patch("q_strip_rear", ["Kr", "CXR3"], ["CXR3", "CXR4"], ["BL4", "CXR4"], ["Kr", "MBK", "BL4"], "quarter", tb)
            L.patch("q_tip_a", ["MKD", "Kr"], ["Kr", "MBK"], ["CNR", "MBK"], ["MKD", "CNR"], "quarter", tb)
            L.patch("q_tip_b", ["DC", "MKD"], ["MKD", "CNR"], ["MDB", "CNR"], ["DC", "MDB"], "quarter", tb)
            L.patch("q_tip_c", ["CNR", "MBK"], ["MBK", "BL4"], ["MDB", "BL4"], ["CNR", "MDB"], "quarter", tb)
        else:
            L.patch("q_strip_rear", ["Kr", "CXR3"], ["CXR3", "CXR4"], ["DC", "BL4", "CXR4"], ["Kr", "DC"], "quarter", tb)
        L.patch("q_strip_front", ["CXR3", "XR3"], ["XR3", "XR4"], ["CXR4", "D4", "XR4"], ["CXR3", "CXR4"], "quarter", tb)
        # --- upper body and greenhouse
        L.patch("sail", ["BL4", "CXR4", "D4"], ["D4", "DLB", "DLT", "RR5"], ["BL5", "RR5"], ["BL4", "BL5"], "quarter", tb)
        L.patch("belt_seal", ["D4", "XR4", "G4"], ["G4", "G4g"], ["DLB", "BR4g", "BF4g", "G4g"], ["D4", "DLB"], "trim_belt", tb)
        L.patch("mirror_sail", ["G4", "A4"], ["A4", "A5"], ["G5", "A5"], ["G4", "G4g", "G5b", "G5"], "pillars", tb)
        L.patch("door_glass", ["BF4g", "G4g"], ["G4g", "G5b"], ["BF5b", "G5b"], ["BF4g", "BF5b"], "glass_side", tg)
        L.patch("b_pillar", ["BR4g", "BF4g"], ["BF4g", "BF5b"], ["BR5b", "BF5b"], ["BR4g", "BR5b"], "trim_b_pillar", tb)
        L.patch("quarter_glass", ["DLB", "BR4g"], ["BR4g", "BR5b"], ["DLT", "BR5b"], ["DLB", "DLT"], "glass_side", tg)
        L.patch("rail_band", ["DLT", "BR5b", "BF5b", "G5b"], ["G5b", "G5"], ["RR5", "HD5", "G5"], ["DLT", "RR5"], "pillars", tb)
        L.patch("windshield", ["HD5", "G5", "A5"], ["A5", "WB1"], ["HD1", "WB1"], ["HD5", "HD1"], "glass_windshield", tg)
        L.patch("roof", ["RR5", "HD5"], ["HD5", "HD1"], ["RR1", "HD1"], ["RR5", "RR1"], "roof", 0.016)
        L.patch("backlight", ["BL5", "RR5"], ["RR5", "RR1"], ["BL1", "RR1"], ["BL5", "BL1"], "glass_rear", tg)
        L.patch("cowl", ["A4", "XF4", "H4"], ["H4", "H1"], ["WB1", "H1"], ["A4", "A5", "WB1"], "trim_cowl", tb)
        L.patch("hood", ["H4", "CXF4", "KH", "HC"] if tip else ["H4", "CXF4", "HC"], ["HC", "LC"], ["H1", "LC"], ["H4", "H1"], "hood", 0.014)
        L.patch("decklid", ["DC", "MDB", "BL4"] if tip else ["DC", "BL4"], ["BL4", "BL5", "BL1"], ["DT", "BL1"], ["DC", "DT"], "decklid", 0.014)
        # V2 (``panels.adaptive_edges``): curvature-adaptive sampling on named layout edges that
        # cross a designed crease, so the patch rows gather at the crease instead of crossing its
        # rounded band obliquely with long cells (same segment counts, feature-aligned spacing).
        for a, b, strength in pn.get("adaptive_edges", []):
            L._get(a, b)[0].adapt = float(strength)
        self.main_nodes = {k: v.copy() for k, v in L.points.items()}
        self._main_layout = L
        return L

    # ------------------------------------------------------------------ end regions
    def _boundary3d(self, chain_uv: list[np.ndarray]) -> np.ndarray:
        uv = np.vstack([c if i == 0 else c[1:] for i, c in enumerate(chain_uv)])
        uv = resample(uv, 600)
        return self.S(uv[:, 0], uv[:, 1])

    def end_region(self, front: bool) -> tuple[Layout, dict]:
        L0 = self._main_layout
        pts = L0.points
        sp = self.d["front" if front else "rear"]
        if front:
            tseam = getattr(self, "_tip_seams", {}).get("front")
            top_uv = [L0._get("LC", "HC")[0].uv[::-1] if ("LC", "HC") in L0.edges else L0.edges[("HC", "LC")].uv[::-1],
                      tseam[::-1] if tseam is not None else
                      L0.edges[("K", "HC")].uv[::-1] if ("K", "HC") in L0.edges else np.linspace(pts["HC"], pts["K"], 40)]
            fs = self.d["panels"]["front_seam"]
            low_deg = self.arch_angle_at_t(True, 0.0, -60, fs["arch_angle_deg"] - 5)
            side_uv = [self.arc(True, low_deg, fs["arch_angle_deg"], 48), np.linspace(pts["F38"], pts["K"], 40)]
        else:
            tseam = getattr(self, "_tip_seams", {}).get("rear")
            top_uv = [L0.edges[("DC", "DT")].uv[::-1], tseam[::-1] if tseam is not None else np.linspace(pts["DC"], pts["Kr"], 40)]
            rs = self.d["panels"]["rear_seam"]
            low_deg = self.arch_angle_at_t(False, 0.0, rs["arch_angle_deg"] + 5, 250)
            side_uv = [self.arc(False, low_deg, rs["arch_angle_deg"], 48), np.linspace(pts["R142"], pts["Kr"], 40)]
        top3 = self._boundary3d(top_uv)  # centre (w = 1) -> side corner
        side3 = self._boundary3d(side_uv)  # arch bottom (w = 0) -> side corner
        cp = np.array(sp["center_profile"])  # (z, x)
        cpts = np.stack([cp[:, 1], np.zeros(len(cp)), cp[:, 0]], 1)
        # Replace the last profile point by the real top-centre point so the regions meet.
        cpts = np.vstack([cpts[:-1], top3[:1]])
        cpts[-1, 1] = 0.0
        top3[0, 1] = 0.0
        C = _curve_fn(SplineND(cpts).sample(400))
        E = _curve_fn(side3)
        sweep = sp["plan_sweep"]
        full = sp["corner_fullness"]
        sgn = 1.0 if front else -1.0

        def wcurve(w):
            c0 = C(np.array([w]))[0]
            e0 = E(np.array([w]))[0]
            # Direction along the body side, heading away from this end of the car.
            idx = int(round(w * (len(side3) - 1)))
            uvs = resample(np.vstack([c if i == 0 else c[1:] for i, c in enumerate(side_uv)]), len(side3))
            te = -sgn * self.tangent_x(uvs[idx, 0], uvs[idx, 1])
            tc = unit(np.array([-sgn * sweep, 1.0, 0.0]))
            ch = np.linalg.norm(e0 - c0)
            return cubic_bezier(c0, c0 + tc * ch * 0.42, e0 - te * ch * full * 0.55, e0, np.linspace(0, 1, 300))

        Ws = [wcurve(0.0), wcurve(1 / 3), wcurve(2 / 3), top3]
        G = GordonRegion(C, E, Ws, [0.0, 1 / 3, 2 / 3, 1.0], mirror_band=sp.get("mirror_g1_band", 0.0))
        arch3 = self.S(side_uv[0][:, 0], side_uv[0][:, 1])
        w_arch = float(np.linalg.norm(np.diff(arch3, axis=0), axis=1).sum() / np.linalg.norm(np.diff(side3, axis=0), axis=1).sum())
        # Arc-length position of the hood (front) / deck (rear) corner node on the top boundary:
        # the boundary turns there, and the turn fans into the region along s = s_corner.
        corner = self.S(np.array([pts["HC" if front else "DC"][0]]), np.array([pts["HC" if front else "DC"][1]]))[0]
        seg = np.linalg.norm(np.diff(top3, axis=0), axis=1)
        kc = int(np.argmin(np.linalg.norm(top3 - corner, axis=1)))
        s_corner = float(seg[:kc].sum() / seg.sum())
        surf = lambda u, v: G(u, v)  # noqa: E731
        feats = features_from_spec(self.spec.sculpt.get("front" if front else "rear", []))
        sculpt = SculptField(feats, step=(0.02, 0.02), outward=_outward) if feats else None
        if sculpt is not None:
            surf = sculpt.wrap(G)
        L = Layout("front" if front else "rear", surf)
        return L, {"C": C, "E": E, "G": G, "W": Ws, "w_arch": w_arch, "s_corner": s_corner, "sculpt": sculpt}

    def front_layout(self) -> Layout:
        if self.d["front"].get("layout_v2"):
            return self._front_layout_v2()
        L, info = self.end_region(True)
        sp = self.d["front"]
        g, it, hl = sp["grille"], sp["intakes"], sp["headlamp"]
        S = [0.0, g["s"][1], hl["s"][0], it["s"][0], it["s"][1], hl["s"][1], 1.0]
        hl_w = lambda s: float(np.interp(s, [hl["s"][0], hl["s"][1]], hl["w_low"]))  # noqa: E731
        W = [0.0, it["w"][0], g["w"][0], it["w"][1], g["w"][1], None, 1.0]
        self._grid_layout(L, S, W, hl_w, {
            (0, 2): "void:grille", (0, 3): "void:grille",
            (3, 1): "void:intake", (3, 2): "void:intake",
            (2, 5): "void:headlamp", (3, 5): "void:headlamp", (4, 5): "void:headlamp",
        }, "front_bumper", side_tags={"bottom": "underside", "top": "panel", "right": "panel"}, w_arch=info["w_arch"])
        self.front_info = info
        return L

    def rear_layout(self) -> Layout:
        if self.d["rear"].get("layout_v2"):
            return self._rear_layout_v2()
        L, info = self.end_region(False)
        sp = self.d["rear"]
        tl, pr = sp["taillamp"], sp["plate_recess"]
        S = [0.0, 0.04, pr["s"][1], tl["s"][1], 1.0]
        tl_w = lambda s: float(np.interp(s, [tl["s"][0], tl["s"][1]], tl["w_low"]))  # noqa: E731
        W = [0.0, pr["w"][0], pr["w"][1], None, 1.0]
        self._grid_layout(L, S, W, tl_w, {
            (0, 1): "void:plate", (1, 1): "void:plate",
            (1, 3): "void:taillamp", (2, 3): "void:taillamp",
        }, "rear_bumper", side_tags={"bottom": "underside", "top": "panel", "right": "panel"}, w_arch=info["w_arch"])
        self.rear_info = info
        return L

    # ------------------------------------------------------------------ V2 fascias
    def _declare_end_lines(self, region: str, info: dict, lv: dict) -> None:
        """Feature lines of an end region: the corner column (s = s_corner, the fan of the
        hood/deck corner, a mesh column by construction) and any sculpt creases."""
        fl = self.feature_lines[region]
        w0 = lv.get("corner_line_from_w", 0.5)
        fl.append({"name": "hood_corner_line" if region == "front" else "deck_corner_line",
                   "path": np.array([[info["s_corner"], w0], [info["s_corner"], 1.0]])})
        if info["sculpt"] is not None:
            for ln in info["sculpt"].feature_lines():
                fl.append({"name": ln["name"], "path": np.asarray(ln["path"], float)})

    def _declare_belt_runout(self, L: Layout, front: bool, max_dist: float = 0.002) -> None:
        """V2 (``layout_v2.belt_runout_line``): the belt crease is designed to run past the seam
        corner K (Kr) and fade out over the end of the car (``belt.sharpness_x`` falls to 0 at
        x_end). The end region is filled from boundary curves sampled on the creased body side, so
        it carries that run-out, at the belt height, while the surface itself turns in plan.
        Declare it as a feature line: per station x between the seam corner and x_end, the point
        of the region surface at height ``belt_z(x)`` (outboard side), mapped into (s, w). Stations
        where no surface point lies within ``max_dist`` of (x, belt_z(x)) end the line. The
        mapping residuals and the line's extent are recorded in ``self.runout_report``."""
        bsx = np.asarray(self.d["belt"].get("sharpness_x", []), float)
        if not len(bsx):
            return
        x_seam = float(self.main_nodes["K" if front else "Kr"][0])
        side = bsx[bsx[:, 0] > x_seam] if front else bsx[bsx[:, 0] < x_seam]
        zero = side[side[:, 1] <= 0]
        if not len(zero):
            return
        x_end = float(zero[np.argmin(np.abs(zero[:, 0] - x_seam)), 0])
        xs = np.linspace(x_seam, x_end, 57)
        ss, ww = np.meshgrid(np.linspace(0, 1, 601), np.linspace(0, 1, 601))
        su, wu = ss.ravel(), ww.ravel()
        P = L.surface(su, wu)
        out = P[:, 1] > 0.3
        uv, res = [], []
        for x in xs:
            bz = float(self.spec.belt_z(x))
            d = np.hypot(P[:, 0] - x, P[:, 2] - bz)
            d[~out] = np.inf
            k = int(np.argmin(d))
            uv.append((su[k], wu[k]))
            res.append(float(d[k]))
        uv, res = np.array(uv), np.array(res)
        ok = res <= max_dist
        n = int(np.argmin(ok)) if not ok.all() else len(ok)
        region = "front" if front else "rear"
        self.runout_report = getattr(self, "runout_report", {})
        self.runout_report[region] = {"x_seam": round(x_seam, 4), "x_end": x_end, "stations": int(n), "of": len(xs),
                                      "max_residual_m": round(float(res[:n].max()), 5) if n else None,
                                      "declared_to_x": round(float(xs[n - 1]), 4) if n else None,
                                      "rule": "surface curve at belt_z(x) between the seam corner and belt.sharpness_x = 0"}
        if n >= 2:
            self.feature_lines[region].append({"name": "belt_crease_T3_runout", "path": uv[:n]})

    @staticmethod
    def _merge_cols(cols, s_corner, min_gap=0.03):
        """Insert the corner column; drop a design column closer than ``min_gap`` to it."""
        out = [c for c in cols if abs(c - s_corner) >= min_gap or c in (0.0, 1.0)]
        return sorted(set(out + [s_corner]))

    @staticmethod
    def _cell_labels(S, W, wfun, rects: dict, prefix: str) -> dict:
        """Grid cells covered by named rectangles in (s, w); a w bound may be "lamp" (the slanted
        lamp line). Returns {(i, j): prefix + name}."""
        out = {}
        for kind, rect in rects.items():
            (s0, s1), (w0, w1) = rect
            for i in range(len(S) - 1):
                for j in range(len(W) - 1):
                    sm = 0.5 * (S[i] + S[i + 1])
                    wl = wfun(sm) if W[j] is None else W[j]
                    wh = wfun(sm) if W[j + 1] is None else W[j + 1]
                    lo = wfun(sm) if w0 == "lamp" else w0
                    hi = wfun(sm) if w1 == "lamp" else w1
                    if s0 - 1e-9 <= S[i] and S[i + 1] <= s1 + 1e-9 and lo - 1e-9 <= wl and wh <= hi + 1e-9:
                        out[(i, j)] = prefix + kind
        return out

    def _end_layout_v2(self, front: bool) -> Layout:
        L, info = self.end_region(front)
        lv = self.d["front" if front else "rear"]["layout_v2"]
        lamp = lv["headlamp" if front else "taillamp"]
        wfun = lambda s: float(np.interp(s, lamp["s"], lamp["w_low"]))  # noqa: E731
        S = self._merge_cols(lv["columns"], info["s_corner"])
        W = [None if w == "lamp" else w for w in lv["rows"]]
        labels = self._cell_labels(S, W, wfun, lv.get("sub_panels", {}), "")
        labels.update(self._cell_labels(S, W, wfun, lv["voids"], "void:"))
        self._grid_layout(L, S, W, wfun, labels, "front_bumper" if front else "rear_bumper",
                          side_tags={"bottom": "underside", "top": "panel", "right": "panel"}, w_arch=info["w_arch"])
        self._declare_end_lines("front" if front else "rear", info, lv)
        if lv.get("belt_runout_line"):
            self._declare_belt_runout(L, front)
        if front:
            self.front_info = info
        else:
            self.rear_info = info
        return L

    def _front_layout_v2(self) -> Layout:
        return self._end_layout_v2(True)

    def _rear_layout_v2(self) -> Layout:
        return self._end_layout_v2(False)

    def _grid_layout(self, L: Layout, S, W, wfun, voids: dict, label: str, side_tags: dict, target: float = 0.012, w_arch: float = 0.0):
        """Tensor grid of patches over (s, w); W entries of None are the slanted lamp line."""
        name = lambda i, j: f"n{i}_{j}"  # noqa: E731
        for i, s in enumerate(S):
            for j, w in enumerate(W):
                L.point(name(i, j), s, wfun(s) if w is None else w)
        for i in range(len(S) - 1):
            for j in range(len(W) - 1):
                lab = voids.get((i, j), label)
                L.patch(f"{label}_{i}_{j}", [name(i, j), name(i + 1, j)], [name(i + 1, j), name(i + 1, j + 1)],
                        [name(i, j + 1), name(i + 1, j + 1)], [name(i, j), name(i, j + 1)], lab, target)
        for i in range(len(S) - 1):
            L._get(name(i, 0), name(i + 1, 0))[0].tag = side_tags["bottom"]
            L._get(name(i, len(W) - 1), name(i + 1, len(W) - 1))[0].tag = side_tags["top"]
        for j in range(len(W) - 1):
            e = L._get(name(len(S) - 1, j), name(len(S) - 1, j + 1))[0]
            mid = 0.5 * (L.points[e.a][1] + L.points[e.b][1])
            e.tag = "arch" if mid < w_arch else side_tags["right"]
