"""Check that the matched benchmark inputs agree with the frozen manifest."""
from hashlib import sha256
import json
from pathlib import Path


def main():
    root = Path(__file__).resolve().parent
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    checked = []
    mismatches = []
    for task in manifest["tasks"]:
        for role in ("prompt", "reference"):
            file = task[role]
            candidate = (root / file).resolve()
            if (not candidate.is_relative_to(root / "inputs") or not candidate.is_file()
                    or sha256(candidate.read_bytes()).hexdigest() != task[f"{role}_sha256"]):
                mismatches.append(file)
            else:
                checked.append(file)
    print(json.dumps({"ok": not mismatches, "checked": checked, "mismatches": mismatches}))
    return int(bool(mismatches))


if __name__ == "__main__":
    raise SystemExit(main())
