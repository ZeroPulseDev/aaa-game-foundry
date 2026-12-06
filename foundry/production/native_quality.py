"""Separate objective package checks, native evidence, and artistic sign-off."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import zlib

import numpy as np

from .native_assets import PILLARS, records, vector
from .native_engines import OBJ, ids, native_op, numeric, object_value, require
from .native_packages import package_validate, portable
from .png_contract import png_content

PILLAR_CHECKS = {
    'geometry': ('dimensions, topology, clearances and support', 'silhouette and visible detail', 'target mesh and collision'),
    'materials': ('slot assignment, textures and shader compatibility', 'surface response against the reference', 'target material assignment'),
    'motion': ('rig, clips and transform channels', 'deformation and motion quality', 'clip playback and interactions'),
    'environment': ('placement, support and collisions', 'lighting and environmental composition', 'traversal and environmental behavior'),
    'gameplay': ('authored interaction contract', 'interaction readability', 'input, response and restoration'),
    'interface': ('bindings, layout and state', 'legibility and composition', 'input and visible state updates'),
}
LEVELS = ('planned','implemented','technically verified','native engine integrated','production validated','reference faithful',
          'generalized across independent references','demonstrated across multiple compatible AI models')
RECEIPTS = ('implementation','technical','native','production','artistic','references','models')


def bounds_for(package):
    meshes={v['id']:v for v in package['meshes']}
    matrices={}; bounds={}
    for component in package['components']:
        t=component['transform']; q=np.asarray(t['rotation'][:3]); w=t['rotation'][3]
        cross=np.cross(q,np.eye(3)).T
        local=np.eye(4)
        local[:3,:3]=(np.eye(3)+2*w*cross+2*cross@cross)*np.asarray(t['scale'])
        local[:3,3]=t['position']
        matrix=matrices.get(component['parent'],np.eye(4))@local
        matrices[component['id']]=matrix
        vertices=np.asarray(meshes[component['mesh']]['vertices'])-component['pivot_m']
        XYZ=vertices@matrix[:3,:3].T+matrix[:3,3]
        bounds[component['id']]=(XYZ.min(0),XYZ.max(0))
    return bounds


@native_op('inspect_quality','Check package criteria and report objective, native-functional, and visual evidence independently for each pillar.',
           {'spec':OBJ},'{schema,asset,pillars,issues,production_acceptance}', ['no inferred artistic score','no native proof from source geometry'])
def inspect_quality(spec):
    spec=object_value(spec,'inspection'); validated=package_validate(spec.get('package'))
    package=validated['package']; metrics=validated['metrics']; criteria=object_value(spec.get('criteria',{}),'criteria')
    tolerance=numeric(criteria.get('dimension_tolerance_m',.001),'dimension tolerance',.000001,1)
    expected=set(ids(criteria.get('components',[]),'required components'))
    has={c['id']:c for c in package['components']}; bounds=bounds_for(package)
    defects=[]

    def issue(pillar, code, component):
        defects.append({'pillar':pillar,'code':code,'component':component})

    for component in sorted(expected-has.keys()): issue('geometry','missing_geometric_feature',component)
    for name, dim in object_value(criteria.get('dimensions_m',{}),'known mesh dimensions').items():
        expected_size=vector(dim,'known dimensions',3)
        require(min(expected_size)>0,'expected dimensions must be positive')
        if name not in metrics or np.max(np.abs(np.asarray(metrics[name]['dimensions_m'])-expected_size))>tolerance:
            issue('geometry','incorrect_dimensions',name)
    for name in ids(criteria.get('meshes_require_closed',[]),'closed meshes'):
        if name not in metrics or metrics[name]['open_edges']: issue('geometry','open_mesh',name)
    for name in ids(criteria.get('colliders',[]),'required collision'):
        if name not in has or has[name]['collision']=='none': issue('geometry','missing_collision_proxy',name)
    for name in ids(criteria.get('grounded_components',[]),'grounded components'):
        if name not in bounds or abs(bounds[name][0][2])>tolerance: issue('geometry','unsupported_or_floating',name)
    pairs=criteria.get('separated_pairs',[])
    require(isinstance(pairs,list) and len(pairs)<=64,'separated pairs must be a bounded list')
    for pair in pairs:
        names=ids(pair,'separated component pair')
        require(len(names)==2 and names[0]!=names[1],'a clearance check needs two distinct components')
        if not all(name in bounds for name in names):
            issue('geometry','missing_clearance_component','/'.join(names)); continue
        (a0,a1),(b0,b1)=(bounds[name] for name in names)
        if np.all(np.minimum(a1,b1)-np.maximum(a0,b0)>tolerance):
            issue('geometry','overlapping_bounds','/'.join(names))
    for value in (criteria.get('requires_animation',False),criteria.get('requires_interaction',False),
                  spec.get('primitive_substitutes',False),spec.get('prototype',False)):
        require(type(value) is bool,'criterion or quality flag must be boolean')
    if criteria.get('requires_animation') and not package['animation_clips']: issue('motion','missing_animation',package['id'])
    if criteria.get('requires_interaction') and not package['interaction']: issue('gameplay','missing_interaction',package['id'])
    if not package['reference_ids']: issue('geometry','missing_reference_evidence',package['id'])
    if spec.get('primitive_substitutes'): issue('geometry','unapproved_primitive_substitutes',package['id'])
    if spec.get('prototype',False): issue('geometry','prototype_fixture',package['id'])
    unsupported=ids(spec.get('unsupported_shader_features',[]),'unsupported shader features')
    for feature in unsupported: issue('materials','unsupported_shader_feature',feature)
    applicable=set(ids(spec.get('applicable',['geometry','materials','gameplay']),'applicable fidelity pillars'))
    require(applicable<=set(PILLARS),'unknown fidelity pillar')
    objective={'geometry','materials'}
    if criteria.get('requires_interaction'): objective.add('gameplay')
    if criteria.get('requires_animation'): objective.add('motion')
    for failure in defects: applicable.add(failure['pillar'])
    attached=object_value(spec.get('evidence',{}),'evidence')
    require(attached.keys()<={'native','visual'},'unknown quality evidence channel')
    root=Path(spec.get('evidence_root','.')).resolve()
    native={}; visual={}
    if 'native' in attached:
        row=json_receipt(root,attached['native'],package['id'],'native')
        require(row.get('engine') in ('unity','unreal') and row.get('editor_executed') is True and row.get('engine_version'),
                'native evidence requires a versioned editor receipt')
        native=object_value(row.get('pillar_verdicts',{}),'native pillar verdicts')
        require(native.keys()<=set(PILLARS),'unknown native fidelity pillar')
        for name, status in native.items():
            require(status in ('editor-pass','runtime-pass','fail') and (status=='fail' or row.get('checks_passed') is True),
                    f'{name} has an unsupported native result')
            if status=='runtime-pass':
                require(row.get('verification_scope')=='runtime-playtest','runtime qualification needs a runtime-playtest receipt')
    for check in records(attached.get('visual',[]),'visual evidence',6):
        pillar=check.get('pillar')
        require(pillar in PILLARS and pillar not in visual,'unknown or repeated visual pillar')
        row=json_receipt(root,check,package['id'],'artistic')
        require(row.get('pillar')==pillar and row.get('reference_id') in package['reference_ids'] and row.get('engine') in ('unity','unreal'),
                'visual review needs the native engine, matching pillar and package reference ID')
        status=row.get('visual_review')
        require(status in ('pending','approved','rejected'),'visual review needs a documented verdict')
        require(status=='pending' or isinstance(row.get('reviewer'),str) and bool(row['reviewer'].strip()),
                'visual approval or rejection needs a reviewer')
        try:
            capture=evidence_content(root,object_value(row.get('capture'),'native PNG capture'),16*1024**2)
            png_content(capture)
        except (ValueError,OSError,SyntaxError,zlib.error):
            require(False,'visual evidence requires a valid bounded PNG capture')
        visual[pillar]='capture-attached-awaiting-review' if status=='pending' else 'review-'+status
        if status=='rejected': issue(pillar,'visual_review_rejected',package['id'])
    for key,status in native.items():
        if status=='fail': issue(key,'native_check_failed',package['id'])
    applicable.update(visual)
    applicable.update(native)
    pillars={}
    for key,(technical,visual_requirement,functional) in PILLAR_CHECKS.items():
        if key not in applicable:
            pillars[key]={'applicable':False}; continue
        status='fail' if any(d['pillar']==key and d['code'] not in ('prototype_fixture','visual_review_rejected','native_check_failed') for d in defects) else (
            'offline-pass' if key in objective else 'pending')
        pillars[key]={'applicable':True,'technical':{'requirement':technical,'status':status},
                      'visual':{'requirement':visual_requirement,'status':visual.get(key,'pending-capture-and-review')},
                      'functional':{'requirement':functional,'status':native.get(key,'pending-native-check')}}
    return {'schema':'aaa-foundry/native-quality/1','asset':package['id'],'pillars':pillars,'issues':defects,
            'production_acceptance':'pending','geometry_measurement':'metric world AABB; overlaps are conservative'}


def scoped_path(root, relative):
    safe=(root/portable(relative)).resolve()
    require(safe.is_relative_to(root.resolve()),'evidence path escapes its root')
    return safe


def evidence_content(root,item,limit):
    item=object_value(item,'evidence artifact')
    path=scoped_path(root,item.get('path'))
    try:
        require(path.is_file() and path.stat().st_size<=limit,'evidence file is missing or oversized')
        content=path.read_bytes()
    except OSError:
        require(False,'could not read evidence')
    require(item.get('sha256')==hashlib.sha256(content).hexdigest(),'evidence SHA-256 mismatch')
    return content


def json_receipt(root,item,subject,kind):
    content=evidence_content(root,item,256*1024)
    try:
        row=object_value(json.loads(content),'receipt')
    except ValueError:
        require(False,'invalid JSON evidence receipt')
    require(row.get('subject')==subject and row.get('kind')==kind,'evidence receipt subject or kind mismatch')
    return row


@native_op('maturity','Evaluate independent, content-addressed evidence gates from L0 to L7.',{'spec':OBJ},
           '{schema,subject,level,label,evidence,blockers}', ['later gates cannot bypass missing earlier receipts','report ignored or invalid evidence'])
def maturity(spec):
    spec=object_value(spec,'evidence specification')
    subject=spec.get('subject'); require(isinstance(subject,str) and 0<len(subject)<=120,'provide an evidence subject')
    root=Path(spec.get('root','.')).resolve()
    require(root.is_dir(),'evidence root must be an existing directory')
    evidence={}
    for item in records(spec.get('receipts',[]),'evidence receipts',28):
        kind=item.get('kind')
        require(kind in RECEIPTS and kind not in evidence,'unknown or duplicate receipt kind')
        evidence[kind]=json_receipt(root,item,subject,kind)
    checks=[
        lambda row: bool(row.get('implementation_commit')),
        lambda row: bool(row.get('test_id')) and row.get('result')=='passed',
        lambda row: row.get('engine') in ('unity','unreal') and bool(row.get('engine_version')) and
                    row.get('editor_executed') is True and row.get('checks_passed') is True,
        lambda row: row.get('owner_accepted') is True and row.get('production_playtest')=='passed',
        lambda row: row.get('visual_review')=='approved' and bool(row.get('reference_id')) and bool(row.get('capture_id')),
        lambda row: len(set(ids(row.get('approved_reference_ids',[]),'independent reference IDs')))>=2,
        lambda row: len(set(ids(row.get('verified_model_ids',[]),'independent model IDs')))>=2,
    ]
    level=0
    for kind, check in zip(RECEIPTS,checks):
        if kind not in evidence or not check(evidence[kind]): break
        level+=1
    return {'schema':'aaa-foundry/native-maturity/1','subject':subject,'level':f'L{level}','label':LEVELS[level],
            'evidence':list(RECEIPTS[:level]),'blockers':list(RECEIPTS[level:level+1])}
