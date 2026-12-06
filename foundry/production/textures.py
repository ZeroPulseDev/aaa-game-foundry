"""Periodic texture synthesis, linear filtering and deterministic UV-space processing."""
from __future__ import annotations

import base64
import math

import numpy as np

from .gltf_character import png_rgba
from .graphics_common import LIST, OBJECT, array, graphics_op, identifier, integer, items, mapping, number, require
from .png_contract import PNG_URI

LIMIT = 256


def raster(tex):
    width, height = [integer(tex.get(k), k, 1, LIMIT) for k in ('width', 'height')]
    channels = integer(tex.get('channels'), 'channels', 1, 4)
    encoding = tex.get('encoding')
    require(encoding in ('srgb', 'linear', 'data') and (encoding != 'srgb' or channels >= 3), 'invalid raster encoding')
    data = array(tex.get('data'), 'pixels', (width*height*channels,)).reshape(height, width, channels)
    require(np.all((0 <= data) & (data <= 1)), 'all raster samples must be 0..1')
    return data, encoding


def pixels(data, encoding='data'):
    if data.ndim == 2:
        data = data[:, :, None]
    h, w, c = data.shape
    return {'schema': 'aaa-foundry/texture-raster/1', 'width': w, 'height': h, 'channels': c,
            'encoding': encoding, 'data': np.round(np.clip(data, 0, 1), 8).ravel().tolist()}


def transfer(data, to_linear):
    result = data.copy()
    rgb = result[..., :3]
    result[..., :3] = (np.where(rgb <= .04045, rgb/12.92, ((rgb+.055)/1.055)**2.4) if to_linear else
                       np.where(rgb <= .0031308, rgb*12.92, 1.055*rgb**(1/2.4)-.055))
    return result


def _noise(rng, u, v, cells):
    lut = rng.random((cells, cells))
    px, py = u*cells, v*cells
    x, y = px.astype(int), py.astype(int)
    sx, sy = px-x, py-y
    sx, sy = sx*sx*(3-2*sx), sy*sy*(3-2*sy)
    a = lut[y % cells, x % cells]*(1-sx)+lut[y % cells, (x+1) % cells]*sx
    b = lut[(y+1) % cells, x % cells]*(1-sx)+lut[(y+1) % cells, (x+1) % cells]*sx
    return a*(1-sy)+b*sy


def _cellular(rng, u, v, cells):
    centers = rng.random((cells, cells, 2))
    px, py = u*cells, v*cells
    x, y = px.astype(int), py.astype(int)
    first, second, tags = np.full_like(u, 5.), np.full_like(u, 5.), np.zeros_like(u)
    for dy in range(-2, 3):
        for dx in range(-2, 3):
            a, b = x+dx, y+dy
            c = centers[b % cells, a % cells]
            d = np.hypot(px-a-c[..., 0], py-b-c[..., 1])
            tags = np.where(d < first, (c[..., 0]+c[..., 1])*.5, tags)
            second = np.minimum(second, np.maximum(first, d))
            first = np.minimum(first, d)
    return first, second, tags


@graphics_op('material.texture_pattern', 'Synthesize seeded tileable value noise, fBm, Voronoi or periodic surface patterns.',
             {'spec': OBJECT}, '{raster,periodic,pattern,seed}', ['continuous periodic sampler', 'samples in [0,1]'])
