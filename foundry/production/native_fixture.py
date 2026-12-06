"""Original diagnostic console and deterministic native payload conversion."""
from __future__ import annotations

from copy import deepcopy
import json
import struct

from .native_assets import asset_transform
from .native_engines import OBJ, native_op, object_value, require
from .native_packages import material_bindings, package_validate

SOURCE = {'source': 'Foundry original inspection console', 'rights': 'approved', 'license': 'repository license'}
DIMENSIONS = {'housing_mesh': [1.2, .46, .8], 'lever_mesh': [.14, .12, .24], 'signal_mesh': [.26, .06, .16]}
REFERENCE = {
    'id': 'inspection_console', 'category': 'mechanical',
    'brief': {
        'prompt': 'Build a compact inspection console with a sliding lever and an illuminated signal panel.',
        'brief_kind': 'warm',
        'pillars': {'geometry': 'Chamfered housing and separated controls', 'materials': 'Paint, bare metal and emissive signal',
                    'gameplay': 'Lever moves between two stops'},
        'references': [{
            'id': 'console_drawing', 'kind': 'technical', 'observation': 'Original fixture design with a lowered front control rail.',
            'pillars': ['geometry', 'materials', 'gameplay'], 'provenance': SOURCE,
            'dimensions': [{'feature': 'housing.width', 'metres': 1.2, 'basis': 'user_dimensioned',
                            'evidence': 'Foundry inspection console fixture dimensions'}],
        }],
    },
    'constraints': {'available_methods': ['precision_surface', 'subdivision', 'procedural', 'unreal_geometry', 'unity_mesh']},
    'components': [
        {'id': 'housing', 'shape': 'repeatable', 'observations': [
            {'kind': 'silhouette', 'reference': 'console_drawing', 'statement': 'Eight-corner housing profile with straight sides.'},
            {'kind': 'material_region', 'reference': 'console_drawing', 'statement': 'Painted cabinet with bare metal along the upper trim.'},
        ]},
        {'id': 'lever', 'parent': 'housing', 'shape': 'repeatable', 'observations': [
            {'kind': 'function', 'reference': 'console_drawing', 'statement': 'Slide horizontally between two stops.'},
            {'kind': 'unknown_dimension', 'reference': 'console_drawing', 'statement': 'Depth of the concealed lever mechanism is unspecified.'},
        ]},
        {'id': 'signal', 'parent': 'housing', 'shape': 'repeatable', 'observations': [
            {'kind': 'landmark', 'reference': 'console_drawing', 'statement': 'Offset emissive panel on the opposite side of the lever.'},
        ]},
    ],
}


def chamfered_prism(key, dimensions, cut, slots):
    x, y, z = (d / 2 for d in dimensions)
    perimeter = [(-x+cut,-y),(x-cut,-y),(x,-y+cut),(x,y-cut),(x-cut,y),(-x+cut,y),(-x,y-cut),(-x,-y+cut)]
    vertices = [[a,b,k] for k in (-z,z) for a,b in perimeter]
    triangles = [[0,i+1,i] for i in range(1,7)] + [[8,8+i,9+i] for i in range(1,7)]
    indices = [0] * 6 + [len(slots)-1] * 6
    for i in range(8):
        j = (i+1) % 8
        triangles.extend([[i,j,j+8],[i,j+8,i+8]])
        indices.extend([0,0])
    return {'id':key,'vertices':vertices,'triangles':triangles,'material_slots':slots,'triangle_slots':indices,
            'uv_channels':diagnostic_uvs(vertices),
            'files':[f'Assets/Exchange/{key}.glb']}


def diagnostic_uvs(vertices):
    """Two full-rank test projections. Texture atlases still require authored unwraps."""
    channels=[]
    for sx,sy in ((.192,.383),(-.371,.156)):
        uv=[(x+sx*z,y+sy*z) for x,y,z in vertices]
        (u0,v0),(u1,v1)=tuple(map(min,zip(*uv))),tuple(map(max,zip(*uv)))
        channels.append([[(u-u0)/(u1-u0),(v-v0)/(v1-v0)] for u,v in uv])
    return channels


