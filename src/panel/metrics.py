"""面板的纯函数指标组装（无 IO、无全局状态，便于单测）。

口径说明（与 `summarize.aggregate` 一致，不另立口径）：
- `total_ms` = 全部事件时长；`attention_ms` = 仅 `duration_kind == "attention"`；
- `by_hour` / `by_hour_attention` 来自 `Facts` 的 `by_hour_ms` / `by_hour_attention_ms`
  （S-17 已由 summarize 侧提供 attention 分桶）；热力图与时段图默认用 **attention**（页面停留），
  「有记录时段」仍按全部事件计（无记录 ≠ 未工作）。
"""
from __future__ import annotations

from datetime import date, timedelta

from .ports import DataSource

WEEKDAYS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]


def iter_days(day_from: str, day_to: str) -> list[str]:
    """闭区间日期列表（含首尾）。"""
    a, b = date.fromisoformat(day_from), date.fromisoformat(day_to)
    if a > b:
        raise ValueError("from 晚于 to")
    return [(a + timedelta(days=i)).isoformat() for i in range((b - a).days + 1)]


def day_row(day: str, facts: dict) -> dict:
    def _hours(key: str) -> list:
        raw = list(facts.get(key) or [0] * 24)
        return (raw + [0] * 24)[:24]

    by_hour = _hours("by_hour_ms")
    by_hour_attention = _hours("by_hour_attention_ms")
    active = sum(1 for v in by_hour if v > 0)
    return {
        "day": day,
        "weekday": date.fromisoformat(day).weekday(),
        "total_ms": int(facts.get("total_ms") or 0),
        "attention_ms": int(facts.get("attention_ms") or 0),
        "event_count": int(facts.get("event_count") or 0),
        "by_hour": by_hour,
        "by_hour_attention": by_hour_attention,
        "active_hours": active,
        "blank_hours": 24 - active,
    }


def build_days(source: DataSource, day_from: str, day_to: str) -> list[dict]:
    """逐日事实（当前实现按天调用 `facts`，即 N 次查询；已提需求要 `Aggregator.matrix`）。"""
    rows = []
    for day in iter_days(day_from, day_to):
        ts_from, ts_to = source.day_bounds(day)
        rows.append(day_row(day, source.facts(ts_from, ts_to, "subject")))
    return rows


def build_weekday_hour(day_rows: list[dict], key: str = "by_hour_attention") -> dict:
    """星期 × 小时矩阵（7 行 × 24 列，行为 WEEKDAYS 顺序）。

    默认用 **attention 桶**（页面停留口径）；`key="by_hour"` 则为全部事件（记录时长）。
    """
    matrix = [[0] * 24 for _ in range(7)]
    for row in day_rows:
        w = int(row["weekday"])
        for hour, ms in enumerate(row.get(key) or row["by_hour"]):
            matrix[w][hour] += int(ms)
    max_ms = max((v for line in matrix for v in line), default=0)
    return {
        "hours": list(range(24)),
        "weekdays": list(WEEKDAYS),
        "matrix": matrix,
        "max_ms": max_ms,
        "metric": "attention" if key == "by_hour_attention" else "total",
    }


def top_groups(facts: dict, limit: int) -> list[dict]:
    groups = list(facts.get("groups") or [])[: max(1, int(limit))]
    return [
        {
            "key": g.get("key"),
            "total_ms": int(g.get("total_ms") or 0),
            "attention_ms": int(g.get("attention_ms") or 0),
            "count": int(g.get("count") or 0),
        }
        for g in groups
    ]


def day_summary(facts: dict) -> dict:
    by_hour = list(facts.get("by_hour_ms") or [0] * 24)
    active = sum(1 for v in by_hour if v > 0)
    return {
        "total_ms": int(facts.get("total_ms") or 0),
        "attention_ms": int(facts.get("attention_ms") or 0),
        "event_count": int(facts.get("event_count") or 0),
        "active_hours": active,
        "blank_hours": 24 - active,
    }


def shift_day(day: str, delta: int) -> str:
    return (date.fromisoformat(day) + timedelta(days=delta)).isoformat()
