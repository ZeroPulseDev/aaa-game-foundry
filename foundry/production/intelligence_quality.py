"""Reference-linked acceptance requirements and explicit, reusable inspections."""
from __future__ import annotations

from pathlib import Path
import json
import zlib

import numpy as np

from ..modeling.registry import OpError
from .animation import anim_validate_clip
from .departments import capability
from .director_evidence import director_contract, inspect_director
from .director_execution import VERSION as DIRECTOR_VERSION, artifact_hashes, file_revision, now, timestamp
from .gameplay import hud_bind, hud_layout_validate
from .intelligence_common import (PILLARS, PROFILES, checked_receipt, intel, key, mapping, receipt, require, rows, word)
from .native_packages import package_validate
from .native_quality import bounds_for, evidence_content
from .navigation import grid_path
from .png_contract import png_content
from .reference_intelligence import finite

CHECKS = {
    'component_present':('technical','geometry'),
    'substitution':('technical','geometry'),
    'dimensions':('technical','geometry'),
    'axis_span':('technical','geometry'),
    'proportion':('technical','geometry'),
    'closed_mesh':('technical','geometry'),
    'ground_contact':('technical','environment'),
    'clearance':('technical','environment'),
    'material_regions':('technical','materials'),
    'texture_channels':('technical','materials'),
    'material_graph':('technical','materials'),
    'direction':('technical',None),
    'clip':('technical','motion'),
    'runtime':('functional',None),
    'capability':('functional','gameplay'),
    'nav_path':('functional','gameplay'),
    'hud_binding':('functional','interface'),
}


def strings(value,label,limit=32):
    return [word(x,label) for x in rows(value,label,limit)]


def positive_vector(value,label):
    vec=rows(value,label,3)
    require(len(vec)==3,f'{label} needs three coordinates')
    return [finite(x,label,1e-9,1e6) for x in vec]


def distinct_keys(value,label,limit=32):
    names=[key(x,label) for x in rows(value,label,limit)]
    require(names and len(set(names))==len(names),f'{label} needs distinct identifiers')
    return names


def normalize_check(raw, pillar):
    row=mapping(raw,'quality check'); kind=row.get('kind')
    require(kind in CHECKS and CHECKS[kind][1] in (None,pillar),f'{kind} is not a {pillar} check')
    params=mapping(row.get('params',{}),'check params')
    effective={}
    if kind in ('dimensions','axis_span','proportion','ground_contact','clearance'):
        effective['tolerance']=finite(params.get('tolerance'),'acceptance tolerance',0,1e4)
    if kind=='dimensions': effective['expected_m']=positive_vector(params.get('expected_m'),'expected world dimensions')
    if kind=='axis_span':
        effective['axis']=params.get('axis')
        require(effective['axis'] in ('x','y','z'),'axis span needs a world axis')
    if kind=='proportion':
        axes=distinct_keys(params.get('axes'),'dimension axes',2)
        require(len(axes)==2 and all(a in ('x','y','z') for a in axes),'proportion needs two distinct axes')
        effective.update(axes=axes,expected_ratio=finite(params.get('expected_ratio'),'expected ratio',1e-6,1e6))
    if kind=='ground_contact': effective['height_m']=finite(params.get('height_m',0),'support height',-1e6,1e6)
    if kind=='clearance': effective['other']=key(params.get('other'),'clearance component')
    if kind in ('material_regions','texture_channels','hud_binding'):
        field={'material_regions':'slots','texture_channels':'channels','hud_binding':'widgets'}[kind]
        effective[field]=distinct_keys(params.get(field),field)
        if kind=='texture_channels': effective['material']=key(params.get('material'),'material ID')
    if kind=='material_graph':
        effective['regions']=distinct_keys(params.get('regions'),'material regions')
        effective['channels']=mapping(params.get('channels'), 'required material channels')
        require(effective['channels'] and effective['channels'].keys() <= {'base_color','roughness','metallic','normal'}
                and all(mode in ('texture','value','graph') for mode in effective['channels'].values()),
                'material channels require texture, intentional value, or a verified graph input')
        if 'native_renderer' in params:
            effective['native_renderer']=key(params['native_renderer'],'native material renderer')
    if kind=='capability': effective['id']=key(params.get('id'),'capability ID')
    if kind=='clip': effective['name']=key(params.get('name'),'animation clip name')
    if kind=='runtime':
        effective['scope']=params.get('scope','runtime-playtest')
        require(effective['scope'] in ('runtime-playtest','browser-runtime','engine-editor'),'unsupported runtime evidence scope')
        if 'route' in params:
            route=distinct_keys(params['route'],'ordered route checkpoints')
            require(len(route)>=2 and effective['scope']!='engine-editor', 'route verification needs a live run through distinct checkpoints')
            effective['route']=route
    if kind=='nav_path':
        for point in ('start','goal'):
            pair=rows(params.get(point),point,2)
            require(len(pair)==2 and all(type(c) is int and 0<=c<128 for c in pair),'navigation checkpoints must be grid cells')
            effective[point]=pair
    require(params.keys()<=effective.keys(),'check includes a parameter with no verifier')
    return {'kind':kind,'params':effective,'channel':CHECKS[kind][0]}


