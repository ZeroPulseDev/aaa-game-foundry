"""Versioned creative direction and brief compiler using the existing production graph."""
from __future__ import annotations

import re

from ..agent import planner
from ..modeling.registry import OpError
from .departments import capability
from .gameplay import hud_bind, hud_layout_validate, input_map_validate, mission_graph_validate, save_roundtrip
from .intelligence_common import (PILLARS, PROFILES, checked_receipt, intel, integer, key, mapping, receipt,
                                  require, rows, word)
from .native_assets import provenance
from .navigation import grid_path
from .reference_compiler import METHODS, SHAPES

DIRECTION = ('art_style','realism','geometry_complexity','material_language','palette','architecture','composition',
             'character_design','lighting','animation','interface','camera','audio','prohibited_substitutions')
GENRES = {
    'open-world-racing':('racing',('vehicle_assets','road_network','traffic','world_streaming','vehicle_dynamics','opponent_route_reference')),
    'third-person-action':('action',('character_animation','third_person_camera','targeting','npc_behaviour','combat','integrated_gameplay','animation_actions','character_lookdev','contact_motion')),
    'first-person-exploration':('exploration',('first_person_camera','modular_architecture','navigation','targeting','integrated_gameplay','character_lookdev','contact_motion')),
    'fighting':('action',('character_animation','targeting','combat','progression','animation_actions','character_lookdev','contact_motion')),
    'role-playing':('rpg',('character_animation','npc_behaviour','combat','progression','world_backend','integrated_gameplay','animation_actions','character_lookdev','contact_motion')),
    'survival':('survival',('terrain','modular_architecture','npc_behaviour','progression','world_backend','integrated_gameplay','character_lookdev','contact_motion')),
}
GENRE_PATTERNS = (
    ('open-world-racing',r'\brace\b|racing|racer|driv'),
    ('fighting',r'fighting|brawler|duel'),
    ('role-playing',r'role[- ]playing|\brpg\b'),
    ('survival',r'surviv|crafting|scaveng'),
    ('third-person-action',r'third[- ]person|action|shooter'),
    ('first-person-exploration',r'\bexplor|first[- ]person|walkthrough'),
)
ASSET_ROOTS = {
    'vehicle':('vehicle_assets','materials','reference_asset_preflight'),
    'architecture':('modular_architecture','materials','reference_asset_preflight'),
    'mechanical':('materials','reference_asset_preflight'),
    'character':('character_assets','character_animation','reference_asset_preflight','character_lookdev','contact_motion'),
}
PROPOSED_COMPONENTS = {
    'vehicle':(('body','designed_skin'),('rolling_assembly','repeatable')),
    'architecture':(('structural_module','repeatable'),('hero_detail','irregular')),
    'mechanical':(('housing','repeatable'),('retention_hardware','repeatable')),
    'character':(('character_body','organic'),('wearable_kit','repeatable')),
    'game':(('navigation_space','repeatable'),('interaction_prop','repeatable')),
}
ENGINES = ('unreal','unity','threejs','native-cpp')
PLATFORMS = ('desktop','web','mobile','xr','console')
DEFAULTS = {
    'art_style':'coherent authored surfaces','realism':'stylized realism','geometry_complexity':'allocate detail by screen prominence',
    'material_language':'physically based surfaces with visible region boundaries','palette':['#182225','#a2aaa0','#c98656'],
    'architecture':'consistent structural module and material rhythm','composition':'legible landmarks and unobstructed routes',
    'character_design':'distinct silhouettes and readable equipment','lighting':'motivated key and readable shadow values',
    'animation':'clear weight transfer and contact','interface':'quiet hierarchy and accessible contrast','camera':'stable view of player intent',
    'audio':'distinct interaction cues over restrained ambience','prohibited_substitutions':['unapproved primitives','generic materials'],
}
COMPONENT_FORMS = {**SHAPES,'interface':'interface_layout','surface':'pbr_surface','motion':'clip_authoring','level':'world_layout'}
PRODUCTION_METHODS = {**METHODS,
    'interface_layout':('ui.hud_layout_validate and ui.hud_bind','resolve layout and live state bindings under the interface contract'),
    'pbr_surface':('material.pbr_contract','normalize authored PBR properties and texture regions'),
    'clip_authoring':('anim.validate_clip','qualify authored tracks against the intended skeleton and motion requirements'),
    'world_layout':('world.world_assemble','derive terrain, roads, architecture and environmental relationships from one specification'),
}


