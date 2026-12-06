"""Stage 3 contract, measurement, anti-slop and bounded repair checks."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path

from PIL import Image
import pytest

from foundry.modeling.examples import run_example
from foundry.modeling.registry import OpError
from foundry.production.creative_intelligence import compile_brief, direct
from foundry.production.intelligence_examples import CONTRACT, EXAMPLES, REF
from foundry.production.intelligence_quality import inspect_quality, quality_contract
from foundry.production import intelligence_repair as continuity
from foundry.production.native_fixture import fixture_package
from foundry.production.reference_intelligence import reconcile
from foundry.production.schemas import validate

ROOT=Path(__file__).resolve().parents[1]


def fixture(name):
    return json.loads((ROOT/'examples'/'reference-intelligence'/f'{name}.json').read_text(encoding='utf-8'))


def test_orthographic_scale_and_same_frame_mask_measurements():
    raw=fixture('vehicle')
    report=reconcile({'id':raw['id'],'references':raw['references']})
    assert validate('reference-reconciliation',report)['valid']
    reference=report['references'][0]
    assert reference['views'][0]['dimensions'][0]['metres']==4
    assert report['correspondences'][0]['landmark']=='front_hub'
    assert not report['silhouette_comparisons']
    source=deepcopy(raw['references'][0])
    source['id']='second-card'
    source['views']=source['views'][:1]
    report=reconcile({'id':raw['id'],'references':[reference_raw:=raw['references'][0],source]})
    assert report['silhouette_comparisons'][0]['iou']==1
    assert any(c['kind']=='unknown' and c['value'] is None for c in report['claims'])
    view=reference_raw['views'][0]
    view['projection']='perspective'
    with pytest.raises(OpError,match='orthographic'):
        reconcile({'id':raw['id'],'references':[reference_raw]})


def test_conflicting_claims_survive_priority_and_need_owner_decision():
    source=deepcopy(REF)
    alt=deepcopy(source['references'][0]); alt['id']='alternate'; alt['priority']=95
    alt['observations'][0]['value']='side passage to beacon'
    source['references'].append(alt)
    unresolved=reconcile(source)
    assert unresolved['conflicts'][0]['preferred_candidate']['reference']=='alternate'
    assert unresolved['conflicts'][0]['status']=='open' and not unresolved['resolutions']
    assert len(unresolved['claims'])==2
    source['resolutions']={'corridor/path':{'authority':'owner','decision':'resolve-route','reference':'route-notes'}}
    resolved=reconcile(source)
    assert resolved['resolutions'][0]['claim']['value']=='entry to beacon'
    assert resolved['conflicts'][0]['status']=='owner-resolved'
    bad=deepcopy(REF)
    bad['references'][0]['observations'][0].update(unit='metres',value=1.2)
    with pytest.raises(OpError,match='observed metres'):
        reconcile(bad)
    bad=deepcopy(REF)
    bad['references'][0]['medium']='image'
    with pytest.raises(OpError,match='media hash'):
        reconcile(bad)


def test_footage_landmark_displacement_keeps_time_and_pixel_units():
    views=[]
    for frame,x in enumerate((10,14,18)):
        views.append({'id':f'v{frame}','projection':'perspective','orientation':'oblique','alignment_group':'fixed_camera',
                      'size_px':[30,20],'time_s':.25*frame,
                      'landmarks':[{'id':'ankle','component':'walker','px':[x,12],'confidence':.8}]})
    record=deepcopy(REF)
    record['references'][0].update(medium='footage',sha256='a'*64,views=views)
    report=reconcile(record)
    assert [track['distance_px'] for track in report['temporal_landmarks']]==[4.,4.]
    assert all(track['duration_s']==.25 for track in report['temporal_landmarks'])
    assert all(not view['dimensions'] for view in report['references'][0]['views'])


def test_approved_creative_direction_requires_an_explicit_new_revision():
    approval={'value':['#aabbcc'],'status':'approved','authority':'owner','decision':'palette-a'}
    first=direct({'id':'hall','decisions':{'palette':approval}})
    assert direct({'id':'hall','previous':first})==first
    with pytest.raises(OpError,match='supersession'):
        direct({'id':'hall','previous':first,'decisions':{'palette':{'value':['#bbccdd']}}})
    second=direct({'id':'hall','previous':first,'decisions':{'palette':{**approval,'value':['#bbccdd'],
                                                                      'decision':'palette-b','supersedes':'palette-a'}}})
    assert second['revision']==2 and second['decisions']['palette']['supersedes']=='palette-a'
    assert validate('creative-direction',second)['valid']


@pytest.mark.parametrize(('genre','node'),[
    ('open-world-racing','road_network'),('third-person-action','third_person_camera'),('first-person-exploration','first_person_camera'),
    ('fighting','combat'),('role-playing','world_backend'),('survival','terrain')])
def test_six_genre_profiles_reuse_planner_and_respect_explicit_requirements(genre,node):
    requested={'engine':'unity','genre':genre,'gameplay_loop':['Read objective','Complete objective'],
               'mandatory_capabilities':['unknown.feature']}
    result=compile_brief({'id':'hall','profile':'frontier','kind':'warm','prompt':'A stylized warehouse for Unreal',
                          'requirements':requested})
    assert result['engine']=='unity' and result['genre']==genre and node in result['graph']['order']
    assert result['gameplay_loop']==requested['gameplay_loop']
    assert not result['graph']['prototype_substitutions'] and not result['can_start_full_production']
    assert {'missing_frontier_reference','unavailable_required_capability'}<={b['code'] for b in result['blockers']}
    assert validate('compiled-brief',result)['valid']


def test_cold_prompt_with_no_specialist_inputs_emits_reviewable_defaults():
    result=compile_brief({'id':'cove','prompt':'Explore an abandoned pump station in the browser.'})
    assert result['engine']=='threejs' and result['genre']=='first-person-exploration'
    assert len(result['components'])>=2 and result['gameplay_loop']
    assert all(x['status']=='proposed' for x in result['assumptions'])
    warm=compile_brief({'id':'cove','prompt':'Explore a pump station.','kind':'warm'})
    assert any(b['code']=='missing_explicit_loop' for b in warm['blockers'])


def test_native_method_qualifications_and_mixed_asset_routing():
    result=compile_brief({'id':'cove','prompt':'Build a compact vehicle','scope':'vehicle','profile':'production',
        'requirements':{'engine':'unity'},'environment':{'available_methods':['unreal_geometry','procedural','precision_surface']},
        'components':[{'id':'body','shape':'designed_skin'},{'id':'wheel','shape':'repeatable','parent':'body'},
                      {'id':'trim','shape':'irregular','methods':['unreal_geometry']} ]})
    assert [c['method'] for c in result['components']]==['precision_surface','procedural',None]
    assert 'different engine' in result['components'][2]['candidates'][0]['blockers'][0]


def test_inspector_flags_deliberate_geometry_material_animation_and_hud_defects():
    def item(id,pillar,component,checks):
        return {'id':id,'component':component,'pillar':pillar,'statement':id,'checks':checks}
    def check(kind,**params):
        return {'kind':kind,'params':params}
    spec=quality_contract({'id':'console','profile':'production','requirements':[
        item('missing','geometry','missing',[check('component_present')]),
        item('body','geometry','housing',[check('substitution'),check('dimensions',expected_m=[1.4,.46,.8],tolerance=.01),
                                         check('proportion',axes=['x','y'],expected_ratio=1,tolerance=.01)]),
        item('surfaces','materials','housing',[check('material_regions',slots=['carbon']),check('texture_channels',channels=['normal'],material='paint')]),
        item('placement','environment','housing',[check('ground_contact',height_m=1,tolerance=.001),check('clearance',other='signal',tolerance=0)]),
        item('motion','motion','lever',[check('clip',name='walk')]),
        item('mechanic','gameplay','lever',[check('capability',id='missing.gameplay'),check('runtime')]),
        item('status','interface','hud',[check('hud_binding',widgets=['counter'])]),
    ]})
    package=fixture_package({})['spec']; package['components'][2]['transform']['position']=[0,0,0]
    report=inspect_quality({'contract':spec,'artifacts':{'housing':{'package':package,'representation':'primitive'},
        'missing':{'package':package},'hud':{'widgets':[{'id':'counter','anchor':'center','size':[100,30],'relative':False,'bind':'score'}]}}})
    codes={x['code'] for x in report['deficiencies']}
    assert {'missing_component','unapproved_primitive_substitution','incorrect_dimensions','incorrect_proportion',
            'missing_material_region','missing_texture_channel','invalid_ground_contact','potential_aabb_intersection',
            'missing_animation','unsupported_gameplay_capability','missing_runtime_evidence','nonfunctional_or_invalid_ui'}<=codes
    assert report['technical']=='fail' and report['functional']=='fail' and report['artistic']=='not-applicable'
    assert validate('quality-inspection',report)['valid']


def test_artistic_capture_and_runtime_scope_require_current_artifact_receipts(tmp_path):
    contract=quality_contract({'id':'hall','applicable':['gameplay'],'requirements':[
        {'id':'run','component':'corridor','pillar':'gameplay','statement':'Reach the beacon live.',
         'checks':[{'kind':'runtime','params':{'scope':'browser-runtime'}}],'artistic':['The goal is legible in the capture.']}]})
    request={'contract':contract,'artifacts':{'corridor':{'grid':['...']}},'evidence_root':str(tmp_path)}
    artifact=inspect_quality(request)['artifact_sha256']['corridor']
    png=tmp_path/'frame.png'
    Image.new('RGB',(2,2),'#343434').save(png)
    runtime=tmp_path/'runtime.json'
    body={'component':'corridor','requirement':'run','artifact_sha256':artifact}
    runtime.write_text(json.dumps({**body,'scope':'engine-editor','executed':True,'status':'pass'}))
    def pointer(path,**extra):
        return {**body,'path':path.name,'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),**extra}
    request['evidence']={'run':{'artistic':pointer(png,verdict='pending'),'functional':pointer(runtime)}}
    bad=inspect_quality(request)
    assert bad['functional']=='fail' and bad['artistic']=='pending'
    runtime.write_text(json.dumps({**body,'scope':'browser-runtime','executed':True,'status':'pass'}))
    request['evidence']['run']['functional']=pointer(runtime)
    requested=inspect_quality(request)
    assert requested['functional']=='pass' and requested['artistic']=='pending'
    request['artifacts']['corridor']['grid']=['.#.']
    assert inspect_quality(request)['functional']=='fail'


def test_repair_stops_when_budget_expires_and_rejects_out_of_cone_writes():
    contract=quality_contract(CONTRACT)
    req={'contract':contract,'components':[{'id':'corridor','cache':'path'},{'id':'beacon','depends_on':['corridor'],'cache':'trigger'},
                                          {'id':'hud','cache':'hud'}],
         'max_attempts':1,'artifacts':{'corridor':{'grid':['.#.']},'hud':{'state':1}},'cache':{'path':'1'*64,'hud':'2'*64}}
    plan=continuity.repair(req)
    assert plan['status']=='planned' and plan['invalidated_cache']==['path','trigger'] and plan['kept']==['hud']
    with pytest.raises(OpError,match='dependency cone'):
        continuity.repair({**req,'replacement':{'corridor':{'grid':['...']},'hud':{}}})
    repair=continuity.repair({**req,'replacement':{'corridor':{'grid':['.#.','###']}}})
    assert repair['status']=='unresolved' and repair['cache']=={'hud':'2'*64}
    assert validate('repair-ledger',repair['ledger'])['valid']
    assert validate('repair-result',repair)['valid']
    continuation={**req,'ledger':repair['ledger'],'artifacts':{'corridor':{'grid':['.#.','###']},'hud':{'state':1}}}
    assert continuity.repair(continuation)['status']=='budget-exhausted'
    with pytest.raises(OpError,match='current inspection'):
        continuity.repair({**req,'ledger':repair['ledger']})


def test_memory_atomic_revisions_metadata_only_and_approved_fields(monkeypatch,tmp_path):
    monkeypatch.setattr(continuity,'MEMORY_ROOT',tmp_path)
    creative=direct({'id':'hall','decisions':{'lighting':{'value':'Practical warm lights','status':'approved',
                                                        'authority':'owner','decision':'warm-key'}}})
    first={'id':'hall','action':'put','data':{'creative':creative,'references':[{'id':'draft','sha256':'3'*64,'rights':'reference_only'}]}}
    saved=continuity.memory(first)['record']
    assert saved['revision']==1 and validate('production-memory',saved)['valid']
    assert continuity.memory({'id':'hall'})['record']==saved
    with pytest.raises(OpError,match='revision changed'):
        continuity.memory(first)
    with pytest.raises(OpError,match='removed'):
        continuity.memory({'id':'hall','action':'put','expected_revision':1,'data':{}})
    unsafe=direct({'id':'hall','decisions':{'audio':{'value':'name@example.com'}}})
    with pytest.raises(OpError,match='private'):
        continuity.memory({'id':'hall','action':'preview','data':{'creative':unsafe}})
    assert not list(tmp_path.glob('*.lock'))


@pytest.mark.parametrize('operation',EXAMPLES)
def test_intelligence_registry_example_executes(operation):
    assert run_example(operation)['ok']
