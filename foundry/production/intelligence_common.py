"""Shared contracts for Stage 3 production intelligence."""
from __future__ import annotations

from functools import wraps
import hashlib
import json
import re

from ..modeling.registry import OpError, op
from .native_engines import OBJ

PROFILES = ('prototype', 'production', 'frontier')
PILLARS = ('geometry', 'materials', 'motion', 'environment', 'gameplay', 'interface')
LIMIT = 262144


def require(condition, message, hint='inspect the operation contract and its example', code='E_INTEL_INPUT'):
    if not condition:
        raise OpError(code, message, hint)


def intel(name, summary, returns, checks, *, namespace='intel', lane='X'):
    def decorate(fn):
        @wraps(fn)
        def checked(spec):
            try:
                require(isinstance(spec, dict), 'spec must be an object')
                return fn(spec)
            except (KeyError, IndexError, ValueError, TypeError, AttributeError, OverflowError):
                raise OpError('E_INTEL_INPUT', f'invalid data for {namespace}.{name}', 'check the registered input example') from None
        return op(namespace+'.'+name, lane, summary, {'spec':OBJ}, {'type':'object', 'doc':returns}, checks, [
            {'code':'E_INTEL_INPUT', 'when':'a production intelligence input is invalid', 'hint':'fix the named field using the example'},
            {'code':'E_INTEL_CONFLICT', 'when':'approved decision, graph or memory revision conflicts', 'hint':'reconcile the existing revision before writing'},
            {'code':'E_INTEL_STORAGE', 'when':'a local record or receipt is missing, altered or inaccessible', 'hint':'verify the workspace and artifact hash'},
        ])(checked)
    return decorate


def key(value, label='identifier'):
    require(isinstance(value,str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,63}',value), f'invalid {label}')
    return value


def word(value, label, limit=500):
    require(isinstance(value,str) and 0<len(value.strip())<=limit, f'{label} requires nonempty text up to {limit} characters')
    return value.strip()


def rows(value, label, limit=96):
    require(isinstance(value,list) and len(value)<=limit, f'{label} requires at most {limit} items')
    return value


def mapping(value, label):
    require(isinstance(value,dict),f'{label} must be an object')
    return value


def integer(value, label, low, high):
    require(type(value) is int and low<=value<=high,f'{label} requires an integer in [{low}, {high}]')
    return value


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()).hexdigest()


def hash_value(value, label):
    require(isinstance(value,str) and re.fullmatch('[a-f0-9]{64}',value),f'{label} requires a lowercase SHA-256')
    return value


def receipt(schema, body):
    payload={'schema':f'aaa-foundry/{schema}/1',**body}
    return {**payload,'sha256':digest(payload)}


def checked_receipt(value, schema):
    value=mapping(value,schema)
    require(value.get('schema')==f'aaa-foundry/{schema}/1' and value.get('sha256')==digest({k:v for k,v in value.items() if k!='sha256'}),
            f'{schema} content hash or schema mismatch')
    return value
