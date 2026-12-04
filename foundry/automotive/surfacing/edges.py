"""Panel thickness: shut-line gap, rolled edge and return flange, as a validated contract.

Wraps :func:`foundry.automotive.layout.finish_panel` (the construction used by every Kestrel
panel) with explicit, checked parameters so other vehicles and panel types can reuse it.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..layout import PanelMesh, finish_panel
from .contracts import require


@dataclass
class RolledEdge:
    gap: float = 0.0035  # shut-line gap between neighbouring panels (m)
    radius: float = 0.0018  # edge roll radius (m)
    segments: int = 3  # quarter-round segments
    flange_depth: dict = field(default_factory=lambda: {"panel": 0.009, "open": 0.010, "arch": 0.042, "underside": 0.016})
    default_depth: float = 0.009

    def validate(self) -> None:
        require(0 < self.gap < 0.02, "gap must be in (0, 20 mm)")
        require(0 < self.radius < 0.01, "edge radius must be in (0, 10 mm)")
        require(1 <= self.segments <= 8, "segments must be 1..8")
        require(all(d > self.radius for d in self.flange_depth.values()), "every flange must be deeper than the edge radius")

    def depth_for(self, tag: str) -> float:
        return self.flange_depth.get(tag, self.default_depth)

    def apply(self, pm: PanelMesh, keep_open=None) -> PanelMesh:
        self.validate()
        return finish_panel(pm, self.gap, self.radius, self.depth_for, keep_open=keep_open, roll_segments=self.segments)
