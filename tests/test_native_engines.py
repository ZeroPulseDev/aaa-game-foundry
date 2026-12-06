"""Tier 1 coverage of native discovery and coordinate/evidence contracts."""
from pathlib import Path

import numpy as np
import pytest

from foundry.modeling.examples import NATIVE_EXAMPLES, run_example
from foundry.modeling.registry import OpError
from foundry.production import native_engines as native
from foundry.production.native_assets import acceptance, asset_plan, asset_transform, reference_spec
from foundry.production.native_examples import ASSET, BRIEF, ENV, PROJECT, REQUEST
from foundry.production.schemas import validate

UE='tests/fixtures/native/unreal/FoundryAudit.uproject'


@pytest.mark.parametrize('name',sorted(NATIVE_EXAMPLES))
def test_registered_native_example(name):
    assert run_example(name)['ok']


def test_provider_inventory_and_passive_hardware(monkeypatch):
    assert validate('native-compatibility',native.catalog())['valid']
    assert set(native.catalog()['providers'])=={'foundry','blender','threejs','unity','unreal','native-cpp','third-party'}
    monkeypatch.setattr(native,'_probe_memory',lambda:{'available_gb':3.5,'total_gb':12})
    monkeypatch.setattr(native,'_probe_gpus',lambda *,allow_exec: [] if not allow_exec else pytest.fail('GPU command execution'))
    evidence=native.detect()
    assert validate('native-environment',evidence)['valid']
    assert evidence['hardware']['free_memory_gb']==3.5 and evidence['hardware']['gpu_features'] is None


def test_project_metadata_is_read_only_and_redacts_dependency_urls(tmp_path):
    fixture=Path(PROJECT)
    unity=native.inspect({'engine':'unity','project':str(fixture)})
    unreal=native.inspect({'engine':'unreal','project':UE})
    assert validate('native-project',unity)['valid'] and validate('native-project',unreal)['valid']
    assert unity['packages']['com.unity.pipeline']=='0.8.2'
    assert unreal['version']=='5.8' and unreal['disabled_plugins']==['ChaosVehiclesPlugin']
    (tmp_path/'ProjectSettings').mkdir(); (tmp_path/'Packages').mkdir()
    (tmp_path/'ProjectSettings/ProjectVersion.txt').write_text('m_EditorVersion: 6000.0.25f1\n')
    (tmp_path/'Packages/manifest.json').write_text('{"dependencies":{"custom":"https://private.example/path?token=example"}}')
    observed=native.inspect({'engine':'unity','project':str(tmp_path)})
    assert observed['packages']=={'custom':None}
    assert native.adapter({'engine':'unity','action':'build','project':str(tmp_path)})['failure']['code']=='E_NATIVE_GATE'
    with pytest.raises(OpError,match='uproject'):
        native.inspect({'engine':'unreal','project':str(fixture)})


def test_routes_observe_target_optins_version_memory_and_licenses():
    report=native.route(REQUEST,ENV)
    assert validate('native-route',report)['valid']
    assert report['selected_engine']=='unity' and not report['ready']
    assert {x['code'] for x in report['candidates'][0]['blockers']}=={'E_NATIVE_GATE'}
    outside_path=native.route(REQUEST,{**ENV,'tools':{'unity_cli':True},'versions':{**ENV['versions'],'blender':['5.3']}})
    assert any(x['provider']=='blender' and x['state']=='detected' for x in outside_path['production_tools'])
    bad=native.route({**REQUEST,'engine_version':'6000.0.25f2','platform':'web','required_techniques':['hdrp'],
                      'asset_rights':'restricted','licenses':{}},
                     {**ENV,'hardware':{'cpu_threads':2,'free_memory_gb':1,'gpu_features':[]}})
    assert {'E_RENDER_PROFILE','E_ASSET_RIGHTS','E_ENGINE_TERMS','E_EDITOR_VERSION','E_MEMORY','E_CPU','E_GPU','E_DEPENDENCY'}<={x['code'] for x in bad['candidates'][0]['blockers']}
    unreal={**REQUEST,'engine':'unreal','transport':'official-mcp','required_techniques':['mesh_processing'],
            'asset_formats':['fbx'],'licenses':{'unreal':'approved'}}
    local={**ENV,'versions':{'unreal':['5.8.1']},'project':native.inspect({'engine':'unreal','project':UE})}
    assert {'E_EXPERIMENTAL','E_BETA'}<={x['code'] for x in native.route(unreal,local)['candidates'][0]['blockers']}
    engine=native.route({**unreal,'allow_experimental':True},local)['candidates'][0]
    assert engine['version']=='5.8.1' and {x['code'] for x in engine['blockers']}=={'E_NATIVE_GATE'}
    web=native.route({'platform':'web','quality':'prototype','required_techniques':['pbr']},{'tools':{'node':True}})
    assert web['selected_engine']=='threejs' and web['ready']
    assert not native.route({'platform':'web','quality':'production','required_techniques':['pbr']},{'tools':{'node':True}})['ready']


