"""Export observed Blender Principled material evidence from the saved, open project.

Run in Blender's Python console via runpy.run_path(...), then call capture().
No render, scene mutation, or Foundry installation is needed in Blender.
"""
from collections import Counter
import hashlib
import json
from pathlib import Path


SOCKETS = {
    'base_color': 'Base Color', 'roughness': 'Roughness', 'metallic': 'Metallic',
    'normal': 'Normal', 'emission': 'Emission Color',
}
COLOR_SPACES = {'sRGB': 'srgb', 'Non-Color': 'linear', 'Linear Rec.709': 'linear', 'Linear': 'linear'}


def file_pointer(path, root):
    path = path.resolve(strict=True)
    relative = path.relative_to(root).as_posix()
    with path.open('rb') as stream:
        return {'path': relative, 'sha256': hashlib.file_digest(stream, 'sha256').hexdigest()}


def link(socket):
    if not socket.is_linked:
        return None
    edges = [edge for edge in socket.links if edge.is_valid and not edge.is_muted]
    if len(edges) != 1:
        raise ValueError(f'Expected one active connection at {socket.name}')
    edge = edges[0]
    while edge.from_node.type == 'REROUTE':
        edge = link(edge.from_node.inputs[0])
        if edge is None:
            raise ValueError('Dangling shader reroute')
    return edge


def image_mapping(node, active_uv):
    edge = link(node.inputs['Vector'])
    scale = [1, 1, 1]
    if edge is not None and edge.from_node.type == 'MAPPING':
        mapper = edge.from_node
        if mapper.vector_type != 'POINT' or link(mapper.inputs['Scale']) is not None:
            raise ValueError('Dynamic or non-point texture mapping needs a scoped native inspector')
        scale = list(mapper.inputs['Scale'].default_value)
        edge = link(mapper.inputs['Vector'])
        if edge is None:
            raise ValueError('Mapping node lacks an observed UV input')
    if edge is None or edge.from_node.type == 'TEX_COORD' and edge.from_socket.name == 'UV':
        uv = active_uv
    elif edge.from_node.type == 'UVMAP' and not edge.from_node.from_instancer:
        uv = edge.from_node.uv_map or active_uv
    else:
        raise ValueError('Texture uses an unsupported coordinate source')
    return uv, scale


def inspect(material, active_uv, root, abspath, intent):
    if not material.use_nodes or material.library is not None:
        raise ValueError('Inspect a local material with an actual shader graph')
    tree = material.node_tree
    output = tree.get_output_node('ALL')
    # Ambiguous renderer-specific output paths cannot stand in for the active graph.
    if output is None or any(node.type == 'OUTPUT_MATERIAL' and node.is_active_output and node.target != 'ALL'
                             for node in tree.nodes):
        raise ValueError('Select one supported active Material Output or supply equivalent native evidence')
    edge = link(output.inputs['Surface'])
    if edge is None or edge.from_node.type != 'BSDF_PRINCIPLED' or edge.from_node.mute:
        raise ValueError('Only a connected Principled surface is supported by this collector')
    shader = edge.from_node
    nodes = {}
    used = set()
    unused = {}

    def visit(node, normal_uv=None, active=()):
        name = node.name
        if name in active or node.mute:
            raise ValueError('Cyclic or muted shader path needs inspection')
        if node.type == 'TEX_IMAGE':
            image = node.image
            if image is None or image.source != 'FILE':
                raise ValueError('Inspect an actual single-file or packed image')
            uv, scale = image_mapping(node, active_uv)
            if normal_uv and uv != normal_uv:
                raise ValueError('Normal decoder and image use different UV maps')
            packed = image.packed_file
            fingerprint = ({'packed_sha256': hashlib.sha256(packed.data).hexdigest()} if packed else
                           {'file': file_pointer(Path(abspath(image.filepath, library=image.library)), root)})
            nodes[name] = {'kind': 'texture', 'color_space': COLOR_SPACES.get(image.colorspace_settings.name),
                           'uv_map': uv, 'scale': scale, **fingerprint}
            used.add(name)
        else:
            socket = {'NORMAL_MAP': 'Color', 'SEPRGB': 'Image', 'SEPARATE_COLOR': 'Color'}.get(node.type)
            if socket is None or (node.type == 'NORMAL_MAP' and node.space != 'TANGENT'):
                raise ValueError(f'Unsupported shader path through {node.type}')
            if node.type == 'NORMAL_MAP':
                normal_uv = node.uv_map or active_uv
            incoming = link(node.inputs[socket])
            if incoming is None:
                raise ValueError(f'Disconnected shader path through {node.type}')
            child = visit(incoming.from_node, normal_uv, (*active, name))
            kind = 'tangent_normal' if node.type == 'NORMAL_MAP' else 'operator'
            nodes[name] = {'kind': kind, 'inputs': [child]}
        return name

    channels = {}
    for channel, socket_name in SOCKETS.items():
        socket = shader.inputs[socket_name]
        edge = link(socket)
        if edge is not None:
            channels[channel] = visit(edge.from_node)
        elif channel in intent.get('values', {}):
            value = socket.default_value
            name = 'input:' + channel
            if name in tree.nodes:
                raise ValueError(f'Shader node name collides with socket evidence ID {name}')
            channels[channel] = name
            nodes[name] = {'kind': 'value', 'value': value if isinstance(value, (float, int)) else list(value),
                           'reason': intent['values'][channel]}
    for node in tree.nodes:
        if node.type == 'TEX_IMAGE' and node.image is not None and node.name not in used:
            nodes[node.name] = {'kind': 'texture'}
            if node.name in intent.get('unused', {}):
                unused[node.name] = intent['unused'][node.name]
    return {'shader': 'Principled BSDF', 'supported': True, 'nodes': nodes, 'channels': channels, 'unused': unused}


def capture(root, regions, out, intent=None):
    """Map region IDs to (object name, material slot index) and append a graph snapshot."""
    import bpy

    if not bpy.data.filepath or bpy.data.is_dirty:
        raise ValueError('Save the exact project revision before inspecting it')
    root = Path(root).resolve(strict=True)
    snapshot = {'inspector': 'Blender Python active Principled sockets and evaluated faces',
                'renderer': 'blender', 'source_sha256': file_pointer(Path(bpy.data.filepath), root)['sha256'],
                'materials': {}, 'regions': {}}
    depsgraph = bpy.context.evaluated_depsgraph_get()
    for name, (object_name, slot) in regions.items():
        obj = bpy.data.objects[object_name].evaluated_get(depsgraph)
        if obj.type != 'MESH' or not 0 <= slot < len(obj.material_slots):
            raise ValueError(f'{name}: expected an evaluated mesh material slot')
        material = obj.material_slots[slot].material
        if material is None:
            raise ValueError(f'{name}: no material is assigned')
        mesh = obj.data
        uv_names = [layer.name for layer in mesh.uv_layers]
        active_uv = next((layer.name for layer in mesh.uv_layers if layer.active_render), None)
        faces = Counter(face.material_index for face in mesh.polygons)[slot]
        snapshot['regions'][name] = {'material': name, 'faces': faces, 'uv_maps': uv_names}
        snapshot['materials'][name] = inspect(material, active_uv, root, bpy.path.abspath, (intent or {}).get(name, {}))
    path = (root / out).resolve()
    path.relative_to(root)
    with path.open('x', encoding='utf-8') as stream:
        json.dump(snapshot, stream, indent=2, allow_nan=False)
        stream.write('\n')
    return file_pointer(path, root)
