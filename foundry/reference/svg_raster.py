"""Minimal, dependency-free SVG reader for line-drawing ingestion.

Parses ``<path>``, ``<rect>``, ``<circle>``, ``<ellipse>``, ``<line>``, ``<polyline>`` and
``<polygon>`` elements with nested ``transform`` attributes, flattens every curve (cubic and
quadratic Béziers, elliptical arcs) into polylines in user units, and rasterises the strokes
with Pillow. Only geometry is read: scripts, external references, filters and text are ignored,
so a hostile SVG cannot execute anything or pull remote content.
"""

from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

import numpy as np

_NUM = re.compile(r"[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?")
_CMD = re.compile(r"([MmLlHhVvCcSsQqTtAaZz])|([-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?)")
_UNITS = {"px": 1.0, "pt": 1.25, "pc": 15.0, "mm": 3.543307, "cm": 35.43307, "in": 90.0, "": 1.0}


@dataclass
class Stroke:
    points: np.ndarray  # (N, 2) in document user units after transforms
    closed: bool
    width: float  # stroke width in user units (already scaled by the transform)
    element_id: str = ""
    filled: bool = False


@dataclass
class SvgDocument:
    width: float
    height: float
    view_box: tuple[float, float, float, float]
    unit: str
    strokes: list[Stroke] = field(default_factory=list)
    ignored_elements: dict[str, int] = field(default_factory=dict)
    texts: list[dict] = field(default_factory=list)  # {"text", "x", "y"} annotations, never rendered

    def bounds(self) -> tuple[float, float, float, float]:
        pts = np.vstack([s.points for s in self.strokes]) if self.strokes else np.zeros((1, 2))
        return float(pts[:, 0].min()), float(pts[:, 1].min()), float(pts[:, 0].max()), float(pts[:, 1].max())


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _parse_length(text: str | None, default: float) -> tuple[float, str]:
    if not text:
        return default, ""
    m = re.match(r"\s*([-+]?[\d.eE+-]+)\s*([a-z%]*)", text)
    if not m:
        return default, ""
    unit = m.group(2)
    return float(m.group(1)) * _UNITS.get(unit, 1.0), unit


def parse_transform(text: str | None) -> np.ndarray:
    mat = np.eye(3)
    if not text:
        return mat
    for name, args in re.findall(r"(\w+)\s*\(([^)]*)\)", text):
        v = [float(x) for x in _NUM.findall(args)]
        t = np.eye(3)
        if name == "matrix" and len(v) == 6:
            t = np.array([[v[0], v[2], v[4]], [v[1], v[3], v[5]], [0, 0, 1.0]])
        elif name == "translate":
            t[0, 2], t[1, 2] = v[0], (v[1] if len(v) > 1 else 0.0)
        elif name == "scale":
            t[0, 0], t[1, 1] = v[0], (v[1] if len(v) > 1 else v[0])
        elif name == "rotate":
            a = math.radians(v[0])
            r = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1.0]])
            if len(v) == 3:
                c = np.array([[1, 0, v[1]], [0, 1, v[2]], [0, 0, 1.0]])
                ci = np.array([[1, 0, -v[1]], [0, 1, -v[2]], [0, 0, 1.0]])
                r = c @ r @ ci
            t = r
        elif name == "skewX":
            t[0, 1] = math.tan(math.radians(v[0]))
        elif name == "skewY":
            t[1, 0] = math.tan(math.radians(v[0]))
        mat = mat @ t
    return mat


def _style(el: ET.Element) -> dict[str, str]:
    out = {k: el.attrib[k] for k in ("stroke", "fill", "stroke-width", "display", "visibility") if k in el.attrib}
    for part in el.attrib.get("style", "").split(";"):
        if ":" in part:
            k, v = part.split(":", 1)
            out[k.strip()] = v.strip()
    return out


def _bezier(p0, p1, p2, p3, tol):
    chord = np.linalg.norm(p3 - p0) + np.linalg.norm(p1 - p0) + np.linalg.norm(p2 - p1) + np.linalg.norm(p3 - p2)
    n = max(2, min(200, int(chord / tol) + 1))
    t = np.linspace(0, 1, n)[1:, None]
    return ((1 - t) ** 3) * p0 + 3 * ((1 - t) ** 2) * t * p1 + 3 * (1 - t) * t * t * p2 + t ** 3 * p3


