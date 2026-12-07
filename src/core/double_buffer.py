"""双缓冲环形队列：采集（生产者）与 flush（消费者）互不阻塞。

设计（冻结区语义）：
- active 块由采集线程写（短锁），swap 后整块交给 flushing；
- flush 侧 drain 快照块，不持有 active 的锁；
- 满时按 evict_key 丢权重最低者（遥测可丢），不阻塞生产者；
  evict_key=None 时退化为 FIFO（丢最老）；
- evict_key 由调用方注入：浏览器采集传 duration_ms——满时丢短停留
  （大概率为分页/跳过），保住高价值事件。
flush 线程化是预留扩展点：当前由 collector 同周期 swap+drain。
"""
from __future__ import annotations

import threading
from typing import Callable, Generic, TypeVar

T = TypeVar("T")


class DoubleBuffer(Generic[T]):
    def __init__(
        self,
        capacity: int,
        evict_key: Callable[[T], float] | None = None,
    ) -> None:
        if capacity < 2:
            # 双缓冲需要 active+flushing 两块，容量 <2 违背设计意图
            # （capacity=1 技术上可跑，但无重叠余量，失去双缓冲意义）
            raise ValueError(
                f"capacity must be >= 2 (double buffer needs active+flushing "
                f"headroom), got {capacity}"
            )
        self._capacity = capacity
        self._evict_key = evict_key  # None = FIFO
        self._lock = threading.Lock()
        self._active: list[T] = []
        self._flushing: list[T] = []
        self.dropped: int = 0

    def push(self, item: T) -> None:
        with self._lock:
            if len(self._active) >= self._capacity:
                if self._evict_key is None:
                    self._active.pop(0)  # FIFO：丢最老
                else:
                    # 质量感知驱逐：丢 evict_key 最小者（短停留）
                    victim = min(
                        range(len(self._active)),
                        key=lambda i: self._evict_key(self._active[i]),
                    )
                    del self._active[victim]
                self.dropped += 1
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

    def take_all(self) -> list[T]:
        """原子取走 active+flushing 全部并清空（接收端批量落盘用）。"""
        with self._lock:
            out = self._flushing + self._active
            self._flushing = []
            self._active = []
            return out

    @property
    def pending(self) -> int:
        with self._lock:
            return len(self._active) + len(self._flushing)
