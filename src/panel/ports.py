"""面板依赖的端口（Protocol）。面板只依赖这些抽象，不依赖 `summarize` / `llm` 的具体实现（DIP）。"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@runtime_checkable
class DataSource(Protocol):
    """只读取数端口（面板永不写 `events`）。"""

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

    def events(self, ts_from: str, ts_to: str, limit: int = 500) -> list[dict]:
        """区间原始事件（含解析后的 `meta`）；面板只用其中的 L1 字段。"""
        ...


@runtime_checkable
class ReportWriter(Protocol):
    """报告写入端口（面板**唯一**的写操作；frozen 时写入被拒绝）。"""

    def put_report(self, day: str, narrative: str, origin: str = "agent") -> bool: ...


@dataclass(frozen=True)
class ReportDraft:
    """引擎产出的一版日报。`origin` ∈ {`agent`（LLM 叙事）, `template`（无 LLM 基线兜底）}。"""

    narrative: str
    origin: str
    degraded: str | None = None  # 降级原因（如 LLM 不可用 → 回落模板）


@runtime_checkable
class ReportEngine(Protocol):
    """日报出稿端口（LLM / 模板兜底由组合根实现；面板不 import `llm`）。"""

    def draft(self, payload: dict) -> ReportDraft: ...


@runtime_checkable
class SubjectNamer(Protocol):
    """可选的展示名增强端口（LLM 不可用时返回 None，调用方回落原名）。"""

    def name(self, items: list[dict]) -> dict[str, str] | None: ...
