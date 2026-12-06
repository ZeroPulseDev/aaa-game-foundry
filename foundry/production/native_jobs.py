"""Prepare bounded, isolated native projects and gate Unreal commandlet execution."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
import uuid

from .. import resources
from .native_engines import OBJ, native_op, numeric, object_value, require
from .native_fixture import fixture_package, mesh_glb, package_convert
from .native_packages import package_validate
from .native_quality import scoped_path
from .pbr import pbr_contract

ROOT = Path(__file__).resolve().parents[2]
WORKSPACE = ROOT/'workspace'/'native-stage2'
UE_PLUGINS = {'GeometryScripting':'Runtime/GeometryScripting', 'PythonScriptPlugin':'Experimental/PythonScriptPlugin',
              'Interchange':'Interchange/Runtime', 'InterchangeEditor':'Interchange/Editor'}
UE_58_REQUIRED_GB = 4.0
PROJECT_NAME = 'FoundryNativeFixture.uproject'
PLAYTEST_SOURCE = ROOT/'runtime'/'unreal'/'native_stage2'/'Playtest'
PLAYTEST_DEST = 'Plugins/FoundryConsolePlaytest'


def write_json(path, content):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(content,indent=2,sort_keys=True,allow_nan=False)+'\n',encoding='utf-8')


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def safe_name(name):
    require(isinstance(name,str) and re.fullmatch(r'[a-zA-Z_][A-Za-z0-9_]{0,55}',name),'native asset labels need 1–56 alphanumeric characters or underscores')
    require(name.upper() not in {'CON','PRN','AUX','NUL',*(f'{p}{i}' for p in ('COM','LPT') for i in range(10))},
            'reserved Windows asset label')
    return name


def unity_job(payload):
    """Flatten nested runtime contracts for JsonUtility's typed, serializable fields."""
    meshes=[]
    for mesh in payload['meshes']:
        meshes.append({k:mesh[k] for k in ('id','material_slots','triangle_slots','model_import')} | {
            'vertices':[v for row in mesh['vertices'] for v in row],'triangles':[v for row in mesh['triangles'] for v in row],
            'uvs':[{'values':[v for pair in channel for v in pair]} for channel in mesh['uv_channels']]})
    components=[{**c,'transform':c['transform'],'parent':c['parent'] or '',
                 'sockets':[{'id':key,'transform':value} for key,value in c['sockets'].items()]} for c in payload['components']]
    materials=[]
    for m in payload['materials']:
        materials.append({**m,'parameters':[{'name':key,'value':value if isinstance(value,list) else [value]}
                                            for key,value in m['parameters'].items()]})
    return {**payload,'meshes':meshes,'components':components,'materials':materials}


def write_obj(path, mesh):
    # The Unity ModelImporter owns OBJ-to-Unity basis conversion. Direct Mesh API data keeps its own basis.
    rows=[f'o {mesh["id"]}']
    rows.extend('v '+' '.join(format(v,'.9g') for v in vertex) for vertex in mesh['vertices'])
    channel=mesh['uv_channels'][0] if mesh['uv_channels'] else None
    if channel: rows.extend('vt '+' '.join(format(v,'.9g') for v in uv) for uv in channel)
    for tri in mesh['triangles']:
        indices=[f'{i+1}/{i+1}' if channel else str(i+1) for i in tri]
        rows.append('f '+' '.join(indices))
    path.write_text('\n'.join(rows)+'\n',encoding='ascii')


