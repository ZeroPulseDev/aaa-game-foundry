"""V2.1 execution fixtures use existing inspector receipts and no engine process."""
from datetime import datetime, timezone
import hashlib
import json

from PIL import Image
import pytest

from foundry.production import director_execution
from foundry.production.director_evidence import BRIEF_FIELDS
from foundry.production.intelligence_quality import inspect_quality, quality_contract
from foundry.production.schemas import validate


def at(minute):
    return f'2026-01-01T00:{minute:02}:00Z'


def fixture_file(root, name, contents):
    path = root / name
    path.write_bytes(contents.encode() if isinstance(contents, str) else contents)
    return {'path': name, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}


@pytest.fixture
def run(tmp_path, monkeypatch):
    clock = [0]
    monkeypatch.setattr(director_execution, 'now', lambda: datetime(2026, 1, 1, 0, clock[0], tzinfo=timezone.utc))

    def revision(name, start, end):
        return {'source': fixture_file(tmp_path, name, name), 'started_at': at(start), 'finished_at': at(end)}

    serial = 0

    def view(minute, renderer='blender'):
        nonlocal serial
        serial += 1
        path = tmp_path / 'image.png'
        Image.new('RGB', (2, 2), (serial, 48, 32)).save(path)
        contents = path.read_bytes()
        ptr = fixture_file(tmp_path, hashlib.sha256(contents).hexdigest() + '.png', contents)
        return {**ptr, 'captured_at': at(minute), 'renderer': renderer, 'camera': 'locked',
                'pose_sha256': 'a'*64, 'focal_length_mm': 35, 'exposure_ev': 0,
                'observation': 'Inspected the model in the attributed view.'}

    def review(asset_hash, minute, views, renderer='blender'):
        return {'artifact_sha256': asset_hash, 'reviewed_at': at(minute+1), 'review_id': 'fixture',
                'verdict': 'approved', 'material_observation': 'Observed specular response.',
                'views': {name: view(minute, renderer) for name in views}}

    subjects = ('frame', 'bay', 'segment', 'street')
    components = [{'id': name, 'role': 'scene' if name == 'street' else 'hero' if name == 'bay' else 'supporting',
                   'scale': scale, 'includes': [subjects[i-1]] if i else [],
                   'material_exemption': 'This fixture isolates review execution.'}
                  for i,(name,scale) in enumerate(zip(subjects, director_execution.SCALES))]
    components[1].update(repeated=True, family='segment')
    components[3]['features'] = {'street': True}
    requirements = [
        {'id': name, 'component': name, 'pillar': 'geometry', 'statement': f'Review {name}',
         'checks': [{'kind': 'substitution'}]}
        for name in subjects
    ] + [{'id': 'walk', 'component': 'street', 'pillar': 'gameplay', 'statement': 'Reach the far gate.',
          'checks': [{'kind': 'runtime', 'params': {'route': ['entrance', 'turn', 'exit']}}]}]
    contract = quality_contract({
        'id': 'street', 'applicable': ['geometry', 'gameplay'], 'requirements': requirements,
        'director': {'version': '2.1', 'runtime': 'walk', 'runtime_mode': 'route',
                     'target_renderer': 'unreal-5', 'components': components},
    })
    records = {name: {'brief': {field: f'Observed {field} on {name}.' for field in BRIEF_FIELDS}} for name in subjects}
    request = {'contract': contract, 'evidence_root': str(tmp_path)}
    plan = inspect_quality({**request, 'director': {'stage': 'plan', 'components': records}})
    assert plan['director_gate']['ready']
    specimen = revision('representative.blend', 1, 2)
    asset_views = ('neutral_detail', 'intended_detail', 'profile', 'construction')
    records['bay']['representative'] = {'revision': specimen, 'review': review(specimen['source']['sha256'], 3, asset_views)}
    segment = revision('representative-segment.blend', 2, 5)
    records['bay']['family_review'] = {
        'subject': 'segment', 'revision': segment, 'review': review(segment['source']['sha256'], 5, asset_views[:2]),
        'variants': [{'id': name, 'revision': revision(name + '.blend', 2, 3),
                      'differences': {'structure': reason}, 'view': view(4)}
                     for name, reason in [('stall', 'Deep open service bay.'), ('vault', 'Closed timber upper story.')]],
    }
    clock[0] = 7
    director = {'stage': 'replicate', 'component': 'bay', 'components': records, 'plan': plan}
    clearance = inspect_quality({**request, 'director': director})
    assert clearance['director_gate']['ready']
    artifacts = {}
    for i, name in enumerate(subjects):
        built = revision(name + '.blend', 8+i, 9+i)
        final = view(13, 'unreal-5' if name == 'street' else 'blender')
        built['final_render'] = {k: final[k] for k in ('path','sha256')}
        artifacts[name] = {'representation': 'authored', 'revision': built}
        views = asset_views if name == 'bay' else asset_views[:2] + (('practical_detail',) if name == 'street' else ())
        asset_review = review('temporary', 13, views, final['renderer'])
        asset_review['views']['intended_detail'] = final
        records[name]['final_review'] = asset_review

    director = {'stage': 'delivery', 'plan': plan, 'components': records, 'clearances': {'bay': clearance}}
    spec = {**request, 'artifacts': artifacts, 'director': director}
    clock[0] = 16
    hashes = inspect_quality(spec)['artifact_sha256']
    for name in subjects:
        records[name]['final_review']['artifact_sha256'] = hashes[name]
    records['street']['final_review']['features'] = {'street': {'status': 'present', 'observation': 'Street passes the threshold.'}}
    runtime = {'component': 'street', 'requirement': 'walk', 'artifact_sha256': hashes['street'],
               'status': 'pass', 'scope': 'runtime-playtest', 'executed': True,
               'build': artifacts['street']['revision']['source'],
               'executed_at': at(15), 'verification': 'authored-route', 'completed': True,
               'checkpoints': ['entrance', 'turn', 'exit']}
    spec['evidence'] = {'walk': {'functional': {**runtime, **fixture_file(tmp_path, 'runtime.json', json.dumps(runtime))}}}
    return spec, runtime, view, clock


