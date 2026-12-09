"""Bounded operation-local reuse of pure verification, never durable trust flags."""

import marshal
from contextvars import ContextVar
from copy import deepcopy
from functools import wraps

_active = ContextVar("reconstruction_verification", default=None)


def verification_session(function):
    """Discard all reuse on exit; nested calls share only this operation's work."""

    @wraps(function)
    def wrapped(*args, **kwargs):
        if _active.get() is not None:
            return function(*args, **kwargs)
        token = _active.set({})
        try:
            return function(*args, **kwargs)
        finally:
            _active.reset(token)

    return wrapped


def reuse_verified(key, compute, copy_result):
    """Only successful checks of exact bytes and verified immutable bases are reused."""
    cache = _active.get()
    if cache is None:
        return compute()

    def byte_weight(value):
        return (
            len(value)
            if type(value) is bytes
            else sum(map(byte_weight, value))
            if type(value) is tuple
            else 0
        )

    weight = byte_weight(key) * 6
    if weight > 128_000_000:
        return compute()
    if key not in cache:
        while cache and (
            len(cache) >= 16
            or sum(row[0] for row in cache.values()) + weight > 128_000_000
        ):
            cache.pop(next(iter(cache)))
        cache[key] = (weight, compute())
    return copy_result(cache[key][1])


def fast_copy(value):
    """Independent copy of plain data via marshal (much faster than deepcopy);
    falls back to deepcopy for values marshal cannot carry."""
    try:
        return marshal.loads(marshal.dumps(value))
    except ValueError:
        return deepcopy(value)
