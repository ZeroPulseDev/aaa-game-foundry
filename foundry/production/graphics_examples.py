"""Bounded contract examples for the material and graphics registry."""

PBR={'id':'coated','base_color':'#86583d','roughness':.42,'clearcoat':.6}
FLAT={'schema':'aaa-foundry/texture-raster/1','width':2,'height':2,'channels':1,'encoding':'data','data':[0,.3,.7,1]}
NORMAL={'schema':'aaa-foundry/texture-raster/1','width':2,'height':2,'channels':3,'encoding':'data','data':[.5,.5,1]*4}
SOURCE={'source':'foundry:example','license':'repository license','type':'procedural'}
LIGHT={'lights':[{'id':'sun','type':'directional','temperature_k':5200,'shadow':{'enabled':True}}],
       'environment':{'texture':'sky'},'probes':[{'id':'shop','asset':'interior','position':[2,1,1]}]}
LIGHT_STEP={'id':'light','op':'graphics.lighting_spec','args':{'spec':LIGHT}}
MANIFEST={'id':'maps','op':'material.texture_manifest','args':{'spec':{'textures':{'orm':{
    'raster':NORMAL,'provenance':SOURCE}}}}}

EXAMPLES={name:{'setup':setup,'args':args} for name,(setup,args) in {
    'material.texture_pattern':([],{'spec':{'pattern':'voronoi','width':16,'height':16,'seed':13}}),
    'material.texture_process':([],{'texture':FLAT,'spec':{'action':'normal'}}),
    'material.texture_combine':([],{'sources':[FLAT,FLAT,FLAT],'spec':{'action':'pack'}}),
    'material.surface_maps':([],{'heightmap':{'schema':'aaa-foundry/texture-raster/1','width':4,'height':4,
        'encoding':'data','channels':1,'data':[0,.3,.7,1]*4},'spec':{'roughness':.67,'exposed_metal':.5}}),
    'material.texture_atlas':([],{'tiles':[{'id':'strip','texture':FLAT}],'spec':{'tile_px':8}}),
    'material.texel_density':([],{'spec':{'positions':[[0,0,0],[2,0,0],[0,2,0]],'uv':[[0,0],[1,0],[0,1]],
                                         'triangles':[[0,1,2]],'texture_size':[64,64]}}),
    'material.pbr_contract':([],{'spec':PBR}),
    'material.normal_detail':([],{'base':NORMAL,'detail':NORMAL}),
    'material.surface_preset':([],{'spec':{'preset':'fabric','size':8,'seed':7}}),
    'material.texture_manifest':([],MANIFEST['args']),
    'material.pbr_gltf':([MANIFEST],{'spec':{**PBR,'textures':{'orm':'orm'}},'manifest':'$maps'}),
    'material.texture_compress':([],{'spec':{'texture':NORMAL,'inspect':True}}),
    'graphics.lighting_spec':([],LIGHT_STEP['args']),
    'graphics.reflection_select':([LIGHT_STEP],{'lighting':'$light','query':{'position':[3,2,1]}}),
    'graphics.weather_step':([],{'state':{'hour':16,'rain':.15},'target':{'rain':.75},'dt_s':3}),
    'graphics.wet_surface':([],{'material':PBR,'weather':{'wetness':.7}}),
    'graphics.streaming_policy':([],{'spec':{'concurrency':2,'retries':1,'cache_entries':1}}),
    'graphics.quality_budget':([],{'spec':{'profile':'low','counters':{'shadow_lights':2}}}),
    'graphics.backend_mapping':([],{'spec':{'backend':'three_webgl','post':{'ambient_occlusion':'screen'}}}),
}.items()}