@intel('quality_contract','Compile six-pillar requirements with authored tolerances, reference attribution and separate evidence channels.',
       '{id,profile,reference_sha256,creative_sha256,pillars,sha256}',
       ['applicable checks remain independent','no universal realism or aggregate score'])
def quality_contract(spec):
    identity=key(spec.get('id'),'quality contract ID'); profile=spec.get('profile','production')
    require(profile in PROFILES,'select a quality profile')
    compiled=checked_receipt(spec['brief'],'compiled-brief') if 'brief' in spec else None
    reference=checked_receipt(spec['reference'],'reference-reconciliation') if 'reference' in spec else None
    require(compiled is None or (compiled['id']==identity and compiled['profile']==profile),'brief identity or profile does not match')
    refhash=reference['sha256'] if reference else None
    require((reference is None or reference['id']==identity) and
            (compiled is None or compiled['reference_sha256']==refhash),'quality contract must use the declared reference revision')
    available={r['id'] for r in reference['references']} if reference else set()
    applicable=set(rows(spec.get('applicable',list(PILLARS)),'applicable pillars',6))
    require(applicable<=set(PILLARS) and applicable,'provide applicable fidelity pillars')
    pillars={p:{'applicable':p in applicable,'requirements':[]} for p in PILLARS}; seen=set()
    for item in rows(spec.get('requirements',[]),'acceptance requirements',96):
        item=mapping(item,'requirement'); rid=key(item.get('id'),'requirement ID')
        pillar=item.get('pillar'); component=key(item.get('component'),'requirement component')
        require(rid not in seen and pillar in applicable,'duplicate requirement or inapplicable pillar')
        seen.add(rid)
        sources=[key(s,'source reference') for s in rows(item.get('references',[]),'requirement references',24)]
        require(set(sources)<=available,'requirement attribution does not exist in the reference bundle')
        checks=[normalize_check(c,pillar) for c in rows(item.get('checks',[]),'quality checks',12)]
        require(len({c['kind'] for c in checks})==len(checks),'requirement cannot repeat check kinds')
        criteria=strings(item.get('artistic',[]),'artistic review criteria',12)
        scoped_checks=set(item.get('evidence',[]))
        require(scoped_checks<={'technical','functional','artistic'},'unknown required evidence channel')
        scoped_checks.update(c['channel'] for c in checks)
        if criteria: scoped_checks.add('artistic')
        require(scoped_checks,'a requirement must have explicit acceptance evidence')
        req={'id':rid,'component':component,'statement':word(item.get('statement'),'requirement statement'),
             'references':sources,'checks':checks,'artistic':criteria,'evidence':sorted(scoped_checks),
             'unsupported':strings(item.get('unsupported',[]),'unsupported features'),
             'uncertainties':strings(item.get('uncertainties',[]),'unresolved uncertainties')}
        if 'reference_feature' in item:
            feature=key(item['reference_feature'],'reference feature')
            related=[c for c in (reference or {}).get('claims',[]) if c['component']==component and
                     c['feature']==feature and c['reference'] in sources]
            require(related,'reference feature requires attributed claims in the bundle')
            req['reference_claims']=related
            if any(c['kind']=='unknown' for c in related):
                req['uncertainties'].append('At least one source leaves this feature unresolved.')
            if any(c['feature']==component+'/'+feature and c['status']=='open' for c in reference['conflicts']):
                req['uncertainties'].append('Reference conflict requires an owner resolution.')
        for check in checks:
            if check['kind']!='axis_span': continue
            require('reference_feature' in item,'axis span needs a reference feature and a scale anchor or documented measure')
            selected=next((x['claim'] for x in reference['resolutions'] if x['feature']==component+'/'+item['reference_feature']
                           and x['claim']['reference'] in sources),None)
            if (selected and selected['kind']=='fact' and selected['unit']=='metres' and
                    selected.get('axis',check['params']['axis'])==check['params']['axis']):
                check['params']['expected_m']=selected['value']
            else:
                req['uncertainties'].append('This world axis has no resolved metric reference claim.')
        pillars[pillar]['requirements'].append(req)
    require(all(pillars[p]['requirements'] for p in applicable),'each applicable pillar needs an acceptance requirement')
    body={'id':identity,'profile':profile,'reference_sha256':refhash,
        'creative_sha256':compiled['creative']['sha256'] if compiled else None,'pillars':pillars}
    if 'director' in spec:
        require(profile != 'prototype', 'Production Director gates require a production or frontier profile')
        body['director'] = director_contract(spec['director'], pillars)
    return receipt('quality-contract',body)


