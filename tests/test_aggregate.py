# -*- coding: utf-8 -*-
"""聚合层单测：attention 口径、时区切日、分桶、Top 排序。"""
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from core.events import Event
from core.writer import EventWriter
from summarize.aggregate import aggregate_day


def _ev(domain, ts_iso, dur, kind, eid):
    return Event(
        source="browser-ext", ts=datetime.fromisoformat(ts_iso), url=f"https://{domain}/",
        domain=domain, title="t", duration_ms=dur, transition=0,
        profile="chrome:Default", event_id=eid, duration_kind=kind,
    )


def _seed(db):
    w = EventWriter(db)
    evs = [
        _ev("github.com", "2026-12-07T06:00:00+00:00", 600_000, "attention", "a1"),
        _ev("github.com", "2026-12-07T06:30:00+00:00", 300_000, "attention", "a2"),
        _ev("bilibili.com", "2026-12-07T07:00:00+00:00", 45_000, "page_open", "a3"),
        _ev("docs.python.org", "2026-12-07T08:00:00+00:00", 1_200_000, "attention", "a4"),
        # 边界：UTC 12-06T16:00 = 本地 12-07 00:00 → 计入 12-07
        _ev("edge-case.com", "2026-12-06T16:00:00+00:00", 10_000, "attention", "a5"),
        # 边界：UTC 12-07T16:00 = 本地 12-08 00:00 → 不计入 12-07
        _ev("next-day.com", "2026-12-07T16:00:00+00:00", 99_000, "attention", "a6"),
    ]
    w.flush(evs)


def test_attention_and_totals():
    db = tempfile.mktemp(suffix=".db")
    _seed(db)
    f = aggregate_day(db, "2026-12-07")
    # 只算 attention：600k+300k+1200k+10k(边界) = 2,110,000
    assert f.total_attention_ms == 2_110_000, f.total_attention_ms
    assert f.total_page_open_ms == 45_000  # page_open 不混入 attention
    assert f.visit_count == 5  # 12-07 当天 5 条（next-day 排除）
    assert f.distinct_domains == 4


def test_timezone_boundary():
    db = tempfile.mktemp(suffix=".db")
    _seed(db)
    f = aggregate_day(db, "2026-12-07")
    doms = [d[0] for d in f.by_domain]
    assert "edge-case.com" in doms  # 本地 00:00 计入当天
    assert "next-day.com" not in doms  # 本地次日 00:00 排除


def test_top_and_hour_bucket():
    db = tempfile.mktemp(suffix=".db")
    _seed(db)
    f = aggregate_day(db, "2026-12-07")
    # attention 排序：docs.python.org(1.2M) > github.com(0.9M) > edge-case(10k) > bilibili(0)
    assert f.by_domain[0][0] == "docs.python.org"
    assert f.by_domain[1][0] == "github.com"
    # 本地小时桶：06:00Z=14时、06:30Z=14时、08:00Z=16时
    assert f.by_hour_ms[14] == 900_000
    assert f.by_hour_ms[16] == 1_200_000


if __name__ == "__main__":
    import traceback

    fns = [(k, v) for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = 0
    for name, fn in fns:
        try:
            fn()
            print(f"PASS {name}")
        except AssertionError:
            failed += 1
            print(f"FAIL {name}")
            traceback.print_exc()
    raise SystemExit(1 if failed else 0)