def direction_value(field,value):
    if field=='palette':
        require(isinstance(value,list) and 1<=len(value)<=12 and all(isinstance(v,str) and re.fullmatch('#[0-9a-fA-F]{6}',v) for v in value),
                'palette requires 1–12 hexadecimal sRGB colors')
        return [v.lower() for v in value]
    if field=='prohibited_substitutions':
        return [word(v,'prohibited substitution',100) for v in rows(value,field,20)]
    return word(value,field)


@intel('direct','Compile persistent creative decisions and require explicit supersession for approved changes.',
       '{id,revision,decisions,sha256}', ['decisions keep status and authority','approved values cannot drift implicitly'])
def direct(spec):
    identity=key(spec.get('id'),'direction ID')
    previous=checked_receipt(spec['previous'],'creative-direction') if 'previous' in spec else None
    require(previous is None or previous['id']==identity,'previous direction belongs to another project')
    changes=mapping(spec.get('decisions',{}),'creative decisions')
    require(changes.keys()<=set(DIRECTION),'unknown creative-direction field')
    decisions=dict(previous['decisions']) if previous else {k:{'value':v,'status':'proposal','basis':'catalog-default'} for k,v in DEFAULTS.items()}
    for field,data in changes.items():
        data=mapping(data,'creative decision'); original=decisions[field]
        state=data.get('status','proposal')
        require(state in ('proposal','approved'),'decision status is proposal or approved')
        record={'value':direction_value(field,data.get('value')),'status':state,'basis':'explicit-creative-direction'}
        if state=='approved':
            require(data.get('authority')=='owner','approved direction needs an owner decision')
            record.update(authority='owner',decision=key(data.get('decision'),'owner decision ID'))
            if original.get('decision')==record['decision'] and 'supersedes' in original:
                record['supersedes']=original['supersedes']
        if original['status']=='approved' and record!=original:
            require(state=='approved' and data.get('supersedes')==original['decision'] and record['decision']!=original['decision'],
                    f'approved {field} requires explicit supersession',code='E_INTEL_CONFLICT')
            record['supersedes']=original['decision']
        decisions[field]=record
    revision=(previous['revision']+int(decisions!=previous['decisions'])) if previous else 1
    return receipt('creative-direction',{'id':identity,'revision':revision,'decisions':decisions})


