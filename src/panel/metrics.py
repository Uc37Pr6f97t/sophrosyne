"""面板的纯函数指标组装（无 IO、无全局状态，便于单测）。

口径说明（与 `summarize.aggregate` 一致，不另立口径）：
- `total_ms` = 全部事件时长；`attention_ms` = 仅 `duration_kind == "attention"`；
- `by_hour_ms` 来自 `Facts`，是**全部事件**的按小时时长（aggregate 未按 duration_kind 拆分，
  已提需求；面板如实标注为"记录时长"）。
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
    by_hour = list(facts.get("by_hour_ms") or [0] * 24)
    by_hour = (by_hour + [0] * 24)[:24]
    active = sum(1 for v in by_hour if v > 0)
    return {
        "day": day,
        "weekday": date.fromisoformat(day).weekday(),
        "total_ms": int(facts.get("total_ms") or 0),
        "attention_ms": int(facts.get("attention_ms") or 0),
        "event_count": int(facts.get("event_count") or 0),
        "by_hour": by_hour,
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


def build_weekday_hour(day_rows: list[dict]) -> dict:
    """星期 × 小时矩阵（7 行 × 24 列，行为 WEEKDAYS 顺序）。"""
    matrix = [[0] * 24 for _ in range(7)]
    for row in day_rows:
        w = int(row["weekday"])
        for hour, ms in enumerate(row["by_hour"]):
            matrix[w][hour] += int(ms)
    max_ms = max((v for line in matrix for v in line), default=0)
    return {
        "hours": list(range(24)),
        "weekdays": list(WEEKDAYS),
        "matrix": matrix,
        "max_ms": max_ms,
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
