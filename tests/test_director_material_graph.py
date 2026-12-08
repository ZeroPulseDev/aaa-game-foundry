"""Inspect graph connections through the existing quality inspector using synthetic native data."""
import hashlib
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace as Node

import pytest

from foundry.production.intelligence_quality import inspect_quality, quality_contract


def pointer(path):
    return {'path': path.name, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}


@pytest.fixture
def material(tmp_path):
    source = tmp_path / 'source.blend'
    source.write_bytes(b'source revision')
    contract = quality_contract({
        'id': 'car', 'applicable': ['materials'],
        'requirements': [{'id': 'paint', 'component': 'body', 'pillar': 'materials',
                          'statement': 'Inspect assigned paint, roughness, metallic and normal response.',
                          'checks': [{'kind': 'material_graph', 'params': {
                              'regions': ['paint'], 'native_renderer': 'blender', 'channels': {
                                  'base_color': 'texture', 'roughness': 'texture', 'metallic': 'value',
                                  'normal': 'texture'}}}]}],
    })
    map_file = tmp_path / 'roughness.exr'
    map_file.write_bytes(b'texture data')
    texture = {'kind': 'texture', 'uv_map': 'UVMap', 'scale': [1, 1], 'packed_sha256': 'a'*64}
    graph = {'shader': 'Principled BSDF', 'supported': True, 'nodes': {
        'base': {**texture, 'color_space': 'srgb'},
        'rough': {**texture, 'color_space': 'linear', 'file': pointer(map_file)},
        'normal': {**texture, 'color_space': 'linear'},
        'decode': {'kind': 'tangent_normal', 'inputs': ['normal']},
        'metal': {'kind': 'value', 'value': 0.0, 'reason': 'Topcoat dielectric material'},
    }, 'channels': {'base_color': 'base', 'roughness': 'rough', 'metallic': 'metal', 'normal': 'decode'}}
    observed = {'source_sha256': pointer(source)['sha256'], 'inspector': 'fixture native graph reader', 'renderer': 'blender',
                'regions': {'paint': {'faces': 36, 'material': 'coat', 'uv_maps': ['UVMap']}},
                'materials': {'coat': graph}}
    spec = {'contract': contract, 'evidence_root': str(tmp_path), 'artifacts': {'body': {'revision': {'source': pointer(source)}}}}

    def run():
        snap = tmp_path / 'material.json'
        snap.write_text(json.dumps(observed), encoding='utf-8')
        spec['artifacts']['body']['material_graph'] = pointer(snap)
        return inspect_quality(spec)

    return observed, graph, run


def test_live_links_decoding_and_slots_are_checked(material):
    _, graph, run = material
    assert run()['technical'] == 'pass'
    graph['nodes']['staged-reference'] = {'kind': 'texture'}
    assert run()['technical'] == 'fail'
    graph['unused'] = {'staged-reference': 'An optional texture from the supplied archive is excluded from this material.'}
    assert run()['technical'] == 'pass'
    graph['nodes']['cycle'] = {'kind': 'operator', 'inputs': ['cycle']}
    graph['channels']['roughness'] = 'cycle'
    assert run()['technical'] == 'fail'


@pytest.mark.parametrize('defect', ['roughness', 'colorspace', 'missing-UV', 'zero-scale', 'wrong-normal-space',
                                   'unused-slot', 'renderer', 'incompatible-shader', 'stale-source', 'stale-image'])
def test_material_execution_blocks_unverified_actual_input(material, tmp_path, defect):
    snapshot, graph, run = material
    if defect == 'roughness':
        graph['channels']['roughness'] = 'metal'
        graph['unused'] = {'rough': 'The file exists but is disconnected.'}
    if defect == 'colorspace':
        graph['nodes']['rough']['color_space'] = 'srgb'
    if defect == 'missing-UV':
        graph['nodes']['rough']['uv_map'] = 'wrong'
    if defect == 'zero-scale':
        graph['nodes']['rough']['scale'] = [1,0]
    if defect == 'wrong-normal-space':
        graph['channels']['normal'] = 'normal'
    if defect == 'unused-slot':
        snapshot['regions']['paint']['faces'] = 0
    if defect == 'renderer':
        snapshot['renderer'] = 'unreal-5'
    if defect == 'incompatible-shader':
        graph['supported'] = False
    if defect == 'stale-source':
        (tmp_path / 'source.blend').write_bytes(b'source edited')
    if defect == 'stale-image':
        (tmp_path / 'roughness.exr').write_bytes(b'texture edited')
    assert run()['technical'] == 'fail'


def test_blender_collector_reads_actual_roughness_socket(tmp_path):
    # Exercise the collector's socket traversal behind Blender's public data interfaces.
    path = Path(__file__).parents[1] / 'skills/aaa-game-director/scripts/inspect_blender_material.py'
    loader = importlib.util.spec_from_file_location('material_collector', path)
    module = importlib.util.module_from_spec(loader)
    loader.loader.exec_module(module)

    def socket(name, source=None):
        return Node(name=name, is_linked=source is not None, default_value=.4,
                    links=[Node(from_node=source, is_valid=True, is_muted=False)] if source else [])

    image = Node(source='FILE', colorspace_settings=Node(name='Non-Color'), packed_file=Node(data=b'pixels'))
    texture = Node(name='loaded roughness', type='TEX_IMAGE', mute=False, image=image,
                   inputs={'Vector': socket('Vector')})
    shader = Node(type='BSDF_PRINCIPLED', mute=False, inputs={name: socket(name) for name in module.SOCKETS.values()})
    output = Node(type='OUTPUT_MATERIAL', is_active_output=True, target='ALL', inputs={'Surface': socket('Surface', shader)})
    tree = Node(nodes=[texture, output], get_output_node=lambda _: output)
    material = Node(use_nodes=True, library=None, node_tree=tree)
    result = module.inspect(material, 'UVMap', tmp_path, None, {'values': {'roughness': 'Scalar intent'}})
    assert result['channels']['roughness'] == 'input:roughness'
    assert result['nodes']['loaded roughness'] == {'kind': 'texture'}
    shader.inputs['Roughness'] = socket('Roughness', texture)
    result = module.inspect(material, 'UVMap', tmp_path, None, {})
    assert result['channels']['roughness'] == 'loaded roughness'
    assert result['nodes']['loaded roughness']['uv_map'] == 'UVMap'
