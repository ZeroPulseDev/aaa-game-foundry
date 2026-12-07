"""Synthetic evidence fixtures exercise the admission logic without starting a renderer."""
import copy
import hashlib
import json

from PIL import Image
import pytest

from foundry.agent.cli import run_op
from foundry.production.intelligence_quality import inspect_quality, quality_contract
from foundry.production.intelligence_repair import repair
from foundry.production.schemas import validate


def pointer(path):
    return {'path': path.name, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}


def review(root, name, artifact, renderer='blender'):
    views = {}
    for index, view in enumerate(('neutral_detail', 'intended_detail', 'profile', 'construction')):
        path = root / f'{name}-{view}.png'
        Image.new('RGB', (2, 2), (index * 63, 48, 32)).save(path)
        views[view] = {**pointer(path), 'camera': view, 'renderer': renderer, 'observation': 'Synthetic fixture observation'}
    return {'artifact_sha256': artifact, 'verdict': 'approved', 'review_id': 'fixture-review',
            'material_observation': 'Synthetic fixture response', 'views': views}


@pytest.fixture
def job(tmp_path):
    contract = quality_contract({
        'id': 'market', 'profile': 'production', 'applicable': ['geometry', 'gameplay'],
        'requirements': [
            {'id': 'bay', 'component': 'bay', 'pillar': 'geometry', 'statement': 'Construct a recessed bay.',
             'checks': [{'kind': 'substitution'}]},
            {'id': 'walk', 'component': 'street', 'pillar': 'gameplay', 'statement': 'Walk the street in the game.',
             'checks': [{'kind': 'runtime'}]},
        ],
        'director': {'version': 2, 'components': [{'id': 'bay', 'role': 'hero', 'repeated': True},
                                                {'id': 'street', 'role': 'scene'}],
                     'runtime': 'walk', 'target_renderer': 'unreal-5'},
    })
    brief = {
        'reference_observation': 'Ref 1, right of the sign, has a visible doorway behind the wall plane.',
        'silhouette': 'Stepped fascia above a deep opening.',
        'primary_volumes': 'Two floor masonry volume.',
        'secondary_forms': 'Deep window and doorway with frame.',
        'construction_details': 'Mullions, drip sill and lintel.',
        'material_regions': 'Masonry, glass and metal frames.',
        'surface_character': 'Grain in masonry and drips below sill.',
        'spatial_relationships': 'Glass set behind structural pier.',
        'viewing_distance': 'One metre on approach.',
        'functional_needs': 'Walk across the threshold.',
        'unknowns': 'Unseen room depth inferred.',
        'method_and_reason': 'Direct Blender model to control the recess.',
    }
    spec = {'contract': contract, 'evidence_root': str(tmp_path),
            'artifacts': {'bay': {'representation': 'authored', 'source': 'a'*64},
                          'street': {'representation': 'authored', 'source': 'b'*64}}}
    ids = inspect_quality(spec)['artifact_sha256']
    spec['director'] = {'components': {
        'bay': {'brief': brief, 'final_review': review(tmp_path, 'final', ids['bay']),
                'representative': {'source_sha256': 'c'*64, 'review': review(tmp_path, 'sample', 'c'*64)}},
        'street': {'brief': copy.deepcopy(brief), 'final_review': review(tmp_path, 'street', ids['street'], 'unreal-5')},
    }}
    runtime = tmp_path / 'runtime.json'
    receipt = {'component': 'street', 'requirement': 'walk', 'artifact_sha256': ids['street']}
    runtime.write_text(json.dumps({**receipt, 'scope': 'runtime-playtest', 'executed': True, 'status': 'pass'}))
    spec['evidence'] = {'walk': {'functional': {**receipt, **pointer(runtime)}}}
    return spec


def replication(job):
    return inspect_quality({**job, 'director': {**job['director'], 'stage': 'replicate', 'component': 'bay'}})


def codes(report):
    return {issue['code'] for issue in report['director_gate']['issues']}


def test_plan_requires_component_observations_and_scope(job):
    job['director']['stage'] = 'plan'
    assert inspect_quality(job)['director_gate']['ready']
    del job['director']['components']['street']['brief']['unknowns']
    report = inspect_quality(job)
    assert not report['director_gate']['ready']
    assert codes(report) == {'missing_component_reference_analysis'}
    assert report['director_gate']['issues'][0]['observed'] == ['unknowns']


