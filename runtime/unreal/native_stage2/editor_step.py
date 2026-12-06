"""Unreal 5.8 isolated editor job. Invoke through native.unreal_execute."""
import json
from pathlib import Path
import traceback

import unreal

ROOT = Path(__file__).resolve().parent
DEST = '/Game/FoundryNativeFixture'


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def vec(v):
    return unreal.Vector(*v)


def xyz(v):
    return [v.x, v.y, v.z]


def near(a, b, tolerance=.1):
    return all(abs(x-y)<=tolerance for x,y in zip(a,b))


def close_transform(actual, requested):
    q=actual.rotation
    rotation=[q.x,q.y,q.z,q.w]
    return (near(xyz(actual.translation),requested['position']) and near(xyz(actual.scale3d),requested['scale'],.001)
            and (near(rotation,requested['rotation'],.001) or near(rotation,[-a for a in requested['rotation']],.001)))


def import_asset(tools, relative, leaf, expected):
    task=unreal.AssetImportTask()
    for name,value in {'filename':str(ROOT/relative),'destination_path':f'{DEST}/{leaf}','automated':True,
                       'replace_existing':False,'save':True}.items():
        task.set_editor_property(name,value)
    tools.import_asset_tasks([task])
    accepted=[asset for asset in task.get_objects() if isinstance(asset,expected)]
    check(len(accepted)==1,f'expected a single {expected.__name__} from {relative}')
    return accepted[0]


def make_material(tools, data, textures):
    api=unreal.MaterialEditingLibrary
    name=data['id']
    master=tools.create_asset('M_'+name,f'{DEST}/Materials',unreal.Material,unreal.MaterialFactoryNew())
    check(master is not None,f'cannot create master material {name}')
    properties={'BaseColor':'MP_BASE_COLOR','Metallic':'MP_METALLIC','Roughness':'MP_ROUGHNESS',
                'EmissiveColor':'MP_EMISSIVE_COLOR','AO':'MP_AMBIENT_OCCLUSION'}
    nodes={}
    output={}

    def expression(cls, properties_, x, y):
        node=api.create_material_expression(master,cls,x,y)
        check(node is not None,f'could not create {cls.__name__}')
        for key,value in properties_.items(): node.set_editor_property(key,value)
        return node

    def multiply(a,b,y):
        node=expression(unreal.MaterialExpressionMultiply,{},-250,y)
        check(api.connect_material_expressions(*a,node,'A') and api.connect_material_expressions(*b,node,'B'),
              'could not link material multiply')
        return node,''

    for i,(param,value) in enumerate(data['parameters'].items()):
        color=isinstance(value,list)
        if color: value=unreal.LinearColor(*value,1.)
        cls=unreal.MaterialExpressionVectorParameter if color else unreal.MaterialExpressionScalarParameter
        nodes[param]=(expression(cls,{'parameter_name':param,'default_value':value},-950,i*100),'')
    output.update({param:nodes[param] for param in properties})
    if data['textures']:
        coord=expression(unreal.MaterialExpressionTextureCoordinate,{},-1300,-200)
        uv_node=expression(unreal.MaterialExpressionAppendVector,{},-1120,-200)
        check(api.connect_material_expressions(*nodes['UVScaleU'],uv_node,'A') and
              api.connect_material_expressions(*nodes['UVScaleV'],uv_node,'B'),'cannot assemble UV scale')
        uv=multiply((coord,''),(uv_node,''),-250)
    sampled={}
    for i, slot in enumerate(data['textures']):
        role=slot['role']; tex=textures[slot['id']]
        sampler={'normal':unreal.MaterialSamplerType.SAMPLERTYPE_NORMAL,'orm':unreal.MaterialSamplerType.SAMPLERTYPE_MASKS}
        node=expression(unreal.MaterialExpressionTextureSampleParameter2D,
                        {'parameter_name':slot['parameter'],'texture':tex,
                         'sampler_type':sampler.get(role,unreal.MaterialSamplerType.SAMPLERTYPE_COLOR)},-600,450+i*150)
        check(api.connect_material_expressions(*uv,node,'UVs'),'cannot link texture UV')
        sampled[slot['parameter']]=tex
        if role=='normal':
            properties['Normal']='MP_NORMAL'; output['Normal']=(node,'RGB')
        elif role=='orm':
            for j,(parameter,channel) in enumerate((('AO','R'),('Roughness','G'),('Metallic','B'))):
                output[parameter]=multiply(nodes[parameter],(node,channel),550+j*100)
        else:
            parameter='BaseColor' if role=='base_color' else 'EmissiveColor'
            output[parameter]=multiply(nodes[parameter],(node,'RGB'),450+i*100)
    for parameter,value in output.items():
        check(api.connect_material_property(*value,getattr(unreal.MaterialProperty,properties[parameter])),
              f'cannot connect material output {parameter}')
    api.recompile_material(master)
    inst=tools.create_asset('MI_'+name,f'{DEST}/Materials',unreal.MaterialInstanceConstant,unreal.MaterialInstanceConstantFactoryNew())
    check(inst is not None,f'cannot create material instance {name}')
    api.set_material_instance_parent(inst,master)
    for param,value in data['parameters'].items():
        if param in ('UVScaleU','UVScaleV') and not sampled: continue
        applied=(api.set_material_instance_vector_parameter_value(inst,param,unreal.LinearColor(*value,1.)) if isinstance(value,list)
                 else api.set_material_instance_scalar_parameter_value(inst,param,value))
        check(applied,f'instance override {param} failed')
    for param,tex in sampled.items():
        check(api.set_material_instance_texture_parameter_value(inst,param,tex),f'instance texture {param} failed')
    api.update_material_instance(inst)
    for item in (master,inst): check(unreal.EditorAssetLibrary.save_loaded_asset(item),f'asset {item.get_name()} did not save')
    return inst