def test_v21_inspector_ready_only_with_all_scales_and_live_route(run):
    spec, _, _, _ = run
    result = inspect_quality(spec)
    assert result['director_gate']['ready'], result['deficiencies']
    assert result['acceptance'] == 'owner-review-required'
    assert validate('quality-contract', spec['contract'])['valid']
    assert validate('quality-inspection', result)['valid']


def test_late_replayed_plan_and_premature_replication_block(run):
    spec, _, _, clock = run
    records = spec['director']['components']
    planning = {name: {'brief': row['brief']} for name, row in records.items()}
    late = inspect_quality({'contract': spec['contract'], 'director': {'stage': 'plan', 'components': planning}})
    clock[0] = 18
    spec['director']['plan'] = late
    assert not inspect_quality(spec)['director_gate']['ready']


@pytest.mark.parametrize('case', ['one-variant','cosmetic-variant','duplicate-variant','early-replication',
                                  'missing-scale','reused-scale','moving-camera','new-render','new-source',
                                  'omitted-feature','overwritten-history','revised-child'])
def test_v21_blocks_incomplete_or_stale_execution(run, tmp_path, case):
    spec, _, view, _ = run
    records = spec['director']['components']
    street = records['street']['final_review']
    if case == 'one-variant':
        records['bay']['family_review']['variants'].pop()
    if case == 'cosmetic-variant':
        records['bay']['family_review']['variants'][0]['differences'] = {'color': 'Blue'}
    if case == 'duplicate-variant':
        records['bay']['family_review']['variants'][0]['revision'] = records['bay']['family_review']['variants'][1]['revision']
    if case == 'early-replication':
        spec['artifacts']['bay']['revision']['started_at'] = at(6)
    if case == 'missing-scale':
        records['segment'].pop('final_review')
    if case == 'reused-scale':
        records['segment']['final_review']['views']['neutral_detail'] = records['frame']['final_review']['views']['neutral_detail']
    if case == 'moving-camera':
        street['views']['practical_detail']['focal_length_mm'] = 50
    if case == 'new-render':
        street['views']['intended_detail'] = view(15, 'unreal-5')
    if case == 'new-source':
        (tmp_path / 'street.blend').write_text('changed same path')
    if case == 'omitted-feature':
        street['features']['street'].update(status='omitted', impact='Blocks route readability.')
    if case == 'overwritten-history':
        prior = view(12, 'unreal-5')
        street['superseded_views'] = [{**prior, 'reason': 'Original response was too flat.'}]
        (tmp_path / prior['path']).write_text('replaced')
    if case == 'revised-child':
        spec['artifacts']['frame']['revision']['source'] = fixture_file(tmp_path, 'changed-frame.blend', 'new execution')
    spec['director']['claim'] = 'owner-review-ready'
    result = inspect_quality(spec)
    assert result['acceptance'] == 'unresolved'
    assert 'unsupported_production_claim' in {d['code'] for d in result['deficiencies']}
    if case == 'revised-child':
        assert result['artifact_sha256']['street'] != spec['evidence']['walk']['functional']['artifact_sha256']


@pytest.mark.parametrize('checkpoints,verification,scope', [
    (['entrance'], 'smoke', 'runtime-playtest'),
    (['exit', 'entrance', 'turn'], 'authored-route', 'runtime-playtest'),
    (['entrance', 'turn', 'exit'], 'authored-route', 'offline-reference-simulation'),
])
def test_route_cannot_be_replaced_by_smoke_offline_or_wrong_order(run, tmp_path, checkpoints, verification, scope):
    spec, runtime, _, _ = run
    runtime.update(checkpoints=checkpoints, verification=verification, scope=scope)
    spec['evidence']['walk']['functional'].update(fixture_file(tmp_path, 'smoke.json', json.dumps(runtime)))
    assert not inspect_quality(spec)['director_gate']['ready']


def test_superseded_capture_is_retained_and_build_is_bound(run, tmp_path):
    spec, runtime, view, _ = run
    final = spec['director']['components']['street']['final_review']
    final['superseded_views'] = [{**view(12, 'unreal-5'), 'reason': 'Original transition was unclear.'}]
    assert inspect_quality(spec)['director_gate']['ready']
    runtime['build'] = fixture_file(tmp_path, 'other.map', 'other build')
    spec['evidence']['walk']['functional'].update(fixture_file(tmp_path, 'changed-build.json', json.dumps(runtime)))
    assert not inspect_quality(spec)['director_gate']['ready']


def test_cannot_issue_replication_clearance_for_submitted_release(run):
    spec, _, _, _ = run
    spec['director'].update(stage='replicate', component='bay')
    gate = inspect_quality(spec)['director_gate']
    assert not gate['ready']
    assert {item['code'] for item in gate['issues']} == {'late_replication_inspection'}
