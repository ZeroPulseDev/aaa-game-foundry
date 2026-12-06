"""Native engine preflight. Read project metadata, qualify routes and report deferred actions."""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
import platform
import re
import shutil
import sys
from functools import wraps
from typing import Protocol

from ..modeling.registry import OpError, op
from ..core.hardware_probe import _probe_gpus, _probe_memory

COMPATIBILITY = Path(__file__).with_name('native_compatibility.json')
OBJ = {'type':'object'}
ACTIONS = ('discover','inspect','asset_construct','asset_import','scene_construct','gameplay_integrate','build','test','capture',
           'prepare_fixture','run_fixture')


def fail(code, message, hint):
    raise OpError(code,message,hint)


def require(value,message,hint='inspect the native operation contract',code='E_NATIVE_INPUT'):
    if not value:
        fail(code,message,hint)


def native_op(name,summary,params,result,validation):
    register=op('native.'+name,'X',summary,params,{'type':'object','doc':result},validation=validation,
              failure_modes=[{'code':'E_NATIVE_INPUT','when':'an input is invalid','hint':'correct the named value'},
                             {'code':'E_NATIVE_PROJECT','when':'project metadata is untrusted, missing or invalid','hint':'select an explicit project root and descriptor'}])
    def decorate(fn):
        @wraps(fn)
        def validated(*args,**kwargs):
            try:
                return fn(*args,**kwargs)
            except (TypeError,KeyError,ValueError,AttributeError) as exc:
                fail('E_NATIVE_INPUT',f'{name} has invalid nested data ({str(exc)[:150]})','use the registered example and validate its types')
        return register(validated)
    return decorate


def object_value(value,name):
    require(isinstance(value,dict),f'{name} must be an object')
    return value


def ids(value,name):
    require(isinstance(value,list) and len(value)<=128 and all(isinstance(x,str) and 0<len(x)<=128 for x in value),
            f'{name} needs at most 128 nonempty string identifiers')
    return value


def numeric(value,name,low=0,high=10**9):
    require(type(value) in (int,float) and math.isfinite(value) and low<=value<=high,f'{name} must be finite in [{low}, {high}]')
    return value


def _version(value):
    if not isinstance(value,str):
        return ()
    m=re.fullmatch(r'(\d{1,5})(?:\.(\d{1,5}))?(?:\.(\d{1,5}))?(?:[abfp]\d+|[-+][\w.-]+)?',value)
    return tuple(int(x or 0) for x in m.groups()) if m else ()


def _at_least(actual, required):
    v=_version(actual)
    return bool(v) and v[:len(required)]>=tuple(required)


def _matches(expected,actual,engine):
    a,b=_version(expected),_version(actual)
    if not a or not b:
        return False
    if engine=='unity':
        return expected==actual
    count=len(expected.split('.'))
    return a[:count]==b[:count]


@native_op('catalog','Discover provider roles, specialist work tracks, and documented engine compatibility bounds.',{},
           '{schema,providers,specialist_tracks}',['vendor availability and Foundry maturity have separate states'])
def catalog():
    return json.loads(COMPATIBILITY.read_text(encoding='utf-8'))


def _known_installations(program_dirs, command_paths):
    versions={'unity':set(),'unreal':set(),'blender':set()}
    seen=set()
    for root in program_dirs:
        for pattern in ('Unity/Hub/Editor/*','Epic Games/UE_*','Blender Foundation/Blender *'):
            for candidate in list(root.glob(pattern))[:32]:
                seen.add(candidate)
    for key in ('unity_editor','unreal_editor','blender'):
        path=command_paths.get(key)
        if path:
            seen.update(list(Path(path).parents)[:4])
    for p in seen:
        if (p/'Editor/Unity.exe').is_file() and _version(p.name):
            versions['unity'].add(p.name)
        if (p/'blender.exe').is_file() and p.name.startswith('Blender ') and _version(p.name[8:]):
            versions['blender'].add(p.name[8:])
        if (p/'Engine/Binaries/Win64/UnrealEditor.exe').is_file() or (p/'Engine/Binaries/Linux/UnrealEditor').is_file():
            try:
                file=p/'Engine/Build/Build.version'
                if file.stat().st_size>4096:
                    continue
                info=json.loads(file.read_text(encoding='utf-8-sig'))
                v='.'.join(str(info[k]) for k in ('MajorVersion','MinorVersion','PatchVersion'))
                if _version(v):
                    versions['unreal'].add(v)
            except (OSError,ValueError,KeyError,TypeError):
                continue
    return {k:sorted(v,key=lambda x:(_version(x),x),reverse=True) for k,v in versions.items()}