def _arc(p0, rx, ry, phi, large, sweep, p1, tol):
    """SVG elliptical arc endpoint parameterisation (SVG 1.1 implementation notes F.6)."""
    if np.allclose(p0, p1):
        return np.empty((0, 2))
    rx, ry = abs(rx), abs(ry)
    if rx == 0 or ry == 0:
        return p1[None, :]
    cphi, sphi = math.cos(math.radians(phi)), math.sin(math.radians(phi))
    dx, dy = (p0 - p1) / 2.0
    x1 = cphi * dx + sphi * dy
    y1 = -sphi * dx + cphi * dy
    lam = (x1 * x1) / (rx * rx) + (y1 * y1) / (ry * ry)
    if lam > 1:
        rx, ry = rx * math.sqrt(lam), ry * math.sqrt(lam)
    num = rx * rx * ry * ry - rx * rx * y1 * y1 - ry * ry * x1 * x1
    den = rx * rx * y1 * y1 + ry * ry * x1 * x1
    coef = math.sqrt(max(0.0, num / den)) if den else 0.0
    if large == sweep:
        coef = -coef
    cx1, cy1 = coef * rx * y1 / ry, -coef * ry * x1 / rx
    cx = cphi * cx1 - sphi * cy1 + (p0[0] + p1[0]) / 2
    cy = sphi * cx1 + cphi * cy1 + (p0[1] + p1[1]) / 2

    def ang(u, v):
        a = math.atan2(u[0] * v[1] - u[1] * v[0], u[0] * v[0] + u[1] * v[1])
        return a

    th1 = ang((1, 0), ((x1 - cx1) / rx, (y1 - cy1) / ry))
    dth = ang(((x1 - cx1) / rx, (y1 - cy1) / ry), ((-x1 - cx1) / rx, (-y1 - cy1) / ry))
    if not sweep and dth > 0:
        dth -= 2 * math.pi
    elif sweep and dth < 0:
        dth += 2 * math.pi
    n = max(2, min(360, int(abs(dth) * max(rx, ry) / tol) + 1))
    t = th1 + dth * np.linspace(0, 1, n)[1:]
    xs = cx + rx * np.cos(t) * cphi - ry * np.sin(t) * sphi
    ys = cy + rx * np.cos(t) * sphi + ry * np.sin(t) * cphi
    return np.stack([xs, ys], axis=1)


def parse_path_d(d: str, tol: float = 0.25) -> list[tuple[np.ndarray, bool]]:
    """Flatten an SVG path ``d`` string into ``(points, closed)`` subpaths (untransformed)."""
    tokens = [(m.group(1), m.group(2)) for m in _CMD.finditer(d)]
    subpaths: list[tuple[np.ndarray, bool]] = []
    cur = np.zeros(2)
    start = np.zeros(2)
    pts: list[np.ndarray] = []
    last_ctrl = None
    last_cmd = ""
    i = 0
    cmd = ""

    def flush(closed: bool):
        nonlocal pts
        if len(pts) >= 2:
            subpaths.append((np.vstack(pts), closed))
        pts = []

    def nums(k):
        nonlocal i
        out = []
        while len(out) < k:
            if i >= len(tokens) or tokens[i][1] is None:
                raise ValueError("truncated path data")
            out.append(float(tokens[i][1]))
            i += 1
        return out

    while i < len(tokens):
        if tokens[i][0]:
            cmd = tokens[i][0]
            i += 1
            if cmd in "Zz":
                if pts:
                    pts.append(start[None, :].copy())
                flush(True)
                cur = start.copy()
                last_cmd = cmd
                continue
        elif not cmd or cmd in "Zz":
            raise ValueError("numbers without a drawing command in path data")
        rel = cmd.islower()
        c = cmd.upper()
        base = cur if rel else np.zeros(2)
        if c == "M":
            x, y = nums(2)
            flush(False)
            cur = base + (x, y)
            start = cur.copy()
            pts = [cur[None, :].copy()]
            cmd = "l" if rel else "L"  # implicit lineto after the first pair
        elif c == "L":
            x, y = nums(2)
            cur = base + (x, y)
            pts.append(cur[None, :].copy())
        elif c == "H":
            (x,) = nums(1)
            cur = np.array([(cur[0] + x) if rel else x, cur[1]])
            pts.append(cur[None, :].copy())
        elif c == "V":
            (y,) = nums(1)
            cur = np.array([cur[0], (cur[1] + y) if rel else y])
            pts.append(cur[None, :].copy())
        elif c == "C":
            v = nums(6)
            p1, p2, p3 = base + v[0:2], base + v[2:4], base + v[4:6]
            pts.append(_bezier(cur, p1, p2, p3, tol))
            last_ctrl, cur = p2, p3
        elif c == "S":
            v = nums(4)
            p1 = 2 * cur - last_ctrl if last_cmd.upper() in ("C", "S") and last_ctrl is not None else cur
            p2, p3 = base + v[0:2], base + v[2:4]
            pts.append(_bezier(cur, p1, p2, p3, tol))
            last_ctrl, cur = p2, p3
        elif c == "Q":
            v = nums(4)
            q, p3 = base + v[0:2], base + v[2:4]
            pts.append(_bezier(cur, cur + 2 / 3 * (q - cur), p3 + 2 / 3 * (q - p3), p3, tol))
            last_ctrl, cur = q, p3
        elif c == "T":
            v = nums(2)
            q = 2 * cur - last_ctrl if last_cmd.upper() in ("Q", "T") and last_ctrl is not None else cur
            p3 = base + v[0:2]
            pts.append(_bezier(cur, cur + 2 / 3 * (q - cur), p3 + 2 / 3 * (q - p3), p3, tol))
            last_ctrl, cur = q, p3
        elif c == "A":
            v = nums(7)
            p3 = base + v[5:7]
            seg = _arc(cur, v[0], v[1], v[2], int(v[3]), int(v[4]), p3, tol)
            if len(seg):
                pts.append(seg)
            cur = p3
        if not pts:
            pts = [cur[None, :].copy()]
        last_cmd = c
    flush(False)
    return subpaths