class PackageEvidence:
    def __init__(self, source):
        self.source=source
        self._result=None
        self._bounds=None

    @property
    def data(self):
        if self._result is None:
            self._result=package_validate(self.source)
        return self._result

    @property
    def bounds(self):
        if self._bounds is None:
            self._bounds=bounds_for(self.data['package'])
        return self._bounds

    def component(self,name):
        return next((c for c in self.data['package']['components'] if c['id']==name),None)

    def mesh(self,component):
        return next(m for m in self.data['package']['meshes'] if m['id']==component['mesh'])


def result(status, code=None, observed=None):
    return {'status':status,**({'code':code} if code else {}),**({'observed':observed} if observed is not None else {})}


def boolean(condition, code, observed=None):
    return result('pass' if condition else 'fail',None if condition else code,observed)


def verify_geometry(kind,p,name,pkg):
    if pkg is None: return result('pending','missing_geometry_artifact')
    component=pkg.component(name)
    if component is None: return result('fail','missing_component')
    if kind=='component_present': return result('pass')
    if kind=='closed_mesh':
        count=pkg.data['metrics'][component['mesh']]['open_edges']
        return boolean(count==0,'open_mesh',count)
    if kind=='material_regions':
        slots=pkg.mesh(component)['material_slots']
        return boolean(set(p['slots'])<=set(slots),'missing_material_region',slots)
    if kind=='texture_channels':
        m=next((m for m in pkg.data['package']['materials'] if m['id']==p['material']),{})
        channels=m.get('textures',{}) if p['material'] in pkg.mesh(component)['material_slots'] else {}
        return boolean(set(p['channels'])<=set(channels),'missing_texture_channel',sorted(channels))
    bottom,top=pkg.bounds[name]; measurements=top-bottom
    if kind=='dimensions':
        return boolean(np.max(np.abs(measurements-p['expected_m']))<=p['tolerance'],'incorrect_dimensions',measurements.tolist())
    if kind=='axis_span':
        actual=float(measurements['xyz'.index(p['axis'])])
        if 'expected_m' not in p: return result('pending','missing_metric_reference',actual)
        return boolean(abs(actual-p['expected_m'])<=p['tolerance'],'incorrect_reference_axis_span',actual)
    if kind=='proportion':
        a,b=('xyz'.index(axis) for axis in p['axes'])
        ratio=float(measurements[a]/measurements[b]) if measurements[b]>0 else None
        return boolean(ratio is not None and abs(ratio-p['expected_ratio'])<=p['tolerance'],'incorrect_proportion',ratio)
    if kind=='ground_contact':
        return boolean(abs(bottom[2]-p['height_m'])<=p['tolerance'],'invalid_ground_contact',float(bottom[2]))
    other=pkg.bounds.get(p['other'])
    if other is None: return result('fail','missing_clearance_component')
    overlap=np.minimum(top,other[1])-np.maximum(bottom,other[0])
    return boolean(not np.all(overlap>p['tolerance']),'potential_aabb_intersection',overlap.tolist())


