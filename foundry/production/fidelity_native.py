"""Version-aware preparation of native fidelity work without running an editor."""
from __future__ import annotations

from .intelligence_common import checked_receipt, intel, receipt, require, rows
from .native_assets import asset_transform
from .native_engines import _at_least, catalog
from .native_packages import material_bindings, package_validate


@intel('native_preflight', 'Resolve native import prerequisites and preserve authored surface and mesh constraints.',
       '{engine,status,maturity,requirements,components,bindings,unsupported,sha256}',
       ['source package and target axes validated offline; native integrations retain L1'],
       namespace='fidelity')
def native_preflight(spec):
    build=checked_receipt(spec.get('build'),'asset-fidelity-build')
    require(build['status']=='constructed-offline','repair geometry and textures before native preflight')
    engine=spec.get('engine')
    require(engine in ('unity','unreal'),'select unity or unreal')
    provider=catalog()['providers'][engine]
    pipeline=spec.get('pipeline','urp' if engine=='unity' else 'opaque')
    version=spec.get('editor_version')
    packages=rows(spec.get('packages',[]),'observed project packages or plugins',64)
    require(all(isinstance(x,str) and x for x in packages),'packages must be names')
    paths={
        'unreal': {'geometry':'GeometryScripting','interchange':'Interchange','collision':'StaticMesh collision',
                   'lod':'editor LOD and Nanite inspection','materials':'Material Instance and layered master material'},
        'unity': {'geometry':'Mesh API','interchange':'com.unity.cloud.gltfast','collision':'Collider and Prefab',
                  'lod':'LODGroup inspection','materials':'HDRP or URP Material and qualified Shader Graph'},
    }[engine]
    require((engine=='unreal' and pipeline=='opaque') or (engine=='unity' and pipeline in ('hdrp','urp')),
            'select an Unreal opaque or Unity URP/HDRP target')
    needed=[paths['interchange']]
    if engine=='unreal' and spec.get('native_mesh_edit',False):
        needed.append(paths['geometry'])
    if engine=='unity':
        needed.append(provider['feature_packages'][pipeline])
    blockers=[]
    if not _at_least(version,provider['editor_min']):
        blockers.append('no compatible editor version supplied')
    blockers += [f'missing project dependency: {item}' for item in needed if item not in packages]
    package=package_validate(build['asset']['package'])['package']
    bindings=[material_bindings({'engine':engine,'profile':pipeline,'material':m}) for m in package['materials']]
    meshes={m['id']:m for m in package['meshes']}
    components=[]
    for component in package['components']:
        mesh=meshes[component['mesh']]
        oriented=asset_transform({'target':engine,'vertices':mesh['vertices'],'triangles':mesh['triangles'],
                                  'transforms':[component['transform']]})
        dimensions=[max(axis)-min(axis) for axis in zip(*oriented['vertices'])]
        components.append({'id':component['id'],'parent':component['parent'],'material_slots':mesh['material_slots'],
            'dimensions_native':dimensions,'collision':component['collision'],'lod_meshes':component['lod_meshes'],
            'transform':oriented['transforms'][0]})
    return receipt('fidelity-native-preflight',{'engine':engine,'status':'blocked' if blockers else 'configured-offline',
        'maturity':'L1','requirements':{'target':paths,'editor_min':provider['editor_min'],'packages':needed},
        'source':'self-contained glTF plus package JSON; verify import in isolated project','components':components,'blockers':blockers,
        'bindings':bindings,'unsupported':['native controlled LOD/Nanite adoption','native live layering, Shader Graph or master graph construction',
                                          'native shader, collision and visual acceptance']})
