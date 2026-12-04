"""Polygon mesh with the attributes the hybrid modeling lanes need.

``PolyMesh`` is the shared exchange type between lanes:

* ``verts`` (n, 3) float, metres; ``faces`` list of vertex-index tuples (quads, triangles, n-gons).
* ``creases``: {(a, b) with a < b: sharpness}. Sharpness follows the OpenSubdiv convention:
  0 smooth, 1..9 semi-sharp (decays by one per subdivision level), ``>= 10`` infinitely sharp.
* ``landmarks``: {name: vertex index}. Vertex indices of a cage survive subdivision (subdivided
  meshes keep the cage vertices first), so a landmark can be tracked through every level.
* ``uv``: optional (n, 2) parameter coordinates (construction domain of the cage).
* ``face_tags``: one string per face (panel, feature or material region); inherited by children.
* ``corners``: vertex indices held fixed by subdivision (corner rule).
* ``meta``: free provenance dict (lane, op, recipe step, source).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

INF_SHARP = 10.0


def edge_key(a: int, b: int) -> tuple[int, int]:
    a, b = int(a), int(b)
    return (a, b) if a < b else (b, a)


@dataclass
class PolyMesh:
    verts: np.ndarray
    faces: list
    creases: dict = field(default_factory=dict)
    landmarks: dict = field(default_factory=dict)
    uv: np.ndarray | None = None
    face_tags: list | None = None
    corners: set = field(default_factory=set)
    meta: dict = field(default_factory=dict)

    def __post_init__(self):
        self.verts = np.asarray(self.verts, float).reshape(-1, 3)
        self.faces = [tuple(int(i) for i in f) for f in self.faces]
        if self.face_tags is None:
            self.face_tags = [""] * len(self.faces)
        if self.uv is not None:
            self.uv = np.asarray(self.uv, float).reshape(-1, 2)

    # ------------------------------------------------------------------ basic topology
    def copy(self) -> "PolyMesh":
        return PolyMesh(self.verts.copy(), list(self.faces), dict(self.creases), dict(self.landmarks),
                        None if self.uv is None else self.uv.copy(), list(self.face_tags), set(self.corners), dict(self.meta))

    def edges(self) -> np.ndarray:
        e = set()
        for f in self.faces:
            for k in range(len(f)):
                e.add(edge_key(f[k], f[(k + 1) % len(f)]))
        return np.array(sorted(e), int).reshape(-1, 2)

    def edge_faces(self) -> dict:
        ef: dict = {}
        for fi, f in enumerate(self.faces):
            for k in range(len(f)):
                ef.setdefault(edge_key(f[k], f[(k + 1) % len(f)]), []).append(fi)
        return ef

    def boundary_edges(self) -> list:
        return [e for e, fs in self.edge_faces().items() if len(fs) == 1]

    def boundary_loops(self) -> list:
        """Ordered boundary vertex loops (following face orientation)."""
        nxt = {}
        ef = self.edge_faces()
        for f in self.faces:
            for k in range(len(f)):
                a, b = f[k], f[(k + 1) % len(f)]
                if len(ef[edge_key(a, b)]) == 1:
                    nxt[a] = b
        loops, seen = [], set()
        for s in list(nxt):
            if s in seen:
                continue
            loop, v = [], s
            while v not in seen and v in nxt:
                seen.add(v)
                loop.append(v)
                v = nxt[v]
            loops.append(loop)
        return loops

    def triangles(self) -> np.ndarray:
        t = []
        for f in self.faces:
            if len(f) == 4:
                a, b, c, d = (self.verts[i] for i in f)
                # split along the shorter diagonal (stable for exporters and validators)
                if np.linalg.norm(a - c) <= np.linalg.norm(b - d):
                    t += [(f[0], f[1], f[2]), (f[0], f[2], f[3])]
                else:
                    t += [(f[0], f[1], f[3]), (f[1], f[2], f[3])]
            else:
                for k in range(1, len(f) - 1):
                    t.append((f[0], f[k], f[k + 1]))
        return np.array(t, int).reshape(-1, 3)

    def face_normals(self) -> np.ndarray:
        n = np.zeros((len(self.faces), 3))
        for i, f in enumerate(self.faces):
            p = self.verts[list(f)]
            n[i] = np.cross(p - p.mean(0), np.roll(p, -1, 0) - p.mean(0)).sum(0)
        return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-30)

    def vertex_normals(self) -> np.ndarray:
        T = self.triangles()
        v = self.verts
        fn = np.cross(v[T[:, 1]] - v[T[:, 0]], v[T[:, 2]] - v[T[:, 0]])
        n = np.zeros_like(v)
        for k in range(3):
            np.add.at(n, T[:, k], fn)
        return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-30)

    def valence(self) -> np.ndarray:
        e = self.edges()
        return np.bincount(e.ravel(), minlength=len(self.verts))

    def stats(self) -> dict:
        sizes = np.bincount([len(f) for f in self.faces], minlength=6)
        val = self.valence()
        bverts = set(i for e in self.boundary_edges() for i in e)
        interior = np.array([i for i in range(len(self.verts)) if i not in bverts and val[i] > 0], int)
        poles = int(np.sum(val[interior] != 4)) if len(interior) else 0
        return {"vertices": int(len(self.verts)), "faces": int(len(self.faces)), "triangles": int(len(self.triangles())),
                "quads": int(sizes[4]), "tris": int(sizes[3]), "ngons": int(sizes[5:].sum()),
                "creased_edges": int(sum(1 for s in self.creases.values() if s > 0)), "landmarks": len(self.landmarks),
                "interior_poles": poles, "boundary_loops": len(self.boundary_loops())}

    # ------------------------------------------------------------------ editing helpers
    def set_crease(self, path: list, sharpness: float = INF_SHARP) -> int:
        n = 0
        ef = self.edge_faces()
        for a, b in zip(path[:-1], path[1:]):
            k = edge_key(a, b)
            if k not in ef:
                raise ValueError(f"crease path step {a}-{b} is not a mesh edge")
            self.creases[k] = float(sharpness)
            n += 1
        return n

    def compact(self) -> "PolyMesh":
        """Drop unreferenced vertices, remapping landmarks, creases, corners and uv."""
        used = sorted(set(i for f in self.faces for i in f))
        remap = -np.ones(len(self.verts), int)
        remap[used] = np.arange(len(used))
        m = PolyMesh(self.verts[used], [tuple(remap[i] for i in f) for f in self.faces],
                     {edge_key(remap[a], remap[b]): s for (a, b), s in self.creases.items() if remap[a] >= 0 and remap[b] >= 0},
                     {k: int(remap[v]) for k, v in self.landmarks.items() if remap[v] >= 0},
                     None if self.uv is None else self.uv[used], list(self.face_tags),
                     {int(remap[c]) for c in self.corners if remap[c] >= 0}, dict(self.meta))
        return m

    def to_arrays(self) -> dict:
        return {"verts": self.verts, "faces": self.faces}


def merge(meshes: list, tags: list | None = None) -> PolyMesh:
    """Concatenate meshes (no welding); landmarks are prefixed with the mesh index or tag."""
    V, F, C, L, T, K = [], [], {}, {}, [], set()
    off = 0
    for i, m in enumerate(meshes):
        p = tags[i] if tags else str(i)
        V.append(m.verts)
        F += [tuple(x + off for x in f) for f in m.faces]
        C.update({(a + off, b + off): s for (a, b), s in m.creases.items()})
        L.update({f"{p}.{k}": v + off for k, v in m.landmarks.items()})
        T += [t or p for t in m.face_tags]
        K |= {c + off for c in m.corners}
        off += len(m.verts)
    return PolyMesh(np.vstack(V), F, C, L, None, T, K)


def weld(m: PolyMesh, tol: float = 1e-7) -> PolyMesh:
    """Merge coincident vertices (keeps the first index of each cluster)."""
    q = np.round(m.verts / tol).astype(np.int64)
    _, first, inv = np.unique(q, axis=0, return_index=True, return_inverse=True)
    inv = inv.ravel()
    remap = first[inv]
    faces, tags = [], []
    for fi, f in enumerate(m.faces):
        g = []
        for i in f:
            r = int(remap[i])
            if not g or g[-1] != r:
                g.append(r)
        if len(g) > 1 and g[0] == g[-1]:
            g.pop()
        if len(g) >= 3:
            faces.append(tuple(g))
            tags.append(m.face_tags[fi])
    out = PolyMesh(m.verts.copy(), faces, {edge_key(remap[a], remap[b]): s for (a, b), s in m.creases.items() if remap[a] != remap[b]},
                   {k: int(remap[v]) for k, v in m.landmarks.items()}, None if m.uv is None else m.uv.copy(),
                   tags, {int(remap[c]) for c in m.corners}, dict(m.meta))
    return out.compact()
