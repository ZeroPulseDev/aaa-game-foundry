"""Run the local character engineering fixture and emit its quality receipt."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from foundry.benchmarks.stage7_character import OUTPUT, benchmark, write_json
from foundry.modeling.registry import OpError
from foundry.production.schemas import validate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--job', type=Path, default=ROOT/'examples/stage7-character/sectional.json')
    parser.add_argument('--validate-only', action='store_true')
    options = parser.parse_args()
    try:
        job = json.loads(options.job.read_text(encoding='utf-8'))
    except (OSError, UnicodeError, ValueError):
        print(json.dumps({'code':'E_STAGE7_JOB_READ','hint':'Supply readable UTF-8 JSON via --job.'}))
        return 2
    contract = validate('character-stage7-job',job)
    if options.validate_only or not contract['valid']:
        print(json.dumps(contract))
        return 0 if contract['valid'] else 2
    try:
        report = benchmark(job)
    except OpError as error:
        print(json.dumps({'code':error.code,'message':str(error),'hint':error.hint}))
        return 1
    write_json(OUTPUT/'report.json',report)
    print(json.dumps(report.get('quality',report),ensure_ascii=True))
    return int(report['status']=='failed')


if __name__=='__main__':
    raise SystemExit(main())
