"""Offline fidelity contracts, calibration and false-positive protection."""
import base64
import io
from copy import deepcopy

import numpy as np
from PIL import Image
import pytest

from foundry.modeling.examples import run_example
from foundry.modeling.registry import OpError
from foundry.production import fidelity, fidelity_projection
from foundry.production.fidelity_examples import EXAMPLES, PART
from foundry.production.fidelity_geometry import construct
from foundry.production.fidelity_material import layer_surface, surfaces
from foundry.production.fidelity_native import native_preflight
from foundry.production.native_packages import geometry
from foundry.production.textures import raster


@pytest.mark.parametrize('name', EXAMPLES)
def test_each_operation_example_is_executable(name):
    result=run_example(name)
    assert result['ok'],result.get('error')


def test_variable_edge_roll_recess_projection_and_lod():
    part={**PART,'corner_rolls_m':[.004,.006,.005,.007]}
    high=construct(part)
    assert {'variable-edge-radius','through-opening'}<=set(high['features'])
    assert geometry(high['mesh'])['open_edges']==0
    p=fidelity_projection.project({'mesh':high['mesh'],'size':32})
    coverage=raster(p['maps']['coverage'])[0]
    assert not coverage[16,16,0] and .40<p['coverage']<.75
    normals=2*raster(p['maps']['normal'])[0]-1
    assert np.allclose(np.linalg.norm(normals,axis=2),1,atol=2e-7)
    assert sum(row['pixels'] for row in p['regions'].values())==int(coverage.sum())
    assert 0<p['texel_density']['texels_per_m']<1000
    low=fidelity_projection.lods({'part':part,'segments':[6,4,2]})['levels']
    assert low[2]['triangles']<low[1]['triangles']<low[0]['triangles']
    assert min(x['silhouette_iou'] for x in low)>.975
    solid=construct({**part,'opening':'recess','recess_m':.024})
    g=fidelity_projection.project({'mesh':solid['mesh'],'size':32,'bounds_m':p['bounds_m']})
    assert raster(g['maps']['coverage'])[0][16,16,0]
    assert g['depth_range_m'][1]-g['depth_range_m'][0]==pytest.approx(.024)
    with pytest.raises(OpError,match='opening clips'):
        construct({**part,'offset_m':[.2,0]})


@pytest.mark.parametrize('kind,feature',[('socket_screw','recessed-drive'),('hex_bolt','hex-head'),
    ('washer','washer-land'),('gasket','compressible-gasket-profile'),('barrel','hinge-barrel'),
    ('flange','attachment-shoulder'),('threaded_fitting','helical-thread')])
def test_closed_machine_profiles(kind,feature):
    part=construct({'id':'stock','kind':kind,'size_m':[.16,.08],'segments':24,'roll_m':.003,'bore_m':.04,
        'pitch_m':.012,'thread_height_m':.003,'regions':{tag:'steel' for tag in ('roll','body','seat','bore','substrate')}})
    assert geometry(part['mesh'])['open_edges']==0 and feature in part['features']
    assert part['dimensions_m'][2]==pytest.approx(.08)


def test_attributed_subdivision_preserves_fixed_landmark_and_regions():
    cube=[[-1,-1,-1],[1,-1,-1],[1,1,-1],[-1,1,-1],[-1,-1,1],[1,-1,1],[1,1,1],[-1,1,1]]
    quads=[[0,3,2,1],[4,5,6,7],[0,1,5,4],[1,2,6,5],[2,3,7,6],[3,0,4,7]]
    result=construct({'id':'cage','kind':'subdivision','positions':cube,'quads':quads,'creases':[[4,5,4]],
        'fixed_vertices':[0],'landmarks':{'datum':0},'face_regions':['body']*5+['trim'],
        'regions':{'body':'body','trim':'rim'},'levels':2})
    assert result['landmarks']['datum']==cube[0] and result['triangles']==192
    assert set(result['mesh']['material_slots'])=={'body','rim'}


def test_layer_png_order_and_inspection_measurement_protection():
    run=run_example('fidelity.inspect')
    env=run['env']
    baked=env['maps']['surfaces'][0]
    original=baked['region']
    spec=deepcopy(EXAMPLES['fidelity.surfaces']['args']['spec']['jobs'][0])
    spec['region']=original
    assert layer_surface({**spec,'previous':baked})==baked
    spec['layers'][0]['roughness']=.15
    revised=layer_surface({**spec,'previous':baked})
    def read(role):
        uri=baked['textures']['coat_'+role]['uri']
        with Image.open(io.BytesIO(base64.b64decode(uri.split(',')[1]))) as im:
            return np.asarray(im.convert('RGB'),dtype=float)
    orm=read('orm')
    assert revised['textures']['coat_orm']['sha256']!=baked['textures']['coat_orm']['sha256']
    assert np.all(orm[:,:,0]==255) and np.all(orm[:,:,2]==0) and np.ptp(orm[:,:,1])>0
    assert np.ptp(read('normal')[:,:,0])>0
    inspection=fidelity.inspect({'plan':env['plan'],'build':env['build'],'measurements':[
        {'component':'frame','kind':'dimensions','dimensions_m':[9,9,9],'tolerance_m':.001,'basis':'false calibration fixture'}]})
    assert inspection['status']=='blocked' and inspection['artistic']['status']=='pending'
    mesh=env['build']['asset']['package']['meshes'][0]
    target=fidelity_projection.project({'mesh':mesh,'size':16})
    silhouette={'component':'frame','kind':'silhouette','basis':'same-coordinate regression witness',
                'bounds_m':target['bounds_m'],'mask':target['maps']['coverage'],'min_iou':.99}
    assert fidelity.inspect({'plan':env['plan'],'build':env['build'],'measurements':[silhouette]})['measurements'][0]['measured_iou']==1


def test_native_dependencies_do_not_unlock_acceptance():
    run=run_example('fidelity.native_preflight')
    native=run['outputs']['result']
    assert native['components'][0]['dimensions_native']==pytest.approx([34,42,5.5])
    assert native['status']=='configured-offline' and native['maturity']=='L1'
    unity=native_preflight({'build':run['env']['build'],'engine':'unity','editor_version':'6000.0.25f1','packages':[]})
    assert unity['status']=='blocked' and unity['maturity']=='L1'
    assert any('packing' in gap for gap in unity['bindings'][0]['unsupported'])
