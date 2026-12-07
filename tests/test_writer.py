# -*- coding: utf-8 -*-
"""writer 单测：落库、event_id 幂等、duration_kind 持久化。"""
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from core.events import Event
from core.writer import EventWriter


def _ev(eid="e1", dur=1000, kind="attention"):
    return Event(
        source="browser-ext", ts=datetime(2026, 12, 7, 6, 0, tzinfo=timezone.utc),
        url="https://a.com/", domain="a.com", title="A", duration_ms=dur,
        transition=0, profile="chrome:Default", visit_id=None, event_id=eid,
        duration_kind=kind,
    )


def test_flush_and_dedup():
    db = tempfile.mktemp(suffix=".db")
    w = EventWriter(db)
    assert w.flush([_ev("e1"), _ev("e2")]) == 2
    # 重复 event_id 幂等
    assert w.flush([_ev("e1")]) == 0
    import sqlite3
    con = sqlite3.connect(db)
    assert con.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 2
    row = con.execute("SELECT duration_kind FROM events WHERE event_id='e1'").fetchone()
    assert row[0] == "attention"


def test_legacy_visit_id_still_supported():
    db = tempfile.mktemp(suffix=".db")
    w = EventWriter(db)
    ev = Event(
        source="browser", ts=datetime(2026, 12, 7, 6, 0, tzinfo=timezone.utc),
        url="https://a.com/", domain="a.com", title="A", duration_ms=1000,
        transition=0, profile="chrome:Default", visit_id=42, duration_kind="page_open",
    )
    assert w.flush([ev]) == 1
    assert w.flush([ev]) == 0  # (source,profile,visit_id) 幂等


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
