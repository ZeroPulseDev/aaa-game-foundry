"""Plain mesh container shared by the pure geometry modules, the validators and the Blender bridge."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
from typing import Any

import numpy as np


@dataclass
class MeshData:
    """Polygon mesh in metres, +X forward, +Y left, +Z up.

    `faces` holds vertex-index lists of any length. `uvs`, when present, holds one (u, v) list
    per face corner, aligned with `faces`, so seams are represented exactly.
    """

    name: str
    vertices: np.ndarray
    faces: list[list[int]]
    uvs: list[list[tuple[float, float]]] | None = None
    component_type: str = "generic"
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.vertices = np.asarray(self.vertices, dtype=float).reshape(-1, 3)

    @property
    def n_faces(self) -> int:
        return len(self.faces)

    def triangles(self) -> np.ndarray:
        """Fan-triangulate every face. Returns (T, 3) vertex indices."""
        tris = []
        for f in self.faces:
            for k in range(1, len(f) - 1):
                tris.append((f[0], f[k], f[k + 1]))
        return np.asarray(tris, dtype=np.int64).reshape(-1, 3)

    def uv_triangles(self) -> np.ndarray | None:
        if self.uvs is None:
            return None
        out = []
        for f_uv in self.uvs:
            for k in range(1, len(f_uv) - 1):
                out.append((f_uv[0], f_uv[k], f_uv[k + 1]))
        return np.asarray(out, dtype=float).reshape(-1, 3, 2)

    def bbox(self) -> tuple[np.ndarray, np.ndarray]:
        return self.vertices.min(axis=0), self.vertices.max(axis=0)

    def to_json(self, path: Path) -> None:
        payload = {
            "name": self.name,
            "component_type": self.component_type,
            "vertices": np.round(self.vertices, 6).tolist(),
            "faces": self.faces,
            "uvs": self.uvs,
            "metadata": self.metadata,
        }
        Path(path).write_text(json.dumps(payload), encoding="utf-8")

    @classmethod
    def from_json(cls, path: Path) -> "MeshData":
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        uvs = d.get("uvs")
        if uvs is not None:
            uvs = [[tuple(c) for c in f] for f in uvs]
        return cls(d["name"], np.asarray(d["vertices"]), d["faces"], uvs, d.get("component_type", "generic"), d.get("metadata", {}))
