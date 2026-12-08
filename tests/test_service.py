# -*- coding: utf-8 -*-
"""S-18：Service.list_days 按配置时区（+8）切日，与 day_bounds 口径一致。"""
import sys
import tempfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from appconfig import ReportCfg
from core.events import Event
from core.writer import EventWriter
from summarize.service import Service


def _ev(eid, ts_iso):
    return Event(source="browser-ext", event_id=eid, ts=datetime.fromisoformat(ts_iso),
                 duration_ms=1000, duration_kind="attention", subject_type="web",
                 subject_name="a.com", subject_title="t")


def test_list_days_uses_local_tz():
    db = tempfile.mktemp(suffix=".db")
    EventWriter(db).flush([
        _ev("a", "2026-12-07T06:00:00+00:00"),   # 北京 12-07 14:00 → 12-07
        _ev("b", "2026-12-07T16:30:00+00:00"),   # 北京 12-08 00:30 → 12-08（UTC 日期是 12-07）
    ])
    svc = Service(db, ReportCfg(tz_offset_hours=8))
    days = svc.list_days()
    assert days == ["2026-12-07", "2026-12-08"], days
    # 若按 UTC 切日，只会得到 ["2026-12-07"]——这正是 S-18 要修的不一致


def test_day_start_hour_shifts_day():
    db = tempfile.mktemp(suffix=".db")
    EventWriter(db).flush([
        _ev("a", "2026-12-08T18:00:00+00:00"),  # 北京 12-09 02:00
        _ev("b", "2026-12-09T01:00:00+00:00"),  # 北京 12-09 09:00
    ])
    # 起点 8 点：A(02:00) 归前一天 12-08；B(09:00) 归 12-09
    svc8 = Service(db, ReportCfg(tz_offset_hours=8, day_start_hour=8))
    assert svc8.list_days() == ["2026-12-08", "2026-12-09"], svc8.list_days()
    # 起点 0 点（自然日）：两条都在 12-09
    svc0 = Service(db, ReportCfg(tz_offset_hours=8, day_start_hour=0))
    assert svc0.list_days() == ["2026-12-09"], svc0.list_days()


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
