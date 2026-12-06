"""Shared command-line entry for the two read-only native preflight skills."""
import argparse
import json

from ..modeling.registry import OpError
from .native_engines import inspect


def main(engine):
    parser=argparse.ArgumentParser(description=f'Inspect one {engine} project without opening an editor.')
    parser.add_argument('--project',required=True)
    args=parser.parse_args()
    try:
        print(json.dumps(inspect({'engine':engine,'project':args.project})))
        return 0
    except OpError as exc:
        print(json.dumps({'error':exc.as_dict()}))
        return 2