def attached_evidence(root, bundle, req, channel, artifact_hash, scope=None, route=None, revision=None):
    entry=bundle.get(channel)
    if entry is None: return result('pending','missing_runtime_evidence' if channel=='functional' else f'missing_{channel}_evidence')
    item=mapping(entry,'evidence entry')
    content=evidence_content(root,item,16*1024**2 if channel=='artistic' else 256*1024)
    require(item.get('requirement')==req['id'] and item.get('component')==req['component'] and
            artifact_hash is not None and item.get('artifact_sha256')==artifact_hash,'evidence does not match current requirement and artifact')
    if channel=='artistic':
        png_content(content)
        verdict=item.get('verdict')
        require(verdict in ('pending','approved','rejected'),'artistic verdict needs a declared review outcome')
        if verdict=='pending': return result('pending','capture_awaiting_review',item['sha256'])
        reviewer=key(item.get('review_id'),'review record')
        return result('pass' if verdict=='approved' else 'fail',None if verdict=='approved' else 'artistic_review_rejected',
                      {'capture_sha256':item['sha256'],'review_id':reviewer})
    row=mapping(json.loads(content),'technical or functional evidence')
    require(row.get('requirement')==req['id'] and row.get('component')==req['component'] and row.get('artifact_sha256')==artifact_hash,
            'evidence receipt content does not match the inspected output')
    if channel=='functional':
        require(row.get('scope')==(scope or 'runtime-playtest') and row.get('executed') is True,'functional evidence has the wrong scope or execution status')
        if revision is not None:
            require(timestamp(revision['finished_at']) <= timestamp(row.get('executed_at')) <= now(),
                    'runtime evidence is outside the inspected revision window')
            build = row.get('build')
            require(build is not None and build in [revision['source'], *revision.get('outputs', [])],
                    'runtime evidence needs the inspected native build file')
            file_revision(root, build)
        if route is not None and row.get('status')=='pass':
            require(row.get('verification')=='authored-route' and row.get('completed') is True and
                    row.get('checkpoints')==route, 'runtime did not complete the declared authored route in order')
    status=row.get('status')
    require(status in ('pass','fail'),'evidence must contain pass or fail')
    return result(status,None if status=='pass' else 'attached_evidence_failed',item['sha256'])


def verify_check(check,req,artifact,pkg,contract,root,evidence,artifact_hash):
    kind=check['kind']; p=check['params']; name=req['component']
    if kind in ('component_present','closed_mesh','dimensions','axis_span','proportion','ground_contact','clearance','material_regions','texture_channels'):
        return verify_geometry(kind,p,name,pkg)
    if kind=='substitution':
        category=artifact.get('representation')
        if category is None: return result('pending','missing_representation_class')
        require(category in ('authored','licensed','primitive','prototype'),'unknown representation class')
        return boolean(category in ('authored','licensed') or contract['profile']=='prototype','unapproved_primitive_substitution',category)
    if kind=='direction':
        expected=contract['creative_sha256']; actual=artifact.get('creative_sha256')
        return boolean(actual==expected,'creative_direction_revision_mismatch',actual) if actual and expected else result('pending','missing_direction_evidence')
    if kind=='capability':
        row=capability(p['id'])
        from ..agent.planner import _cap_ok
        qualified,_=_cap_ok(row,contract['profile'])
        return boolean(qualified,'unsupported_gameplay_capability',row['state'] if row else 'unavailable')
    if kind=='runtime':
        revision=artifact.get('revision',{}) if contract.get('director',{}).get('version')==DIRECTOR_VERSION else None
        return attached_evidence(root,evidence,req,'functional',artifact_hash,p['scope'],p.get('route'),revision)
    if kind=='material_graph':
        from .material_graph import verify_material
        return verify_material(root,artifact,p)
    if kind=='clip':
        clip=artifact.get('clips',{}).get(p['name'])
        if clip is None: return result('fail','missing_animation')
        data=anim_validate_clip(clip,skeleton=artifact.get('skeleton'))
        return boolean(data['valid'],'invalid_animation',data['errors'][:8])
    if kind=='nav_path':
        grid=artifact.get('grid')
        if grid is None: return result('pending','missing_navigation_grid')
        require(len(grid)<=128 and all(len(row)<=128 for row in grid),'navigation inspection grid exceeds 128×128')
        data=grid_path(grid,start=p['start'],goal=p['goal'],diagonal=False)
        return result('pass',observed={'path':data['path'],'cost':data['cost'],'scope':'offline-reference-simulation'})
    widgets=artifact.get('widgets')
    if widgets is None: return result('pending','missing_widget_artifact')
    require(isinstance(widgets,list) and len(widgets)<=64,'widget inspection exceeds the fixture budget')
    if not widgets: return result('fail','missing_ui_bindings')
    layout=hud_layout_validate(widgets)
    bound=hud_bind(widgets,artifact.get('state',{}))
    missing=set(p['widgets'])-{k for k,v in bound['widgets'].items() if v['text'] is not None}
    return boolean(layout['valid'] and not missing and not bound['unresolved'],'nonfunctional_or_invalid_ui',
                   {'missing':sorted(missing),'unresolved':bound['unresolved'],'layout_errors':layout['errors'][:8]})


