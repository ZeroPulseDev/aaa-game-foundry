"""Stage 2 contract, quality, axis and resource admission checks (Tier 1)."""
import copy
import hashlib
import json

import numpy as np
from PIL import Image
import pytest

from foundry.modeling.examples import run_example
from foundry.modeling.registry import OpError
from foundry.production import native_jobs
from foundry.production.native_assets import asset_transform
from foundry.production.native_fixture import fixture_package, package_convert
from foundry.production.native_packages import material_bindings, package_validate
from foundry.production.native_quality import inspect_quality, maturity
from foundry.production.reference_compiler import CLASSES, compile_asset
from foundry.production.schemas import validate


def test_reference_compilation_keeps_uncertainty_and_hybrid_routing():
    source=copy.deepcopy(fixture_package({})['reference'])
    source['components'][0]['shape']='designed_skin'
    source['components'][2]['shape']='organic'
    source['constraints']['available_methods'].remove('subdivision')
    for category in CLASSES:
        source['category']=category
        build=compile_asset(source)
        assert build['category']==category
        assert [c['authoring']['method'] for c in build['components']]==['precision_surface','procedural','subdivision']
        assert build['components'][2]['authoring']['status']=='blocked'
        assert not build['components'][1]['unresolved'][0].get('ratio')
    assert validate('reference-asset-input',source)['valid']
    assert validate('reference-asset',build)['valid']
    source['components'][1]['observations'][1]['value']=.3
    with pytest.raises(OpError, match='uncertain'):
        compile_asset(source)


def test_material_channels_and_unsupported_features_are_explicit():
    pbr={'id':'coat','base_color':'#808080','roughness':.24,'metallic':.3,'uv_scale':[2,3],
         'emissive':[.125,.25,.5],'emissive_strength':2,'clearcoat':.3,
         'textures':{'orm':'coat_orm','base_color':'coat_color','normal':'coat_normal'}}
    ue=material_bindings({'engine':'unreal','material':pbr})
    unity=material_bindings({'engine':'unity','profile':'hdrp','material':pbr})
    assert np.allclose(ue['parameters']['BaseColor'],.2158605)
    assert ue['parameters']['EmissiveColor']==[.25,.5,1]
    assert ue['parameters']['UVScaleU']==2
    assert 'clearcoat' in ue['unsupported'] and any('green-channel' in x for x in ue['unsupported'])
    packed=next(x for x in ue['textures'] if x['role']=='orm')
    assert packed['channels']=={'occlusion':'r','roughness':'g','metallic':'b'} and packed['space']=='data'
    assert unity['parameters']['_Smoothness']==.76 and unity['uv_scale']==[2,3]
    assert any('orm texture' in x for x in unity['unsupported'])
    assert validate('native-material',ue)['valid'] and validate('native-material',unity)['valid']


@pytest.mark.parametrize('mutation,message',[
    ('face','invalid triangle indices'),('winding','inconsistent triangle winding'),('inside_out','reversed winding'),('cycle','hierarchy'),
    ('uv','UV count'),('texture','missing texture'),('path','portable relatives'),
])
def test_package_rejects_invalid_source_geometry_and_references(mutation,message):
    package=fixture_package({})['spec']
    mesh=package['meshes'][0]
    if mutation=='face': mesh['triangles'][0]=[0,1,999]
    elif mutation=='winding': mesh['triangles'][0].reverse()
    elif mutation=='inside_out': mesh['triangles']=[row[::-1] for row in mesh['triangles']]
    elif mutation=='cycle': package['components'][0]['parent']='lever'
    elif mutation=='uv': mesh['uv_channels'][0].pop()
    elif mutation=='texture': package['materials'][0]['textures']={'base_color':'absent'}
    else: mesh['files']=['../outside.glb']
    with pytest.raises(OpError,match=message):
        package_validate(package)


def test_package_bounds_axes_winding_and_hierarchy():
    fixture=fixture_package({})
    prepared=package_validate(fixture['spec'])
    assert validate('native-package',prepared)['valid']
    assert prepared['native_acceptance']=='pending'
    assert prepared['metrics']['housing_mesh']['triangles']==28
    assert prepared['metrics']['housing_lod']['triangles']==16
    assert all(not m['open_edges'] for m in prepared['metrics'].values())
    assert all(m['uv_channels']==2 for m in prepared['metrics'].values())
    assert [c['parent'] for c in prepared['package']['components']]==[None,'housing','housing']
    source=fixture['spec']['meshes'][0]
    for engine, expected in [('unreal',[46.,120.,80.]),('unity',[1.2,.8,.46])]:
        result=package_convert({'engine':engine,'package':fixture['spec']})
        assert validate('native-editor-payload',result)['valid']
        native=result['meshes'][0]
        assert np.allclose(np.ptp(native['vertices'],axis=0),expected)
        assert native['triangles'][0]==[source['triangles'][0][0],source['triangles'][0][2],source['triangles'][0][1]]
        reversed_=asset_transform({'source':engine,'target':'foundry','vertices':native['vertices'],'triangles':native['triangles']})
        assert np.allclose(reversed_['vertices'],source['vertices'])
        assert reversed_['triangles']==source['triangles']
    assert np.allclose(result['components'][0]['sockets']['service_port']['position'],[.44,.24,-.23])


