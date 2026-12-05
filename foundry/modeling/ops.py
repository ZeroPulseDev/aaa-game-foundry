"""Imports every module that registers operations (single place for the registry)."""

from . import assembly, cage, candidates, curves, interface, lane_a, network, nurbs, package, radial, sculpt, shell, validate  # noqa: F401
from . import subd  # noqa: F401,E402
from .examples import attach as _attach_examples  # noqa: E402
from .registry import REGISTRY as _REGISTRY  # noqa: E402

_attach_examples(_REGISTRY)
