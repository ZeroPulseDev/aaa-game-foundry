"""Design intent of the Phase 2B.2.2 component benchmark (one spec, every lane reads it).

``intent(comp, spec)`` returns the designer's surface as a function (u, v) -> xyz: the analytic
base form plus the declared features, evaluated with the *same* feature classes the Phase 2B.2.1
library uses. Lane A meshes this field densely (the current method). Lanes B and C only sample it
at their sparse construction points (cage vertices / section curves) and let their own
representation (subdivision / B-splines) produce the surface in between.

For the default dimensions the base functions equal the library's ``fender_base``, ``door_base``
and ``hood_base`` exactly (checked by the regression tests), so lane A really is the unchanged
current method on the same design.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from ..automotive.surfacing.fields import Bump, Crease, Ridge, SculptField

ROOT = Path(__file__).resolve().parents[2]
SPEC_PATH = ROOT / "references/phase2b22/component_benchmark_spec.json"


def load_spec(path: Path | None = None) -> dict:
    return json.loads(Path(path or SPEC_PATH).read_text(encoding="utf-8"))


def variant_spec(spec: dict, comp: str) -> dict:
    """The component spec with its ``variant`` dimensions applied (reusability test)."""
    c = json.loads(json.dumps(spec["components"][comp]))
    var = c.get("variant", {})
    for k, v in var.items():
        if isinstance(v, dict):
            c[k].update(v)
        else:
            c["base"][k] = v
    return c


# --------------------------------------------------------------------------------------- bases
def side_base(b: dict):
    """Side panels (fender, door, intake): x = L u, z = z0 + H v, y = y0 + bow sin(pi u)
    - curve (v - curve_v)^2 [- tumble max(v - tumble_v, 0)^2]."""
    L, z0, H, y0, bow, cur, cv = b["length"], b["z0"], b["height"], b["y0"], b["bow"], b["curve"], b["curve_v"]
    tb, tv = b.get("tumble", 0.0), b.get("tumble_v", 1.0)

    def f(u, v):
        u, v = np.asarray(u, float), np.asarray(v, float)
        x = L * u
        z = z0 + H * v
        y = y0 + bow * np.sin(np.pi * u) - cur * (v - cv) ** 2 - tb * np.clip(v - tv, 0, None) ** 2
        return np.stack(np.broadcast_arrays(x, y, z), -1)
    return f


def hood_base(b: dict):
    L, W, z0, cr, r1, r2 = b["length"], b["width"], b["z0"], b["crown"], b["rise"], b["rise2"]

    def f(u, v):
        u, v = np.asarray(u, float), np.asarray(v, float)
        y = -W / 2 + W * u
        x = L * v
        z = z0 + cr * (1 - (2 * u - 1) ** 2) + r1 * v - r2 * v * v
        return np.stack(np.broadcast_arrays(x, y, z), -1)
    return f


def base_fn(comp: str, c: dict):
    return hood_base(c["base"]) if comp == "hood" else side_base(c["base"])


# --------------------------------------------------------------------------------------- features
def arch_uv(c: dict, r: float, ang):
    b, a = c["base"], c["arch"]
    ang = np.asarray(ang, float)
    return np.stack([(a["center_x"] + r * np.sin(ang)) / b["length"], (a["center_z"] + r * np.cos(ang) - b["z0"]) / b["height"]], -1)


def crease_v(c: dict):
    f = [x for x in c["features"] if x["type"] == "crease_line"][0]
    return lambda u: f["v0"] + f["rise"] * np.asarray(u, float)


def features(comp: str, c: dict) -> list:
    out = []
    for f in c["features"]:
        t = f["type"]
        if t == "bump":
            out.append(Bump(name=f["name"], center=tuple(f["center_uv"]), radii=tuple(f["radii_m"]), height=f["height"]))
        elif t == "arch_lip":
            R = c["arch"]["radius"] + f["radius_offset"]
            th = math.acos(max(-1.0, min(1.0, (c["base"]["z0"] - c["arch"]["center_z"]) / c["arch"]["radius"])))
            path = [tuple(p) for p in arch_uv(c, R, np.linspace(-th - 0.35, th + 0.35, 71))]
            out.append(Ridge(name=f["name"], path=path, width=f["width"], height=f["height"]))
        elif t == "crease_line":
            cv = crease_v(c)
            out.append(Crease(name=f["name"], path=[(-0.05, float(cv(-0.05))), (1.05, float(cv(1.05)))], lip=f["lip"],
                              above_width=f["above_width"], depth=f["depth"], below_width=f["below_width"]))
        elif t == "ridge_v":
            out.append(Ridge(name=f["name"], path=[(0.0, f["v"]), (1.0, f["v"])], width=f["width"], height=f["height"], end_taper=0.05))
        elif t == "crease_u":
            p = [(f["u"], -0.05), (f["u"], 1.05)] if f["facing"] < 0 else [(f["u"], 1.05), (f["u"], -0.05)]
            out.append(Crease(name=f["name"], path=p, lip=f["lip"], above_width=f["above_width"], depth=f["depth"], below_width=f["below_width"]))
    return out


def outward_dir(comp: str):
    d = np.array([0.0, 0.0, 1.0]) if comp == "hood" else np.array([0.0, 1.0, 0.0])
    return lambda p: np.tile(d, (len(p), 1))


def intent(comp: str, c: dict, overrides: dict | None = None):
    """Design-intent surface (u, v) -> xyz. ``overrides``: {feature name: {field: value}}."""
    feats = features(comp, c)
    for f in feats:
        for k, v in (overrides or {}).get(f.name, {}).items():
            setattr(f, k, v)
    sc = SculptField(feats, outward=outward_dir(comp))
    return sc.wrap(base_fn(comp, c)), sc


def declared_lines_uv(comp: str, c: dict) -> dict:
    """Declared feature lines (designed tangent breaks / boundaries) in (u, v)."""
    if comp == "door":
        cv = crease_v(c)
        u = np.linspace(0, 1, 60)
        return {"shoulder_line": np.stack([u, cv(u)], 1)}
    if comp == "hood":
        v = np.linspace(0, 1, 60)
        return {f["name"]: np.stack([np.full(60, f["u"]), v], 1) for f in c["features"] if f["type"] == "crease_u"}
    if comp == "fender":
        th = math.acos((c["base"]["z0"] - c["arch"]["center_z"]) / c["arch"]["radius"])
        return {"arch_edge": arch_uv(c, c["arch"]["radius"], np.linspace(-th, th, 90))}
    if comp == "intake":
        return {"outline": rounded_outline(c["outline_uv"], c["corner_radius_uv"])}
    return {}


def rounded_outline(corners, radius: float, per_corner: int = 10) -> np.ndarray:
    """Closed polygon with circular corner fillets (uv), counter-clockwise as given."""
    P = np.asarray(corners, float)
    out = []
    n = len(P)
    for i in range(n):
        a, b, c = P[i - 1], P[i], P[(i + 1) % n]
        d1 = (a - b) / np.linalg.norm(a - b)
        d2 = (c - b) / np.linalg.norm(c - b)
        ang = math.acos(np.clip(d1 @ d2, -1, 1))
        t = radius / math.tan(ang / 2)
        p1, p2 = b + d1 * t, b + d2 * t
        bis = (d1 + d2) / np.linalg.norm(d1 + d2)
        cen = b + bis * (radius / math.sin(ang / 2))
        a1 = math.atan2(*(p1 - cen)[::-1])
        a2 = math.atan2(*(p2 - cen)[::-1])
        da = (a2 - a1 + math.pi) % (2 * math.pi) - math.pi
        for k in range(per_corner + 1):
            th = a1 + da * k / per_corner
            out.append(cen + radius * np.array([math.cos(th), math.sin(th)]))
    return np.array(out)


def rounded_outline_metric(corners_uv, radius_m: float, scale_uv, per_corner: int = 10) -> np.ndarray:
    """Rounded outline whose corner radius is in metres although the corners are given in an
    anisotropic (u, v) domain: round in the metric-scaled domain (u * su, v * sv), then unscale."""
    S = np.asarray(scale_uv, float)
    return rounded_outline(np.asarray(corners_uv, float) * S, radius_m, per_corner) / S


def handle_corner_radius_m(c: dict) -> float:
    h = c["handle"]
    return h["corner_frac"] * (h["dv1"] - h["dv0"]) * 0.5 * c["base"]["height"]


def reference_curves(comp: str, c: dict, F) -> dict:
    """Key curves of the design intent in 3D (the reference every lane is measured against)."""
    out = {}
    g = np.linspace(0, 1, 200)
    for name in c["reference_curves"]:
        if name.startswith("section_u"):
            u = float(name[9:])
            v = g
            if comp == "fender":  # stop at the arch
                a = c["arch"]
                x = u * c["base"]["length"]
                dz = math.sqrt(max(a["radius"] ** 2 - (x - a["center_x"]) ** 2, 0.0))
                vmin = (a["center_z"] + dz - c["base"]["z0"]) / c["base"]["height"] + 0.01
                v = np.linspace(min(max(vmin, 0.0), 0.99), 1, 200)
            if comp == "door":
                h = c["handle"]
                if h["u0"] - 0.02 <= u <= h["u1"] + 0.02:
                    continue
            if comp == "intake":
                continue
            out[name] = F(np.full_like(v, u), v)
        elif name.startswith("section_v"):
            v = float(name[9:])
            out[name] = F(g, np.full_like(g, v))
        elif name == "centre_line":
            out[name] = F(np.full_like(g, 0.5), g)
        elif name in ("crease_R", "crease_L"):
            f = [x for x in c["features"] if x["type"] == "crease_u" and x["name"].endswith(name[-1])][0]
            out[name] = F(np.full_like(g, f["u"]), g)
        elif name == "shoulder_line":
            out[name] = F(g, crease_v(c)(g))
        elif name == "arch_edge":
            th = math.acos((c["base"]["z0"] - c["arch"]["center_z"]) / c["arch"]["radius"])
            uv = arch_uv(c, c["arch"]["radius"], np.linspace(-th, th, 200))
            out[name] = F(uv[:, 0], uv[:, 1])
        elif name == "haunch_crown":
            f = [x for x in c["features"] if x["name"] == "haunch"][0]
            u = np.linspace(f["center_uv"][0] - 0.25, f["center_uv"][0] + 0.25, 100)
            out[name] = F(u, np.full_like(u, f["center_uv"][1]))
        elif name == "outline":
            o = rounded_outline(c["outline_uv"], c["corner_radius_uv"])
            out[name] = F(o[:, 0], o[:, 1])
    return out