def prepare(root, engine, package, profile, asset_root=None):
    package=package_validate(package)['package']
    require(not package['skeleton'] and not package['animation_clips'],'editor fixture adapters support static packages only')
    for rows in (package['components'],package['meshes'],package['materials'],package['textures']):
        values=[safe_name(row['id']).casefold() for row in rows]
        require(len(values)==len(set(values)),'native asset names collide case-insensitively')
    for c in package['components']:
        for name in c['sockets']: safe_name(name)
    payload=package_convert({'engine':engine,'package':package,**({'profile':profile} if profile else {})})
    require(not any(m['unsupported'] for m in payload['materials']),
            'native material features are unsupported; run native.material_bindings before preparing this package')
    uses={}
    for m in payload['materials']:
        for slot in m['textures']:
            kind='color' if slot['space']=='srgb' else slot['role']
            require(uses.setdefault(slot['id'],kind)==kind,'one texture is bound with conflicting import settings')
    material={m['id']:pbr_contract({k:v for k,v in m.items() if k not in ('opacity','uv_scale')})['material'] for m in package['materials']}
    sources={}
    for texture in payload['textures']:
        require(asset_root is not None,'provide an explicit project-local texture root')
        path=scoped_path(asset_root,texture['path'])
        require(path.suffix.lower()=='.png' and path.is_file() and 0<path.stat().st_size<=8*1024*1024,
                'native fixture accepts only bounded PNG textures')
        require(digest(path)==texture['sha256'],'texture content hash does not match package manifest')
        with path.open('rb') as f:
            require(f.read(8)==b'\x89PNG\r\n\x1a\n','texture does not have a PNG signature')
        sources[texture['id']]=path
        texture['path']=f'Assets/Exchange/{texture["id"]}.png'
    for source, converted in zip(package['meshes'],payload['meshes']):
        converted['exchange']=f'Assets/Exchange/{source["id"]}.glb'
        if engine=='unity': converted['model_import']=f'Assets/Exchange/{source["id"]}.obj'
    root.mkdir(parents=False,exist_ok=False)
    exchange=root/'Assets'/'Exchange'
    exchange.mkdir(parents=True)
    for texture in payload['textures']: shutil.copyfile(sources[texture['id']],root/texture['path'])
    for source, converted in zip(package['meshes'],payload['meshes']):
        (root/converted['exchange']).write_bytes(mesh_glb(source,material))
        if engine=='unity': write_obj(root/converted['model_import'],source)
    if engine=='unreal':
        write_json(root/PROJECT_NAME,{'FileVersion':3,'EngineAssociation':'5.8','Category':'Foundry',
                   'Description':'Isolated Foundry engineering fixture','Plugins':[{'Name':p,'Enabled':True} for p in UE_PLUGINS]})
        write_json(root/'Job.json',payload)
        shutil.copyfile(ROOT/'runtime'/'unreal'/'native_stage2'/'editor_step.py',root/'editor_step.py')
        shutil.copytree(PLAYTEST_SOURCE,root/PLAYTEST_DEST)
    else:
        version='6000.0.25f1'
        (root/'ProjectSettings').mkdir()
        (root/'ProjectSettings'/'ProjectVersion.txt').write_text(f'm_EditorVersion: {version}\n',encoding='utf-8')
        packages={'urp':'com.unity.render-pipelines.universal','hdrp':'com.unity.render-pipelines.high-definition'}
        write_json(root/'Packages'/'manifest.json',{'dependencies':{packages[profile]:'17.0.3'}})
        write_json(root/'Job.json',unity_job(payload))
        shutil.copytree(ROOT/'runtime'/'unity'/'native_stage2'/'Assets',root/'Assets',dirs_exist_ok=True)
    files={p.relative_to(root).as_posix():digest(p) for p in sorted(root.rglob('*')) if p.is_file()}
    marker={'schema':'aaa-foundry/native-job/1','engine':engine,'asset':package['id'],'files':files}
    write_json(root/'FoundryIsolatedJob.json',marker)
    return marker


@native_op('prepare_project','Prepare an isolated, versioned native fixture or preview its dependencies.',
           {'spec':OBJ},'{schema,status,engine,job,required_dependencies,files}', ['never writes to an existing native project'])
