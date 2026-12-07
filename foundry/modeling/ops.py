"""Imports every module that registers operations (single place for the registry)."""

from . import assembly, cage, candidates, curves, interface, lane_a, network, nurbs, package, radial, sculpt, shell, validate  # noqa: F401
from . import subd  # noqa: F401,E402
from ..production import animation, character, characters, gameplay, gltf, gltf_character, ik, locomotion, materials, navigation, retarget, rig, schemas, traffic, vehicle, world  # noqa: F401,E402  (department ops share the registry)
from ..production import architecture, environment, infrastructure, spatial_world, terrain, world_pipeline  # noqa: F401,E402
from ..production import graphics, pbr, textures  # noqa: F401,E402
from ..production import native_assets, native_engines, native_fixture, native_jobs, native_quality, reference_compiler  # noqa: F401,E402
from ..production import creative_intelligence, intelligence_quality, intelligence_repair, reference_intelligence  # noqa: F401,E402
from ..production import asset_delivery, asset_execution, character_production, playable_foundation  # noqa: F401,E402
from ..production import fidelity, fidelity_native, fidelity_projection  # noqa: F401,E402
from ..production import driving_reference, functional_assets, gameplay_acceptance, gameplay_actions, gameplay_simulation  # noqa: F401,E402
from ..production import character_assembly, character_delivery, character_motion, character_skin, organic_character  # noqa: F401,E402
from .examples import attach as _attach_examples  # noqa: E402
from .registry import REGISTRY as _REGISTRY  # noqa: E402

_attach_examples(_REGISTRY)