@native_op('detect','Detect local editors, CLI binaries and hardware evidence without launching tools.',{},
           '{schema,tools,versions,hardware}',['missing or unprobed facts remain unknown','never attach to active projects'])
def detect():
    commands={'unity_cli':'unity','unity_editor':'Unity.exe' if sys.platform=='win32' else 'Unity',
              'unreal_editor':'UnrealEditor','blender':'blender','node':'node','toktx':'toktx','cpp':'cl' if sys.platform=='win32' else 'c++'}
    paths={name:shutil.which(command) for name,command in commands.items()}
    roots={Path(os.environ[k]) for k in ('ProgramFiles','ProgramFiles(x86)') if os.environ.get(k)}
    if sys.platform=='win32':
        roots.add(Path(os.environ.get('SystemDrive','C:')+'/Program Files'))
    versions=_known_installations(roots,paths)
    memory={}
    try:
        memory=_probe_memory()
    except OSError:
        pass
    gpus=_probe_gpus(allow_exec=False)
    vram=max((g['vram_gb'] for g in gpus),default=0) or None
    return {'schema':'aaa-foundry/native-environment/1','tools':{k:bool(p) for k,p in paths.items()},'versions':versions,
            'hardware':{'os':platform.system(),'cpu_threads':os.cpu_count(),'free_memory_gb':memory.get('available_gb') or None,
                        'total_memory_gb':memory.get('total_gb') or None,'graphics_adapters':sorted({g['name'] for g in gpus}),
                        'gpu_features':None,'vram_gb':vram}}


def _read_project(root,relative,limit=2_000_000):
    name=root/relative
    try:
        safe=name.resolve(strict=True)
        require(safe.is_relative_to(root) and safe.is_file(),f'{relative} leaves the project root',code='E_NATIVE_PROJECT')
        require(safe.stat().st_size<=limit,f'{relative} exceeds the metadata limit',code='E_NATIVE_PROJECT')
        with safe.open('rb') as file:
            data=file.read(limit+1)
        require(len(data)<=limit,f'{relative} exceeds the metadata limit',code='E_NATIVE_PROJECT')
        return data.decode('utf-8-sig')
    except (OSError,UnicodeError):
        fail('E_NATIVE_PROJECT',f'could not read {relative}','choose a project with a valid local descriptor')


def _read_json(root,relative):
    try:
        return object_value(json.loads(_read_project(root,relative)),str(relative))
    except ValueError:
        fail('E_NATIVE_PROJECT',f'{relative} is invalid JSON','repair the selected project metadata')


@native_op('inspect','Inspect metadata for one explicitly named Unity or Unreal project.',{'spec':OBJ},
           '{schema,engine,version,packages,plugins,observed}', ['bounded metadata reads','no engine startup or project mutation'])
def inspect(spec):
    spec=object_value(spec,'spec')
    engine=spec.get('engine'); path=spec.get('project')
    require(engine in ('unity','unreal') and isinstance(path,str) and path,'provide an engine and a selected project path')
    try:
        root=Path(path).resolve(strict=True)
    except (OSError,ValueError):
        fail('E_NATIVE_PROJECT','selected project path does not resolve','select a valid Unity directory or Unreal project descriptor')
    version=None; plugins=[]; disabled=[]; packages={}; editor_association=None
    if engine=='unity':
        require(root.is_dir(),'Unity requires a project directory',code='E_NATIVE_PROJECT')
        txt=_read_project(root,'ProjectSettings/ProjectVersion.txt',4096)
        match=re.search(r'^m_EditorVersion:\s*(\S+)',txt,re.M)
        require(match and _version(match.group(1)),'invalid Unity project editor version',code='E_NATIVE_PROJECT')
        version=match.group(1)
        manifest=_read_json(root,'Packages/manifest.json')
        declared=object_value(manifest.get('dependencies',{}),'Unity dependencies')
        # Vendor tokens can be embedded in dependency URLs. Emit literal versions only.
        packages={k:v if _version(v) else None for k,v in declared.items() if re.fullmatch(r'[\w.-]{1,120}',k)}
        lock_path='Packages/packages-lock.json'
        if (root/lock_path).exists():
            locked=object_value(_read_json(root,lock_path).get('dependencies',{}),'Unity lock dependencies')
            for key,row in locked.items():
                if re.fullmatch(r'[\w.-]{1,120}',key) and isinstance(row,dict) and _version(row.get('version')):
                    packages[key]=row['version']
    else:
        require(root.is_file() and root.suffix.lower()=='.uproject','Unreal requires a .uproject path',code='E_NATIVE_PROJECT')
        data=_read_json(root.parent,root.name)
        association=data.get('EngineAssociation')
        editor_association=association if isinstance(association,str) and _version(association) else None
        version=editor_association
        for row in data.get('Plugins',[]):
            if isinstance(row,dict) and isinstance(row.get('Name'),str) and re.fullmatch(r'[\w.-]{1,120}',row['Name']):
                (plugins if row.get('Enabled') is True else disabled).append(row['Name'])
    return {'schema':'aaa-foundry/native-project/1','engine':engine,'version':version,'packages':dict(sorted(packages.items())),
            'plugins':sorted(set(plugins)),'disabled_plugins':sorted(set(disabled)),
            'observed':'project-metadata-only','editor_association':editor_association}