def test_quality_issues_and_reference_pending_are_independent():
    fixture=fixture_package({})
    request={'package':fixture['spec'],'criteria':fixture['criteria'],'prototype':True}
    result=inspect_quality(request)
    assert validate('native-quality',result)['valid']
    assert [i['code'] for i in result['issues']]==['prototype_fixture']
    assert result['pillars']['geometry']['technical']['status']=='offline-pass'
    assert result['pillars']['materials']['visual']['status']=='pending-capture-and-review'
    assert result['pillars']['gameplay']['functional']['status']=='pending-native-check'
    request['criteria']['dimensions_m']['housing_mesh']=[1,1,1]
    request['package']['components'][0]['transform']['position'][2]=2
    request['package']['reference_ids']=[]
    result=inspect_quality(request)
    assert {'incorrect_dimensions','unsupported_or_floating','missing_reference_evidence'}<={
        i['code'] for i in result['issues']}
    assert result['production_acceptance']=='pending'


def test_maturity_requires_content_and_never_skips_a_gate(tmp_path):
    subject='inspection_console'
    request={'subject':subject,'root':str(tmp_path),'receipts':[]}
    assert maturity(request)['level']=='L0'
    def receipt(kind,value):
        file=tmp_path/f'{kind}.json'
        file.write_text(json.dumps({'kind':kind,'subject':subject,**value}),encoding='utf-8')
        request['receipts'].append({'kind':kind,'path':file.name,'sha256':hashlib.sha256(file.read_bytes()).hexdigest()})
        return file
    receipt('implementation',{'implementation_commit':'example-checksum'})
    receipt('artistic',{'visual_review':'approved','reference_id':'example','capture_id':'example'})
    assert maturity(request)['level']=='L1'
    technical=receipt('technical',{'test_id':'test asset package','result':'passed'})
    got=maturity(request)
    assert got['level']=='L2' and got['blockers']==['native'] and validate('native-maturity',got)['valid']
    technical.write_text('{}',encoding='utf-8')
    with pytest.raises(OpError,match='SHA-256'): maturity(request)
    request['receipts'][-1]['path']='../technical.json'
    with pytest.raises(OpError,match='portable relatives'): maturity(request)


def test_quality_attaches_valid_capture_and_limits_native_claim_to_report_scope(tmp_path):
    fixture=fixture_package({})
    req={'package':fixture['spec'],'criteria':fixture['criteria'],'evidence_root':str(tmp_path),'evidence':{}}
    image=tmp_path/'capture.png'
    Image.new('RGB',(3,2),'#125678').save(image)
    def pointer(path):
        return {'path':path.name,'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
    def make_json(name,row):
        path=tmp_path/f'{name}.json'
        path.write_text(json.dumps({'kind':name,'subject':'inspection_console','engine':'unreal',**row}),encoding='utf-8')
        return pointer(path)
    native={'engine_version':'5.8.1','editor_executed':True,'checks_passed':True,
            'verification_scope':'editor commandlet / NullRHI','pillar_verdicts':{'geometry':'editor-pass'}}
    req['evidence']['native']=make_json('native',native)
    req['evidence']['visual']=[{'pillar':'geometry',**make_json('artistic',{'pillar':'geometry','reference_id':'console_drawing',
                                                                          'capture':pointer(image),'visual_review':'pending'})}]
    result=inspect_quality(req)
    assert result['pillars']['geometry']['visual']['status']=='capture-attached-awaiting-review'
    assert result['pillars']['geometry']['functional']['status']=='editor-pass'
    assert result['production_acceptance']=='pending'
    native['pillar_verdicts']['geometry']='runtime-pass'
    req['evidence']['native']=make_json('native',native)
    with pytest.raises(OpError,match='runtime-playtest'): inspect_quality(req)


def test_unreal_guard_blocks_before_process_creation(monkeypatch,tmp_path):
    monkeypatch.delenv('FOUNDRY_IGNORE_RESOURCE_GUARD',raising=False)
    monkeypatch.setattr(native_jobs,'verified_job',lambda _:tmp_path)
    monkeypatch.setattr(native_jobs,'unreal_install',lambda: ('editor','5.8.1',{'GeometryScripting':True}))
    monkeypatch.setattr(native_jobs.resources,'guard',lambda *a: {'ok':False,'reason':'memory fixture'})
    monkeypatch.setattr(native_jobs.subprocess,'run',lambda *a,**kw: pytest.fail('the editor must remain unlaunched'))
    result=native_jobs.unreal_execute({'execute':True,'authorized':True,'experimental_opt_in':True,'job':'generated'})
    assert result['status']=='deferred' and not result['editor_executed']
    with pytest.raises(OpError,match='requires'):
        native_jobs.unreal_execute({'execute':True,'authorized':False})


def test_all_stage2_registry_examples_run():
    for name in ('compile_asset','material_bindings','package_validate','fixture_package','package_convert',
                 'inspect_quality','maturity','prepare_project','unreal_execute'):
        assert run_example(f'native.{name}')['ok'],name
