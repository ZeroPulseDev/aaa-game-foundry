"""Inspect observed shader connections through the existing materials quality check."""
from __future__ import annotations

import json
import math
from functools import lru_cache

from .director_execution import file_revision
from .intelligence_common import hash_value, mapping, require, rows, word
from .native_quality import evidence_content


def reachable(nodes, start):
    visited = set()
    active = set()

    def walk(name):
        require(name in nodes and name not in active, 'shader graph has a missing node or cycle')
        if name in visited:
            return
        visited.add(name)
        active.add(name)
        node = mapping(nodes[name], 'shader node')
        require(node.get('kind') in ('value', 'texture', 'operator', 'tangent_normal'), 'unsupported shader graph node')
        destinations = rows(node.get('inputs', []), 'observed graph connections', 32)
        require(bool(destinations) == (node['kind'] in ('operator', 'tangent_normal')), 'shader node connections do not match its kind')
        for item in destinations:
            walk(item)
        active.remove(name)

    walk(start)
    return visited


def validate_material(root, graph, channels, uv_maps):
    word(graph.get('shader'), 'inspected shader')
    require(graph.get('supported') is True, 'material shader compatibility is unverified')
    nodes = mapping(graph.get('nodes'), 'observed shader nodes')
    require(len(nodes) <= 256, 'shader graph exceeds the inspection limit')
    outputs = mapping(graph.get('channels'), 'observed shader inputs')
    unused = mapping(graph.get('unused', {}), 'unused texture justifications')
    textures = {name for name, node in nodes.items() if node.get('kind') == 'texture'}
    require(unused.keys() <= textures, 'unused texture justification refers to an unknown texture')
    used = set()
    spaces = {'base_color': 'srgb', 'emission': 'srgb', 'roughness': 'linear', 'metallic': 'linear',
              'normal': 'linear', 'ambient_occlusion': 'linear', 'opacity': 'linear'}
    for channel, start in outputs.items():
        require(channel in spaces, 'unsupported material input in observation')
        graph_nodes = reachable(nodes, start)
        inputs = graph_nodes & textures
        used.update(inputs)
        expected = channels.get(channel)
        if expected == 'texture':
            require(inputs, f'{channel} has no connected texture')
        if expected == 'value':
            require(nodes[start]['kind'] == 'value', f'{channel} is not an observed socket value')
        if nodes[start]['kind'] == 'value':
            value = nodes[start].get('value')
            values = value if isinstance(value, list) else [value]
            require(0 < len(values) <= 4 and all(type(v) in (float, int) and math.isfinite(v) for v in values),
                    f'{channel} is missing a valid observed value')
            word(nodes[start].get('reason'), f'{channel} value intent')
        for texture in inputs:
            item = nodes[texture]
            require(item.get('color_space') == spaces[channel], f'{channel} uses the wrong texture color space')
            require(item.get('uv_map') in uv_maps, f'{channel} uses missing or unsupported UV coordinates')
            scale = rows(item.get('scale'), 'observed texture scale', 3)
            require(2 <= len(scale) <= 3 and all(type(v) in (int,float) and math.isfinite(v) and v != 0 for v in scale),
                    f'{channel} has an invalid or unverified texture scale')
        if channel == 'normal' and inputs:
            # Every route from the normal socket to an image must cross a tangent decode.
            @lru_cache(maxsize=512)
            def decoded(name, tangent=False):
                node = nodes[name]
                tangent = tangent or node['kind'] == 'tangent_normal'
                return tangent if name in textures else all(decoded(n, tangent) for n in node.get('inputs', []))

            require(decoded(start), 'normal textures must pass through tangent-space decoding')
    require(channels.keys() <= outputs.keys(), 'material is missing a required shader input')
    require(textures - used == unused.keys(), 'loaded but disconnected textures require an explicit justification')
    for reason in unused.values():
        word(reason, 'intentionally unused texture')
    for name in used:
        node = nodes[name]
        if 'file' in node:
            file_revision(root, node['file'])
        else:
            hash_value(node.get('packed_sha256'), 'packed texture digest')


def verify_material(root, artifact, params):
    # Verify the actual graph snapshot belongs to the same authored or imported source file.
    native = params.get('native_renderer')
    graphs = mapping(artifact.get('material_graphs', {}), 'native material graph evidence')
    pointer = graphs.get(native, artifact.get('material_graph'))
    if pointer is None:
        return {'status': 'pending', 'code': 'missing_material_graph'}
    scope = mapping(pointer, 'material graph evidence')
    snapshot = mapping(json.loads(evidence_content(root, scope, 1024**2)), 'observed material graph')
    revision = artifact['revision']
    source_pointer = scope.get('source', revision['source'])
    require(source_pointer in [revision['source'], *revision.get('outputs', [])],
            'material graph must observe a file in the current production revision')
    source = file_revision(root, source_pointer)
    require(snapshot.get('source_sha256') == source, 'material graph was observed on a different source revision')
    word(snapshot.get('inspector'), 'native material inspection method')
    renderer = word(snapshot.get('renderer'), 'observed material renderer')
    if native:
        require(renderer == native, 'material verification needs the declared native renderer')
    regions = mapping(snapshot.get('regions'), 'observed surface assignments')
    require(set(params['regions']) <= regions.keys(), 'required material regions are unassigned')
    materials = mapping(snapshot.get('materials'), 'observed materials')
    for name in params['regions']:
        region = mapping(regions[name], 'region assignment')
        require(type(region.get('faces')) is int and region['faces'] > 0, 'material slot is not assigned to regions with geometry')
        uv_maps = rows(region.get('uv_maps', []), 'mesh UV maps', 16)
        validate_material(root, materials[region['material']], params['channels'], uv_maps)
    return {'status': 'pass', 'observed': {'renderer': renderer, 'regions': params['regions'],
                                          'graph_sha256': scope['sha256']}}