def mesh_from_buffers(row, material_ids):
    buffers=unreal.GeometryScriptSimpleMeshBuffers(vertices=[vec(v) for v in row['vertices']],
                                                   triangles=[unreal.IntVector(*t) for t in row['triangles']])
    for i, channel in enumerate(row['uv_channels']):
        buffers.set_editor_property(f'uv{i}',[unreal.Vector2D(*uv) for uv in channel])
    mesh=unreal.new_object(unreal.DynamicMesh)
    mesh.append_buffers_to_mesh(buffers)
    check(mesh.get_triangle_count()==len(row['triangles']),f'Geometry Script triangle mismatch for {row["id"]}')
    mesh.enable_material_ids()
    for i,slot in enumerate(row['triangle_slots']):
        mesh.set_triangle_material_id(i,material_ids[slot])
    return mesh


def execute(data, report):
    tools=unreal.AssetToolsHelpers.get_asset_tools()
    level=unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    actors=unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    meshes=unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
    check(all((tools, level, actors, meshes)), 'required native editor subsystems are unavailable')
    check(level.new_level(f'{DEST}/InspectionConsoleMap'), 'could not create isolated map')
    textures={}
    roles={slot['id']:slot['role'] for m in data['materials'] for slot in m['textures']}
    for entry in data['textures']:
        key=entry['id']
        if key not in roles: continue
        tex=import_asset(tools,entry['path'],'Textures',unreal.Texture2D)
        tex.set_editor_property('srgb',entry['space']=='srgb')
        if roles[key]=='normal': tex.set_editor_property('compression_settings',unreal.TextureCompressionSettings.TC_NORMALMAP)
        if roles[key]=='orm': tex.set_editor_property('compression_settings',unreal.TextureCompressionSettings.TC_MASKS)
        check(unreal.EditorAssetLibrary.save_loaded_asset(tex),'texture settings were not saved')
        textures[key]=tex
    materials={m['id']:make_material(tools,m,textures) for m in data['materials']}
    witnesses={}
    compiled={}
    rows={mesh['id']:mesh for mesh in data['meshes']}
    options=unreal.GeometryScriptCreateNewStaticMeshAssetOptions()
    for name,value in {'enable_recompute_normals':True,'enable_recompute_tangents':True,'enable_nanite':False,
                       'enable_collision':False}.items():
        options.set_editor_property(name,value)
    # Dynamic construction and external import are checked independently.
    for key,row in rows.items():
        imported=import_asset(tools,row['exchange'],'Imported',unreal.StaticMesh)
        dynamic=mesh_from_buffers(row,list(range(len(row['material_slots']))))
        native,outcome=unreal.GeometryScript_NewAssetUtils.create_new_static_mesh_asset_from_mesh(dynamic,f'{DEST}/Native/SM_{key}',options)
        check(native is not None and outcome==unreal.GeometryScriptOutcomePins.SUCCESS,f'failed to create static mesh {key}')
        slots=[]
        for material_id in row['material_slots']:
            slot=unreal.StaticMaterial()
            slot.set_editor_property('material_interface',materials[material_id])
            slot.set_editor_property('material_slot_name',unreal.Name(material_id))
            slots.append(slot)
        native.set_editor_property('static_materials',slots)
        dimensions=[max(v[i] for v in row['vertices'])-min(v[i] for v in row['vertices']) for i in range(3)]
        a=xyz(native.get_bounding_box().max-native.get_bounding_box().min)
        b=xyz(imported.get_bounding_box().max-imported.get_bounding_box().min)
        check(near(a,dimensions),f'wrong native dimensions for {key}: {a} vs {dimensions}')
        check(near(b,dimensions),f'wrong import dimensions or axes for {key}: {b} vs {dimensions}')
        uv=meshes.get_num_uv_channels(native,0)
        check(uv>=len(row['uv_channels']) and meshes.get_num_uv_channels(imported,0)>=len(row['uv_channels']),
              f'UV requirement failed for {key}')
        check(meshes.get_number_materials(native)==len(slots),f'wrong native slot count for {key}')
        check(all(native.get_material(i)==materials[mid] for i,mid in enumerate(row['material_slots'])),f'wrong native material slots for {key}')
        compiled[key]=native
        witnesses[key]={'built_dimensions_cm':a,'imported_dimensions_cm':b,'triangles':dynamic.get_triangle_count(),
                        'uv_channels':uv,'material_slots':len(slots)}
    scene={}
    authored=set()
    for c in data['components']:
        key=c['id']; model=compiled[c['mesh']]; transform=c['transform']
        source_slots=rows[c['mesh']]['material_slots']
        first_use=c['mesh'] not in authored
        for lod_index,lod in enumerate(c['lod_meshes'] if first_use else [],1):
            lod_row=rows[lod]
            check(set(lod_row['material_slots'])<=set(source_slots),'LOD needs the LOD0 material IDs')
            remap=[source_slots.index(mid) for mid in lod_row['material_slots']]
            source=mesh_from_buffers(lod_row,remap)
            write=unreal.GeometryScriptMeshWriteLOD(lod_index=lod_index)
            opt=unreal.GeometryScriptCopyMeshToAssetOptions()
            opt.set_editor_property('enable_recompute_normals',True)
            opt.set_editor_property('enable_recompute_tangents',True)
            _, outcome=unreal.GeometryScript_AssetUtils.copy_mesh_to_static_mesh(source,model,opt,write,use_section_materials=False)
            check(outcome==unreal.GeometryScriptOutcomePins.SUCCESS,f'LOD build failed for {key}')
        if first_use and c['collision']!='none':
            shape=unreal.ScriptCollisionShapeType.BOX if c['collision']=='box' else unreal.ScriptCollisionShapeType.NDOP26
            check(meshes.add_simple_collisions(model,shape)>=0 and meshes.get_simple_collision_count(model)>0,f'missing collision for {key}')
        actor=actors.spawn_actor_from_class(unreal.StaticMeshActor,unreal.Vector())
        check(actor is not None,f'could not spawn {key}')
        actor.set_actor_label(key)
        component=actor.get_component_by_class(unreal.StaticMeshComponent)
        component.set_mobility(unreal.ComponentMobility.MOVABLE)
        component.set_static_mesh(model)
        if c['parent']:
            actor.attach_to_actor(scene[c['parent']],unreal.Name(''),unreal.AttachmentRule.KEEP_RELATIVE,
                                  unreal.AttachmentRule.KEEP_RELATIVE,unreal.AttachmentRule.KEEP_RELATIVE,False)
            check(actor.get_attach_parent_actor()==scene[c['parent']],f'parent attachment failed for {key}')
        pose=unreal.Transform(location=vec(transform['position']),rotation=unreal.Quat(*transform['rotation']),
                              scale=vec(transform['scale']))
        actor.set_actor_relative_transform(pose,False,True)
        saved_pose=unreal.Transform(location=component.get_editor_property('relative_location'),
                                    rotation=component.get_editor_property('relative_rotation').quaternion(),
                                    scale=component.get_editor_property('relative_scale3d'))
        check(close_transform(saved_pose,transform),f'native transform checks failed for {key}')
        for name,socket_pose in (c['sockets'].items() if first_use else []):
            socket=unreal.new_object(unreal.StaticMeshSocket,outer=model)
            for prop,value in {'socket_name':unreal.Name(name),'relative_location':vec(socket_pose['position']),
                               'relative_rotation':unreal.Quat(*socket_pose['rotation']).rotator(),
                               'relative_scale':vec(socket_pose['scale'])}.items():
                socket.set_editor_property(prop,value)
            model.add_socket(socket)
            check(model.find_socket(unreal.Name(name)) is not None,f'attachment socket {name} missing')
        check(unreal.EditorAssetLibrary.save_loaded_asset(model),f'model {key} did not save')
        scene[key]=actor
        witnesses[c['mesh']].update(collision_shapes=meshes.get_simple_collision_count(model),lods=meshes.get_lod_count(model))
        check(witnesses[c['mesh']]['lods']>=1+len(c['lod_meshes']),f'LOD count mismatch for {key}')
        authored.add(c['mesh'])
    if interaction:=data.get('interaction'):
        actor=scene[interaction['component']]
        travel=interaction['delta']
        tag='FoundryTravel:X={:.6f} Y={:.6f} Z={:.6f}'.format(*travel)
        actor.set_editor_property('tags',[unreal.Name('FoundryFixtureLever'),unreal.Name(tag)])
        component=actor.get_component_by_class(unreal.StaticMeshComponent)
        start=component.get_editor_property('relative_location')
        delta=vec(travel); destination=start+delta
        actor.set_actor_relative_location(destination,False,True)
        check(near(xyz(component.get_editor_property('relative_location')),xyz(destination)),'lever did not reach second stop')
        actor.set_actor_relative_location(start,False,True)
        check(near(xyz(component.get_editor_property('relative_location')),xyz(start)),'lever did not restore its initial stop')
    if data['id']=='inspection_console':
        shot=actors.spawn_actor_from_class(unreal.CameraActor,unreal.Vector(-240.,-165.,130.),unreal.Rotator())
        check(shot is not None,'fixture camera could not be spawned')
        aim=unreal.Vector(0.,0.,45.)-shot.get_actor_location()
        shot.set_actor_rotation(aim.rotator(),False)
        shot.set_editor_property('tags',[unreal.Name('FoundryFixtureCamera')])
        light=actors.spawn_actor_from_class(unreal.DirectionalLight,unreal.Vector(),unreal.Rotator(pitch=-45.,yaw=35.))
        check(light is not None,'fixture light could not be spawned')
    check(unreal.EditorLoadingAndSavingUtils.save_current_level(),'native map save failed')
    report['checks']={'geometry':witnesses,'materials':sorted(materials),'actors':sorted(scene),
                      'interaction':'editor-translation-and-restore' if data.get('interaction') else 'not-requested',
                      'saved_level':f'{DEST}/InspectionConsoleMap'}


def main():
    data=json.loads((ROOT/'Job.json').read_text(encoding='utf-8'))
    result={'kind':'native','subject':data['id'],'engine':'unreal','engine_version':unreal.SystemLibrary.get_engine_version(),
            'editor_executed':True,'checks_passed':False,'verification_scope':'editor commandlet / NullRHI'}
    try:
        execute(data,result)
        result['checks_passed']=True
        result['pillar_verdicts']={'geometry':'editor-pass','materials':'editor-pass'}
        if data.get('interaction'): result['pillar_verdicts']['gameplay']='editor-pass'
    except Exception as exc:
        result['error']=str(exc)
        unreal.log_error(traceback.format_exc())
        raise
    finally:
        (ROOT/'NativeEvidence.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')


if __name__=='__main__':
    main()