@pytest.mark.parametrize('view', ['neutral_detail', 'intended_detail', 'profile', 'construction'])
def test_representative_rejects_missing_diagnostic_view(job, view):
    del job['director']['components']['bay']['representative']['review']['views'][view]
    report = replication(job)
    assert not report['director_gate']['ready']
    assert report['director_gate']['replication_clearance'] == {}
    assert codes(report) == {'missing_' + view}


def test_representative_rejects_invalid_and_reused_captures(job, tmp_path):
    views = job['director']['components']['bay']['representative']['review']['views']
    views['profile'] = views['intended_detail']
    (tmp_path / views['construction']['path']).write_bytes(b'not a PNG')
    findings = replication(job)['director_gate']['issues']
    assert {row['observed'] for row in findings} == {'profile', 'construction'}


def test_delivery_rejects_premature_and_stale_replication(job):
    assert 'premature_or_unverified_replication' in codes(inspect_quality(job))
    bay = job['director']['components']['bay']
    bay['replication_clearance'] = replication(job)['director_gate']['replication_clearance']['bay']
    report = inspect_quality(job)
    assert report['director_gate']['ready']
    assert report['acceptance'] == 'owner-review-required'
    assert validate('quality-contract', job['contract'])['valid']
    assert validate('quality-inspection', report)['valid']
    bay['representative']['review']['review_id'] = 'new-review'
    assert 'premature_or_unverified_replication' in codes(inspect_quality(job))


def test_delivery_separates_visual_technical_runtime_and_claim_failures(job):
    bay = job['director']['components']['bay']
    bay['replication_clearance'] = replication(job)['director_gate']['replication_clearance']['bay']
    job['director']['claim'] = 'owner-review-ready'
    job['director']['resource_blockers'] = {'runtime': 'Guard blocked the runtime.'}
    del job['evidence']
    bay['final_review']['verdict'] = 'rejected'
    del bay['final_review']['material_observation']
    report = inspect_quality(job)
    assert report['acceptance'] == 'unresolved'
    dispositions = {row['code']: row['disposition'] for row in report['director_gate']['issues']}
    assert dispositions == {'asset_visually_rejected': 'visual-deficiency',
                            'missing_material_observation': 'evidence-missing',
                            'missing_runtime_evidence': 'resource-blocked',
                            'unsupported_production_claim': 'technical-failure'}
    job['artifacts']['bay']['representation'] = 'prototype'
    assert 'unapproved_primitive_substitution' in codes(inspect_quality(job))


def test_delivery_requires_target_renderer_and_current_export(job):
    records = job['director']['components']
    records['bay']['replication_clearance'] = replication(job)['director_gate']['replication_clearance']['bay']
    records['street']['final_review']['views']['intended_detail']['renderer'] = 'blender'
    job['artifacts']['bay']['source'] = 'd'*64
    assert codes(inspect_quality(job)) == {'stale_asset_review', 'invalid_or_reused_capture'}


def test_existing_repair_retains_unaffected_director_review(job, tmp_path):
    records = job['director']['components']
    records['bay']['replication_clearance'] = replication(job)['director_gate']['replication_clearance']['bay']
    original, replacement = job['artifacts'], {'representation': 'authored', 'source': 'd'*64}
    replacement_hash = inspect_quality({**job, 'artifacts': {**original, 'bay': replacement}})['artifact_sha256']['bay']
    original['bay']['representation'] = 'prototype'
    updated = {**records['bay'], 'final_review': review(tmp_path, 'repaired', replacement_hash)}
    request = {**job, 'components': [{'id': 'bay'}, {'id': 'street'}],
               'replacement': {'bay': replacement}, 'replacement_director_components': {'bay': updated}}
    report = repair(request)
    assert report['status'] == 'repaired'
    assert report['kept'] == ['street']
    assert report['inspection']['director_gate']['ready']


def test_cli_fails_closed_when_production_gate_blocks(job, monkeypatch, tmp_path):
    path = tmp_path / 'inspect.json'
    path.write_text(json.dumps({'spec': job}))
    monkeypatch.setattr('sys.argv', ['foundry', 'intel.inspect', '--args', '@' + str(path), '--require-production-gate'])
    assert run_op() == 2
    job['director']['stage'] = 'plan'
    path.write_text(json.dumps({'spec': job}))
    assert run_op() == 0
