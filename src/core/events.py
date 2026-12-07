"""事件契约：采集器（扩展/未来其他源）与 writer 之间的唯一数据结构。

schema 演进（2026-12-07，扩展方案）：
- 新增 event_id：扩展事件的稳定唯一 id，作幂等键（替代 visit_id）；
- 新增 duration_kind："attention"（扩展：前台可见真值）| "page_open"（旧快照：页面开着的上限）。
- visit_id 改为可选（旧快照源用；扩展源为 None）。
schema 变更属冻结区，见 docs/目录规则.md 与变更记忆。
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Event:
    """规范化事件。所有时间均为 UTC。"""

    source: str
    ts: datetime
    url: str
    domain: str
    title: str
    duration_ms: int
    transition: int
    profile: str
    visit_id: int | None = None
    event_id: str | None = None
    duration_kind: str = "page_open"
