"""Shared JSON entry for Stage 2 skills."""
import argparse
import json
from pathlib import Path

from ..modeling.registry import OpError
from .native_fixture import fixture_package
from .native_jobs import prepare_project, unreal_execute
from .reference_compiler import compile_asset


def main(engine):
    parser=argparse.ArgumentParser(description='Run a scoped Foundry native Stage 2 operation.')
    if engine is None:
        parser.add_argument('--input',type=Path)
    else:
        parser.add_argument('--prepare',action='store_true')
        parser.add_argument('--input',type=Path,help='a JSON native-stage2-request package with project-local texture root')
        if engine=='unreal':
            parser.add_argument('--run-job')
            parser.add_argument('--authorize',action='store_true')
            parser.add_argument('--experimental',action='store_true')
        else:
            parser.add_argument('--profile',choices=['urp','hdrp'],default=None)
    args=parser.parse_args()
    try:
        if args.input:
            data=json.loads(args.input.read_text(encoding='utf-8-sig'))
        else:
            data={}
        if engine is None:
            result=compile_asset(data if args.input else fixture_package({})['reference'])
        elif engine=='unreal' and args.run_job:
            result=unreal_execute({'execute':True,'job':args.run_job,'authorized':args.authorize,
                                   'experimental_opt_in':args.experimental})
        else:
            if engine=='unity' and args.profile: data['profile']=args.profile
            result=prepare_project({**data,'engine':engine,'preview':not args.prepare})
        print(json.dumps(result))
        return 0 if result.get('status') not in ('deferred','failed') else 1
    except (OpError,OSError,ValueError,TypeError) as exc:
        error=exc.as_dict() if isinstance(exc,OpError) else {'code':'E_NATIVE_INPUT','message':str(exc),'hint':'use a readable JSON input'}
        print(json.dumps({'error':error}))
        return 2
