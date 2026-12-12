"""A memo for values that are expensive to build and shared by every request of a running API.

functools.cache and lru_cache do not stop two threads from computing the same value at once: each thread that
misses runs the function, and the first ones to arrive after a restart all do the same minutes of work and hold
the same memory. `shared_cache` is a drop-in replacement (same cache_info() and cache_clear()) that is
single-flight: the first caller of a key computes it, later callers of that key wait for its result (or its error).
A cache_clear() while a value is being computed lets that computation finish but does not store its result.
With ttl (seconds, or a function returning seconds, read on each call) an entry is used for that long only; ttl 0
keeps nothing but still lets concurrent callers share one computation.
"""
from __future__ import annotations

import threading
import time
from collections import OrderedDict
from functools import _CacheInfo, wraps

_KW = object()


class _Flight:
    __slots__ = ("done", "error", "value")

    def __init__(self):
        self.done = threading.Event()
        self.value = None
        self.error: BaseException | None = None


def shared_cache(fn=None, *, maxsize: int | None = None, ttl=None):
    """@shared_cache or @shared_cache(maxsize=N, ttl=S): a thread-safe, single-flight lru_cache (maxsize None =
    unbounded, ttl None = entries never expire)."""
    def deco(f):
        data: OrderedDict = OrderedDict()
        flights: dict = {}
        lock = threading.Lock()
        stats = {"hits": 0, "misses": 0, "generation": 0}

        @wraps(f)
        def wrapper(*args, **kwargs):
            key = (*args, _KW, *sorted(kwargs.items())) if kwargs else args
            life = ttl() if callable(ttl) else ttl
            now = time.monotonic()
            with lock:
                if key in data:
                    born, value = data[key]
                    if life is None or now - born < life:
                        stats["hits"] += 1
                        data.move_to_end(key)
                        return value
                    del data[key]
                flight = flights.get(key)
                owner = flight is None
                if owner:
                    stats["misses"] += 1
                    flight = flights[key] = _Flight()
                    generation = stats["generation"]
            if not owner:
                flight.done.wait()
                if flight.error is not None:
                    raise flight.error
                return flight.value
            try:
                flight.value = f(*args, **kwargs)
            except BaseException as e:
                flight.error = e
                raise
            else:
                with lock:
                    if stats["generation"] == generation and (life is None or life > 0):   # not cleared meanwhile
                        data[key] = (now, flight.value)
                        if life is not None:                   # drop expired entries, so they hold no memory
                            for k in [k for k, (born, _) in data.items() if now - born >= life and k != key]:
                                del data[k]
                        if maxsize is not None and len(data) > maxsize:
                            data.popitem(last=False)
            finally:
                with lock:
                    if flights.get(key) is flight:
                        del flights[key]
                flight.done.set()
            return flight.value

        def cache_info() -> _CacheInfo:
            with lock:
                return _CacheInfo(stats["hits"], stats["misses"], maxsize, len(data))

        def cache_clear() -> None:
            with lock:
                data.clear()
                flights.clear()                                  # later callers start afresh, on the new data
                stats["hits"] = stats["misses"] = 0
                stats["generation"] += 1

        wrapper.cache_info = cache_info
        wrapper.cache_clear = cache_clear
        wrapper.cache_parameters = lambda: {"maxsize": maxsize, "typed": False, "ttl": ttl}
        return wrapper

    return deco(fn) if fn is not None else deco
