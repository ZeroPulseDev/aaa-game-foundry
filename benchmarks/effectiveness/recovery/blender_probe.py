import bpy
from mathutils import Vector
from pathlib import Path
import json,sys
from time import perf_counter

start=perf_counter()
out=Path(sys.argv[sys.argv.index('--')+1]).resolve()
scene=bpy.context.scene
# Keep factory camera and lamp, replacing the stock cube with one documented bevel check.
bpy.data.objects.remove(bpy.data.objects['Cube'],do_unlink=True)
bpy.ops.mesh.primitive_cylinder_add(vertices=32, radius=.75, depth=.40)
part=bpy.context.object
modifier=part.modifiers.new('Rounded edge','BEVEL')
modifier.width=.08
modifier.segments=3
bpy.ops.object.modifier_apply(modifier=modifier.name)
mat=bpy.data.materials.new('Coated metal diagnostic')
mat.diffuse_color=(.05,.23,.23,1.)
mat.roughness=.35
mat.metallic=.52
part.data.materials.append(mat)
scene.camera.location=(1.9,-2.5,1.6)
scene.camera.rotation_euler=(Vector((0,0,0))-scene.camera.location).to_track_quat('-Z','Y').to_euler()
light=bpy.data.objects['Light']
light.location=(0,-2,2.5)
light.data.energy=650
scene.render.engine='BLENDER_EEVEE'
scene.render.resolution_x=160
scene.render.resolution_y=112
scene.render.resolution_percentage=100
scene.render.image_settings.file_format='PNG'
scene.render.filepath=str(out/'host-blender-render.png')
bpy.ops.render.render(write_still=True)
import gpu
print('BENCH_HOST_RENDER '+json.dumps({'version':bpy.app.version_string,'engine':scene.render.engine,'backend':gpu.platform.backend_type_get(),'renderer':gpu.platform.renderer_get(),'vertices':len(part.data.vertices),'width':160,'height':112,'elapsed_s':round(perf_counter()-start,3)}))
