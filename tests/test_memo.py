"""engine/memo.py: a thread-safe, single-flight replacement for functools.cache / lru_cache."""
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from engine.memo import shared_cache


def test_concurrent_first_calls_compute_once():
    calls = []

    @shared_cache
    def build(x):
        calls.append(x)
        time.sleep(0.2)
        return [x]

    with ThreadPoolExecutor(8) as ex:
        got = list(ex.map(build, [1] * 8))
    assert calls == [1] and all(g is got[0] for g in got)
    assert build.cache_info().currsize == 1 and build.cache_info().misses == 1
    build.cache_clear()
    assert build.cache_info().currsize == 0
    build(1)
    assert calls == [1, 1]


def test_errors_reach_every_waiter_and_are_not_kept():
    calls = []

    @shared_cache
    def bad(x):
        calls.append(x)
        time.sleep(0.1)
        raise ValueError("no")

    def call(_):
        with pytest.raises(ValueError):
            bad(1)
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(call, range(4)))
    assert calls == [1]
    with pytest.raises(ValueError):
        bad(1)
    assert calls == [1, 1]                                  # not cached: tried again


def test_maxsize_and_ttl():
    calls = []
    life = {"s": 60.0}

    @shared_cache(maxsize=2, ttl=lambda: life["s"])
    def f(x, k=0):
        calls.append((x, k))
        return x

    f(1), f(2), f(1), f(3)                                  # 2 is the least recently used: dropped
    assert f.cache_info().currsize == 2
    f(2)
    assert calls == [(1, 0), (2, 0), (3, 0), (2, 0)]
    f(2, k=1)
    assert calls[-1] == (2, 1)
    life["s"] = 0.0                                         # nothing kept, nothing reused
    n = len(calls)
    f(5), f(5)
    assert len(calls) == n + 2


def test_clear_during_a_computation_does_not_store_the_old_value():
    started, release = threading.Event(), threading.Event()
    seen = []

    @shared_cache
    def f():
        seen.append(1)
        started.set()
        release.wait(2)
        return len(seen)

    t = threading.Thread(target=f)
    t.start()
    started.wait(2)
    f.cache_clear()
    release.set()
    t.join()
    assert f.cache_info().currsize == 0
