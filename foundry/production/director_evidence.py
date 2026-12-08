"""Production Director evidence, evaluated by the existing intelligence inspector."""
from __future__ import annotations

from .director_execution import VERSION, inspect_execution, normalize
from .intelligence_common import digest, hash_value, key, mapping, require, rows, word
from .native_quality import evidence_content
from .png_contract import png_content


BRIEF_FIELDS = (
    'reference_observation', 'silhouette', 'primary_volumes', 'secondary_forms',
    'construction_details', 'material_regions', 'surface_character', 'spatial_relationships',
    'viewing_distance', 'functional_needs', 'unknowns', 'method_and_reason',
)
DETAIL_VIEWS = ('neutral_detail', 'intended_detail')
HERO_VIEWS = (*DETAIL_VIEWS, 'profile', 'construction')


def director_contract(raw, pillars):
    config = mapping(raw, 'director production contract')
    version = config.get('version')
    require(version in (2, VERSION), 'select Production Director version 2 or 2.1')
    requirements = [req for pillar in pillars.values() for req in pillar['requirements']]
    required_components = {req['component'] for req in requirements}
    components = {}
    for value in rows(config.get('components'), 'director components', 96):
        row = mapping(value, 'director component')
        name = key(row.get('id'), 'director component ID')
        role = row.get('role')
        require(name not in components and role in ('hero', 'supporting', 'scene'),
                'director components need unique IDs and an explicit visual role')
        repeated = row.get('repeated', False)
        require(type(repeated) is bool and not (repeated and role == 'scene'),
                'only component families can require repeated construction')
        exemption = row.get('material_exemption')
        components[name] = {'role': role, 'repeated': repeated,
                            'material_exemption': word(exemption, 'material exemption') if exemption is not None else None}
    require(components and components.keys() == required_components,
            'director coverage must include every component named in the quality contract')
    has_scene = any(row['role'] == 'scene' for row in components.values())
    runtime = config.get('runtime')
    runtime_exemption = config.get('runtime_exemption')
    require((runtime is None) != (runtime_exemption is None), 'declare a runtime check or give a scoped exemption')
    target = config.get('target_renderer')
    if target is not None or has_scene:
        target = key(target, 'target renderer')
    if runtime is None:
        runtime_exemption = word(runtime_exemption, 'runtime exemption')
    else:
        runtime = key(runtime, 'director runtime requirement')
        required = next((r for r in requirements if r['id'] == runtime), None)
        require(required and any(c['kind'] == 'runtime' and c['params']['scope'] != 'engine-editor'
                                 for c in required['checks']), 'director runtime needs a live playtest requirement')
    result = {'version': version, 'components': components, 'target_renderer': target,
              'runtime': runtime, 'runtime_exemption': runtime_exemption}
    if version == VERSION:
        result['excluded_scales'] = normalize(config, components, requirements)
        require(not any(c['scale'] == 'scene' for c in components.values()) or target,
                'scene-scale review requires a target renderer')
        if runtime is not None:
            mode = config.get('runtime_mode')
            require(mode in ('route', 'interaction'), 'classify native playtest as route or interaction')
            require(any(c['kind'] == 'runtime' and c['params']['scope'] != 'engine-editor' and
                        (mode != 'route' or c['params'].get('route')) for c in required['checks']),
                    'route playtests require ordered authored checkpoints')
            result['runtime_mode'] = mode
    return result


def review_capture(root, value, renderer=None):
    capture = mapping(value, 'production capture')
    word(capture.get('observation'), 'view observation')
    key(capture.get('camera'), 'capture camera')
    actual = key(capture.get('renderer'), 'capture renderer')
    require(renderer is None or renderer == actual, 'intended scene view must use the declared renderer')
    png_content(evidence_content(root, capture, 16 * 1024**2))
    return capture['sha256']


