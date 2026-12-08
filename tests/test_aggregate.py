# -*- coding: utf-8 -*-
"""聚合层单测（通用）：attention 口径、时区切日、分桶、Top 排序。"""
import sys
import tempfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from core.events import Event
from core.writer import EventWriter
from summarize.aggregate import aggregate_range, day_bounds_utc


def _ev(name, ts_iso, dur, kind, eid):
    return Event(
        source="browser-ext", event_id=eid, ts=datetime.fromisoformat(ts_iso),
        duration_ms=dur, duration_kind=kind, subject_type="web",
        subject_name=name, subject_title="t", meta={"url": f"https://{name}/"},
    )


def _seed(db):
    EventWriter(db).flush([
        _ev("github.com", "2026-12-07T06:00:00+00:00", 600_000, "attention", "a1"),
        _ev("github.com", "2026-12-07T06:30:00+00:00", 300_000, "attention", "a2"),
        _ev("bilibili.com", "2026-12-07T07:00:00+00:00", 45_000, "wallclock", "a3"),
        _ev("docs.python.org", "2026-12-07T08:00:00+00:00", 1_200_000, "attention", "a4"),
        # 边界：UTC 12-06T16:00 = 本地 12-07 00:00 → 计入
        _ev("edge-case.com", "2026-12-06T16:00:00+00:00", 10_000, "attention", "a5"),
        # 边界：UTC 12-07T16:00 = 本地 12-08 00:00 → 排除
        _ev("next-day.com", "2026-12-07T16:00:00+00:00", 99_000, "attention", "a6"),
    ])


def test_totals_and_attention():
    db = tempfile.mktemp(suffix=".db"); _seed(db)
    f = aggregate_range(db, *day_bounds_utc("2026-12-07"), group_by="subject")
    assert f.event_count == 5
    assert f.attention_ms == 2_110_000  # 不含 wallclock 45k、不含 next-day
    assert f.total_ms == 2_155_000      # 含 wallclock
    assert len(f.groups) == 4


def test_timezone_boundary():
    db = tempfile.mktemp(suffix=".db"); _seed(db)
    f = aggregate_range(db, *day_bounds_utc("2026-12-07"), group_by="subject")
    keys = [g["key"] for g in f.groups]
    assert "edge-case.com" in keys
    assert "next-day.com" not in keys


def test_top_and_hour():
    db = tempfile.mktemp(suffix=".db"); _seed(db)
    f = aggregate_range(db, *day_bounds_utc("2026-12-07"), group_by="subject")
    assert f.groups[0]["key"] == "docs.python.org"  # attention 1.2M 最大
    assert f.groups[1]["key"] == "github.com"
    assert f.by_hour_ms[14] == 900_000   # 06:00/06:30 UTC = 14 时
    assert f.by_hour_ms[16] == 1_200_000  # 08:00 UTC = 16 时
    # S-17：attention 口径单独分桶（wallclock 不计入）
    assert f.by_hour_attention_ms[14] == 900_000
    assert f.by_hour_attention_ms[16] == 1_200_000
    assert f.by_hour_ms[15] == 45_000        # wallclock 计入"全部"
    assert f.by_hour_attention_ms[15] == 0   # 但不计入 attention


def test_day_bounds_start_hour():
    # 默认 0 点：12-08 自然日 = UTC [12-07T16:00, 12-08T16:00)
    a = day_bounds_utc("2026-12-08", 8, 0)
    assert a == ("2026-12-07T16:00:00+00:00", "2026-12-08T16:00:00+00:00"), a
    # 起点 8 点：当地 12-08 08:00 = UTC 12-08T00:00 → 次日 08:00 = UTC 12-09T00:00
    b = day_bounds_utc("2026-12-08", 8, 8)
    assert b == ("2026-12-08T00:00:00+00:00", "2026-12-09T00:00:00+00:00"), b


def test_group_by_source():
    db = tempfile.mktemp(suffix=".db"); _seed(db)
    f = aggregate_range(db, *day_bounds_utc("2026-12-07"), group_by="source")
    assert f.groups[0]["key"] == "browser-ext"


if __name__ == "__main__":
    import traceback

    fns = [(k, v) for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = 0
    for name, fn in fns:
        try:
            fn(); print(f"PASS {name}")
        except AssertionError:
            failed += 1; print(f"FAIL {name}"); traceback.print_exc()
    raise SystemExit(1 if failed else 0)
