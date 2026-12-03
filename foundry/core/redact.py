"""Make evidence files portable and free of personal paths before they are written to the repo."""

from __future__ import annotations

from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]


def redact_paths(obj: Any, repo_root: Path = REPO_ROOT) -> Any:
    """Replace the repository root with '.' and the home directory with '~' in every string."""
    pairs = []
    for base, label in ((repo_root.resolve(), "."), (Path.home().resolve(), "~")):
        for form in {str(base), base.as_posix(), str(base).replace("\\", "\\\\")}:
            pairs.append((form, label))
    pairs.sort(key=lambda p: -len(p[0]))

    def _fix(value: Any) -> Any:
        if isinstance(value, str):
            for old, new in pairs:
                if old in value:
                    value = value.replace(old, new)
            return value
        if isinstance(value, dict):
            return {k: _fix(v) for k, v in value.items()}
        if isinstance(value, list):
            return [_fix(v) for v in value]
        return value

    return _fix(obj)
