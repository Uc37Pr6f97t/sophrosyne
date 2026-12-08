"""聚合层：events → 区间事实（确定性 SQL/Python，纯函数，服务侧）。

口径：
- total_ms：所有事件 duration 之和；attention_ms：仅 duration_kind=="attention"；
- group_by ∈ {subject, subject_type, source, hour}；
- 日期/小时按配置时区（默认 +08:00，中国无 DST）；
- 每次全量重算、无累积误差。
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

_GROUP_COL = {
    "subject": "subject_name",
    "subject_type": "subject_type",
    "source": "source",
    "hour": "__hour",
}


@dataclass
class Facts:
    ts_from: str
    ts_to: str
    group_by: str
    total_ms: int = 0
    attention_ms: int = 0
    event_count: int = 0
    # [{key, total_ms, attention_ms, count}]
    groups: list = field(default_factory=list)
    by_hour_ms: list = field(default_factory=lambda: [0] * 24)           # 全部事件时长（含非 attention）
    by_hour_attention_ms: list = field(default_factory=lambda: [0] * 24)  # 仅 attention（纯前台停留口径）

    def to_dict(self) -> dict:
        return {
            "ts_from": self.ts_from,
            "ts_to": self.ts_to,
            "group_by": self.group_by,
            "total_ms": self.total_ms,
            "attention_ms": self.attention_ms,
            "event_count": self.event_count,
            "groups": self.groups,
            "by_hour_ms": self.by_hour_ms,
            "by_hour_attention_ms": self.by_hour_attention_ms,
        }


def day_bounds_utc(day: str, off_h: int = 8, start_h: int = 0) -> tuple[str, str]:
    """'第 day 天' 的 UTC 区间 = 本地 [day start_h:00, 次日 start_h:00)。
    start_h=0 为自然日；start_h=8 使当地 08:00→次日 08:00 为一天（夜班凌晨归前一天）。"""
    from datetime import date, time

    d = date.fromisoformat(day)
    tz = timezone(timedelta(hours=off_h))
    start_local = datetime.combine(d, time(hour=start_h), tzinfo=tz)
    end_local = start_local + timedelta(days=1)
    return start_local.astimezone(timezone.utc).isoformat(), end_local.astimezone(timezone.utc).isoformat()


def aggregate_range(
    db_path: str,
    ts_from: str,
    ts_to: str,
    group_by: str = "subject",
    off_h: int = 8,
    limit: int = 50,
) -> Facts:
    if group_by not in _GROUP_COL:
        raise ValueError(f"group_by must be one of {list(_GROUP_COL)}")
    from pathlib import Path

    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(db_path))
    con.execute("PRAGMA busy_timeout=5000")
    try:
        rows = con.execute(
            "SELECT subject_type, subject_name, source, ts, duration_ms, duration_kind "
            "FROM events WHERE ts >= ? AND ts < ?",
            (ts_from, ts_to),
        ).fetchall()
    finally:
        con.close()

    facts = Facts(ts_from=ts_from, ts_to=ts_to, group_by=group_by)
    tz = timezone(timedelta(hours=off_h))
    agg: dict[str, dict] = {}

    for stype, sname, source, ts, dur, kind in rows:
        dur = dur or 0
        is_att = kind == "attention"
        facts.event_count += 1
        facts.total_ms += dur
        if is_att:
            facts.attention_ms += dur
        if group_by == "subject":
            key = sname or "(unknown)"
        elif group_by == "subject_type":
            key = stype or "(unknown)"
        elif group_by == "source":
            key = source or "(unknown)"
        else:  # hour
            key = str(datetime.fromisoformat(ts).astimezone(tz).hour)
        g = agg.setdefault(key, {"key": key, "total_ms": 0, "attention_ms": 0, "count": 0})
        g["total_ms"] += dur
        g["attention_ms"] += dur if is_att else 0
        g["count"] += 1
        hh = datetime.fromisoformat(ts).astimezone(tz).hour
        facts.by_hour_ms[hh] += dur
        if is_att:
            facts.by_hour_attention_ms[hh] += dur

    groups = sorted(agg.values(), key=lambda g: (-g["attention_ms"], -g["total_ms"]))
    facts.groups = groups[:limit]
    return facts


class Aggregator:
    """注入配置的聚合器（组合根创建后下传；组件不依赖全局配置）。"""

    def __init__(self, report_cfg) -> None:
        self.tz = report_cfg.tz_offset_hours
        self.day_start_hour = getattr(report_cfg, "day_start_hour", 0)
        self.top_n = report_cfg.aggregate_top_n

    def day_bounds(self, day: str) -> tuple[str, str]:
        return day_bounds_utc(day, self.tz, self.day_start_hour)

    def range(self, db_path: str, ts_from: str, ts_to: str, group_by: str = "subject") -> "Facts":
        return aggregate_range(db_path, ts_from, ts_to, group_by, off_h=self.tz, limit=self.top_n)

