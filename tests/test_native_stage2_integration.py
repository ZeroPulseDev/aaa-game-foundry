"""Offline, filesystem and agent-surface integration for the bounded editor fixture (Tier 2)."""
import base64
import json
from pathlib import Path
import struct
import subprocess
import sys

import pytest

from foundry.agent import discovery, mcp_server, planner
from foundry.modeling.recipe import load, run
from foundry.modeling.registry import OpError
from foundry.production import native_jobs
from foundry.production.gltf import validate_doc
from foundry.production.native_engines import adapter, inspect
from foundry.production.schemas import validate

ROOT=Path(__file__).resolve().parents[1]


def test_specialists_use_shared_operations():
    cases={'reference-asset-compilation':'aaa-foundry/reference-asset/1',
           'unreal-native-production':'aaa-foundry/native-prepare/1','unity-native-preparation':'aaa-foundry/native-prepare/1'}
    for skill, schema in cases.items():
        response=subprocess.run([sys.executable,f'skills/{skill}/scripts/run.py'],cwd=ROOT,capture_output=True,text=True,timeout=15,check=True)
        assert json.loads(response.stdout)['schema']==schema


def test_recipe_mcp_and_planner_surface_keep_native_acceptance_pending():
    recipe=load(ROOT/'foundry/production/recipes/native_inspection_console.json')
    assert discovery.recipe_validate(recipe)['valid']
    for engine in ('unreal','unity'):
        report=run(recipe,{'engine':engine})
        assert report['ok'],report.get('error')
        rows=report['outputs']
        assert rows['project']['engine']==engine and rows['project']['status']=='preview'
        assert rows['package']['native_acceptance']=='pending'
        assert rows['quality']['pillars']['geometry']['technical']['status']=='offline-pass'
        plan=planner.plan(f'{engine} reference-driven exploration','production')
        assert any(row['scope']=='preflight-only' and row['ready'] for row in plan['nodes'] if 'scope' in row)
        assert not plan['executable']
    message=mcp_server.handle({'jsonrpc':'2.0','id':1,'method':'tools/call',
        'params':{'name':'foundry_op_run','arguments':{'name':'native.material_bindings','full':True,
        'args':{'spec':{'engine':'unreal','material':{'id':'metal','metallic':.8}}}}}})
    output=json.loads(message['result']['content'][0]['text'])
    assert output['ok'] and output['result']['parameters']['Metallic']==.8


def test_projects_are_isolated_and_inputs_are_real_files(tmp_path,monkeypatch):
    monkeypatch.setattr(native_jobs,'WORKSPACE',tmp_path)
    monkeypatch.setattr(native_jobs,'ROOT',ROOT)
    # Write directly to isolated test destinations outside the normal generated workspace.
    from foundry.production.native_fixture import fixture_package
    package=fixture_package({})['spec']
    ue=tmp_path/('unreal-'+'0'*32); unity=tmp_path/'unity'
    native_jobs.prepare(ue,'unreal',package,None)
    native_jobs.prepare(unity,'unity',package,'urp')
    assert native_jobs.verified_job(ue.name)==ue
    metadata=inspect({'engine':'unreal','project':str(ue/native_jobs.PROJECT_NAME)})
    assert 'GeometryScripting' in metadata['plugins'] and metadata['editor_association']=='5.8'
    assert 'com.unity.render-pipelines.universal' in inspect({'engine':'unity','project':str(unity)})['packages']
    for root in (ue,unity):
        job=json.loads((root/'Job.json').read_text(encoding='utf-8'))
        assert validate('native-editor-payload',job)['valid']
        assert len(job['components'])==3
        for glb in (root/'Assets'/'Exchange').glob('*.glb'):
            data=glb.read_bytes()
            magic,version,length=struct.unpack_from('<4sII',data)
            size,tag=struct.unpack_from('<I4s',data,12)
            doc=json.loads(data[20:20+size])
            bin_size,bin_tag=struct.unpack_from('<I4s',data,20+size)
            assert (magic,version,length,tag,bin_tag)==(b'glTF',2,len(data),b'JSON',b'BIN\0')
            assert doc['buffers'][0]['byteLength']==bin_size and len(data)==28+size+bin_size
            assert len(doc['meshes'][0]['primitives'])==(2 if 'housing_mesh' in glb.name else 1)
            assert all(v['byteOffset']+v['byteLength']<=bin_size for v in doc['bufferViews'])
            doc['buffers'][0]['uri']='data:application/octet-stream;base64,'+base64.b64encode(data[28+size:]).decode()
            verdict=validate_doc(doc)
            assert verdict['valid'],verdict['errors']
    assert len(list((unity/'Assets'/'Exchange').glob('*.obj')))==4
    assert (unity/'Assets'/'FoundryFixture'/'Editor'/'Stage2Editor.cs').is_file()
    playtest=json.loads((ue/native_jobs.PLAYTEST_DEST/'FoundryConsolePlaytest.uplugin').read_text(encoding='utf-8'))
    assert playtest['EnabledByDefault'] is False and playtest['Modules'][0]['Type']=='Runtime'
    (ue/'editor_step.py').write_text('changed',encoding='utf-8')
    with pytest.raises(OpError,match='changed'):
        native_jobs.verified_job(ue.name)


def test_shared_dispatcher_preserves_previous_editor_gate():
    project=adapter({'engine':'unity','action':'prepare_fixture'})
    assert project['status']=='preview'
    assert adapter({'engine':'unity','action':'run_fixture'})['failure']['code']=='E_NATIVE_GATE'
    assert adapter({'engine':'unreal','action':'asset_import'})['status']=='deferred'