def inspect_director(contract, raw, artifacts, hashes, base_deficiencies, root, evaluate):
    config = contract['director']
    strict = config['version'] == VERSION
    data = mapping(raw, 'director evidence')
    stage = data.get('stage', 'delivery')
    require(stage in ('plan', 'replicate', 'delivery'), 'director stage must be plan, replicate or delivery')
    require(data.get('claim') in (None, 'owner-review-ready'), 'director claim must request owner review')
    components = config['components']
    target = data.get('component')
    require(target in components and components[target]['repeated'] if stage == 'replicate' else target is None,
            'replication needs a declared repeated component')
    evidence = mapping(data.get('components', {}), 'director component evidence')
    require(evidence.keys() <= components.keys(), 'director evidence includes an undeclared component')
    blockers = mapping(data.get('resource_blockers', {}), 'director resource blockers')
    require(blockers.keys() <= {*components, 'runtime'}, 'resource blocker has an unknown scope')
    blockers = {name: word(reason, 'recorded resource blocker') for name, reason in blockers.items()}
    issues = []
    replication = {}

    def issue(name, check, code, channel, status='pending', observed=None):
        pillar = {'technical': 'geometry', 'artistic': 'geometry', 'functional': 'gameplay'}[channel]
        if check == 'material_review':
            pillar = 'materials'
        blocker = blockers.get('runtime' if check == 'director_runtime' else name) if channel != 'technical' else None
        failures = {'technical': 'technical-failure', 'artistic': 'visual-deficiency', 'functional': 'functional-failure'}
        state = 'evidence-missing' if status == 'pending' else failures[channel]
        row = {'requirement': 'director-' + check, 'component': name, 'pillar': pillar, 'channel': channel,
               'check': check, 'code': code, 'status': status,
               'disposition': 'resource-blocked' if status == 'pending' and blocker else state}
        if observed is not None:
            row['observed'] = observed
        if row['disposition'] == 'resource-blocked':
            row['blocker'] = blocker
        issues.append(row)

    def verify_views(name, review, *, revision, views, renderer=None):
        if not isinstance(review, dict) or not review:
            issue(name, 'asset_review', 'missing_asset_review', 'artistic')
            return False
        if review.get('artifact_sha256') != revision or not revision:
            issue(name, 'asset_review', 'stale_asset_review', 'technical', 'fail')
            return False
        prior = len(issues)
        verdict = review.get('verdict')
        reviewer = review.get('review_id')
        review_id = evaluate(key, reviewer, 'visual review ID')
        if verdict == 'rejected' and isinstance(review_id, str):
            issue(name, 'asset_review', 'asset_visually_rejected', 'artistic', 'fail')
        elif verdict != 'approved' or not isinstance(review_id, str):
            issue(name, 'asset_review', 'missing_attributed_visual_approval', 'artistic')
        capture_rows = mapping(review.get('views', {}), 'production review views')
        seen = set()
        for view in views:
            check = 'material_review' if view in DETAIL_VIEWS and not components[name]['material_exemption'] else 'asset_review'
            if view not in capture_rows:
                issue(name, check, 'missing_' + view, 'artistic')
                continue
            capture = evaluate(review_capture, root, capture_rows[view], renderer if view == 'intended_detail' else None)
            if not isinstance(capture, str) or capture in seen:
                issue(name, check, 'invalid_or_reused_capture', 'technical', 'fail', view)
            else:
                seen.add(capture)
        material = review.get('material_observation')
        if not components[name]['material_exemption'] and (not isinstance(material, str) or not material.strip()):
            issue(name, 'material_review', 'missing_material_observation', 'artistic')
        return len(issues) == prior

    for name, component in components.items():
        row = mapping(evidence.get(name, {}), 'director component record')
        brief = mapping(row.get('brief', {}), 'component feature brief')
        missing = [field for field in BRIEF_FIELDS if not isinstance(brief.get(field), str) or not brief[field].strip()]
        if missing:
            issue(name, 'feature_brief', 'missing_component_reference_analysis', 'technical', observed=missing)
        if strict or stage == 'plan' or (stage == 'replicate' and name != target):
            continue
        views = HERO_VIEWS if component['role'] == 'hero' else DETAIL_VIEWS
        if component['repeated']:
            sample = mapping(row.get('representative', {}), 'representative component')
            revision = evaluate(hash_value, sample.get('source_sha256'), 'representative production source hash')
            if not isinstance(revision, str):
                issue(name, 'replication', 'missing_or_invalid_representative', 'artistic')
            elif verify_views(name, sample.get('review'), revision=revision, views=views):
                replication[name] = digest({'contract': contract['sha256'], 'component': name, 'brief': brief,
                                            'representative': sample})
            if stage == 'delivery' and (name not in replication or row.get('replication_clearance') != replication[name]):
                issue(name, 'replication', 'premature_or_unverified_replication', 'technical', 'fail')
        if stage == 'delivery':
            representation = mapping(artifacts.get(name, {}), 'production artifact').get('representation')
            if representation not in ('authored', 'licensed'):
                issue(name, 'representation', 'unapproved_primitive_substitution' if representation else 'missing_representation_class',
                      'technical', 'fail' if representation else 'pending')
            renderer = config['target_renderer'] if component['role'] == 'scene' else None
            verify_views(name, row.get('final_review'), revision=hashes.get(name), views=views, renderer=renderer)
    execution = None
    if strict:
        execution, replication = inspect_execution(contract, data, artifacts, hashes, root, stage, target,
                                                     issue, evaluate, verify_views, review_capture)
    runtime = config['runtime']
    if stage == 'delivery' and runtime is not None:
        for finding in base_deficiencies:
            if finding['requirement'] == runtime and finding['check'] == 'runtime':
                issue(finding['component'], 'director_runtime', finding['code'], 'functional', finding['status'])
    if data.get('claim') == 'owner-review-ready' and (stage != 'delivery' or issues or base_deficiencies):
        issue(contract['id'], 'delivery_claim', 'unsupported_production_claim', 'technical', 'fail')
    ready = not issues and (stage != 'delivery' or not base_deficiencies)
    return {'version': config['version'], 'stage': stage, 'ready': ready, 'disposition': 'accepted-within-tested-scope' if ready else 'unresolved',
            'replication_clearance': replication if ready and stage == 'replicate' else {},
            'runtime_exemption': config['runtime_exemption'],
            'material_exemptions': {name: row['material_exemption'] for name, row in components.items() if row['material_exemption']},
            **({'execution': execution} if strict and ready else {}),
            'issues': issues}
