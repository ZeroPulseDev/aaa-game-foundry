"""Read-only, minimal fixtures for the native preflight contracts."""

PROJECT='tests/fixtures/native/unity'
ENV={'tools':{'unity_cli':True,'blender':True},'versions':{'unity':['6000.0.25f1']},
     'project':{'engine':'unity','version':'6000.0.25f1','packages':{'com.unity.pipeline':'0.8.2','com.unity.cloud.gltfast':'6.11.0'}},
     'hardware':{'cpu_threads':8,'free_memory_gb':11,'vram_gb':8,'gpu_features':['hdrp']}}
REQUEST={'engine':'unity','platform':'desktop','genre':'exploration','quality':'production','required_techniques':['asset_import','pbr'],
         'asset_formats':['glb'],'asset_rights':'approved','licenses':{'unity':'approved'},
         'budget':{'max_seconds':120,'min_free_gb':4,'min_cpu_threads':4}}
PROVENANCE={'source':'Foundry native preflight fixture','rights':'approved','license':'repository license'}
BRIEF={'prompt':'Explore a compact rain-soaked transit station.','brief_kind':'cold','pillars':{'environment':'credible wet weather'},
       'references':[{'id':'station-light','kind':'appearance','observation':'Warm windows against cool pavement',
                     'pillars':['materials','environment'],'provenance':{'source':'example observation','rights':'reference_only'}}]}
ASSET={'id':'station_module','provenance':PROVENANCE,'channels':['mesh_hierarchy','uv_channels','material_slots','collision','sockets'],
       'targets':[{'engine':'unity','format':'glb'},{'engine':'unreal','format':'fbx'}]}
EXAMPLES={f'native.{k}':{'args':v} for k,v in {
    'catalog':{}, 'detect':{}, 'inspect':{'spec':{'engine':'unity','project':PROJECT}},
    'adapter':{'spec':{'engine':'unreal','action':'discover'}},
    'route':{'request':REQUEST,'environment':ENV},'reference_spec':{'spec':BRIEF},'asset_plan':{'spec':ASSET},
    'asset_transform':{'spec':{'target':'unreal','vertices':[[0,0,0],[1,0,0],[0,1,0]],'triangles':[[0,1,2]]}},
    'acceptance':{'spec':{'quality':'production','attempt':0}},
}.items()}
EXAMPLES.update({f'native.{k}':{'args':{'spec':v}} for k,v in {
    'fixture_package':{},
    'maturity':{'subject':'inspection_console'},
    'prepare_project':{'engine':'unreal','preview':True},
    'unreal_execute':{'execute':False},
}.items()})
EXAMPLES.update({f'native.{k}':{'setup':[{'id':'fixture','op':'native.fixture_package','args':{'spec':{}}}],'args':{'spec':v}} for k,v in {
    'compile_asset':'$fixture.reference',
    'material_bindings':{'engine':'unreal','material':'$fixture.spec.materials.0'},
    'package_validate':'$fixture.spec',
    'package_convert':{'engine':'unity','package':'$fixture.spec'},
    'inspect_quality':{'package':'$fixture.spec','criteria':'$fixture.criteria','prototype':True},
}.items()})
