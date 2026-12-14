"""Small rigid hierarchy fixtures, independent of Blender."""
import runpy
from pathlib import Path

compare = runpy.run_path(str(Path(__file__).resolve().parents[1] /
                            "skills/photoreal-kitbash-director/scripts/check_controls.py"))["compare"]


def test_transform_equivalence():
    original = [{"name": "spin", "rotation": [0, 0, 1, 0], "translation": [1, 0, 0]}]
    exported = [{"name": "spin", "matrix": [-1, 0, 0, 0, 0, -1, 0, 0,
                                             0, 0, 1, 0, 1, 0, 0, 1]}]
    assert not compare(original, exported, ["spin"])
    exported[0]["matrix"][12] += .001
    assert compare(original, exported, ["spin"]) == ["spin: changed local transform"]


def test_control_chain():
    old = [{"name": "steer", "children": [1]}, {"name": "spin"}]
    new = [{"name": "spin"}, {"name": "steer", "children": [0]}]
    assert not compare(old, new, ["spin"])
    assert compare(old, new + [new[0]], ["spin"])
    assert compare(old, [{"name": "steer"}], ["spin"])
    new[1]["extras"] = {"axis": "z"}
    assert compare(old, new, ["spin"]) == ["steer: changed extras"]
    new[1]["children"] = []
    assert compare(old, new, ["spin"]) == ["spin: changed parent path"]
