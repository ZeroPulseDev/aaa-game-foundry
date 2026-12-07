"""Small runnable examples for the production execution contracts."""
import base64
import struct


PROVENANCE={'source':'Foundry original engineering example','rights':'approved','license':'repository license'}
SKELETON={'joints':[{'name':'root','head':[0,0,0],'tail':[0,0,1]}, {'name':'tip','parent':'root','head':[0,0,1],'tail':[0,0,2]}]}
LAYOUT={'level_grid':['...','##.'],'spawn':[0,0],'objective_cell':[2,0]}
PART={'id':'shell','kind':'panel','size_m':[1.2,1.1,.2],'bevel_m':.01,
      'opening_m':[.8,.7],'opening':'through','regions':{'surface':'paint','edge':'paint','reveal':'paint'}}


def embedded_clip():
    data=struct.pack('<8f',0,1,0,0,0,0,0,-.4)
    return {'asset':{'version':'2.0'},'nodes':[{'name':'root','children':[1]},{'name':'tip'}],
            'scene':0,'scenes':[{'nodes':[0]}],
            'buffers':[{'byteLength':len(data),'uri':'data:application/octet-stream;base64,'+base64.b64encode(data).decode()}],
            'bufferViews':[{'buffer':0,'byteLength':8},{'buffer':0,'byteOffset':8,'byteLength':24}],
            'accessors':[{'type':'SCALAR','componentType':5126,'bufferView':0,'count':2,'min':[0],'max':[1]},
                         {'type':'VEC3','componentType':5126,'bufferView':1,'count':2}],
            'animations':[{'name':'advance','samplers':[{'input':0,'output':1,'interpolation':'LINEAR'}],
                           'channels':[{'sampler':0,'target':{'node':0,'path':'translation'}}]}]}


REFERENCES={'id':'sample_module','references':[{'id':'drawing','purpose':'technical','category':'mechanical','provenance':PROVENANCE,
    'observations':[{'component':'shell','feature':'aperture','kind':'fact','value':'through','confidence':1.,
                     'statement':'The diagram includes an axial opening and a retained upper bolt.'}]}]}
PARTS=[{'id':'shell','geometry':PART},{'id':'bolt','parent':'shell','geometry':{
    'kind':'fastener','radius_m':.025,'head_m':.013,'length_m':.035,'regions':{'surface':'paint'}}}]
BUILD={'brief':'$brief','reference':'$ref','provenance':PROVENANCE,'parts':PARTS,
       'materials':[{'id':'paint','pbr':{'base_color':'#536954','roughness':.5}}],
       'features':[{'id':'pass','tier':'secondary','component':'shell','feature':'through-opening','size_m':.7,'view_distance_m':1.},
                   {'id':'bolt','tier':'tertiary','component':'bolt','feature':'hex-head','size_m':.05,'view_distance_m':1.}]}
BASE=[
    {'id':'ref','op':'intel.reconcile','args':{'spec':REFERENCES}},
    {'id':'brief','op':'intel.compile','args':{'spec':{'id':'sample_module','scope':'architecture','prompt':'Build a service portal.',
       'reference':'$ref','components':[{'id':'shell','shape':'repeatable','references':['drawing']},
                                      {'id':'bolt','parent':'shell','shape':'repeatable','references':['drawing']}]}}}
]
GOOD={'id':'good','op':'production.build_asset','args':{'spec':BUILD}}
CLIP={'id':'clip','op':'production.import_clip','args':{'spec':{'gltf':embedded_clip(),'skeleton':SKELETON}}}
EXAMPLES={
    'production.part':{'args':{'spec':PART}},
    'production.aperture_check':{'setup':[{'id':'panel','op':'production.part','args':{'spec':PART}}],
                                 'args':{'spec':{'mesh':'$panel.mesh','min_m':[-.2,-.2],'max_m':[.2,.2]}}},
    'production.build_asset':{'setup':BASE,'args':{'spec':BUILD}},
    'production.export_asset':{'setup':BASE+[GOOD],'args':{'spec':{'build':'$good'}}},
    'production.repair_asset':{'setup':BASE+[GOOD,
        {'id':'bad','op':'production.build_asset','args':{'spec':{**BUILD,'parts':PARTS[:1]}}},
        {'id':'quality','op':'intel.quality_contract','args':{'spec':{'id':'sample_module','applicable':['geometry'],'requirements':[
            {'id':'bolt','component':'bolt','pillar':'geometry','statement':'The upper fastener is required.', 'checks':[{'kind':'component_present'}]}]}}}],
        'args':{'spec':{'contract':'$quality','components':[{'id':'bolt','cache':'bolt'}],'component':'bolt','before':'$bad','after':'$good'}}},
    'production.first_person':{'args':{'spec':{'layout':LAYOUT,'timeline':[{'forward':1,'frames':58},{'interact':True}]}}},
    'production.gameplay_events':{'args':{'spec':{'events':[{'id':'pick','kind':'pickup','target':'key'},
                                {'id':'equip','kind':'equip','target':'key','slot':'hand'}]}}},
    'production.npc_perception':{'args':{'spec':{'layout':LAYOUT,'observer':[.5,.5],'target':[2.5,.5]}}},
    'production.bind_weights':{'args':{'spec':{'skeleton':SKELETON,'positions':[[0,0,.2],[.05,0,1.8]],'max_influences':2}}},
    'production.import_clip':{'args':CLIP['args']},
    'production.retarget_contacts':{'setup':[CLIP],'args':{'spec':{'source':SKELETON,'target':SKELETON,'clip':'$clip.clip',
        'mapping':{'root':'root','tip':'tip'},'contacts':[{'joint':'tip','start_s':0.,'end_s':1.,'tolerance_m':.5}]}}},
}
