"""事件契约 v3：通用事件信封（多源共用）。

公共列：source / event_id / ts / duration_ms / duration_kind；
主体：subject_type / subject_name / subject_title（web=域名、app=进程名…）；
源特有字段：meta（dict，如 url/transition/pid/file_path）；
幂等键：(source, event_id)。
schema 属冻结区，见 docs/目录规则.md §7 与 src/summarize/CONTRACT.md。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class Event:
    source: str
    event_id: str | None
    ts: datetime
    duration_ms: int = 0
    duration_kind: str = "attention"
    subject_type: str = ""
    subject_name: str = ""
    subject_title: str = ""
    meta: dict[str, Any] = field(default_factory=dict)
    profile: str = ""
