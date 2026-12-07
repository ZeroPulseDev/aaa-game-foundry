"""Runnable small examples for the shared fidelity operation contracts."""
from .production_examples import PROVENANCE

PART={'id':'frame','kind':'rolled_panel','size_m':[.42,.34,.055],'roll_m':.007,
      'corner_radii_m':[.034,.02,.03,.022],'opening_m':[.25,.19],'opening':'through','regions':
      {'body':'coat','roll':'coat','lip':'coat','reveal':'coat'}}
TRACE={'reference':'drawing','component':'frame','feature':'finish'}
REGION={'id':'coat','category':'painted-metal','finish':'machined enamel','physical_repeat_m':.12,'trace':TRACE,
        'pbr':{'base_color':'#3b7779','metallic':0,'roughness':.42}}
LAYERS=[{'id':'cutter_lines','kind':'manufacturing','basis':'Directional tooling specified in the fixture.',
         'mask':{'kind':'pattern','axis':'u','count':3,'contrast':.6},'height_m':.0003,'roughness':.61}]
JOBS=[{'region':REGION,'layers':LAYERS,'size':8}]
SUBJECT={'id':'frame_example','references':[{'id':'drawing','purpose':'technical','category':'mechanical','provenance':PROVENANCE,
    'observations':[{'component':'frame','feature':'finish','kind':'fact','value':'enamel','confidence':1,
                     'statement':'The authored drawing specifies enamel on the main frame.'}]}]}
REF={'id':'ref','op':'intel.reconcile','args':{'spec':SUBJECT}}
PROFILE={'id':'target','op':'fidelity.profile','args':{'spec':{'profile':'engineering'}}}
BRIEF={'id':'brief','op':'intel.compile','args':{'spec':{'id':'frame_example','scope':'mechanical',
    'prompt':'Build a frame for an instrument pod.','reference':'$ref',
    'components':[{'id':'frame','shape':'repeatable','references':['drawing']}]}}}
PARTS=[{'id':'frame','geometry':PART}]
PLAN={'id':'plan','op':'fidelity.plan','args':{'spec':{'brief':'$brief','reference':'$ref','profile':'$target',
    'parts':PARTS,'requirements':[
        {'id':'form','component':'frame','tier':'primary','feature':'volume','size_m':.42,'trace':{'kind':'reference',**TRACE}},
        {'id':'pivot','component':'frame','tier':'runtime','feature':'pivot','size_m':.025,
         'trace':{'kind':'functional','basis':'Mount from the center fixture datum.','interface':'mount'}}]}}}
REG={'id':'region','op':'fidelity.material_region','args':{'spec':{**REGION,'reference':'$ref'}}}
SURFACES={'id':'maps','op':'fidelity.surfaces','args':{'spec':{'reference':'$ref','jobs':JOBS}}}
MESH={'id':'mesh','op':'fidelity.part','args':{'spec':PART}}
ASSET={'id':'build','op':'fidelity.build','args':{'spec':{'plan':'$plan','surfaces':'$maps.surfaces','asset':{
    'brief':'$brief','reference':'$ref','parts':PARTS,'provenance':PROVENANCE}}}}
RUN=[REF,PROFILE,BRIEF,PLAN,SURFACES,ASSET]
EXAMPLES={
    'fidelity.profile':{'args':{'spec':{'profile':'hero'}}},
    'fidelity.part':{'args':MESH['args']},
    'fidelity.material_region':{'setup':[REF],'args':REG['args']},
    'fidelity.layer_surface':{'setup':[REF,REG],'args':{'spec':{'region':'$region','layers':LAYERS,'size':8}}},
    'fidelity.surfaces':{'setup':[REF],'args':SURFACES['args']},
    'fidelity.plan':{'setup':[REF,PROFILE,BRIEF],'args':PLAN['args']},
    'fidelity.build':{'setup':RUN[:-1],'args':ASSET['args']},
    'fidelity.inspect':{'setup':RUN,'args':{'spec':{'plan':'$plan','build':'$build'}}},
    'fidelity.project':{'setup':[MESH],'args':{'spec':{'mesh':'$mesh.mesh','size':16}}},
    'fidelity.lods':{'args':{'spec':{'part':PART,'segments':[4,2]}}},
    'fidelity.native_preflight':{'setup':RUN,'args':{'spec':{'build':'$build','engine':'unreal',
                                                          'editor_version':'5.8.1','packages':['Interchange']}}},
}
