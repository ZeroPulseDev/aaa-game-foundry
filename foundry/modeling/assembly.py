"""Lane E: component assembly with identities, transforms, pivots, material slots, provenance and
explicit interface contracts.

An :class:`Assembly` holds :class:`Node` s. Each node keeps its *local* mesh, a 4x4 transform, a
pivot (local point the transform rotates about), material slots (face tag -> material), the lane
and recipe step that produced it, and a parent. Nothing is merged: identities survive export.

Interfaces replace name whitelists. A contract says that two nodes may meet, *where* (a world
AABB) and *how deep* (maximum penetration). :meth:`Assembly.check_interfaces` measures every
crossing between every node pair; a crossing counts as intended only if a contract covers that
pair, the crossing lies inside the contract region and the measured penetration depth is within
the limit. Everything else is reported as a violation.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
from dataclasses import dataclass, field

import numpy as np

from .mesh import PolyMesh
from .registry import OpError, op


@dataclass
class Interface:
    a: str
    b: str
    kind: str  # seated | bonded | through | flush_gap
    region_min: np.ndarray
    region_max: np.ndarray
    max_depth_m: float
    reason: str

    def matches(self, x: str, y: str) -> bool:
        return (fnmatch.fnmatch(x, self.a) and fnmatch.fnmatch(y, self.b)) or (fnmatch.fnmatch(x, self.b) and fnmatch.fnmatch(y, self.a))

    def as_dict(self):
        return {"a": self.a, "b": self.b, "kind": self.kind, "region_min": self.region_min.tolist(), "region_max": self.region_max.tolist(),
                "max_depth_m": self.max_depth_m, "reason": self.reason}


@dataclass
class Node:
    name: str
    mesh: PolyMesh
    transform: np.ndarray = field(default_factory=lambda: np.eye(4))
    pivot: np.ndarray = field(default_factory=lambda: np.zeros(3))
    materials: dict = field(default_factory=dict)
    lane: str = ""
    provenance: dict = field(default_factory=dict)
    parent: str | None = None

    def world_mesh(self, nodes: dict) -> PolyMesh:
        M = self.world_matrix(nodes)
        m = self.mesh.copy()
        P = np.hstack([m.verts, np.ones((len(m.verts), 1))]) @ M.T
        m.verts = P[:, :3]
        return m

    def world_matrix(self, nodes: dict) -> np.ndarray:
        # rotate/scale about the pivot: T * Pv * M * Pv^-1
        Pv = np.eye(4)
        Pv[:3, 3] = self.pivot
        Pi = np.eye(4)
        Pi[:3, 3] = -self.pivot
        M = Pv @ self.transform @ Pi
        if self.parent:
            M = nodes[self.parent].world_matrix(nodes) @ M
        return M


class Assembly:
    def __init__(self, name: str):
        self.name = name
        self.nodes: dict[str, Node] = {}
        self.interfaces: list[Interface] = []

    def add(self, node: Node) -> None:
        if node.name in self.nodes:
            raise OpError("E_DUPLICATE", f"node {node.name} exists")
        if node.parent and node.parent not in self.nodes:
            raise OpError("E_PARENT", f"parent {node.parent} not found")
        self.nodes[node.name] = node

    def world(self) -> dict:
        return {k: n.world_mesh(self.nodes) for k, n in self.nodes.items()}

    def manifest(self) -> dict:
        out = []
        for k, n in self.nodes.items():
            h = hashlib.sha256(np.ascontiguousarray(n.mesh.verts).tobytes() + json.dumps(n.mesh.faces).encode()).hexdigest()[:16]
            out.append({"name": k, "lane": n.lane, "parent": n.parent, "pivot": np.round(n.pivot, 6).tolist(),
                        "transform": np.round(n.transform, 6).tolist(), "materials": n.materials,
                        "faces": len(n.mesh.faces), "vertices": len(n.mesh.verts), "geometry_sha256_16": h, "provenance": n.provenance})
        return {"assembly": self.name, "nodes": out, "interfaces": [i.as_dict() for i in self.interfaces]}

    def check_interfaces(self, pad: float = 1e-4) -> dict:
        from .geom import closest_points
        from .validate import cross_hits
        W = self.world()
        names = list(W)
        lo = {k: W[k].verts.min(0) for k in names}
        hi = {k: W[k].verts.max(0) for k in names}
        pairs = []
        for i, x in enumerate(names):
            for y in names[i + 1:]:
                if np.any(lo[x] > hi[y] + pad) or np.any(lo[y] > hi[x] + pad):
                    continue
                q = cross_hits(W[x], W[y])
                if not len(q):
                    continue
                # penetration depth: vertices of each part behind the other's surface near the hits
                depth = 0.0
                for s, t in ((x, y), (y, x)):
                    near = np.min(np.linalg.norm(W[s].verts[:, None] - q[None], axis=2), axis=1) < 0.05
                    if near.any():
                        cp, cn = closest_points(W[t], W[s].verts[near])
                        sd = ((W[s].verts[near] - cp) * cn).sum(1)
                        depth = max(depth, float(max(0.0, -sd.min())))
                con = [c for c in self.interfaces if c.matches(x, y)]
                status, why = "violation", "no interface contract for this pair"
                if con:
                    c = con[0]
                    inside = np.all((q >= c.region_min - pad) & (q <= c.region_max + pad), axis=1)
                    if not inside.all():
                        why = f"{int((~inside).sum())} crossings outside the contract region"
                    elif depth > c.max_depth_m + 1e-6:
                        why = f"penetration {depth * 1000:.2f} mm > contract {c.max_depth_m * 1000:.2f} mm"
                    else:
                        status, why = "intended", c.reason
                pairs.append({"a": x, "b": y, "crossings": int(len(q)), "penetration_m": round(depth, 5), "status": status, "detail": why})
        return {"pairs": pairs, "violations": sum(1 for p in pairs if p["status"] == "violation"),
                "intended": sum(1 for p in pairs if p["status"] == "intended"), "label": "measured"}


@op("assembly.build", "E", "Assemble meshes from any lane into named nodes with transforms, pivots, material slots, provenance and interface contracts; returns the assembly with a measured interface report.",
    params={"name": {"type": "string"}, "nodes": {"type": "list", "min_items": 1,
                                                  "doc": "[{name, mesh, lane, translate?, rotate_deg? [x,y,z], scale?, pivot?, materials?, parent?, provenance?}]"},
            "interfaces": {"type": "list", "default": [], "doc": "[{a, b, kind, region_min, region_max, max_depth_m, reason}]"}},
    returns={"type": "object", "doc": "Assembly (manifest via .manifest(); report in .report)"},
    failure_modes=[{"code": "E_DUPLICATE", "when": "two nodes share a name", "hint": "names are identities; make them unique"},
                   {"code": "E_PARENT", "when": "parent listed after the child or missing", "hint": "list parents first"}])
def build(name, nodes, interfaces=()):
    A = Assembly(name)
    for nd in nodes:
        T = np.eye(4)
        if "rotate_deg" in nd:
            rx, ry, rz = np.radians(nd["rotate_deg"])
            Rx = np.array([[1, 0, 0], [0, np.cos(rx), -np.sin(rx)], [0, np.sin(rx), np.cos(rx)]])
            Ry = np.array([[np.cos(ry), 0, np.sin(ry)], [0, 1, 0], [-np.sin(ry), 0, np.cos(ry)]])
            Rz = np.array([[np.cos(rz), -np.sin(rz), 0], [np.sin(rz), np.cos(rz), 0], [0, 0, 1]])
            T[:3, :3] = Rz @ Ry @ Rx
        if "scale" in nd:
            T[:3, :3] = T[:3, :3] * float(nd["scale"])
        if "translate" in nd:
            T[:3, 3] = nd["translate"]
        mesh = nd["mesh"]
        if not isinstance(mesh, PolyMesh):
            raise OpError("E_PARAM", f"node {nd.get('name')}: mesh must be a mesh result")
        mats = nd.get("materials", {})
        if isinstance(mats, (list, tuple)):  # material slots in order
            mats = {f"slot{i}": str(x) for i, x in enumerate(mats)}
        prov = nd.get("provenance", {})
        if isinstance(prov, str):
            prov = {"source": prov}
        A.add(Node(nd["name"], mesh, T, np.asarray(nd.get("pivot", [0, 0, 0]), float), dict(mats),
                   nd.get("lane", mesh.meta.get("lane", "")), dict(prov), nd.get("parent")))
    for c in interfaces:
        A.interfaces.append(Interface(c["a"], c["b"], c.get("kind", "bonded"), np.asarray(c["region_min"], float), np.asarray(c["region_max"], float),
                                      float(c["max_depth_m"]), c.get("reason", "")))
    A.report = A.check_interfaces()
    return A