def evaluate(fn,*args):
    try:
        return fn(*args)
    except OpError as exc:
        return result('fail',exc.code,{'message':exc.message,'hint':exc.hint})
    except (KeyError, IndexError, AttributeError, TypeError, ValueError, OSError, SyntaxError, zlib.error):
        return result('fail','invalid_evidence_payload')


@intel('inspect','Run applicable package, animation, navigation and interface validations and attach scoped evidence.',
       '{id,contract_sha256,findings,deficiencies,technical,functional,artistic,sha256}',
       ['independent gate status','missing playtest evidence cannot pass an offline check'])
def inspect_quality(spec):
    contract=checked_receipt(spec.get('contract'),'quality-contract')
    artifacts=mapping(spec.get('artifacts',{}),'component artifacts')
    attached=mapping(spec.get('evidence',{}),'evidence by requirement')
    root=Path(spec.get('evidence_root','.')).resolve()
    hashes=(artifact_hashes(contract,artifacts) if contract.get('director',{}).get('version')==DIRECTOR_VERSION else
            {name:receipt('inspected-component',{'id':name,'artifact':value})['sha256'] for name,value in artifacts.items()})
    findings=[]; deficiencies=[]; packages={}
    for pillar,data in contract['pillars'].items():
        for req in data['requirements']:
            name=req['component']; artifact=mapping(artifacts.get(name,{}),'component artifact')
            evidence=mapping(attached.get(req['id'],{}),'requirement evidence')
            if 'package' in artifact and name not in packages: packages[name]=PackageEvidence(artifact['package'])
            channels={'technical':[],'functional':[],'artistic':[]}
            for check in req['checks']:
                out=evaluate(verify_check,check,req,artifact,packages.get(name),contract,root,evidence,hashes.get(name))
                channels[check['channel']].append({'check':check['kind'],**out})
            for channel in req['evidence']:
                if channel=='artistic' or not channels[channel]:
                    out=evaluate(attached_evidence,root,evidence,req,channel,hashes.get(name))
                    channels[channel].append({'check':'review' if channel=='artistic' else 'receipt',**out})
            if req['unsupported']:
                channels['technical'].append({'check':'support','status':'fail','code':'unsupported_capabilities','observed':req['unsupported']})
            if req['uncertainties']:
                channels['technical'].append({'check':'uncertainty','status':'pending','code':'unresolved_uncertainties','observed':req['uncertainties']})
            findings.append({'requirement':req['id'],'component':name,'pillar':pillar,'channels':channels})
            for channel, entries in channels.items():
                for entry in entries:
                    if entry['status']!='pass':
                        deficiencies.append({'requirement':req['id'],'component':name,'pillar':pillar,'channel':channel,**entry})
    director_gate = None
    if 'director' in contract:
        director_gate = inspect_director(contract, spec.get('director', {}), artifacts, hashes, deficiencies, root, evaluate)
        deficiencies.extend(director_gate['issues'])
    else:
        require('director' not in spec, 'director evidence requires a versioned director contract')
    statuses={}
    for channel in ('technical','functional','artistic'):
        checks=[v['status'] for finding in findings for v in finding['channels'][channel]]
        if director_gate:
            checks.extend(issue['status'] for issue in director_gate['issues'] if issue['channel']==channel)
        statuses[channel]='fail' if 'fail' in checks else 'pending' if 'pending' in checks else 'pass' if checks else 'not-applicable'
    body={'id':contract['id'],'contract_sha256':contract['sha256'],'artifact_sha256':hashes,
        'findings':findings,'deficiencies':deficiencies,**statuses,
        'acceptance':'owner-review-required' if not deficiencies else 'unresolved'}
    if director_gate:
        body['director_gate'] = director_gate
        body['acceptance'] = ('owner-review-required' if director_gate['stage']=='delivery' and director_gate['ready']
                              else 'unresolved')
    return receipt('quality-inspection',body)
