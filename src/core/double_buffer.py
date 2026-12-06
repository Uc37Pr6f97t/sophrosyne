"""双缓冲环形队列：采集（生产者）与 flush（消费者）互不阻塞。

设计（冻结区语义）：
- active 块由采集线程写（短锁），swap 后整块交给 flushing；
- flush 侧 drain 快照块，不持有 active 的锁；
- 满时丢最老并计数（遥测数据可丢），不阻塞生产者。
flush 线程化是预留扩展点：当前由 collector 同周期 swap+drain。
"""
from __future__ import annotations

import threading
from typing import Generic, TypeVar

T = TypeVar("T")


class DoubleBuffer(Generic[T]):
    def __init__(self, capacity: int) -> None:
        if capacity < 2:
            # 双缓冲需要 active+flushing 两块，容量 <2 违背设计意图
            # （capacity=1 技术上可跑，但无重叠余量，失去双缓冲意义）
            raise ValueError(
                f"capacity must be >= 2 (double buffer needs active+flushing "
                f"headroom), got {capacity}"
            )
        self._capacity = capacity
        self._lock = threading.Lock()
        self._active: list[T] = []
        self._flushing: list[T] = []
        self.dropped: int = 0

    def push(self, item: T) -> None:
        with self._lock:
            if len(self._active) >= self._capacity:
                self._active.pop(0)  # 丢最老，遥测可丢
                self.dropped += 1
                return
            self._active.append(item)

    def swap(self) -> list[T] | None:
        """active 非空则整体交换到 flushing，返回 flushing 块；否则 None。"""
        with self._lock:
            if not self._active:
                return None
            self._flushing = self._active
            self._active = []
            return self._flushing

    def drain(self) -> list[T]:
        """取走并清空 flushing 块（flush 侧调用）。"""
        with self._lock:
            out, self._flushing = self._flushing, []
            return out

    @property
    def pending(self) -> int:
        with self._lock:
            return len(self._active) + len(self._flushing)
