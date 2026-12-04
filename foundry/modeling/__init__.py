"""Hybrid geometry engine (Phase 2B.2.2).

Lanes: A procedural (``lane_a``), B feature-driven subdivision (``cage``, ``subd``), C precision
patches (``nurbs``), D sculpt / optional AI candidates (``sculpt``, ``candidates``), E assembly
(``assembly``), V validation (``validate``). Operations are registered with machine-readable
contracts in ``registry`` and composed through JSON recipes (``recipe``).
"""

from .mesh import PolyMesh  # noqa: F401
from .registry import OpError, call, contracts  # noqa: F401