@native_op('fixture_package','Build the lightweight inspection console package and its offline acceptance criteria.',{'spec':OBJ},
           '{schema,reference,spec,criteria}', ['original portable geometry','source dimensions and interaction stable'])
def fixture_package(spec):
    require(not object_value(spec,'fixture options'), 'the bounded reference fixture has no generation options')
    materials = [
        {'id':'paint','base_color':'#315e63','metallic':.2,'roughness':.52},
        {'id':'alloy','base_color':'#c1b8a3','metallic':.82,'roughness':.3},
        {'id':'indicator','base_color':'#1e602f','roughness':.38,'emissive':'#80efac','emissive_strength':2.5},
    ]
    meshes = [
        chamfered_prism('housing_mesh',DIMENSIONS['housing_mesh'],.045,['paint','alloy']),
        chamfered_prism('lever_mesh',DIMENSIONS['lever_mesh'],.018,['alloy']),
        chamfered_prism('signal_mesh',DIMENSIONS['signal_mesh'],.012,['indicator']),
        chamfered_prism('housing_lod',DIMENSIONS['housing_mesh'],.08,['paint']),
    ]
    # An octagonal bipyramid gives the diagnostic housing a smaller triangle count.
    lod=meshes[-1]
    lod['vertices'] = lod['vertices'][:8] + [[0,0,.4],[0,0,-.4]]
    lod['vertices'] = [[x,y,0] for x,y,_ in lod['vertices'][:8]] + lod['vertices'][8:]
    lod['triangles'] = [[i,(i+1)%8,8] for i in range(8)] + [[(i+1)%8,i,9] for i in range(8)]
    lod['triangle_slots'] = [0]*16
    lod['uv_channels'] = diagnostic_uvs(lod['vertices'])
    components = [
        {'id':'housing','mesh':'housing_mesh','transform':{'position':[0,0,.4]},'collision':'box','lod_meshes':['housing_lod'],
         'sockets':{'service_port':{'position':[.44,-.23,.24]}}},
        {'id':'lever','mesh':'lever_mesh','parent':'housing','transform':{'position':[-.28,-.31,.12]},'collision':'box'},
        {'id':'signal','mesh':'signal_mesh','parent':'housing','transform':{'position':[.32,-.27,.23]}},
    ]
    package = {'id':'inspection_console','provenance':SOURCE,'reference_ids':['console_drawing'],'materials':materials,'meshes':meshes,
               'components':components,'textures':[],'interaction':{'kind':'toggle_translation','component':'lever','delta_m':[.13,0,0]},
               'editable_sources':['foundry/production/native_fixture.py'],'limitations':['prototype engineering fixture','no skeletal rig or animation clips']}
    criteria = {'dimensions_m':DIMENSIONS,'dimension_tolerance_m':.001,'components':['housing','lever','signal'],
                'colliders':['housing','lever'],'meshes_require_closed':['housing_mesh','lever_mesh','signal_mesh','housing_lod'],
                'separated_pairs':[['lever','signal']],'grounded_components':['housing'],'requires_interaction':True}
    return {'schema':'aaa-foundry/native-fixture/1','reference':deepcopy(REFERENCE),'spec':deepcopy(package),'criteria':deepcopy(criteria)}


def payload_for(engine, package, profile=None):
    def trs_list(values):
        return asset_transform({'target':engine,'transforms':values})['transforms']

    meshes = []
    for mesh in package['meshes']:
        converted = asset_transform({'target':engine,'vertices':mesh['vertices'],'triangles':mesh['triangles']})
        meshes.append({**mesh,'vertices':converted['vertices'],'triangles':converted['triangles']})
    components=[]
    for original in package['components']:
        require(not any(original['pivot_m']), 'native fixture accepts mesh-local origin pivots only')
        component={**original,'transform':trs_list([original['transform']])[0]}
        component['sockets']={key:trs_list([value])[0] for key,value in original['sockets'].items()}
        components.append(component)
    bindings = []
    for material in package['materials']:
        request={'engine':engine,'material':material}
        if profile: request['profile']=profile
        bindings.append(material_bindings(request))
    interaction=package['interaction']
    if interaction:
        delta=trs_list([{'position':interaction['delta_m']}])[0]['position']
        interaction={**interaction,'delta':delta}
    units='centimetres' if engine=='unreal' else 'metres'
    return {'schema':'aaa-foundry/native-editor-payload/1','id':package['id'],'engine':engine,'units':units,'materials':bindings,
            'textures':package['textures'],'meshes':meshes,'components':components,'interaction':interaction}


