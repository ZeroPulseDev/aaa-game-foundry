"""Compare rigid GLB node contracts without loading textures or Blender."""
import argparse
import json
import math
import struct


def read(path):
    with open(path, "rb") as stream:
        magic, version, total, length, kind = struct.unpack("<4sIIII", stream.read(20))
        if (magic, version, kind) != (b"glTF", 2, 0x4E4F534A) or length + 20 > total:
            raise ValueError("Expected GLB 2.0 with a JSON chunk")
        return json.loads(stream.read(length))["nodes"]


def matrix(node):
    if "matrix" in node:
        return node["matrix"]
    x, y, z, w = node.get("rotation", [0, 0, 0, 1])
    a, b, c = node.get("scale", [1, 1, 1])
    return [
        a*(1-2*(y*y+z*z)), a*2*(x*y+w*z), a*2*(x*z-w*y), 0,
        b*2*(x*y-w*z), b*(1-2*(x*x+z*z)), b*2*(y*z+w*x), 0,
        c*2*(x*z+w*y), c*2*(y*z-w*x), c*(1-2*(x*x+y*y)), 0,
        *node.get("translation", [0, 0, 0]), 1,
    ]


def chain(nodes, name):
    parents = {child: i for i, node in enumerate(nodes) for child in node.get("children", [])}
    matches = [i for i, node in enumerate(nodes) if node.get("name") == name]
    if not name or len(matches) != 1:
        raise ValueError(f"Expected one named node {name!r}, found {len(matches)}")
    i = matches[0]
    path = []
    while i is not None:
        if len(path) >= len(nodes):
            raise ValueError("Cycle in node tree")
        node = nodes[i]
        path.append((node.get("name"), matrix(node), node.get("extras", {})))
        i = parents.get(i)
    return path


def compare(old, new, names):
    if not names:
        raise ValueError("Specify named controls explicitly for mesh-only assets")
    errors = []
    for name in names:
        try:
            a, b = chain(old, name), chain(new, name)
        except ValueError as exc:
            errors.append(str(exc))
            continue
        if [v[0] for v in a] != [v[0] for v in b]:
            errors.append(f"{name}: changed parent path")
            continue
        for (part, m, extras), (_, other, updated) in zip(a, b):
            if len(m) != 16 or len(other) != 16 or not all(
                    math.isclose(x, y, abs_tol=1e-5, rel_tol=0) for x, y in zip(m, other)):
                errors.append(f"{part}: changed local transform")
            if extras != updated:
                errors.append(f"{part}: changed extras")
    return sorted(set(errors))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline")
    parser.add_argument("candidate")
    parser.add_argument("names", nargs="*", help="defaults to all baseline non-mesh nodes")
    args = parser.parse_args()
    old = read(args.baseline)
    names = args.names or [node.get("name") for node in old if "mesh" not in node]
    errors = compare(old, read(args.candidate), names)
    print(json.dumps(dict(checked=len(names), differences=errors), indent=2))
    raise SystemExit(bool(errors))
