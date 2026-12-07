"""聚合层：events → 当日事实（纯函数 + SQL，零 LLM、零累积误差）。

口径：
- 只把 duration_kind=="attention" 计入"真实停留"（attention）；page_open 单独统计不混入；
- 按本地时区（默认东八区固定 +08:00，中国无 DST）切日；
- 每次全量重算，无状态、可幂等，供报告"事实层"使用。
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone

CHINA_OFFSET_HOURS = 8


@dataclass
class DayFacts:
    day: str
    total_attention_ms: int = 0
    total_page_open_ms: int = 0
    visit_count: int = 0
    distinct_domains: int = 0
    # [[domain, attention_ms, visit_count], ...] 按 attention_ms 降序
    by_domain: list = field(default_factory=list)
    by_hour_ms: list = field(default_factory=lambda: [0] * 24)
    first_ts: str | None = None
    last_ts: str | None = None

    def to_dict(self) -> dict:
        return {
            "day": self.day,
            "total_attention_ms": self.total_attention_ms,
            "total_page_open_ms": self.total_page_open_ms,
            "visit_count": self.visit_count,
            "distinct_domains": self.distinct_domains,
            "by_domain": self.by_domain,
            "by_hour_ms": self.by_hour_ms,
            "first_ts": self.first_ts,
            "last_ts": self.last_ts,
        }


def _boundaries(day: date, off_h: int) -> tuple[str, str]:
    tz = timezone(timedelta(hours=off_h))
    start = datetime.combine(day, time.min, tzinfo=tz).astimezone(timezone.utc)
    end = (datetime.combine(day, time.min, tzinfo=tz) + timedelta(days=1)).astimezone(
        timezone.utc
    )
    return start.isoformat(), end.isoformat()


def aggregate_day(
    db_path: str,
    day: str | date,
    off_h: int = CHINA_OFFSET_HOURS,
    top_n: int = 20,
) -> DayFacts:
    if isinstance(day, str):
        day = date.fromisoformat(day)
    start_iso, end_iso = _boundaries(day, off_h)
    con = sqlite3.connect(str(db_path))
    try:
        rows = con.execute(
            "SELECT domain, ts, duration_ms, duration_kind FROM events "
            "WHERE ts >= ? AND ts < ?",
            (start_iso, end_iso),
        ).fetchall()
    finally:
        con.close()

    facts = DayFacts(day=day.isoformat())
    tz = timezone(timedelta(hours=off_h))
    dom_ms: dict[str, int] = {}
    dom_cnt: dict[str, int] = {}
    stamps: list[datetime] = []

    for domain, ts, dur, kind in rows:
        dur = dur or 0
        is_att = kind == "attention"
        facts.visit_count += 1
        if is_att:
            facts.total_attention_ms += dur
        else:
            facts.total_page_open_ms += dur
        dom_ms[domain] = dom_ms.get(domain, 0) + (dur if is_att else 0)
        dom_cnt[domain] = dom_cnt.get(domain, 0) + 1
        dt = datetime.fromisoformat(ts).astimezone(tz)
        facts.by_hour_ms[dt.hour] += dur if is_att else 0
        stamps.append(dt)

    items = sorted(dom_ms.items(), key=lambda x: (-x[1], -dom_cnt[x[0]]))[:top_n]
    facts.by_domain = [[d, ms, dom_cnt[d]] for d, ms in items]
    facts.distinct_domains = len(dom_ms)
    if stamps:
        facts.first_ts = min(stamps).isoformat()
        facts.last_ts = max(stamps).isoformat()
    return facts
