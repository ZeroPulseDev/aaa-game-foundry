"""Validation shared by the graphics and material contracts."""
from functools import wraps

from ..modeling.registry import OpError, op
from .world_common import array, identifier, integer, items, mapping, number, require

OBJECT = {'type': 'object'}
LIST = {'type': 'list'}


def graphics_op(name, summary, params, result, validation):
    register = op(name, 'M' if name.startswith('material.') else 'Q', summary, params,
                  {'type': 'object', 'doc': result}, validation=validation,
                  failure_modes=[{'code': 'E_WORLD', 'when': 'graphics input violates a nested data contract',
                                  'hint': 'inspect the named field and the runnable operation example'},
                                 {'code': 'E_BUDGET', 'when': 'work exceeds the reference resource bounds',
                                  'hint': 'reduce the texture dimensions, scene size or sample count'}])

    def decorate(fn):
        @wraps(fn)
        def checked(*args, **kwargs):
            for key, value in {**dict(zip(params, args)), **kwargs}.items():
                if params[key]['type'] == 'object' and (value is not None or 'default' not in params[key]):
                    mapping(value, key)
            try:
                return fn(*args, **kwargs)
            except (KeyError, TypeError, ValueError, IndexError, AttributeError, OverflowError) as exc:
                raise OpError('E_WORLD', f'{name} received invalid data ({str(exc)[:140]})',
                              'compare the input to the operation contract and example') from exc
        return register(checked)
    return decorate