def choose_methods(components, engine, reference, environment, profile, creative):
    default={'precision_surface','subdivision','procedural','interface_layout','pbr_surface','clip_authoring','world_layout'}
    available=set(environment.get('available_methods',sorted(default)))
    require(available<=PRODUCTION_METHODS.keys(),'unknown available production method')
    seen={}; table={}
    source_ids={row['id']:row for row in reference['references']}
    for raw in rows(components,'components',64):
        raw=mapping(raw,'component')
        name=key(raw.get('id'),'component ID'); form=raw.get('shape')
        require(name not in seen and form in COMPONENT_FORMS,'duplicate component or unsupported construction shape')
        seen[name]=raw.get('parent')
        refs=set(rows(raw.get('references',[]),'component reference IDs',24))
        require(refs<=source_ids.keys(),'component names an unavailable reference')
        matching=COMPONENT_FORMS[form]
        options=rows(raw.get('methods',[matching]),'allowed component methods',8)
        require(options and set(options)<=PRODUCTION_METHODS.keys() and len(set(options))==len(options),'component needs distinct supported method candidates')
        # Restrict native modeling to the selected engine and keep the author-supplied preference order after the form match.
        options=sorted(options,key=lambda m:m!=matching)
        candidates=[]
        for method in options:
            dependency,reason=PRODUCTION_METHODS[method]
            blockers=[]
            if method not in available and method!='licensed_asset': blockers.append('method dependency has no local availability evidence')
            if method in ('unreal_geometry','unity_mesh'):
                owner={'unreal_geometry':'unreal','unity_mesh':'unity'}[method]
                if engine!=owner: blockers.append('native operation belongs to a different engine')
                if profile!='prototype': blockers.append('native construction acceptance is still at L1')
            if method=='licensed_asset':
                asset=provenance(raw['source_asset']) if 'source_asset' in raw else {}
                if asset.get('rights')!='approved' or not asset.get('license'):
                    blockers.append('reuse requires an approved source and known license')
            if method=='local_reconstruction' and (environment.get('allow_local_reconstruction') is not True or
                not any(source_ids[r]['purpose']=='technical' for r in refs)):
                blockers.append('reconstruction requires local opt-in and attributed technical views')
            if profile!='prototype' and raw.get('primitive_standin') is True:
                blockers.append('profile disallows primitive stand-ins')
            candidates.append({'method':method,'dependency':dependency,'reason':reason,'blockers':blockers})
        selected=next((item['method'] for item in candidates if not item['blockers']),None)
        final_method={'unreal':'unreal_geometry','unity':'unity_mesh'}.get(engine)
        table[name]={'id':name,'parent':raw.get('parent'),'shape':form,'reference_ids':sorted(refs),'method':selected,
                     'status':'routed' if selected else 'blocked','candidates':candidates,
                     'engine_finalization':{'method':final_method,'status':'native-evidence-pending'} if final_method else None,
                     'creative_direction_sha256':creative['sha256']}
    for name,parent in seen.items():
        prior={name}
        while parent is not None:
            require(parent in seen and parent not in prior,'component hierarchy has a missing parent or cycle')
            prior.add(parent); parent=seen[parent]
    return list(table.values())


SLICE_FIELDS = ('level_grid','spawn','objective_cell','objective','on_success','on_reset','audio_feedback',
                'input_map','required_devices','missions','hud_widgets','initial_state')


def describe_slice(spec):
    domain=mapping(spec,'playable slice')
    require(set(domain)==set(SLICE_FIELDS),'playable slice needs its declared controls, level, progression, state and feedback fields')
    grid=rows(domain['level_grid'],'playable slice grid',128)
    require(grid and all(isinstance(row,(str,list)) and len(row)<=128 for row in grid),'playable slice grid exceeds its bounded budget')
    for field in ('spawn','objective_cell'):
        coords=rows(domain[field],field,2)
        require(len(coords)==2 and all(type(cell) is int and 0<=cell<128 for cell in coords),'playable slice coordinates need two integer cells')
    for field in ('objective','on_success','on_reset','audio_feedback'):
        word(domain[field],field)
    devices=[key(device,'input device') for device in rows(domain['required_devices'],'input devices',4)]
    require(devices,'playable slice needs an input device')
    input_map=mapping(domain['input_map'],'input map'); missions=mapping(domain['missions'],'mission graph')
    widgets=rows(domain['hud_widgets'],'HUD widgets',48)
    require(widgets,'playable slice needs objective UI')
    state=mapping(domain['initial_state'],'initial state')
    checks={}
    try:
        route=grid_path(grid,domain['spawn'],domain['objective_cell'],diagonal=False)
        checks['route']={'pass':True,'cost':route['cost'],'cells':len(route['path'])}
    except OpError as exc:
        checks['route']={'pass':False,'error':exc.as_dict()}
    coverage=input_map_validate(input_map,devices)
    uncovered={context:{device:missing for device,missing in row.items() if missing}
               for context,row in coverage['coverage'].items() if any(row.values())}
    checks['input']={'pass':coverage['valid'] and not uncovered,'unbound':uncovered,'errors':coverage['errors']}
    flow=mission_graph_validate(missions)
    checks['progression']={'pass':flow['valid'],'unreachable':flow['unreachable'],'order':flow['order']}
    layout=hud_layout_validate(widgets); binding=hud_bind(widgets,state)
    checks['hud']={'pass':layout['valid'] and not binding['unresolved'] and any(v['text'] is not None for v in binding['widgets'].values()),
                   'unbound':binding['unresolved'],'issues':layout['errors']}
    save=save_roundtrip(state,version=1)
    checks['reset_state']={'pass':save['ok'],'checksum':save['checksum']}
    return {'spec':domain,'offline_checks':checks,'runtime':'pending'}


