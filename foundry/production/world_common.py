"""Shared contracts for metric, Z-up world operations."""
from __future__ import annotations

import hashlib
import json
import math
from functools import wraps

import numpy as np

from ..modeling.registry import OpError, op


def world_op(name, summary, params, returns, checks):
    register = op("world." + name, "W", summary, params, {"type": "object", "doc": returns},
              validation=checks, failure_modes=[
                  {"code": "E_WORLD", "when": "nested data or geometry violates the world contract",
                   "hint": "check the reported field, metric dimensions and coordinate convention"},
                  {"code": "E_BUDGET", "when": "the request exceeds the bounded reference workload",
                   "hint": "reduce resolution, item count or split the work by region"},
              ])

    def decorate(fn):
        @wraps(fn)
        def validated(*args, **kwargs):
            values = {**dict(zip(params, args)), **kwargs}
            for name, val in values.items():
                spec = params[name]
                if spec['type'] == 'object' and (val is not None or 'default' not in spec):
                    mapping(val, name)
            try:
                return fn(*args, **kwargs)
            except (KeyError, AttributeError, TypeError, IndexError, ValueError, OverflowError) as exc:
                raise OpError('E_WORLD', f"{fn.__name__} received invalid nested data ({str(exc)[:180]})",
                              'use the world operation example and verify nested IDs, arrays and fields') from exc
        return register(validated)
    return decorate


def require(ok, message, hint="check the world operation contract", code="E_WORLD"):
    if not ok:
        raise OpError(code, message, hint)


def number(value, field, minimum=-math.inf, maximum=math.inf):
    require(isinstance(value, (float, int, np.number)) and not isinstance(value, (bool, np.bool_))
            and math.isfinite(value) and minimum <= value <= maximum,
            f"{field} must be finite in [{minimum}, {maximum}]")
    return float(value)


def integer(value, field, minimum, maximum):
    require(isinstance(value, (int, np.integer)) and not isinstance(value, (bool, np.bool_))
            and minimum <= value <= maximum, f"{field} must be an integer in [{minimum}, {maximum}]")
    return int(value)


def array(value, field, shape=None):
    try:
        result = np.asarray(value, dtype=float)
    except (TypeError, ValueError, OverflowError) as exc:
        raise OpError("E_WORLD", f"{field} must contain numeric coordinates", "use a rectangular numeric array") from exc
    require((shape is None or result.shape == shape) and np.isfinite(result).all(),
            f"{field} requires finite coordinates" + (f" of shape {shape}" if shape else ""))
    return result


def mapping(value, field):
    require(isinstance(value, dict), f"{field} must be an object")
    return value


def items(value, field, limit):
    require(isinstance(value, (list, tuple)), f"{field} must be an array")
    require(len(value) <= limit, f"{field} exceeds {limit} entries", "subdivide the input", "E_BUDGET")
    return value


def identifier(value, field):
    require(isinstance(value, str) and 0 < len(value) <= 128 and all(c.isascii() and
            (c.isalnum() or c in ".:_-") for c in value), f"{field} requires a stable ASCII identifier")
    return value


def signature(value):
    try:
        encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise OpError("E_WORLD", "value cannot be serialized", "use finite JSON data") from exc
    return hashlib.sha256(encoded.encode()).hexdigest()


def field(heightfield):
    spec = mapping(heightfield, "heightfield")
    data = array(spec.get("heights"), "heightfield.heights")
    require(data.ndim == 2 and min(data.shape) >= 2, "heightfield needs at least two rows and columns")
    require(max(data.shape) <= 257, "heightfield exceeds 257 samples per axis",
            "work on smaller contiguous regions", "E_BUDGET")
    origin = array(spec.get("origin", [0, 0]), "heightfield.origin", (2,))
    spacing = number(spec.get("cell_m", spec.get("spacing_m")), "heightfield.cell_m", 0.001, 10000)
    return data, origin, spacing


def grid_json(data, origin, spacing):
    return {"schema": "aaa-foundry/terrain-grid/1", "type": "heightfield", "origin": origin.tolist(),
            "cell_m": spacing, "heights": data.tolist()}


def mesh(vertices, triangles, uv=None, normals=None):
    return {"vertices": vertices, "triangles": triangles,
            **({"uv": uv} if uv is not None else {}), **({"normals": normals} if normals is not None else {})}


def bounds(value, field_name="bounds", dims=2):
    box = array(value, field_name, (2, dims))
    require((box[0] < box[1]).all(), f"{field_name} max must exceed min on each axis")
    return box


def intersects(a, b):
    return bool(np.all(a[0] <= b[1]) and np.all(b[0] <= a[1]))


def point_segment(point, a, b):
    direction = b - a
    denominator = float(direction.dot(direction))
    t = float(np.clip((point - a).dot(direction) / denominator, 0, 1)) if denominator else 0.0
    return float(np.linalg.norm(point - a - t * direction)), t


def chunk_key(x, y):
    return f"{x}_{y}"


OBJECT = {"type": "object"}
LIST = {"type": "list"}
