"""面板依赖的端口（Protocol）。面板只依赖这些抽象，不依赖 `summarize` / `llm` 的具体实现（DIP）。"""
from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class DataSource(Protocol):
    """只读取数端口（面板永不写库）。"""

    def today(self) -> str:
        """按报表时区返回今天（YYYY-MM-DD）。"""
        ...

    def day_bounds(self, day: str) -> tuple[str, str]:
        """某天的 [起, 止) UTC ISO 边界（按报表时区切日）。"""
        ...

    def facts(self, ts_from: str, ts_to: str, group_by: str = "subject") -> dict:
        """区间事实（结构同 `summarize.aggregate.Facts.to_dict()`）。"""
        ...

    def report(self, day: str) -> dict | None:
        """某天报告（无则 None）。"""
        ...


@runtime_checkable
class SubjectNamer(Protocol):
    """可选的展示名增强端口（LLM 不可用时返回 None，调用方回落原名）。"""

    def name(self, items: list[dict]) -> dict[str, str] | None: ...