def prepare_project(spec):
    spec=object_value(spec,'project preparation'); engine=spec.get('engine')
    require(engine in ('unreal','unity'),'select unreal or unity')
    profile=spec.get('profile','urp') if engine=='unity' else None
    require(engine!='unity' or profile in ('urp','hdrp'),'Unity project profile must be URP or HDRP')
    preview=spec.get('preview',True); require(type(preview) is bool,'preview must be boolean')
    package=spec.get('package') or fixture_package({})['spec']
    package_validate(package)
    dependencies={'version':'5.8.x','plugins':list(UE_PLUGINS),'geometry_scripting':'requires experimental opt-in'} if engine=='unreal' else {
        'version':'6000.0.25f1','pipeline':profile,'pipeline_package_version':'17.0.3'}
    output={'schema':'aaa-foundry/native-prepare/1','status':'preview','engine':engine,'required_dependencies':dependencies,'files':[]}
    if preview: return output
    asset_root=None
    if 'asset_root' in spec:
        asset_root=scoped_path(ROOT,spec['asset_root'])
        require(asset_root.is_dir(),'asset_root must be a repository-local directory')
    try:
        require(WORKSPACE.resolve().is_relative_to(ROOT.resolve()),'fixture workspace escapes repository')
        WORKSPACE.mkdir(parents=True,exist_ok=True)
        location=WORKSPACE/f'{engine}-{uuid.uuid4().hex}'
        marker=prepare(location,engine,package,profile,asset_root)
    except OSError as exc:
        require(False,f'cannot write isolated project ({exc.strerror})','check free disk space and workspace permissions','E_NATIVE_PROJECT')
    return {**output,'status':'prepared','job':location.name,'files':sorted(marker['files']),'editor_executed':False,
            'bytes':sum((location/p).stat().st_size for p in marker['files'])}


def verified_job(token):
    require(isinstance(token,str) and re.fullmatch(r'unreal-[a-f0-9]{32}',token),'provide a generated Unreal job ID')
    root=scoped_path(WORKSPACE,token)
    require(root.parent==WORKSPACE.resolve() and root.is_dir(),'generated job directory missing')
    marker=root/'FoundryIsolatedJob.json'
    require(marker.is_file() and marker.stat().st_size<256*1024,'generated job marker missing')
    data=json.loads(marker.read_text(encoding='utf-8'))
    require(data.get('schema')=='aaa-foundry/native-job/1' and data.get('engine')=='unreal','incorrect generated job marker')
    offsets=data.get('files',{})
    files={p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file()}
    require(files==set(offsets)|{marker.name},'job inputs changed or this job already attempted execution')
    for rel, sha256 in offsets.items():
        p=scoped_path(root,rel)
        require(p==root/rel and p.is_file() and p.stat().st_size<=8*1024*1024 and digest(p)==sha256,'job input changed')
    require((root/'editor_step.py').read_bytes()==(ROOT/'runtime/unreal/native_stage2/editor_step.py').read_bytes(),
            'job bridge differs from the repository version')
    expected_plugins=[{'Name':p,'Enabled':True} for p in UE_PLUGINS]
    expected_project={'FileVersion':3,'EngineAssociation':'5.8','Category':'Foundry',
                      'Description':'Isolated Foundry engineering fixture','Plugins':expected_plugins}
    require(json.loads((root/PROJECT_NAME).read_text(encoding='utf-8'))==expected_project,'unexpected project configuration')
    playtest_files={}
    for p in PLAYTEST_SOURCE.rglob('*'):
        if p.is_file(): playtest_files[f'{PLAYTEST_DEST}/{p.relative_to(PLAYTEST_SOURCE).as_posix()}']=digest(p)
    require(set(offsets)-{'editor_step.py',PROJECT_NAME,'Job.json'} <= {
        p for p in offsets if re.fullmatch(r'Assets/Exchange/[A-Za-z0-9_]+\.(?:png|glb)',p)} | playtest_files.keys(),
        'job contains unapproved inputs')
    require(all(offsets.get(path)==sha for path,sha in playtest_files.items()),'playtest inputs differ from repository source')
    return root


