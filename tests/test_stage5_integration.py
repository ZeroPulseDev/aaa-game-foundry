"""Verify two independent parameter sets through one recipe and publish real artifacts."""
import json
from copy import deepcopy
from pathlib import Path

from PIL import Image
import pytest

from foundry.agent.discovery import recipe_validate
from foundry.modeling.recipe import load, run
from foundry.production import asset_delivery
from foundry.production.gltf import validate_doc
from foundry.production.schemas import validate

ROOT=Path(__file__).resolve().parents[1]
RECIPE=ROOT/'foundry/production/recipes/asset_fidelity.json'


def job(name):
    return load(ROOT/f'examples/stage5-fidelity/{name}.json')


@pytest.mark.parametrize('name,feature',[('union','helical-thread'),('louver','variable-edge-radius')])
def test_same_recipe_builds_distinct_hardware_and_textures(name,feature,monkeypatch,tmp_path):
    monkeypatch.setattr(asset_delivery,'ROOT',tmp_path)
    monkeypatch.setattr(asset_delivery,'FIDELITY_DELIVERY',tmp_path/'fidelity-assets')
    rec=load(RECIPE)
    assert recipe_validate(rec)['valid']
    spec=job(name)
    for part in spec['parts']:
        assert validate('fidelity-part-request',part['geometry'])['valid']
    for surface in spec['surface_jobs']:
        assert validate('fidelity-surface-job',surface)['valid']
    result=run(rec,{**spec,'write':name=='louver'})
    assert result['ok'],result.get('error')
    out=result['outputs']
    env=result['env']
    assert out['status']=='constructed-offline' and out['interaction']['status']=='offline-pass'
    assert any(r['feature']==feature and r['status']=='verified-offline' for r in out['inspection']['geometry'])
    assert out['inspection']['artistic']['status']=='pending'
    for key,schema in [('profile','asset-fidelity-profile'),('plan','asset-fidelity-plan'),('build','asset-fidelity-build'),
                       ('inspection','asset-fidelity-inspection')]:
        assert validate(schema,env[key])['valid']
    asset=env['build']['asset']
    assert validate('constructed-asset',asset)['valid']
    periods=asset['package']['evidence']['material_periods_m'][spec['parts'][0]['id']]
    assert len(set(periods.values()))>1
    if name=='louver':
        path=tmp_path/out['delivery']['path']
        doc=json.loads((path/'asset.gltf').read_text())
        report=validate_doc(doc)
        assert report['valid'] and report['stats']['images_checked']==9
        with Image.open(path/'review.png') as preview:
            assert preview.size==(840,620)


def test_unavailable_route_and_local_rebuild_preserve_hashes():
    recipe=load(RECIPE)
    job_data=job('louver')
    original=run(recipe,job_data)
    assets=original['env']['build']['asset']
    revisions=deepcopy(job_data)
    blade=next(p for p in revisions['parts'] if p['id']=='vane_1')
    blade['geometry']['roll_m']=.0039
    prior={s['region']['id']:s for s in original['env']['surfaces']['surfaces']}
    revised=run(recipe,{**revisions,'cache':assets['cache'],'previous_surfaces':prior})
    assert revised['ok'],revised.get('error')
    assert [row['component'] for row in revised['outputs']['parts'] if row['status']=='built']==['vane_1']
    assert set(revised['env']['surfaces']['reused'])==set(prior)
    alternate=deepcopy(job_data)
    alternate['brief_components'][0]['methods']=['blender_mesh']
    blocked=run(recipe,alternate)
    assert not blocked['ok']
    assert blocked['env']['build']['asset'] is None and blocked['env']['inspection']['status']=='blocked'
