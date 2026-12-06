"""Small executable world-operation examples used by the registry and Tier 1."""

GRID = {'id': 'crossroads', 'quality': 'prototype', 'seed': 12,
        'terrain': {'resolution': 17, 'cell_m': 6, 'elevation_m': [0, 0]},
        'grid': {'bounds': [[8, 8], [88, 88]], 'columns': 3, 'rows': 3},
        'districts': {'park_every': 4}, 'max_instances': 30}

TERRAIN = {'id': 'h', 'op': 'world.terrain_generate', 'args': {'spec': {'resolution': 9, 'cell_m': 8,
            'seed': 5, 'elevation_m': [0, .25]}}}
CHUNKS = {'id': 't', 'op': 'world.terrain_chunks', 'args': {'heightfield': '$h', 'chunk_cells': 4}}
BIOMES = {'id': 'b', 'op': 'world.biome_map', 'args': {'heightfield': '$h', 'rules': [{'name': 'meadow'}]}}
STREETS = {'id': 's', 'op': 'world.street_grid', 'args': {'spec': {'bounds': [[8, 8], [56, 56]]}}}
ROADS = {'id': 'r', 'op': 'world.road_build', 'args': {'spec': '$s', 'heightfield': '$h'}}
MANIFEST = {'id': 'w', 'op': 'world.world_manifest', 'args': {'spec': {'id': 'contract-demo'},
            'heightfield': '$h', 'terrain': '$t', 'entities': [], 'assets': []}}
ASSEMBLE = {'id': 'fixture', 'op': 'world.world_assemble', 'args': {'spec': GRID}}
STREAM = {'id': 'lifecycle', 'op': 'world.stream_tick', 'args': {'world': '$w', 'viewer': {'position': [15, 18]},
          'policy': {'active_limit': 2}}}

EXAMPLES = {f'world.{name}': {'setup': setup, 'args': args} for name, (setup, args) in {
    'terrain_generate': ([], TERRAIN['args']),
    'terrain_analyze': ([TERRAIN], {'heightfield': '$h', 'mask': {'slope_deg': [0, 25]}}),
    'terrain_edit': ([TERRAIN], {'heightfield': '$h', 'erosion': {'thermal_steps': 2, 'hydraulic_steps': 2}}),
    'terrain_chunks': ([TERRAIN], CHUNKS['args']),
    'terrain_seams': ([TERRAIN, CHUNKS], {'terrain': '$t'}),
    'biome_map': ([TERRAIN], BIOMES['args']),
    'scatter_instances': ([TERRAIN, BIOMES], {'heightfield': '$h', 'biomes': '$b',
        'assets': [{'id': 'rock', 'kind': 'rock', 'provenance': 'prototype'}],
        'rules': [{'asset': 'rock', 'distance_m': 2}], 'params': {'max_instances': 4}}),
    'street_grid': ([], STREETS['args']),
    'road_build': ([TERRAIN, STREETS], ROADS['args']),
    'road_earthwork': ([TERRAIN, STREETS, ROADS], {'heightfield': '$h', 'roads': '$r'}),
    'urban_layout': ([TERRAIN, STREETS, ROADS], {'roads': '$r', 'spec': {'seed': 1}}),
    'building_layout': ([], {'spec': {'id': 'store', 'footprint': [[0, 0], [8, 12]], 'roof': 'gable'}}),
    'world_manifest': ([TERRAIN, CHUNKS], MANIFEST['args']),
    'world_query': ([TERRAIN, CHUNKS, MANIFEST], {'world': '$w', 'query': {'xy': [5, 8]}}),
    'stream_tick': ([TERRAIN, CHUNKS, MANIFEST], STREAM['args']),
    'world_snapshot': ([TERRAIN, CHUNKS, MANIFEST, STREAM], {'world': '$w', 'snapshot': '$lifecycle.state'}),
    'performance_report': ([TERRAIN, CHUNKS, MANIFEST], {'world': '$w', 'view': {'position': [5, 8, 0]}, 'budget': {}}),
    'world_assemble': ([], ASSEMBLE['args']),
    'world_reference_sim': ([ASSEMBLE], {'fixture': '$fixture', 'steps': 12}),
}.items()}