def unreal_install():
    roots=[]
    for key in ('ProgramFiles','ProgramW6432'):
        if os.environ.get(key): roots.append(Path(os.environ[key])/'Epic Games'/'UE_5.8')
    if found:=shutil.which('UnrealEditor-Cmd'): roots.append(Path(found).resolve().parents[3])
    for root in dict.fromkeys(roots):
        descriptor=root/'Engine/Build/Build.version'
        cmd=root/'Engine/Binaries/Win64/UnrealEditor-Cmd.exe'
        if not descriptor.is_file() or not cmd.is_file(): continue
        v=json.loads(descriptor.read_text(encoding='utf-8-sig'))
        if (v.get('MajorVersion'),v.get('MinorVersion'))!=(5,8): continue
        plugins={p:(root/'Engine/Plugins'/folder/f'{p}.uplugin').is_file() for p,folder in UE_PLUGINS.items()}
        return cmd,f'5.8.{v["PatchVersion"]}',plugins
    return None,None,{}


@native_op('unreal_execute','Run the generated Unreal 5.8 editor fixture with scoped authorization and a memory guard.',
           {'spec':OBJ},'{schema,status,engine_version,guard,checks,evidence}', ['generated project only','preview never starts the editor'])
def unreal_execute(spec):
    spec=object_value(spec,'Unreal execution')
    result={'schema':'aaa-foundry/native-run/1','engine':'unreal','mode':'editor-commandlet-null-rhi','editor_executed':False,
            'visual_evidence':'pending','playtest':'pending'}
    execute=spec.get('execute',False)
    require(type(execute) is bool,'execute must be boolean')
    deferral=lambda reason,**more: {**result,'status':'deferred','reason':reason,**more}
    if not execute: return {**result,'status':'preview','required_memory_gib':UE_58_REQUIRED_GB,'required_reserve_gib':1.5}
    require(spec.get('authorized') is True and spec.get('experimental_opt_in') is True,
            'execution requires isolated job authorization and experimental Geometry Scripting opt-in')
    require(os.environ.get('FOUNDRY_IGNORE_RESOURCE_GUARD')!='1','native execution requires the resource guard')
    timeout=numeric(spec.get('timeout_s',240),'native execution timeout',30,360)
    root=verified_job(spec.get('job'))
    editor,version,plugins=unreal_install()
    result.update(engine_version=version,available_plugins=plugins)
    if editor is None or not all(plugins.values()): return deferral('Unreal 5.8 commandlet or required plugins unavailable')
    guarded=resources.guard('Unreal Stage 2 cold commandlet',UE_58_REQUIRED_GB)
    if not guarded['ok']: return deferral(guarded['reason'],guard=guarded)
    started=time.monotonic(); evidence=root/'NativeEvidence.json'
    args=[str(editor),str(root/PROJECT_NAME),'-run=pythonscript',f'-script={root/"editor_step.py"}',
          '-unattended','-nop4','-nosplash','-NullRHI','-NoSound','-stdout','-FullStdOutLogOutput']
    try:
        with (root/'Editor.log').open('xb') as log:
            process=subprocess.run(args,cwd=root,stdout=log,stderr=subprocess.STDOUT,timeout=timeout,check=False)
    except subprocess.TimeoutExpired:
        return {**result,'status':'failed','editor_executed':True,'reason':'commandlet timed out','guard':guarded}
    except OSError as exc:
        return {**result,'status':'failed','reason':f'commandlet could not start ({exc.strerror})','guard':guarded}
    result.update(editor_executed=True,returncode=process.returncode,guard=guarded,
                  elapsed_s=round(time.monotonic()-started,3),log='Editor.log')
    if not evidence.is_file() or evidence.stat().st_size>256*1024:
        return {**result,'status':'failed','reason':'missing or oversized native receipt'}
    row=json.loads(evidence.read_text(encoding='utf-8'))
    passed=process.returncode==0 and row.get('checks_passed') is True and row.get('editor_executed') is True
    return {**result,'status':'native-editor-pass' if passed else 'failed','checks':row.get('checks',{}),'reason':row.get('error'),
            'evidence':{'path':evidence.name,'sha256':digest(evidence)}}
