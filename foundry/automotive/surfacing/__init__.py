"""Reusable automotive surfacing library (Phase 2B.2.1).

Every capability is a plain function or dataclass with explicit parameters, a ``validate()``
contract that rejects inputs it cannot honour, and deterministic behaviour (no randomness), so an
agent can drive it from a design spec and a test can pin its output.

Modules
-------
``patches``     tensor-product Bezier patches, boundary-constrained (Coons) patches, multi-patch
                surfaces with G1 enforcement and exact curvature.
``fields``      sculpt fields in a surface's parameter domain: bumps (convex/concave), ridges and
                channels along paths, character-line creases with concave scallops; symmetric or
                one-sided (asymmetric) features; applied along the base surface normal.
``loft``        adaptive cross-section lofting along a spine with rotation-minimising frames.
``openings``    recessed openings: entry roll, drafted walls, floor; lens/bezel layers.
``edges``       panel thickness: gap shrink, rolled edge, return flange (contract around
                :func:`foundry.automotive.layout.finish_panel`).
``refine``      curvature-adaptive edge sampling, per-patch local refinement, feature-aligned
                strip layouts (feature curves become mesh lines).
``continuity``  G0/G1/G2 diagnostics across boundaries and sharp-edge classification against
                declared feature lines (intended creases versus defects).
``examples``    deterministic demonstration panels (door, fender, hood) used by the tests.
"""

from .contracts import ContractError, require  # noqa: F401
