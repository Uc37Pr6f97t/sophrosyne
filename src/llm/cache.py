"""结果缓存端口与实现。

键由 `tasks.run_task` 计算（任务名 + 版本 + 模型 + 输入的 sha256）。
默认实现是**进程内**缓存：不动 SQLite schema（迁移属冻结区，需另提需求）。
"""
from __future__ import annotations

from collections import OrderedDict
from typing import Protocol, runtime_checkable


@runtime_checkable
class Cache(Protocol):
    def get(self, key: str) -> str | None: ...
    def set(self, key: str, value: str) -> None: ...


class NullCache:
    """不缓存（`cache: false` 或测试用）。"""

    def get(self, key: str) -> str | None:
        return None

    def set(self, key: str, value: str) -> None:
        return None


class InMemoryCache:
    """LRU 上界的进程内缓存（重启即失效；已知限制见 CONTRACT.md）。"""

    def __init__(self, max_entries: int = 512) -> None:
        self._max = max(1, int(max_entries))
        self._data: "OrderedDict[str, str]" = OrderedDict()

    def get(self, key: str) -> str | None:
        val = self._data.get(key)
        if val is not None:
            self._data.move_to_end(key)
        return val

    def set(self, key: str, value: str) -> None:
        self._data[key] = value
        self._data.move_to_end(key)
        while len(self._data) > self._max:
            self._data.popitem(last=False)

    def __len__(self) -> int:
        return len(self._data)
