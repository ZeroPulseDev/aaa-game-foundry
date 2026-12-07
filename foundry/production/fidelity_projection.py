"""Bounded orthographic baking and parametric mesh reconstruction for distance LODs."""
from __future__ import annotations

import numpy as np

from .fidelity_geometry import KINDS, construct
from .intelligence_common import digest, intel, integer, mapping, receipt, require, rows
from .native_packages import geometry
from .reference_intelligence import finite
from .textures import pixels, texel_density


def bounds_xy(vertices):
    lo, hi = vertices.min(axis=0), vertices.max(axis=0)
    margin = (hi[:2] - lo[:2]) * .015
    return np.r_[lo[:2] - margin, hi[:2] + margin]


def visible(mesh, size, bounds):
    pos = np.asarray(mesh['vertices'], dtype=float)
    uv = (pos[:, :2] - bounds[:2]) / (bounds[2:] - bounds[:2])
    raster_xy = uv * size - .5
    depth = np.full((size, size), -np.inf)
    ids = np.full((size, size), -1, dtype=int)
    normals = np.zeros((size, size, 3))
    for indices, slot in zip(mesh['triangles'], mesh['triangle_slots']):
        face = pos[indices]
        normal = np.cross(face[1] - face[0], face[2] - face[0])
        if normal[2] <= 1e-12:
            continue
        normal /= np.linalg.norm(normal)
        p, q, r = raster_xy[indices]
        lo = np.floor(np.minimum(np.minimum(p, q), r)).astype(int).clip(0, size)
        hi = (np.ceil(np.maximum(np.maximum(p, q), r)).astype(int) + 1).clip(0, size)
        if np.any(lo >= hi):
            continue
        x0, y0 = lo
        x1, y1 = hi
        yy, xx = np.mgrid[y0:y1, x0:x1]
        u, v = q - p, r - p
        den = u[0] * v[1] - u[1] * v[0]
        a = ((xx - p[0]) * v[1] - (yy - p[1]) * v[0]) / den
        b = (u[0] * (yy - p[1]) - u[1] * (xx - p[0])) / den
        z = face[0, 2] + a * (face[1, 2] - face[0, 2]) + b * (face[2, 2] - face[0, 2])
        window = np.s_[y0:y1, x0:x1]
        draw = (a >= -1e-9) & (b >= -1e-9) & (a + b <= 1 + 1e-9) & (z > depth[window] + 1e-10)
        depth[window][draw] = z[draw]
        ids[window][draw] = slot
        normals[window][draw] = normal
    return depth, ids, normals, uv


@intel('project', 'Bake a real bounded local XY projection from the highest visible +Z surface.',
       '{maps,coverage,regions,depth_range_m,texel_density,scope,sha256}',
       ['orthographic chart only; vertical surfaces, occlusion bakes and general UV transfer are unsupported'],
       namespace='fidelity')
def project(spec):
    mesh = mapping(spec.get('mesh'), 'projection mesh')
    geometry(mesh)
    size = integer(spec.get('size', 40), 'bake edge', 8, 96)
    verts = np.asarray(mesh['vertices'], dtype=float)
    require(len(mesh['triangles']) <= 12000, 'projection exceeds 12000 triangles')
    raw = spec.get('bounds_m', bounds_xy(verts).tolist())
    require(isinstance(raw, list) and len(raw) == 4, 'projection bounds must be xmin, ymin, xmax, ymax')
    bounds = np.array([finite(value, 'projection bound', -1000, 1000) for value in raw])
    require(min(bounds[2:] - bounds[:2]) > .0001, 'projection bounds need positive XY area')
    depth, ids, normals, uv = visible(mesh, size, bounds)
    mask = ids >= 0
    require(mask.any(), 'projection misses the source mesh at this resolution')
    low, high = float(depth[mask].min()), float(depth[mask].max())
    height = np.where(mask, (depth - low) / max(high - low, 1e-12), 0)
    normals[~mask] = (0, 0, 1)
    require(len(mesh['material_slots']) <= 254, 'projection material IDs exceed 8-bit palette')
    density = texel_density({'positions': verts.tolist(), 'triangles': mesh['triangles'],
                            'uv': uv.tolist(), 'texture_size': [size, size]})
    return receipt('fidelity-projection', {'bounds_m': bounds.tolist(), 'coverage': float(mask.mean()),
        'depth_range_m': [low, high], 'regions': {str(i + 1): {'id': name, 'pixels': int((ids == i).sum())}
                                                for i, name in enumerate(mesh['material_slots'])},
        'texel_density': density, 'maps': {'coverage': pixels(mask[:, :, None], 'data'),
        'height': pixels(height[:, :, None], 'data'), 'normal': pixels(normals * .5 + .5, 'data'),
        'material_ids': pixels((ids[:, :, None] + 1) / 255, 'data')},
        'scope': 'local +Z planar bake, row zero at minimum Y; projected geometry normals, ID and height only'})


@intel('lods', 'Rebuild coarser analytic parts with feature, material, envelope and silhouette gates.',
       '{levels,scope,sha256}', ['for supported parametric parts; no arbitrary mesh retopology or native LOD registration'],
       namespace='fidelity')
def lods(spec):
    part = mapping(spec.get('part'), 'source part parameters')
    require(part.get('kind') in KINDS[:-1], 'LOD reconstruction requires an analytic part')
    sequence = rows(spec.get('segments'), 'LOD steps', 4)
    require(len(sequence) >= 2 and all(type(s) is int for s in sequence)
            and all(a > b for a, b in zip(sequence, sequence[1:])), 'LOD steps must decrease strictly')
    floor = finite(spec.get('min_iou', .975), 'minimum aligned silhouette agreement', .9, 1)
    drift = finite(spec.get('max_dimension_error_m', .002), 'dimension tolerance', .00005, .1)
    parts = [construct({**part, 'segments': segments}) for segments in sequence]
    source = parts[0]
    common = bounds_xy(np.asarray(source['mesh']['vertices']))
    high = visible(source['mesh'], 48, common)[1] >= 0
    require(high.any(), 'LOD source has no measurable +Z silhouette')
    levels = []
    for segments, result in zip(sequence, parts):
        require(result['features'] == source['features'] and
                result['mesh']['material_slots'] == source['mesh']['material_slots'], 'LOD lost a feature or material slot')
        current = visible(result['mesh'], 48, common)[1] >= 0
        iou = float((high & current).sum() / (high | current).sum())
        error = max(abs(a - b) for a, b in zip(source['dimensions_m'], result['dimensions_m']))
        require(iou >= floor and error <= drift, 'LOD violates silhouette or envelope tolerance')
        levels.append({'segments': segments, 'mesh': result['mesh'], 'triangles': result['triangles'],
                       'mesh_sha256': digest(result['mesh']), 'silhouette_iou': iou, 'dimension_error_m': error})
    require(all(a['triangles'] > b['triangles'] for a, b in zip(levels, levels[1:])), 'LOD reconstruction did not reduce triangles')
    return receipt('fidelity-lods', {'levels': levels, 'scope': 'analytic reconstruction with aligned +Z silhouette evidence'})
