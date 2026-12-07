# -*- coding: utf-8 -*-
"""DoubleBuffer 单测：容量校验、交换/drain、FIFO 与按权重驱逐。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from core.double_buffer import DoubleBuffer


class Ev:
    def __init__(self, dur: int) -> None:
        self.duration_ms = dur


def test_capacity_validation():
    try:
        DoubleBuffer(1)
        raise AssertionError("应拒绝 capacity<2")
    except ValueError as e:
        assert "must be >= 2" in str(e) and "got 1" in str(e)


def test_swap_drain_basic():
    b = DoubleBuffer[Ev](2)
    b.push(Ev(10))
    got = b.swap()
    assert got is not None and len(got) == 1 and got[0].duration_ms == 10
    assert len(b.drain()) == 1  # 取走 flushing 块
    assert b.drain() == []  # 再取已空
    b.push(Ev(20))
    assert b.pending == 1  # 在 active 里
    assert b.swap() is not None
    assert len(b.drain()) == 1


def test_fifo_eviction_default():
    b = DoubleBuffer[Ev](3)
    b.push(Ev(10)); b.push(Ev(20)); b.push(Ev(30))
    assert b.dropped == 0
    b.push(Ev(40))  # 满 → 丢最老(10)
    assert b.swap() is not None
    evs = b.drain()
    assert [e.duration_ms for e in evs] == [20, 30, 40]
    assert b.dropped == 1


def test_weighted_eviction():
    b = DoubleBuffer[Ev](3, evict_key=lambda e: e.duration_ms)
    b.push(Ev(10)); b.push(Ev(20)); b.push(Ev(30))
    b.push(Ev(5))   # 满 → 丢 duration 最小者(10)，5 留下
    assert b.swap() is not None
    evs = b.drain()
    assert [e.duration_ms for e in evs] == [20, 30, 5]
    assert b.dropped == 1


def test_weighted_eviction_preserves_long_stay():
    b = DoubleBuffer[Ev](2, evict_key=lambda e: e.duration_ms)
    b.push(Ev(600_000))  # 10 分钟长停留
    b.push(Ev(1_000))    # 1 秒短停留
    b.push(Ev(2_000))    # 满 → 丢 1s，保住 10min
    assert b.swap() is not None
    evs = b.drain()
    assert [e.duration_ms for e in evs] == [600_000, 2_000]


def test_take_all():
    b = DoubleBuffer[Ev](3)
    b.push(Ev(1)); b.push(Ev(2))
    b.swap()           # 1,2 → flushing
    b.push(Ev(3))      # active=[3]
    got = b.take_all()
    assert [e.duration_ms for e in got] == [1, 2, 3]
    assert b.pending == 0


if __name__ == "__main__":
    import traceback

    fns = [(k, v) for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = 0
    for name, fn in fns:
        try:
            fn()
            print(f"PASS {name}")
        except AssertionError:
            failed += 1
            print(f"FAIL {name}")
            traceback.print_exc()
    raise SystemExit(1 if failed else 0)
