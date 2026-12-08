"""Install the director and its portable production skill dependencies from this checkout."""
import argparse
from datetime import datetime, timezone
from pathlib import Path
import shutil


SKILLS = (
    'aaa-game-director', 'photoreal-kitbash-director', 'world-ground-and-road-architect',
    'urban-connector-and-dress', 'trim-sheet-and-orm-baker', 'parallax-interior-baker',
    'cinematic-atmosphere-and-fx', 'aaa-vfx-foundry', 'gameplay-physics-and-audio',
)
IGNORE = shutil.ignore_patterns('__pycache__', '*.pyc')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--agent', choices=('codex', 'claude'), default='codex')
    parser.add_argument('--dest', type=Path, help='override the agent skill directory')
    parser.add_argument('--update', action='store_true', help='back up and replace previously installed skill folders')
    args = parser.parse_args()
    source = Path(__file__).resolve().parents[1] / 'skills'
    default = '.agents' if args.agent == 'codex' else '.claude'
    destination = (args.dest or Path.home() / default / 'skills').expanduser().resolve()
    if destination == source or destination.is_relative_to(source):
        parser.error('choose an installation directory outside the source skill tree')
    if not all((source / name / 'SKILL.md').is_file() for name in SKILLS):
        parser.error('the checkout is missing a production skill')
    existing = [destination / name for name in SKILLS if (destination / name).exists() or (destination / name).is_symlink()]
    for folder in existing:
        if not folder.is_dir() or any(
            path.is_symlink() or getattr(path, 'is_junction', lambda: False)()
            for path in (folder, *folder.rglob('*'))
        ):
            parser.error(f'existing skill contains a non-regular path: {folder}')
    if existing and not args.update:
        parser.error('skill folders already exist; use --update to back them up')
    if existing:
        stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        backup = destination.parent / 'foundry-skill-backups' / stamp
        for path in existing:
            shutil.copytree(path, backup / path.name, symlinks=True)
        print(f'Backup: {backup}')
    for name in SKILLS:
        shutil.copytree(source / name, destination / name, ignore=IGNORE, dirs_exist_ok=args.update)
    print(f'Installed {len(SKILLS)} skills in {destination}')


if __name__ == '__main__':
    main()