@intel('compile','Compile a cold or warm asset/game brief into reusable production requirements and acceptance gates.',
       '{id,genre,engine,profile,graph,components,creative,assumptions,blockers,gates,sha256}',
       ['explicit user engine and requirements override defaults','frontier is a target with production gates'])
def compile_brief(spec):
    identity=key(spec.get('id'),'brief ID'); prompt=word(spec.get('prompt'),'creative prompt',12000)
    kind=spec.get('kind','cold'); scope=spec.get('scope','game'); profile=spec.get('profile','production')
    require(kind in ('cold','warm') and scope in ('game',*ASSET_ROOTS) and profile in PROFILES,'invalid brief kind, scope or quality profile')
    creative=checked_receipt(spec['creative'],'creative-direction') if 'creative' in spec else direct({'id':identity})
    require(creative['id']==identity,'creative direction belongs to another brief')
    reference=checked_receipt(spec['reference'],'reference-reconciliation') if 'reference' in spec else {'id':identity,'references':[],'resolutions':[],'conflicts':[]}
    require(reference['id']==identity,'reference bundle belongs to another brief')
    user=mapping(spec.get('requirements',{}),'explicit requirements')
    require(user.keys()<={'engine','platform','genre','gameplay_loop','mandatory_capabilities','features','budget','playable_slice'},'unknown explicit requirement')
    environment=mapping(spec.get('environment',{}),'production environment')
    assumptions=[]; blockers=[]
    def proposed(field,value,why):
        assumptions.append({'field':field,'value':value,'basis':why,'status':'proposed'})
        return value
    inferred=next((g for g,pat in GENRE_PATTERNS if re.search(pat,prompt,re.I)),None)
    raw_genre=user.get('genre')
    genre=raw_genre or (proposed('genre',inferred or 'first-person-exploration','cold brief interpretation') if scope=='game' else None)
    require(genre in GENRES or genre is None,'unknown game genre')
    platform=user.get('platform') or proposed('platform','web' if re.search(r'\b(web|browser|webgl)\b',prompt,re.I) else 'desktop','platform inferred from prompt')
    require(platform in PLATFORMS,'unknown target platform')
    mentioned=planner.engine_for(prompt).removeprefix('engine_').replace('_','-')
    engine=user.get('engine')
    if engine is not None:
        require(engine in ENGINES,'unknown selected engine')
    elif mentioned!='threejs' or re.search(r'three[. ]?js|\bwebgl\b',prompt,re.I):
        engine=mentioned
    else:
        engine=proposed('engine','unreal' if profile=='frontier' and platform=='desktop' else 'threejs','target-profile default')
    loop=[word(step,'explicit gameplay loop step') for step in rows(user.get('gameplay_loop',[]),'gameplay loop',16)]
    if scope=='game' and not loop:
        if kind=='warm': blockers.append({'code':'missing_explicit_loop','subject':'gameplay_loop'})
        loop=proposed('gameplay_loop',['orient to the objective','perform the core interaction','receive feedback','reset or continue'],
                      'genre-independent playable slice proposal')
    playable=None
    if 'playable_slice' in user:
        require(scope=='game','playable slice belongs to a game brief')
        playable=describe_slice(user['playable_slice'])
        for name,check in playable['offline_checks'].items():
            if not check['pass']: blockers.append({'code':'invalid_playable_slice','subject':name})
    budget=mapping(user.get('budget',{}),'execution budget')
    requested_nodes=[key(node,'planner feature') for node in rows(user.get('features',[]),'planner features',32)]
    extra_nodes=tuple(n for n in requested_nodes if n in planner.NODES)
    for node in requested_nodes:
        if node not in planner.NODES: blockers.append({'code':'unsupported_feature','subject':node})
    mandatory=[key(cap,'capability ID') for cap in rows(user.get('mandatory_capabilities',[]),'mandatory capabilities',32)]
    for cid in mandatory:
        entry=capability(cid)
        if not planner._cap_ok(entry,profile)[0]:
            blockers.append({'code':'unavailable_required_capability','subject':cid})
    roots=None if scope=='game' else list(ASSET_ROOTS[scope])
    if scope=='game': extra_nodes+=('modular_architecture','production_optimization')+GENRES[genre][1]
    native_context=environment.get('native_context')
    if native_context is not None or engine in ('unity','unreal') or budget or platform not in ('desktop','web'):
        ctx=mapping(native_context or {},'native context')
        request={**mapping(ctx.get('request',{}),'native routing request'),'engine':engine,'platform':platform,
                 'genre':GENRES[genre][0] if genre else 'exploration'}
        if budget: request['budget']=budget
        if scope!='game' and 'required_techniques' not in request: request['required_techniques']=['pbr','asset_import'] if engine in ('unity','unreal') else ['pbr']
        native_context={'request':request,'environment':mapping(ctx.get('environment',{}),'native routing environment')}
    graph=planner.plan(prompt,profile,native_context,engine_override='engine_'+engine.replace('-','_'),roots=roots,extra_nodes=extra_nodes,
                       infer_features=kind=='cold' and raw_genre is None)
    if 'error' in graph:
        require(False,graph['error']['message'],graph['error']['hint'])
    composition=spec.get('components')
    if composition is None:
        candidates=PROPOSED_COMPONENTS['vehicle' if scope=='game' and genre=='open-world-racing' else scope]
        composition=proposed('components',[{'id':name,'shape':shape} for name,shape in candidates],'initial authoring work packages')
    components=choose_methods(composition,engine,reference,environment,profile,creative)
    for component in components:
        cid=component['id']
        component['reference_requirements']=[r for r in reference['resolutions'] if r['claim']['component']==cid and
                                             r['claim']['reference'] in component['reference_ids']]
        component['uncertainties']=[r for r in reference.get('claims',[]) if r['component']==cid and r['kind']=='unknown' and
                                    r['reference'] in component['reference_ids']]
    for component in components:
        if component['status']=='blocked': blockers.append({'code':'unavailable_component_method','subject':component['id']})
    for conflict in reference['conflicts']:
        if conflict['status']=='open': blockers.append({'code':'unresolved_reference_conflict','subject':conflict['feature']})
    for candidate in graph.get('native_route',{}).get('candidates',[]):
        if candidate['engine']==engine:
            blockers.extend({'code':gap['code'],'subject':engine,'message':gap['message']} for gap in candidate['blockers'])
    if profile=='frontier' and not reference['references']:
        blockers.append({'code':'missing_frontier_reference','subject':identity})
    sought=rows(spec.get('assumptions',[]),'declared assumptions',32)
    for item in sought:
        item=mapping(item,'assumption'); name=key(item.get('field'),'assumption field')
        approved=item.get('authority')=='owner' and 'decision' in item
        value=word(item.get('value'),'assumption value')
        assumptions.append({'field':name,'value':value,'basis':'owner direction' if approved else 'agent proposal',
                            'status':'approved' if approved else 'proposed',**({'decision':key(item['decision'])} if approved else {})})
        if item.get('material') is True and not approved and profile!='prototype':
            blockers.append({'code':'unapproved_material_assumption','subject':name})
    return receipt('compiled-brief',{'id':identity,'kind':kind,'scope':scope,'genre':genre,'engine':engine,'platform':platform,'profile':profile,
        'graph':graph,'components':components,'creative':creative,'reference_sha256':reference.get('sha256'),
        'assumptions':assumptions,'gameplay_loop':loop,'playable_slice':playable,'blockers':blockers,'missing_capabilities':graph['missing'],
        'gates':{p:['technical','functional','artistic'] for p in PILLARS},'can_start_full_production':graph['executable'] and not blockers,
        'evidence_scope':'compiled requirements; game execution and acceptance are separate'})