def texture_pattern(spec):
    width, height = [integer(spec.get(k, 32), k, 2, LIMIT) for k in ('width', 'height')]
    seed = integer(spec.get('seed', 0), 'seed', 0, 2**32-1)
    cells = integer(spec.get('cells', 6), 'cells', 1, 64)
    octaves = integer(spec.get('octaves', 4), 'octaves', 1, 7)
    persistence = number(spec.get('persistence', .55), 'persistence', .05, .95)
    pattern = spec.get('pattern', 'fbm')
    require(pattern in ('noise', 'fbm', 'cellular', 'voronoi', 'weave', 'grain', 'scratches'), 'unknown texture pattern')
    y, x = np.indices((height, width), dtype=float)
    phase = array(spec.get('phase', [0, 0]), 'phase', (2,))
    u, v = (x/width+phase[0]) % 1, (y/height+phase[1]) % 1
    rng = np.random.default_rng(seed)
    if pattern in ('cellular', 'voronoi'):
        first, second, tags = _cellular(rng, u, v, cells)
        values = first if pattern == 'cellular' else tags*.65+np.clip((second-first)*4, 0, 1)*.35
    elif pattern in ('weave', 'grain', 'scratches'):
        base = _noise(rng, u, v, cells)
        if pattern == 'weave':
            a, b = np.cos(u*cells*2*np.pi), np.cos(v*cells*2*np.pi)
            values = .5+.23*a+.23*b*np.sign(np.cos((u+v)*cells*2*np.pi))
        else:
            warp = .35*base if pattern == 'grain' else .013*base
            wave = .5+.5*np.cos((v*cells+warp)*2*np.pi)
            values = wave*.65+base*.35 if pattern == 'grain' else wave**26*(base > .48)
    else:
        weights = [persistence**i for i in range(1 if pattern == 'noise' else octaves)]
        values = sum(w*_noise(rng, u, v, min(512, cells*2**i)) for i, w in enumerate(weights))/sum(weights)
    return {'raster': pixels(values), 'periodic': True, 'pattern': pattern, 'seed': seed}


def _normal(h, strength, direction):
    dx = (np.roll(h, -1, axis=1)-np.roll(h, 1, axis=1))*strength*.5
    dy_down = (np.roll(h, -1, axis=0)-np.roll(h, 1, axis=0))*strength*.5
    normals = np.stack((-dx, dy_down*direction, np.ones_like(h)), axis=-1)
    return normals/np.linalg.norm(normals, axis=-1, keepdims=True)*.5+.5


def _weights(old, new):
    start = np.arange(new)*old/new
    end = start+old/new
    samples = np.arange(old)
    return np.maximum(0, np.minimum(end[:, None], samples+1)-np.maximum(start[:, None], samples))/(old/new)


def _resize(data, w, h, encoding, normal_map=False):
    original = transfer(data, True) if encoding == 'srgb' else data
    values = np.einsum('yi,ijc,xj->yxc', _weights(data.shape[0], h), original, _weights(data.shape[1], w), optimize=True)
    if normal_map:
        vectors = values*2-1
        norms = np.linalg.norm(vectors, axis=-1, keepdims=True)
        values = np.where(norms > 1e-8, vectors/np.maximum(norms, 1e-8), [0, 0, 1])*.5+.5
    return transfer(np.clip(values, 0, 1), False) if encoding == 'srgb' else values


@graphics_op('material.texture_process', 'Convert color spaces, area-resize, build mips or derive tangent normals with periodic derivatives.',
             {'texture': OBJECT, 'spec': OBJECT}, '{raster,mips,normal_orientation?}',
             ['filter sRGB in linear space', 'preserve data channels and renormalize normal mip samples'])