class NativeAdapter(Protocol):
    """Future editor integrations answer the same operation and evidence contract."""
    def discover(self) -> dict: ...
    def inspect(self, project: str) -> dict: ...
    def dispatch(self, action: str, job: dict) -> dict: ...


class PreflightAdapter:
    def __init__(self,engine):
        self.engine=engine

    def discover(self):
        return catalog()['providers'][self.engine]

    def inspect(self,project):
        return inspect({'engine':self.engine,'project':project})

    def dispatch(self,action,job):
        require(action in ACTIONS,'unsupported adapter action')
        if action=='discover':
            return {'status':'completed','result':self.discover()}
        if action=='inspect':
            return {'status':'completed','result':self.inspect(job.get('project'))}
        if action in ('prepare_fixture','run_fixture'):
            from .native_jobs import prepare_project, unreal_execute
            if action=='prepare_fixture':
                result=prepare_project(job)
                return {'status':result['status'],'result':result}
            if self.engine=='unreal':
                result=unreal_execute(job)
                return {'status':result['status'],'result':result}
        return {'status':'deferred','failure':{'code':'E_NATIVE_GATE','message':f'{action} has no verified Foundry editor driver',
                'hint':'qualify a reviewed adapter in an isolated project and attach target-editor evidence'}}


@native_op('adapter','Dispatch discovery, inspection and explicitly requested isolated fixtures through the shared adapter.',{'spec':OBJ},
           '{engine,action,status,result?,failure?}',['arbitrary native mutations remain gated','fixture execution requires scoped opt-in'])
def adapter(spec):
    spec=object_value(spec,'spec')
    engine,action=spec.get('engine'),spec.get('action')
    require(engine in ('unity','unreal'),'native adapter is unity or unreal')
    return {'engine':engine,'action':action,**PreflightAdapter(engine).dispatch(action,spec)}


GENRES = {
    'racing': ['vehicle','pbr','world_streaming'], 'action': ['rigging','pbr','navigation'],
    'rpg': ['world_streaming','rigging','ui'], 'survival': ['world_streaming','navigation','ui'],
    'exploration': ['world_streaming','pbr','navigation'],
}
ENGINES = {'unity','unreal','threejs','native-cpp'}
PLATFORMS = {'desktop','web','mobile','xr','console'}
NATIVE_FEATURE_POLICY = {'nanite':('nanite',8), 'lumen':('lumen',8), 'hdrp':('hdrp',6)}


def _platform_block(provider,target,techniques):
    if target in ('web','mobile') and set(techniques)&{'hdrp','nanite','lumen'}:
        return 'E_RENDER_PROFILE', 'the requested renderer feature needs a separately qualified target-platform profile'
    if target=='console':
        return 'E_CONSOLE_SDK','console SDK and publishing access need separate platform evidence'
    if target=='xr' and provider=='threejs':
        return 'E_PLATFORM','this adapter has no XR validation'
    return None


@native_op('route','Rank engine and specialist routes against declared constraints and report qualification gaps.',
           {'request':OBJ,'environment':OBJ},'{schema,target,requested_engine,selected_engine,ready,candidates,production_tools}',
           ['configured engines are not implicitly replaced','documented native features never imply verified execution'])
