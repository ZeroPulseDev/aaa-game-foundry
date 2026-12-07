"""Bounded component repair transactions and local, revisioned production memory."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import tempfile

from ..modeling.registry import OpError
from .creative_intelligence import DIRECTION, PRODUCTION_METHODS, direction_value
from .intelligence_common import (LIMIT, checked_receipt, hash_value, intel, integer, key, mapping, receipt,
                                  require, rows, word)
from .intelligence_quality import inspect_quality
from .reference_intelligence import finite

ROOT = Path(__file__).resolve().parents[2]
MEMORY_ROOT = ROOT/'workspace'/'reference-intelligence'
REPAIR_TOOLS = {
    'component_present':('assembly.build','add or restore the missing authored component'),
    'substitution':('assembly.build','replace the stand-in with an approved source component'),
    'dimensions':('assembly.build','correct the component assembly scale and verify against the anchor'),
    'axis_span':('assembly.build','correct the measured axis span and verify against the scale anchor'),
    'proportion':('assembly.build','revisit the affected component dimensions using the attributed proportion'),
    'closed_mesh':('validate.mesh','locate open boundaries and repair the authored mesh'),
    'ground_contact':('assembly.build','correct the component local placement'),
    'clearance':('assembly.build','correct placement or resolve the flagged bounding-box overlap'),
    'material_regions':('material.pbr_contract','restore the missing surface region and assignment'),
    'texture_channels':('material.texture_manifest','restore the required source texture channel'),
    'clip':('anim.validate_clip','repair or supply the required animation clip'),
    'direction':('intel.direct','restore the approved direction revision or request supersession'),
    'nav_path':('nav.grid_path','correct the affected route geometry and rerun the original checkpoint query'),
    'hud_binding':('ui.hud_bind','fix the state path or the affected widget layout'),
}


def dependency_graph(values, contract):
    nodes={}
    for value in rows(values,'repair dependency nodes',96):
        row=mapping(value,'dependency node'); name=key(row.get('id'),'dependency node ID')
        require(name not in nodes,'duplicate dependency node')
        parents=tuple(key(p,'dependency ID') for p in rows(row.get('depends_on',[]),'component dependencies',48))
        require(len(set(parents))==len(parents),'duplicate node dependency')
        nodes[name]={'depends_on':parents,'cache':key(row['cache'],'cache key') if 'cache' in row else None}
    required={r['component'] for p in contract['pillars'].values() for r in p['requirements']}
    require(required<=nodes.keys(),'repair graph is missing a requirement component')
    order=[]; remaining=set(nodes)
    while remaining:
        ready=sorted(n for n in remaining if set(nodes[n]['depends_on'])<=set(order))
        require(ready,'repair graph has a cycle or an unknown dependency',code='E_INTEL_CONFLICT')
        order.extend(ready); remaining.difference_update(ready)
    caches=[n['cache'] for n in nodes.values() if n['cache']]
    require(len(set(caches))==len(caches),'cache keys need unique component ownership')
    return nodes,order


def receipt_scope(name,inspection):
    return {x['requirement']:x['channels'] for x in inspection['findings'] if x['component']==name}


@intel('repair','Plan or apply one local repair, recheck its dependency cone, and preserve bounded before/after history.',
       '{status,target,invalidated_cache,kept,ledger,inspection,sha256}',
       ['unaffected artifacts stay byte-equivalent','regressions stay visible and consume the attempt budget'])
def repair(spec):
    contract=checked_receipt(spec.get('contract'),'quality-contract')
    nodes,order=dependency_graph(spec.get('components',[]),contract)
    original=mapping(spec.get('artifacts',{}),'component artifacts')
    require(original.keys()<=nodes.keys(),'artifact ownership must be present in the dependency graph')
    evidence=mapping(spec.get('evidence',{}),'original evidence')
    cache=mapping(spec.get('cache',{}),'component cache')
    require(cache.keys()<={n['cache'] for n in nodes.values()},'cache contains an unowned key')
    for value in cache.values(): hash_value(value,'cache fingerprint')
    args={'contract':contract,'artifacts':original,'evidence':evidence,
          **({'evidence_root':spec['evidence_root']} if 'evidence_root' in spec else {})}
    if 'director' in spec:
        args['director'] = spec['director']
    baseline=inspect_quality(args)
    limit=integer(spec.get('max_attempts',3),'repair attempt budget',0,8)
    history=[]
    if 'ledger' in spec:
        ledger=checked_receipt(spec['ledger'],'repair-ledger')
        require(ledger['contract_sha256']==contract['sha256'] and ledger['limit']==limit and
                ledger['current_inspection_sha256']==baseline['sha256'],'repair continuation requires the current inspection and same budget',
                code='E_INTEL_CONFLICT')
        history=rows(ledger['history'],'repair history',8)
    ledger=receipt('repair-ledger',{'contract_sha256':contract['sha256'],'limit':limit,'history':history,
                                   'current_inspection_sha256':baseline['sha256']})
    body={'status':'ready-for-review' if not baseline['deficiencies'] else 'manual-or-blocked',
          'inspection':baseline,'ledger':ledger,'kept':order,'invalidated_cache':[],'target':None,'cache':cache}
    selected=spec.get('requirement')
    if selected is not None: key(selected,'repair requirement')
    actionable=[d for d in baseline['deficiencies'] if d['status']=='fail' and d['check'] in REPAIR_TOOLS and
                (selected is None or d['requirement']==selected)]
    if not actionable: return receipt('repair-result',body)
    if len(history)>=limit: return receipt('repair-result',{**body,'status':'budget-exhausted'})
    failure=actionable[0]
    target=failure['component']; impacted={target}
    for name in order:
        if impacted.intersection(nodes[name]['depends_on']): impacted.add(name)
    affected=[name for name in order if name in impacted]
    kept=[name for name in order if name not in impacted]
    operation,reason=REPAIR_TOOLS[failure['check']]
    action={'requirement':failure['requirement'],'failed_check':failure['check'],'operation':operation,'reason':reason,'revalidate':'intel.inspect'}
    plan={**body,'status':'planned','action':action,'target':target,'affected':affected,'kept':kept,
          'invalidated_cache':[nodes[n]['cache'] for n in affected if nodes[n]['cache']],'attempts_left':limit-len(history)}
    if 'replacement' not in spec: return receipt('repair-result',plan)
    replacement=mapping(spec['replacement'],'replacement artifacts')
    require(target in replacement and replacement.keys()<=impacted,'repair replacement must include the failed component and stay inside its dependency cone')
    approved={key(n,'accepted component') for n in rows(spec.get('accepted_components',[]),'accepted components',96)}
    require(approved<=nodes.keys() and not (replacement.keys()&approved),'repair cannot replace an accepted component',code='E_INTEL_CONFLICT')
    require(replacement[target]!=original.get(target),'repair replacement must change the failed component')
    affected_requirements={r['id'] for p in contract['pillars'].values() for r in p['requirements'] if r['component'] in impacted}
    after_evidence=mapping(spec.get('replacement_evidence',{}),'replacement evidence')
    require(after_evidence.keys()<=affected_requirements,'repair cannot replace evidence outside its dependency cone')
    new_evidence={**{k:v for k,v in evidence.items() if k not in affected_requirements},**after_evidence}
    revised_director = mapping(spec.get('replacement_director_components', {}),'replacement director components')
    require(not revised_director or ('director' in contract and revised_director.keys()<=impacted),
            'repair cannot replace director evidence outside its dependency cone')
    if revised_director:
        director = mapping(args.get('director', {}),'director evidence')
        args['director'] = {**director,'components':{**director.get('components',{}),**revised_director}}
    after=inspect_quality({**args,'artifacts':{**original,**replacement},'evidence':new_evidence})
    require(all(receipt_scope(n,after)==receipt_scope(n,baseline) for n in kept),'unaffected quality evidence changed',code='E_INTEL_CONFLICT')
    after_entries=[v for item in after['findings'] if item['requirement']==failure['requirement']
                   for v in item['channels'][failure['channel']] if v['check']==failure['check']]
    fixed=bool(after_entries and after_entries[0]['status']=='pass')
    prior_failed={(v['component'],v['requirement'],v['check'],v['code']) for v in baseline['deficiencies'] if v['status']=='fail'}
    new_failed=[v for v in after['deficiencies'] if v['status']=='fail' and
                (v['component'],v['requirement'],v['check'],v['code']) not in prior_failed]
    verdict='regressed' if new_failed else 'repaired' if fixed else 'unresolved'
    history=history+[{'attempt':len(history)+1,'component':target,'requirement':failure['requirement'],'operation':operation,
                      'before_sha256':baseline['sha256'],'after_sha256':after['sha256'],'verdict':verdict}]
    ledger=receipt('repair-ledger',{'contract_sha256':contract['sha256'],'limit':limit,'history':history,
                                   'current_inspection_sha256':after['sha256']})
    return receipt('repair-result',{**plan,'status':verdict,'inspection':after,'ledger':ledger,
        'attempts_left':limit-len(history),'still_unresolved':after['deficiencies'],
        'cache':{k:v for k,v in cache.items() if k not in plan['invalidated_cache']},'evidence':new_evidence})


PRIVATE_TEXT = re.compile(r'(?i)(https?://|[a-z]:[/\\]|[/\\](?:users|home)[/\\]|'
                          r'[\w.%+-]+@[\w.-]+\.[a-z]{2,}|\b(?:AKIA|gh[pousr]_|sk-(?:proj-)?)[a-z0-9_-]{12,}'
                          r'|\b(?:bearer|api[_ -]?key|password|secret)\s*[:=])')


def reject_private(values):
    require(not PRIVATE_TEXT.search(json.dumps(values,ensure_ascii=False)),'memory contains private paths, contact details or credentials')


def memory_content(raw,project):
    raw=mapping(raw,'memory data')
    require(raw.keys()<={'references','creative','components','rejections','quality','repairs','blockers'},'memory allows only production records')
    creative=checked_receipt(raw['creative'],'creative-direction') if 'creative' in raw else None
    if creative:
        require(creative['id']==project and set(creative['decisions'])==set(DIRECTION),'creative direction belongs to another project')
        for name,decision in creative['decisions'].items():
            direction_value(name,decision['value'])
            require(set(decision)<={'value','status','basis','authority','decision','supersedes'},'unknown creative memory field')
    refs={}
    for value in rows(raw.get('references',[]),'reference memory',64):
        row=mapping(value,'reference memory record'); rid=key(row.get('id'),'reference ID')
        require(rid not in refs and row.keys()<={'id','sha256','rights'},'duplicate reference or raw reference material in memory')
        require(row.get('rights') in ('approved','reference_only','restricted','unknown'),'unknown reference rights')
        refs[rid]={'id':rid,'sha256':hash_value(row.get('sha256'),'reference hash'),'rights':row['rights']}
    components={}
    for value in rows(raw.get('components',[]),'component memory',96):
        row=mapping(value,'component specification'); cid=key(row.get('id'),'component ID')
        require(cid not in components and row.keys()<={'id','spec_sha256','method','parent','dimensions_m'} and row.get('method') in PRODUCTION_METHODS,
                'duplicate component, unknown method or extra component memory fields')
        component={'id':cid,'spec_sha256':hash_value(row.get('spec_sha256'),'component specification hash'),'method':row['method'],
                   'parent':key(row['parent'],'parent') if row.get('parent') else None}
        if 'dimensions_m' in row:
            vec=rows(row['dimensions_m'],'physical component dimensions',3)
            require(len(vec)==3,'component dimensions need three axes')
            component['dimensions_m']=[finite(x,'component dimension',1e-6,1e6) for x in vec]
        components[cid]=component
    # Each row is intentionally a small stable identifier/hash record that agents can use to retrieve local evidence.
    fields={
        'rejections':('component','method','reason'),
        'quality':('requirement','contract_sha256','evidence_sha256'),
        'repairs':('component','before_sha256','after_sha256','verdict'),
        'blockers':('subject','code'),
    }
    collections={}
    for field,columns in fields.items():
        collection=[]
        for value in rows(raw.get(field,[]),field,96):
            row=mapping(value,'continuation record')
            require(set(row)==set(columns),f'{field} entry has unexpected fields')
            collection.append({c:hash_value(row[c],c) if c.endswith('sha256') else key(row[c],c) for c in columns})
        collections[field]=collection
    record={'references':list(refs.values()),'creative':creative,'components':list(components.values()),**collections}
    reject_private(record)
    return record


def read_memory(path,project):
    require(not path.is_symlink(),'memory file cannot be a link',code='E_INTEL_STORAGE')
    if not path.exists(): return None
    require(path.stat().st_size<=LIMIT,'memory file is oversized',code='E_INTEL_STORAGE')
    try:
        record=checked_receipt(json.loads(path.read_bytes()),'production-memory')
    except (ValueError,OpError):
        raise OpError('E_INTEL_STORAGE','memory integrity verification failed','recover a verified checkpoint') from None
    require(record['id']==project,'memory subject mismatch',code='E_INTEL_STORAGE')
    return record


@intel('memory','Read or atomically checkpoint project-local production continuity with revision checks.',
       '{status,record}', ['private media stays out of the memory document','stale writers cannot overwrite a revision'])
def memory(spec):
    project=key(spec.get('id'),'project ID')
    require(re.fullmatch('[a-z][a-z0-9_-]{0,47}',project),'project memory ID must be a portable lower-case slug')
    action=spec.get('action','get')
    require(action in ('get','put','preview'),'memory action is get, put or preview')
    root=MEMORY_ROOT.absolute(); file=root/(project+'.json')
    require(root.resolve()==root,'production memory directory cannot redirect to another location',code='E_INTEL_STORAGE')
    try:
        if action=='get':
            current=read_memory(file,project)
            return {'status':'loaded','record':current} if current else {'status':'empty','record':None}
        expected=integer(spec.get('expected_revision',0),'expected memory revision',0,1_000_000)
        data=memory_content(spec.get('data',{}),project)
        if action=='preview':
            return {'status':'preview','record':receipt('production-memory',{'id':project,'revision':expected+1,'data':data})}
        root.mkdir(parents=True,exist_ok=True)
        lock=root/(project+'.lock')
        try:
            fd=os.open(lock,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        except FileExistsError:
            raise OpError('E_INTEL_CONFLICT','another writer owns the project checkpoint','inspect and resume the current memory revision') from None
        try:
            current=read_memory(file,project)
            require((current['revision'] if current else 0)==expected,'project memory revision changed',code='E_INTEL_CONFLICT')
            previous=current['data'].get('creative') if current else None
            if previous:
                proposed=data['creative']
                require(proposed and proposed['revision']>=previous['revision'],'approved creative memory cannot be removed or rewound',
                        code='E_INTEL_CONFLICT')
                for name,value in previous['decisions'].items():
                    if value['status']=='approved':
                        candidate=proposed['decisions'][name]
                        require(candidate['status']=='approved' and (candidate==value or
                                proposed['revision']>previous['revision'] and candidate.get('supersedes')==value.get('decision')
                                and candidate.get('decision')!=value.get('decision')),
                                'approved creative memory needs a new owner revision',code='E_INTEL_CONFLICT')
            record=receipt('production-memory',{'id':project,'revision':expected+1,'data':data})
            blob=json.dumps(record,indent=2,allow_nan=False,ensure_ascii=False).encode()
            require(len(blob)<=LIMIT,'production memory is oversized')
            with tempfile.NamedTemporaryFile(dir=root,delete=False) as tmp:
                temp=Path(tmp.name)
                try:
                    tmp.write(blob); tmp.flush(); os.fsync(tmp.fileno())
                except OSError:
                    tmp.close(); temp.unlink(missing_ok=True)
                    raise
            try:
                os.replace(temp,file)
            finally:
                temp.unlink(missing_ok=True)
            return {'status':'saved','record':record}
        finally:
            os.close(fd); lock.unlink()
    except OSError as exc:
        require(False,f'local production memory I/O failed ({exc.strerror})',code='E_INTEL_STORAGE')