def test_interchange_units_axes_winding_and_target_checks():
    plan=asset_plan(ASSET)
    assert validate('native-asset',plan)['valid']
    assert plan['targets']['unity:glb']['payload_coordinates']=='gltf-y-up-metres'
    assert plan['targets']['unity:glb']['basis_scope']=='direct_native_construction_only'
    src={'vertices':[[0,0,0],[1,0,0],[0,2,0]],'normals':[[0,0,1]]*3,'tangents':[[1,0,0,1]]*3,'triangles':[[0,1,2]],
         'transforms':[{'position':[1,2,3],'rotation':[0,0,2**-.5,2**-.5],'scale':[2,1,3]}]}
    unity=asset_transform({**src,'target':'unity'})
    ue=asset_transform({**src,'target':'unreal'})
    assert unity['transforms'][0]['position']==[1,3,2] and ue['transforms'][0]['position']==[200,100,300]
    assert ue['triangles']==[[0,2,1]] and unity['tangents'][0][-1]==-1
    for engine,result in [('unity',unity),('unreal',ue)]:
        back=asset_transform({**result,'source':engine,'target':'foundry'})
        assert back['vertices']==src['vertices'] and back['triangles']==src['triangles'] and back['tangents']==src['tangents']
        assert np.allclose(back['transforms'][0]['rotation'],src['transforms'][0]['rotation'])
        v=np.asarray(result['vertices']); a,b,c=result['triangles'][0]
        assert np.dot(np.cross(v[b]-v[a],v[c]-v[a]),result['normals'][0])>0


def test_reference_uncertainty_and_independent_acceptance():
    brief=reference_spec(BRIEF)
    assert validate('reference-production',brief)['valid'] and len(brief['pillars'])==6
    assert brief['references'][0]['dimensions']==[] and brief['references'][0]['uncertainty']
    item={**BRIEF['references'][0],'dimensions':[{'metres':3,'feature':'beam','basis':'measured','evidence':'fixture tape measure'}]}
    with pytest.raises(OpError,match='dimensions'):
        reference_spec({**BRIEF,'references':[item]})
    warm=reference_spec({**BRIEF,'brief_kind':'warm','references':[{**item,'kind':'technical'}]})
    assert warm['references'][0]['dimensions'][0]['metres']==3
    proof={'status':'pass','artifact':'evidence/fixture.png','sha256':'a'*64}
    states={'technical':{k:proof for k in ('geometry','import','runtime')},'artistic':{k:proof for k in brief['pillars']}}
    assert acceptance(states)['ready_for_owner']
    assert not acceptance({**states,'prototype_asset':True})['ready_for_owner']
    states['artistic']['motion']={**proof,'status':'fail','defect':'stiff_motion','component':'player-rig'}
    repair=acceptance(states)
    assert repair['technical']['ready'] and not repair['artistic']['ready'] and repair['repair_components']==['player-rig']
    assert acceptance({**states,'attempt':3})['repair_components']==[]