def _apply(mat: np.ndarray, pts: np.ndarray) -> np.ndarray:
    h = np.hstack([pts, np.ones((len(pts), 1))])
    return (h @ mat.T)[:, :2]


def load_svg(path_or_text: str, tol: float = 0.25) -> SvgDocument:
    text = path_or_text
    if not path_or_text.lstrip().startswith("<"):
        with open(path_or_text, "r", encoding="utf-8") as fh:
            text = fh.read()
    # Refuse DTD entity expansion (billion-laughs) before parsing.
    if "<!ENTITY" in text:
        raise ValueError("SVG with DTD entities is not accepted")
    root = ET.fromstring(text)
    w, unit = _parse_length(root.attrib.get("width"), 0.0)
    h, _ = _parse_length(root.attrib.get("height"), 0.0)
    if unit == "%":
        w, h, unit = 0.0, 0.0, "px"
    vb = root.attrib.get("viewBox")
    if vb:
        vbx = tuple(float(x) for x in _NUM.findall(vb))
    else:
        vbx = (0.0, 0.0, w, h)
    doc = SvgDocument(width=w or vbx[2], height=h or vbx[3], view_box=vbx, unit=unit or "px")
    skip = {"metadata", "defs", "namedview", "title", "desc", "script", "style", "image", "clipPath", "mask", "pattern", "symbol", "marker", "linearGradient", "radialGradient"}
    ids = {el.attrib["id"]: el for el in root.iter() if "id" in el.attrib}

    def ref_id(value: str | None) -> str | None:
        if not value:
            return None
        m = re.search(r"#([^)\s]+)", value)
        return m.group(1) if m else None

    def walk(el: ET.Element, mat: np.ndarray, inherited: dict[str, str], depth: int = 0, via_ref: bool = False):
        tag = _local(el.tag)
        if depth > 16:
            doc.ignored_elements["reference_depth_limit"] = doc.ignored_elements.get("reference_depth_limit", 0) + 1
            return
        if tag in skip and not via_ref:
            doc.ignored_elements[tag] = doc.ignored_elements.get(tag, 0) + 1
            return
        st = dict(inherited)
        st.update(_style(el))
        if st.get("display") == "none" or st.get("visibility") == "hidden":
            return
        m = mat @ parse_transform(el.attrib.get("transform"))
        if tag == "text":
            tx = _apply(m, np.array([[float(el.attrib.get("x", 0)), float(el.attrib.get("y", 0))]]))[0]
            doc.texts.append({"text": "".join(el.itertext()).strip(), "x": float(tx[0]), "y": float(tx[1])})
            return
        if tag == "use":
            target = ids.get(ref_id(el.attrib.get("{http://www.w3.org/1999/xlink}href") or el.attrib.get("href")) or "")
            if target is not None:
                t = np.eye(3)
                t[0, 2], t[1, 2] = float(el.attrib.get("x", 0)), float(el.attrib.get("y", 0))
                walk(target, m @ t, st, depth + 1, via_ref=True)
            return
        mask = ids.get(ref_id(el.attrib.get("mask")) or "")
        if mask is not None:
            # A mask limits paint to the mask's own shapes: keep their geometry, drop the masked fill.
            doc.ignored_elements["masked_fill_replaced_by_mask_geometry"] = doc.ignored_elements.get("masked_fill_replaced_by_mask_geometry", 0) + 1
            for ch in mask:
                walk(ch, m, st, depth + 1, via_ref=True)
            return
        scale = math.sqrt(abs(np.linalg.det(m[:2, :2]))) or 1.0
        subs: list[tuple[np.ndarray, bool]] = []
        a = el.attrib
        f = lambda k, d=0.0: float(_NUM.findall(a.get(k, str(d)))[0]) if a.get(k) else d  # noqa: E731
        if tag == "path" and a.get("d"):
            subs = parse_path_d(a["d"], tol / scale)
        elif tag == "rect":
            x, y, rw, rh = f("x"), f("y"), f("width"), f("height")
            subs = [(np.array([[x, y], [x + rw, y], [x + rw, y + rh], [x, y + rh], [x, y]]), True)]
        elif tag in ("circle", "ellipse"):
            cx, cy = f("cx"), f("cy")
            rx = f("r") if tag == "circle" else f("rx")
            ry = f("r") if tag == "circle" else f("ry")
            n = max(16, int(2 * math.pi * max(rx, ry) * scale / tol))
            t = np.linspace(0, 2 * math.pi, n)
            subs = [(np.stack([cx + rx * np.cos(t), cy + ry * np.sin(t)], 1), True)]
        elif tag == "line":
            subs = [(np.array([[f("x1"), f("y1")], [f("x2"), f("y2")]]), False)]
        elif tag in ("polyline", "polygon"):
            v = [float(x) for x in _NUM.findall(a.get("points", ""))]
            p = np.array(v[: len(v) // 2 * 2]).reshape(-1, 2)
            if tag == "polygon" and len(p):
                p = np.vstack([p, p[:1]])
            subs = [(p, tag == "polygon")]
        stroke = st.get("stroke", "none")
        fill = st.get("fill", "black" if tag != "line" else "none")
        sw, _ = _parse_length(st.get("stroke-width"), 1.0)
        for pts, closed in subs:
            if len(pts) < 2:
                continue
            if stroke == "none" and fill == "none":
                continue
            if stroke == "none" and fill.lower() in ("#fff", "#ffffff", "white", "rgb(255, 255, 255)"):
                doc.ignored_elements["background_fill"] = doc.ignored_elements.get("background_fill", 0) + 1
                continue
            doc.strokes.append(Stroke(points=_apply(m, pts), closed=closed, width=(sw * scale if stroke != "none" else 0.0),
                                      element_id=a.get("id", ""), filled=(fill not in ("none", "transparent"))))
        for ch in el:
            walk(ch, m, {k: v for k, v in st.items() if k not in ("display",)}, depth, via_ref)

    walk(root, np.eye(3), {})
    return doc


def rasterize(doc: SvgDocument, px_per_unit: float, margin_px: int = 8, min_width_px: float = 1.0):
    """Draw every stroke black on white. Returns ``(PIL.Image 'L', transform)`` where
    ``transform`` maps document units → pixels as ``px = (pt - origin) * px_per_unit + margin``."""
    from PIL import Image, ImageDraw

    x0, y0, x1, y1 = doc.bounds()
    wpx = int(math.ceil((x1 - x0) * px_per_unit)) + 2 * margin_px
    hpx = int(math.ceil((y1 - y0) * px_per_unit)) + 2 * margin_px
    img = Image.new("L", (wpx, hpx), 255)
    dr = ImageDraw.Draw(img)
    origin = np.array([x0, y0])
    for s in doc.strokes:
        p = (s.points - origin) * px_per_unit + margin_px
        wpx_line = max(min_width_px, s.width * px_per_unit)
        dr.line([tuple(q) for q in p.tolist()], fill=0, width=int(round(wpx_line)))
    return img, {"origin": origin.tolist(), "px_per_unit": px_per_unit, "margin_px": margin_px}