@native_op('package_convert','Derive direct native construction data and qualified material bindings from one package.',{'spec':OBJ},
           '{schema,id,engine,units,materials,meshes,components,textures,interaction}', ['axis and winding match the shared conversion','no editor execution'])
def package_convert(spec):
    spec=object_value(spec,'conversion options'); engine=spec.get('engine')
    require(engine in ('unity','unreal'),'select unity or unreal')
    package=package_validate(spec.get('package'))['package']
    if engine=='unreal':
        asset_settings={}
        meshes={m['id']:m for m in package['meshes']}
        for component in package['components']:
            key=component['mesh']
            definition={k:component[k] for k in ('collision','lod_meshes','sockets')}
            require(asset_settings.setdefault(key,definition)==definition,
                    'Unreal shared StaticMesh instances require identical collision, LODs and sockets')
            for lod in component['lod_meshes']:
                require(set(meshes[lod]['material_slots'])<=set(meshes[key]['material_slots']),
                        'Unreal LOD slots must reference the base mesh material slots')
    return payload_for(engine,package,spec.get('profile'))


def mesh_glb(mesh, materials):
    """Write one metric Y-up GLB; the external importer owns basis conversion."""
    converted=asset_transform({'target':'threejs','vertices':mesh['vertices'],'triangles':mesh['triangles']})
    data=bytearray()
    views=[]; accessors=[]

    def add(values, fmt, components, kind, target, extrema=False):
        width=struct.calcsize('<'+fmt)
        flat=[v for row in values for v in row]
        size=len(flat)*width
        views.append({'buffer':0,'byteOffset':len(data),'byteLength':size,'target':target})
        data.extend(struct.pack('<'+str(len(flat))+fmt,*flat))
        data.extend(bytes((-len(data))%4))
        accessor={'bufferView':len(views)-1,'componentType':components,'count':len(values),'type':kind}
        if extrema:
            accessor.update(min=[min(axis) for axis in zip(*values)],max=[max(axis) for axis in zip(*values)])
        accessors.append(accessor)
        return len(accessors)-1

    positions=add(converted['vertices'],'f',5126,'VEC3',34962,True)
    attrs={'POSITION':positions}
    for i, channel in enumerate(mesh['uv_channels']):
        attrs[f'TEXCOORD_{i}']=add(channel,'f',5126,'VEC2',34962)
    primitives=[]; gltf_materials=[]
    for index, name in enumerate(mesh['material_slots']):
        faces=[[v] for face,slot in zip(converted['triangles'],mesh['triangle_slots']) if index==slot for v in face]
        if not faces: continue
        material=materials[name]
        gltf_materials.append({'name':name,'pbrMetallicRoughness':{'baseColorFactor':material['base_color']+[1],
                               'metallicFactor':material['metallic'],'roughnessFactor':material['roughness']}})
        primitives.append({'attributes':attrs,'indices':add(faces,'I',5125,'SCALAR',34963),'material':len(gltf_materials)-1})
    doc={'asset':{'version':'2.0','generator':'AAA Game Foundry'},'scene':0,'scenes':[{'nodes':[0]}],
         'nodes':[{'name':mesh['id'],'mesh':0}],'meshes':[{'name':mesh['id'],'primitives':primitives}],
         'materials':gltf_materials,'buffers':[{'byteLength':len(data)}],'bufferViews':views,'accessors':accessors}
    encoded=json.dumps(doc,separators=(',',':')).encode()
    encoded+=b' '*((-len(encoded))%4)
    return (struct.pack('<4sII',b'glTF',2,28+len(encoded)+len(data))+struct.pack('<I4s',len(encoded),b'JSON')+
            encoded+struct.pack('<I4s',len(data),b'BIN\0')+data)
