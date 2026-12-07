"""Read-only, bounded UV and PBR diagnostics for an existing Stage 5 export."""
from __future__ import annotations

import argparse
import base64
from collections import defaultdict
from io import BytesIO
import json
from pathlib import Path

import numpy as np
from PIL import Image

from ..production.asset_delivery import byte_hash
from ..production.gltf import validate_doc


def inspect(path):
    doc = json.loads(path.read_text(encoding='utf-8'))
    if not validate_doc(doc)['valid']:
        raise ValueError('expected a validated Foundry glTF export')
    if path.stat().st_size > 5_000_000 or len(doc['buffers']) != 1:
        raise ValueError('surface audit requires one small embedded buffer')
    binary = base64.b64decode(doc['buffers'][0]['uri'].split(',', 1)[1], validate=True)

    def accessor(i, arity):
        a = doc['accessors'][i]
        view = doc['bufferViews'][a['bufferView']]
        if a['componentType'] != 5126 or 'byteStride' in view or 'sparse' in a:
            raise ValueError('audit requires tightly packed float attributes')
        return np.frombuffer(binary, '<f4', a['count'] * arity,
                             view.get('byteOffset', 0) + a.get('byteOffset', 0)).reshape(-1, arity)

    metrics = dict(triangles=0, degenerate_uv_triangles=0, mirrored_uv_triangles=0,
                   tangents_exported=0, same_material_uv_discontinuities=0, same_material_shared_edges=0)
    for mesh in doc['meshes']:
        edges = defaultdict(list)
        for prim in mesh['primitives']:
            attrs = prim['attributes']
            points = accessor(attrs['POSITION'], 3).reshape(-1, 3, 3)
            uv = accessor(attrs['TEXCOORD_0'], 2).reshape(-1, 3, 2)
            if doc['accessors'][prim['indices']]['count'] != points.size // 3:
                raise ValueError('expected triangle-expanded Stage 5 geometry')
            delta = uv[:, 1:] - uv[:, :1]
            det = delta[:, 0, 0]*delta[:, 1, 1] - delta[:, 0, 1]*delta[:, 1, 0]
            metrics['triangles'] += len(points)
            metrics['tangents_exported'] += len(points) if 'TANGENT' in attrs else 0
            metrics['degenerate_uv_triangles'] += int((abs(det) < 1e-8).sum())
            metrics['mirrored_uv_triangles'] += int((det < -1e-8).sum())
            for face, tex in zip(points, uv):
                for i, j in ((0, 1), (1, 2), (2, 0)):
                    a,b = sorted((i,j), key=lambda n: tuple(face[n]))
                    edge = (prim['material'], tuple(face[a]), tuple(face[b]))
                    edges[edge].append(np.stack([tex[a],tex[b]]))
        for pair in edges.values():
            if len(pair)==2:
                metrics['same_material_shared_edges'] += 1
                residual = pair[0] - pair[1]
                if not np.allclose(residual, np.round(residual[0]), atol=.0001, rtol=0.):
                    metrics['same_material_uv_discontinuities'] += 1
    textures = {}
    for mat in doc['materials']:
        pbr=mat.get('pbrMetallicRoughness', {})
        row={}
        for name,t in (('orm',pbr.get('metallicRoughnessTexture')),('normal',mat.get('normalTexture')),
                       ('albedo',pbr.get('baseColorTexture'))):
            if not t: continue
            index=doc['textures'][t['index']]['source']
            with Image.open(BytesIO(base64.b64decode(doc['images'][index]['uri'].split(',',1)[1],validate=True))) as im:
                values=np.asarray(im.convert('RGB'),float)/255
            row[name]={'size':list(values.shape[:2]),
                      'max_u_wrap_delta':round(float(np.max(abs(values[:,0]-values[:,-1]))),6),
                      'max_v_wrap_delta':round(float(np.max(abs(values[0]-values[-1]))),6)}
            if name=='orm':
                row[name]['roughness_range']=[round(float(values[:,:,1].min()),6),round(float(values[:,:,1].max()),6)]
            if name=='normal':
                row[name]['max_unit_length_error']=round(float(abs(np.linalg.norm(2*values-1,axis=-1)-1).max()),6)
        textures[mat['name']]=row
    return {'source_sha256':byte_hash(path),'geometry':metrics,'textures':textures,
            'scope':'existing mesh and decoded textures; no geometry rebuild, native render, measured reflectance or normal transfer'}


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('asset',type=Path)
    print(json.dumps(inspect(parser.parse_args().asset),indent=2))
