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


class GordonRegion:
    """Gordon surface from two s-curves (centre C(w), side E(w)) and w-curves W_k at nodes w_k.

    The side curve E has a corner where the wheel arch meets the panel seam. A plain linear
    blend (1 - s) C + s E would carry that corner across the whole region as a crease, so the
    interior blends against a smoothed copy of E and the exact E is restored only in a band
    next to the side boundary (``edge_band``): the corner stays on the boundary where it belongs.
    """

    def __init__(self, C, E, Ws, wnodes, ns: int = 241, nw: int = 241, edge_smooth: float = 0.05, edge_band: float = 0.25):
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
        self.table = SectionField(s, w, G)

    def __call__(self, s, w):
        return self.table(s, w)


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

    # ------------------------------------------------------------------ helpers (main region)
    def S(self, x, t):
        return self.field(x, t)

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
        for nm, deg in (("R142", rs["arch_angle_deg"]), ("R90", 90), ("R30", 30), ("RT1", aRT1), ("RB", aRB)):
            P(nm, *self.arch_uv(False, deg))
        L.edge("F150", "F90", self.arc(True, 150, 90)).tag = "arch"
        L.edge("F90", "F38", self.arc(True, 90, fs["arch_angle_deg"])).tag = "arch"
        L.edge("FT1", "F150", self.arc(True, aFT1, 150)).tag = "arch"
        L.edge("FB", "FT1", self.arc(True, aFB, aFT1)).tag = "arch"
        L.edge("R142", "R90", self.arc(False, rs["arch_angle_deg"], 90)).tag = "arch"
        L.edge("R90", "R30", self.arc(False, 90, 30)).tag = "arch"
        L.edge("RT1", "R30", self.arc(False, aRT1, 30)).tag = "arch"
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
        for a, b in (("F38", "K"), ("K", "HC"), ("HC", "LC"), ("R142", "Kr"), ("Kr", "DC"), ("DC", "DT")):
            L._get(a, b)[0].tag = "panel"
        tb = 0.012  # body target edge length
        tg = 0.020  # glass
        # --- lower body
        L.patch("fF_up_front", ["F90", "F38"], ["F38", "K"], ["CXF3", "K"], ["F90", "CXF3"], "fender_front", tb)
        L.patch("fF_up_rear", ["F150", "F90"], ["F90", "CXF3"], ["XF3", "CXF3"], ["F150", "XF3"], "fender_front", tb)
        L.patch("fF_low_rear", ["XF1", "FT1"], ["FT1", "F150"], ["XF3", "F150"], ["XF1", "XF3"], "fender_front", tb)
        L.patch("fF_rocker", ["XF0", "FB"], ["FB", "FT1"], ["XF1", "FT1"], ["XF0", "XF1"], "fender_front", tb)
        L.patch("fF_strip_front", ["CXF3", "K"], ["K", "HC"], ["CXF4", "HC"], ["CXF3", "CXF4"], "fender_front", tb)
        L.patch("fF_strip_rear", ["XF3", "CXF3"], ["CXF3", "CXF4"], ["XF4", "H4", "CXF4"], ["XF3", "XF4"], "fender_front", tb)
        L.patch("door_low", ["XR1", "XF1"], ["XF1", "XF3"], ["XR3", "XF3"], ["XR1", "XR3"], "door", tb)
        L.patch("door_strip", ["XR3", "XF3"], ["XF3", "XF4"], ["XR4", "G4", "A4", "XF4"], ["XR3", "XR4"], "door", tb)
        L.patch("sill", ["XR0", "XF0"], ["XF0", "XF1"], ["XR1", "XF1"], ["XR0", "XR1"], "sill", tb)
        L.patch("q_up_rear", ["R142", "R90"], ["R90", "CXR3"], ["Kr", "CXR3"], ["R142", "Kr"], "quarter", tb)
        L.patch("q_up_front", ["R90", "R30"], ["R30", "XR3"], ["CXR3", "XR3"], ["R90", "CXR3"], "quarter", tb)
        L.patch("q_low_front", ["RT1", "XR1"], ["XR1", "XR3"], ["R30", "XR3"], ["RT1", "R30"], "quarter", tb)
        L.patch("q_rocker", ["RB", "XR0"], ["XR0", "XR1"], ["RT1", "XR1"], ["RB", "RT1"], "quarter", tb)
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
        L.patch("hood", ["H4", "CXF4", "HC"], ["HC", "LC"], ["H1", "LC"], ["H4", "H1"], "hood", 0.014)
        L.patch("decklid", ["DC", "BL4"], ["BL4", "BL5", "BL1"], ["DT", "BL1"], ["DC", "DT"], "decklid", 0.014)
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
            top_uv = [L0._get("LC", "HC")[0].uv[::-1] if ("LC", "HC") in L0.edges else L0.edges[("HC", "LC")].uv[::-1],
                      L0.edges[("K", "HC")].uv[::-1] if ("K", "HC") in L0.edges else np.linspace(pts["HC"], pts["K"], 40)]
            fs = self.d["panels"]["front_seam"]
            low_deg = self.arch_angle_at_t(True, 0.0, -60, fs["arch_angle_deg"] - 5)
            side_uv = [self.arc(True, low_deg, fs["arch_angle_deg"], 48), np.linspace(pts["F38"], pts["K"], 40)]
        else:
            top_uv = [L0.edges[("DC", "DT")].uv[::-1], np.linspace(pts["DC"], pts["Kr"], 40)]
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
        G = GordonRegion(C, E, Ws, [0.0, 1 / 3, 2 / 3, 1.0])
        arch3 = self.S(side_uv[0][:, 0], side_uv[0][:, 1])
        w_arch = float(np.linalg.norm(np.diff(arch3, axis=0), axis=1).sum() / np.linalg.norm(np.diff(side3, axis=0), axis=1).sum())
        L = Layout("front" if front else "rear", lambda u, v: G(u, v))
        return L, {"C": C, "E": E, "G": G, "W": Ws, "w_arch": w_arch}

    def front_layout(self) -> Layout:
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
