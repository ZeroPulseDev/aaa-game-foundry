"""Execution bindings for V2.1 of the existing Director evidence gate."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
from pathlib import Path

from .intelligence_common import checked_receipt, digest, hash_value, key, mapping, require, rows, word
from .native_quality import scoped_path

VERSION = '2.1'
SCALES = ('component', 'asset', 'family', 'scene')


def normalize(config, components, requirements):
    exclusions = mapping(config.get('excluded_scales', {}), 'excluded review scales')
    scales = {row['id']: row.get('scale') for row in config['components']}
    present = set(scales.values())
    require(present <= set(SCALES), 'declare a review scale for each subject')
    require(set(exclusions) == set(SCALES) - present, 'justify each unused production scale')
    for source in config['components']:
        name = source['id']
        item = components[name]
        scale = source['scale']
        includes = [key(value, 'review dependency') for value in rows(source.get('includes', []), 'review dependencies', 32)]
        require(len(set(includes)) == len(includes) and all(
            child in scales and SCALES.index(scales[child]) < SCALES.index(scale) for child in includes),
            'assembled reviews can include only distinct subjects at lower scales')
        require(includes or not any(SCALES.index(other) < SCALES.index(scale) for other in present),
                'link assembled review scopes to their applicable lower-scale dependencies')
        require(item['role'] != 'scene' or scale == 'scene', 'scene roles require scene-scale review')
        family = source.get('family')
        exception = source.get('family_exemption')
        if item['repeated']:
            require((family is None) != (exception is None), 'repetition requires a family inspection or supporting-scope justification')
        require(family is None or item['repeated'] and scales.get(family) == 'family' and any(
            row['id'] == family and name in row.get('includes', []) for row in config['components']),
            'replication family must include the repeated subject')
        require(exception is None or item['repeated'] and item['role'] == 'supporting',
                'family exemptions apply only to repeated supporting assets')
        lookdev = source.get('lookdev', scale == 'scene')
        require(type(lookdev) is bool and (scale != 'scene' or lookdev), 'scene reviews require fixed-camera look development')
        known = {r['id'] for r in requirements if r['component'] == name}
        features = {**{r['id']: True for r in requirements if r['component'] == name and
                       (r.get('reference_claims') or r['artistic'])},
                    **mapping(source.get('features', {}), 'reference feature coverage')}
        require(features.keys() <= known and all(type(required) is bool for required in features.values()),
                'reference features must reference subject requirements and declare whether required')
        item.update(scale=scale, includes=includes, family=family,
                    family_exemption=word(exception, 'family exemption') if exception is not None else None,
                    lookdev=lookdev, features=features)
        own_graph = any(c['kind'] == 'material_graph' for r in requirements if r['component'] == name for c in r['checks'])
        require(own_graph or item['material_exemption'], 'declare material graph coverage or justify a scoped exemption')
    return {scale: word(reason, 'scale exclusion') for scale, reason in exclusions.items()}


def timestamp(value):
    require(isinstance(value, str) and value.endswith('Z'), 'execution timestamps must be UTC ISO-8601')
    return datetime.fromisoformat(value[:-1] + '+00:00')


def now():
    return datetime.now(timezone.utc)


def file_revision(root, item):
    item = mapping(item, 'file revision')
    expected = hash_value(item.get('sha256'), 'file revision digest')
    with scoped_path(root, item.get('path')).open('rb') as stream:
        actual = hashlib.file_digest(stream, 'sha256').hexdigest()
    require(actual == expected, 'current file does not match its recorded revision')
    return actual


def artifact_hashes(contract, artifacts):
    """A changed child invalidates current reviews and runtime receipts for enclosing scopes."""
    components = contract['director']['components']
    hashes = {}
    for name in sorted(components, key=lambda subject: SCALES.index(components[subject]['scale'])):
        if name in artifacts:
            hashes[name] = digest({'contract': contract['sha256'], 'id': name, 'artifact': artifacts[name],
                                   'includes': {child: hashes.get(child) for child in components[name]['includes']}})
    return hashes


def accepted_gate(raw, contract, stage, scope):
    evidence = checked_receipt(raw, 'quality-inspection')
    gate = evidence['director_gate']
    require(evidence['contract_sha256'] == contract['sha256'] and gate['version'] == VERSION
            and gate['stage'] == stage and gate['ready'] is True and gate['execution']['scope_sha256'] == scope,
            'prior inspector receipt is stale, unready, or belongs to another stage')
    return timestamp(gate['execution']['issued_at'])


def captured_review(root, review, *, finished, current, lookdev, features):
    reviewed = timestamp(review['reviewed_at'])
    require(finished <= reviewed <= current, 'review predates production or is in the future')
    observations = mapping(review.get('features', {}), 'reference feature observations')
    require(observations.keys() == features.keys(), 'review must address every declared reference feature')
    for feature, required in features.items():
        row = mapping(observations[feature], 'reference feature observation')
        word(row.get('observation'), 'feature observation')
        require(row.get('status') == 'present' or row.get('status') == 'omitted' and not required,
                f'required reference feature omitted or unverified: {feature}')
        if row['status'] == 'omitted':
            word(row.get('impact'), 'omission impact')
    frames = mapping(review['views'], 'capture views')
    for frame in frames.values():
        capture_time = timestamp(frame['captured_at'])
        require(finished <= capture_time <= reviewed, 'capture must follow the reviewed production revision')
        capture_path(frame)
    if lookdev:
        compare = [frames[name] for name in ('neutral_detail', 'practical_detail', 'intended_detail')]
        require(len({(r['renderer'], r['camera'], hash_value(r['pose_sha256'], 'camera pose'), r['focal_length_mm'], r['exposure_ev'])
                     for r in compare}) == 1, 'look development must preserve camera, focal length and exposure')
        require(all(type(r['focal_length_mm']) in (int, float) and 0 < r['focal_length_mm'] <= 2000
                    and type(r['exposure_ev']) in (int, float) and -40 <= r['exposure_ev'] <= 40 for r in compare),
                'invalid focal length or exposure evidence')
    active = {frame['sha256'] for frame in frames.values()}
    archived = set()
    for frame in rows(review.get('superseded_views', []), 'superseded visual evidence', 64):
        capture_path(frame)
        require(frame['sha256'] not in active | archived, 'superseded captures must be distinct from current and archived views')
        archived.add(frame['sha256'])
        file_revision(root, frame)
        word(frame.get('reason'), 'superseded capture reason')
        require(timestamp(frame['captured_at']) <= reviewed, 'superseded capture is newer than the review')
    return reviewed


def capture_path(frame):
    digest_value = hash_value(frame.get('sha256'), 'render digest')
    require(Path(frame['path']).name == digest_value + '.png', 'store captures under their content hash')


def production_interval(root, revision, earliest, current):
    source = file_revision(root, revision['source'])
    for output in rows(revision.get('outputs', []), 'production outputs', 24):
        file_revision(root, output)
    start, finish = timestamp(revision['started_at']), timestamp(revision['finished_at'])
    require(earliest < start <= finish <= current, 'production must begin after its gate and have a valid time interval')
    return source, start, finish


def inspect_execution(contract, data, artifacts, hashes, root, stage, target, issues, evaluate, verify_views, review_capture):
    components = contract['director']['components']
    records = mapping(data.get('components', {}), 'production evidence')
    current = now()
    scope = digest({'contract': contract['sha256'], 'briefs': {
        name: records.get(name, {}).get('brief') for name in components}})
    plan = stage == 'plan'
    clearances = mapping(data.get('clearances', {}), 'replication receipts')
    require(clearances.keys() <= {n for n, c in components.items() if c['repeated']}, 'unknown replication receipt subject')
    if plan:
        require(not artifacts and all(set(r) <= {'brief'} for r in records.values()),
                'run the planning gate with briefs before attaching produced artifacts')
        return {'scope_sha256': scope, 'issued_at': current.isoformat().replace('+00:00', 'Z')}, {}

    def mark(name, code, detail):
        issues(name, 'execution', code, 'technical', 'fail', detail)

    planning = evaluate(accepted_gate, data.get('plan'), contract, 'plan', scope)
    if not isinstance(planning, datetime) or planning > current:
        mark(contract['id'], 'missing_or_stale_planning_receipt', 'Run the matching inspector plan before production.')
        return None, {}
    if stage == 'replicate' and (target in artifacts or 'final_review' in records.get(target, {})):
        mark(target, 'late_replication_inspection', 'Request clearance before submitting the replicated asset.')
        return None, {}

    def sample(name, specimen, family=False):
        from .material_graph import verify_material

        source, _, finish = production_interval(root, specimen['revision'], planning, current)
        review = specimen['review']
        reviewed = captured_review(root, review, finished=finish, current=current,
                                   lookdev=False, features=components[name]['features'])
        for requirement in contract['pillars']['materials']['requirements']:
            if requirement['component'] == name:
                for check in requirement['checks']:
                    if check['kind'] == 'material_graph':
                        require(verify_material(root, specimen, check['params'])['status'] == 'pass',
                                'representative material connections must be verified before replication')
        views = ('neutral_detail', 'intended_detail') if family or components[name]['role'] != 'hero' else (
            'neutral_detail', 'intended_detail', 'profile', 'construction')
        require(verify_views(name, review, revision=source, views=views), 'representative review is incomplete')
        return reviewed

    def family_review(name, row):
        family = components[name]['family']
        if family is None:
            return None
        segment = row['family_review']
        require(segment.get('subject') == family, 'replication needs the declared assembled family')
        reviewed = sample(family, segment, family=True)
        variants = rows(segment.get('variants'), 'reviewed contrasting samples', 12)
        members, ids = set(), set()
        images = {v['sha256'] for v in segment['review']['views'].values()}
        for variant in variants:
            source, _, finish = production_interval(root, variant['revision'], planning, current)
            identity = key(variant.get('id'), 'family sample ID')
            require(source not in members and identity not in ids and finish <= timestamp(segment['revision']['finished_at']),
                    'distinct family samples must exist before the assembled segment is finished')
            members.add(source)
            ids.add(identity)
            differences = mapping(variant.get('differences'), 'family contrast')
            require(set(differences) & {'silhouette', 'structure', 'layout', 'purpose', 'behavior'},
                    'contrast requires a substantive form, use or behavior difference')
            for observation in differences.values():
                word(observation, 'family contrast observation')
            view = variant['view']
            capture_path(view)
            require(finish <= timestamp(view['captured_at']) <= reviewed, 'family sample view falls outside its review window')
            image = review_capture(root, view)
            require(image not in images, 'family sample evidence must be independent')
            images.add(image)
        require(len(members) >= 2, 'inspect two meaningfully contrasting samples before broad replication')
        return reviewed

    replication = {}
    names = (target,) if stage == 'replicate' else tuple(components)
    contained = {child for component in components.values() for child in component['includes']}
    used = {}
    for name in names:
        component = components[name]
        row = records.get(name, {})

        def clearance():
            specimen = row['representative']
            reviewed = sample(name, specimen)
            family_time = family_review(name, row)
            reviewed = max(reviewed, family_time) if family_time else reviewed
            token = digest({'plan': data['plan']['sha256'], 'scope': scope, 'subject': name,
                            'representative': specimen, 'family_review': row.get('family_review')})
            return token, reviewed

        replica_at = None
        if component['repeated']:
            checked = evaluate(clearance)
            if not isinstance(checked, tuple):
                mark(name, 'invalid_representative_or_family_execution', checked.get('observed', checked.get('code')))
            else:
                token, reviewed = checked
                if stage == 'replicate':
                    replication[name] = token
                else:
                    def clearance_time():
                        saved = clearances[name]
                        when = accepted_gate(saved, contract, 'replicate', scope)
                        require(saved['director_gate']['replication_clearance'].get(name) == token and reviewed <= when <= current,
                                'replication clearance must match the reviewed sample and family')
                        return when

                    replica_at = evaluate(clearance_time)
                    if not isinstance(replica_at, datetime):
                        mark(name, 'stale_or_missing_replication_receipt', 'Use the matching inspector clearance before replication.')
                        replica_at = None
        if stage != 'delivery':
            continue

        def final():
            artifact = artifacts[name]
            revision = artifact['revision']
            if component['repeated']:
                require(replica_at is not None, 'replication needs a clearance issued before it begins')
            _, _, finish = production_interval(root, revision, replica_at or planning, current)
            require(artifact['representation'] in ('authored', 'licensed'), 'delivery needs authored or licensed representation')
            for child in component['includes']:
                require(child in hashes and timestamp(artifacts[child]['revision']['finished_at']) <= finish,
                        'assembly revision must include the latest declared dependency')
            review = row['final_review']
            views = ('neutral_detail', 'intended_detail')
            if component['role'] == 'hero':
                views += ('profile', 'construction')
            if component['lookdev']:
                views += ('practical_detail',)
            captured_review(root, review, finished=finish, current=current,
                            lookdev=component['lookdev'], features=component['features'])
            intended = review['views']['intended_detail']
            require(revision['final_render'] == {k: intended[k] for k in ('path', 'sha256')},
                    'delivery review must match the latest declared final render')
            renderer = contract['director']['target_renderer'] if component['scale'] == 'scene' or name not in contained else None
            require(verify_views(name, review, revision=hashes.get(name), views=views, renderer=renderer),
                    'delivery review is incomplete')
            fingerprints = {review['views'][view]['sha256'] for view in views}
            require(all(used.get(value, component['scale']) == component['scale'] for value in fingerprints),
                    'one capture cannot satisfy distinct production scales')
            used.update(dict.fromkeys(fingerprints, component['scale']))
            return True

        checked = evaluate(final)
        if checked is not True:
            mark(name, 'invalid_or_stale_delivery_execution', checked.get('observed', checked.get('code')))

    return {'scope_sha256': scope, 'issued_at': current.isoformat().replace('+00:00', 'Z')}, replication