def route(request,environment):
    request=object_value(request,'request'); environment=object_value(environment,'environment')
    engine=request.get('engine','auto'); target=request.get('platform','desktop'); quality=request.get('quality','production')
    genre=request.get('genre','exploration'); transport=request.get('transport','default')
    require(engine in ENGINES|{'auto'} and target in PLATFORMS and quality in ('prototype','production'),'unknown engine, platform or quality')
    require(genre in GENRES and transport in ('default','official-mcp'),'unknown genre or transport')
    experimental=request.get('allow_experimental',False); external=request.get('allow_third_party',False)
    require(isinstance(experimental,bool) and isinstance(external,bool),'opt-ins must be boolean')
    formats=ids(request.get('asset_formats',[]),'asset formats')
    providers=catalog()['providers']
    techniques=ids(request.get('required_techniques',GENRES[genre]),'required techniques')
    require(set(techniques)<=set().union(*(set(p['techniques']) for p in providers.values())), 'unknown technique')
    project=object_value(environment.get('project',{}),'project evidence'); hardware=object_value(environment.get('hardware',{}),'hardware')
    versions=object_value(environment.get('versions',{}),'editor versions'); tools=object_value(environment.get('tools',{}),'tools')
    require(all(isinstance(v,bool) for v in tools.values()),'tool observations must be boolean')
    budget=object_value(request.get('budget',{}),'budget')
    free=hardware.get('free_memory_gb'); threads=hardware.get('cpu_threads'); gpu=hardware.get('vram_gb')
    gpu_features=set(ids(hardware.get('gpu_features') if hardware.get('gpu_features') is not None else [],'GPU features'))
    if free is not None: numeric(free,'free memory')
    if threads is not None: numeric(threads,'CPU threads')
    if gpu is not None: numeric(gpu,'VRAM')
    runtime_s=numeric(budget.get('max_seconds',0),'max seconds')
    ram_need=numeric(budget.get('min_free_gb',0),'minimum free GB')
    cpu_need=numeric(budget.get('min_cpu_threads',0),'minimum CPU threads')
    licenses=object_value(request.get('licenses',{}),'engine licenses')
    rights=request.get('asset_rights','unknown' if formats else 'no_input_assets')
    require(rights in ('approved','restricted','unknown','no_input_assets') and (not formats or rights!='no_input_assets'), 'invalid asset rights')
    options=[]
    for name in sorted(ENGINES if engine=='auto' else {engine}):
        p=providers[name]; blockers=[]

        def block(code,message,hint):
            blockers.append({'code':code,'message':message,'hint':hint})

        if target not in p['platforms']:
            block('E_PLATFORM',f'{name} has no {target} route in this manifest','choose a supported target or explicitly select another engine')
        if problem:=_platform_block(name,target,techniques):
            block(*problem,'choose the target render profile and obtain platform acceptance evidence')
        if bad:=sorted(set(formats)-set(p['formats'])):
            block('E_FORMAT',f"missing asset format support for {', '.join(bad)}",'use a validated native interchange output')
        if rights in ('restricted','unknown'):
            block('E_ASSET_RIGHTS','input asset use is not approved','record provenance and scope of granted use before import')
        if gap:=sorted(set(techniques)-set(p['techniques'])):
            block('E_FEATURE',f"missing engine coverage for {', '.join(gap)}",'qualify an engine-specific integration for these techniques')
        if ram_need and (free is None or free<ram_need):
            block('E_MEMORY','free memory does not satisfy the requested reserve','measure host memory or lower the workload size')
        if cpu_need and (threads is None or threads<cpu_need):
            block('E_CPU','CPU threads do not satisfy the budget','measure CPU capacity or reduce the workload size')
        for feature,(feature_tag,minimum) in NATIVE_FEATURE_POLICY.items():
            if feature in techniques and (gpu is None or gpu<minimum or feature_tag not in gpu_features):
                block('E_GPU',f'{feature} needs qualified graphics features and {minimum} GiB for this Foundry preflight policy',
                      'supply target hardware or a validated fallback profile with owner approval')
        selected_version=None
        if name in ('unity','unreal'):
            if licenses.get(name)!='approved':
                block('E_ENGINE_TERMS','engine use and distribution terms need project approval','record the approved engine and platform entitlement')
            local=ids(versions.get(name,[]),'installed editor versions')
            evidence=project if project.get('engine')==name else {}
            selected_version=request.get('engine_version') if engine==name else None
            selected_version=selected_version or evidence.get('version')
            if selected_version is None:
                selected_version=max((v for v in local if _version(v)),key=lambda v:(_version(v),v),default=None)
            chosen=max((v for v in local if _matches(selected_version,v,name)),key=lambda v:(_version(v),v),default=None)
            if not chosen or not _at_least(chosen,p['editor_min']):
                block('E_EDITOR_VERSION','required editor version was not found in the supplied install evidence',
                      'inspect the actual installation and match the project version')
            if evidence.get('version') and not _matches(evidence['version'],chosen or selected_version,name):
                block('E_PROJECT_VERSION','requested editor and project descriptor versions differ','review a project copy before any version upgrade')
            selected_version=chosen or selected_version
            explicitly_versioned=_version(evidence.get('version'))
            if not explicitly_versioned:
                block('E_PROJECT_VERSION_UNKNOWN','the selected project has no verified editor association',
                      'supply the project metadata and resolve its installed editor association')
            packages=object_value(evidence.get('packages',{}),'project packages')
            plugins=ids(evidence.get('plugins',[]),'project plugins')
            requirements={p['asset_plugins'][f] for f in formats if f in p['asset_plugins']}
            requirements.update(p['feature_packages'][f] for f in techniques if f in p['feature_packages'])
            if name=='unity':
                pipeline=p['transport']['required_package']; requirements.add(pipeline)
                if not tools.get('unity_cli'):
                    block('E_CLI','Unity CLI is absent from the supplied tool evidence','use the already approved CLI installation')
                if pipeline in packages and not _at_least(packages[pipeline],p['transport']['pipeline_loopback_min']):
                    block('E_PACKAGE_VERSION','Pipeline loopback policy requires a known package version of at least 0.8.0',
                          'inspect the project package lock and verify the selected installation')
            elif transport=='official-mcp':
                requirements.add(p['transport']['mcp_plugin'])
                if not _at_least(selected_version,p['transport']['mcp_editor_min']):
                    block('E_MCP_VERSION','official Unreal MCP requires Unreal 5.8 or later','select a compatible installed editor')
                if not experimental:
                    block('E_EXPERIMENTAL','official Unreal MCP needs explicit experimental opt-in','use reviewed editor automation or authorize this experimental path')
            if name=='unreal' and 'mesh_processing' in techniques and not experimental:
                block('E_BETA','Geometry Scripting needs a separate beta acceptance decision','choose the reviewed external mesh path or opt in for an editor test')
            missing=sorted(requirements-(packages.keys() if name=='unity' else set(plugins)))
            if missing:
                block('E_DEPENDENCY',f"missing project dependency evidence for {', '.join(missing)}",
                      'verify the exact project package or plugin version and enabled state')
            if runtime_s==0:
                block('E_BUDGET','no native execution duration was supplied','declare an execution budget before a native job')
            block('E_NATIVE_GATE','Foundry editor import, build and runtime acceptance remain open',
                  'run the native fixture in an isolated project and capture technical and artistic evidence')
        elif not tools.get('node' if name=='threejs' else 'cpp'):
            block('E_RUNTIME_TOOL','runtime tool did not appear in the supplied environment','verify the referenced runtime is available locally')
        if quality=='production' and name not in ('unity','unreal'):
            block('E_PRODUCTION_EVIDENCE','the existing runtime is a reference for this route','require target-native production evidence')
        if name=='native-cpp':
            block('E_CPP_GATE','the current C++ conformance gate remains open','run the deferred standalone conformance milestone')
        fit=len(set(techniques)&set(p['techniques']))
        preference=3 if target=='web' and name in ('threejs','unity') else 2 if genre=='racing' and name=='unreal' else 1 if target in ('mobile','xr') and name=='unity' else 0
        options.append({'engine':name,'version':selected_version,'fit':fit,'preference':preference,'provider_status':p['status'],
                        'ready':not blockers,'blockers':blockers})
    options.sort(key=lambda x:(not x['ready'],sum(b['code'] in ('E_PLATFORM','E_RENDER_PROFILE') for b in x['blockers']),
                               -x['fit'],-x['preference'],len(x['blockers']),x['engine']))
    best=options[0]
    production_tools=[{'provider':'foundry','state':'available','use':'shared specification, validation and conversion'}]
    blender_present=tools.get('blender') or any(_version(v) for v in ids(versions.get('blender',[]),'installed Blender versions'))
    if blender_present and set(formats)&{'fbx','glb','gltf','blend'}:
        production_tools.append({'provider':'blender','state':'detected','use':'authoring and interchange export'})
    if external and licenses.get('third-party')=='approved' and tools.get('toktx'):
        production_tools.append({'provider':'third-party','state':'optional','use':'local KTX2 encoding'})
    return {'schema':'aaa-foundry/native-route/1','target':target,'quality':quality,'genre':genre,'requested_engine':engine,
            'selected_engine':best['engine'],'ready':best['ready'],'candidates':options,'production_tools':production_tools}