def texture_process(texture, spec):
    data, encoding = raster(texture)
    action = spec.get('action')
    require(action in ('convert', 'resize', 'mips', 'normal'), 'unknown texture processing action')
    if action == 'convert':
        target = spec.get('encoding')
        require(encoding in ('srgb', 'linear') and target in ('srgb', 'linear') and data.shape[2] >= 3,
                'color conversion requires RGB/RGBA color samples')
        return {'raster': pixels(transfer(data, target == 'linear') if target != encoding else data, target), 'mips': []}
    if action == 'normal':
        require(encoding == 'data' and data.shape[2] == 1, 'normal requires single-channel height data')
        orientation = spec.get('orientation', 'opengl')
        require(orientation in ('opengl', 'directx'), 'normal orientation must be opengl or directx')
        strength = number(spec.get('strength', 3), 'normal strength', .01, 100)
        return {'raster': pixels(_normal(data[:, :, 0], strength, 1 if orientation == 'opengl' else -1)),
                'normal_orientation': orientation, 'mips': []}
    normal = spec.get('normal_map', False)
    require(isinstance(normal, bool) and (not normal or (encoding == 'data' and data.shape[2] == 3)),
            'normal mip mapping needs a three-channel data raster')
    w = integer(spec.get('width', data.shape[1]), 'resize width', 1, LIMIT)
    h = integer(spec.get('height', data.shape[0]), 'resize height', 1, LIMIT)
    base = _resize(data, w, h, encoding, normal)
    levels = []
    while action == 'mips' and max(w, h) > 1:
        w, h = max(1, w//2), max(1, h//2)
        levels.append(pixels(_resize(base, w, h, encoding, normal), encoding))
    return {'raster': pixels(base, encoding), 'mips': levels}


@graphics_op('material.texture_combine', 'Pack scalar channels or blend aligned textures in linear space with a mask.',
             {'sources': LIST, 'spec': OBJECT}, '{raster}', ['keep channel order', 'preserve mask semantics'])
def texture_combine(sources, spec):
    sources = [raster(r) for r in items(sources, 'source textures', 4)]
    require(sources and len({a.shape[:2] for a, _ in sources}) == 1, 'raster dimensions must match')
    if spec.get('action', 'pack') == 'pack':
        require(all(a.shape[2] == 1 and e == 'data' for a, e in sources), 'packing requires scalar data channels')
        return {'raster': pixels(np.concatenate([a for a, _ in sources], axis=2))}
    require(spec.get('action') == 'blend' and len(sources) == 3, 'blend expects two rasters and a mask')
    (a, e), (b, eb), (mask, em) = sources
    require(a.shape == b.shape and e == eb and mask.shape[2] == 1 and em == 'data', 'incompatible blend inputs')
    if e == 'srgb':
        a, b = transfer(a, True), transfer(b, True)
    blend = a*(1-mask)+b*mask
    return {'raster': pixels(transfer(blend, False) if e == 'srgb' else blend, e)}


@graphics_op('material.surface_maps', 'Derive roughness, color variation, scratches, dirt and wear from an authored height signal.',
             {'heightmap': OBJECT, 'spec': OBJECT, 'geometry': {**OBJECT, 'default': None}},
             '{maps,geometry_assisted}', ['pack ORM in R/G/B order', 'label approximate cavity when no geometry input exists'])
def surface_maps(heightmap, spec, geometry=None):
    h, e = raster(heightmap)
    require(h.shape[2] == 1 and e == 'data', 'height input must be a single data channel')
    h = h[:, :, 0]
    w, rows = h.shape[1], h.shape[0]
    seed = integer(spec.get('seed', 0), 'seed', 0, 2**32-1)
    rough = number(spec.get('roughness', .65), 'mean roughness', 0, 1)
    metal = number(spec.get('metallic', 0), 'metallic', 0, 1)
    wear_strength = number(spec.get('wear', .3), 'wear', 0, 1)
    color = array(spec.get('base_color_linear', [.18, .2, .22]), 'color', (3,))
    require(np.all((color >= 0) & (color <= 1)), 'linear color must be [0,1]')
    lap = sum(np.roll(h, delta, axis) for axis in (0, 1) for delta in (-1, 1))*.25-h
    cavity, edge = np.maximum(lap*2, 0), np.maximum(-lap*2, 0)
    if geometry is not None:
        def mask(key, default):
            if key not in geometry:
                return default
            a, encoding = raster(geometry[key])
            require(a.shape == (*h.shape, 1) and encoding == 'data', 'geometry raster must match height samples')
            return a[..., 0]
        cavity, edge = mask('cavity', cavity), mask('edge', edge)
    scratches = np.asarray(texture_pattern({'width': w, 'height': rows, 'seed': seed, 'pattern': 'scratches',
                                           'cells': 16})['raster']['data']).reshape(h.shape)
    wear = np.clip((edge+scratches*.3)*wear_strength, 0, 1)
    dirt = np.clip(cavity*.9*(1-h), 0, 1)
    ao = 1-np.clip(cavity*.55, 0, 1)
    roughness = np.clip(rough+(h-.5)*.28+dirt*.2-wear*.22, 0, 1)
    metallic = np.clip(metal*(1-dirt*.7)+wear*number(spec.get('exposed_metal', 0), 'exposed metal', 0, 1), 0, 1)
    rgb = np.clip(color*(.76+h[..., None]*.45)*(1-dirt[..., None]*.4), 0, 1)
    return {'maps': {'base_color': pixels(transfer(rgb, False), 'srgb'), 'normal': pixels(_normal(h, 3, 1)),
                     'orm': pixels(np.stack((ao, roughness, metallic), -1)), 'height': heightmap,
                     'wear': pixels(wear), 'dirt': pixels(dirt), 'scratches': pixels(scratches)},
            'geometry_assisted': sorted(geometry.keys() & {'edge', 'cavity'}) if geometry is not None else []}


def png_asset(tex):
    data, encoding = raster(tex)
    h, w, c = data.shape
    b = np.rint(data*255).astype(np.uint8)
    if c < 3:
        b = np.repeat(b[:, :, :1], 3, axis=2) if c == 1 else np.pad(b, ((0, 0), (0, 0), (0, 1)))
    if c < 4:
        b = np.pad(b, ((0, 0), (0, 0), (0, 1)), constant_values=255)
    raw = png_rgba(w, h, lambda x, y: b[y, x])
    return PNG_URI+base64.b64encode(raw).decode(), w, h, encoding


@graphics_op('material.texture_atlas', 'Bake aligned texture tiles into a UV atlas with edge-dilated padding.',
             {'tiles': LIST, 'spec': OBJECT}, '{raster,regions,padding_px}',
             ['bake actual pixels into atlas', 'record UV bounds in bottom-left convention'])
def texture_atlas(tiles, spec):
    tiles = items(tiles, 'tiles', 32)
    require(tiles, 'atlas needs at least one tile')
    size = integer(spec.get('tile_px', 32), 'tile size', 2, LIMIT)
    padding = integer(spec.get('padding_px', 2), 'atlas padding', 1, 16)
    columns = integer(spec.get('columns', min(4, len(tiles))), 'columns', 1, 32)
    step = size+padding*2
    w, h = step*columns, step*math.ceil(len(tiles)/columns)
    require(max(w, h) <= LIMIT, 'atlas dimensions exceed 256', code='E_BUDGET')
    first, encoding = raster(tiles[0]['texture'])
    atlas = np.zeros((h, w, first.shape[2]))
    regions = {}
    for i, tile in enumerate(tiles):
        name = identifier(tile.get('id'), 'tile id')
        data, e = raster(tile['texture'])
        require(name not in regions and e == encoding and data.shape[2] == first.shape[2], 'duplicate or mismatched atlas tile')
        x, y = i % columns*step, i//columns*step
        atlas[y:y+step, x:x+step] = np.pad(_resize(data, size, size, e), ((padding,padding),(padding,padding),(0,0)), mode='edge')
        regions[name] = {'uv_min': [(x+padding)/w, 1-(y+padding+size)/h],
                         'uv_max': [(x+padding+size)/w, 1-(y+padding)/h], 'pixels': [x+padding,y+padding,size,size]}
    return {'raster': pixels(atlas, encoding), 'regions': regions, 'padding_px': padding}


@graphics_op('material.texel_density', 'Measure UV-space area coverage relative to metric triangle area.',
             {'spec': OBJECT}, '{texels_per_m,world_area_m2,uv_area,degenerate_faces}',
             ['metric dimensions', 'exclude zero-area faces and report their count'])
def texel_density(spec):
    positions, uv = array(spec['positions'], 'positions'), array(spec['uv'], 'uv')
    require(positions.ndim == 2 and positions.shape[1] == 3 and uv.shape == (len(positions), 2), 'UVs must align with vertices')
    require(len(positions) <= 100000, 'UV mesh too large', code='E_BUDGET')
    faces = np.asarray(spec['triangles'])
    require(faces.ndim == 2 and faces.shape[1] == 3 and np.issubdtype(faces.dtype,np.integer)
            and min(faces.flat) >= 0 and max(faces.flat) < len(positions), 'invalid triangle indices')
    width, height = [integer(v, 'texture dimensions', 1, 16384) for v in spec.get('texture_size', [1024,1024])]
    xyz, xy = positions[faces], uv[faces]
    m = np.linalg.norm(np.cross(xyz[:,1]-xyz[:,0],xyz[:,2]-xyz[:,0]), axis=1)*.5
    a, b = xy[:,1]-xy[:,0], xy[:,2]-xy[:,0]
    t = abs(a[:,0]*b[:,1]-a[:,1]*b[:,0])*.5
    use = (m>1e-12)&(t>1e-12)
    require(use.any(), 'mesh contains no jointly valid UV and world triangles')
    return {'texels_per_m': math.sqrt(float(t[use].sum()*width*height/m[use].sum())),
            'world_area_m2': float(m[use].sum()), 'uv_area': float(t[use].sum()), 'degenerate_faces': int((~use).sum())}
