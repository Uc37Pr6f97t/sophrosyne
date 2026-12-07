# -*- coding: utf-8 -*-
"""writer 单测：通用信封落库、(source,event_id) 幂等、meta_json 持久化。"""
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from core.events import Event
from core.writer import EventWriter


def _ev(eid="e1", dur=1000, kind="attention", name="a.com"):
    return Event(
        source="browser-ext", event_id=eid,
        ts=datetime(2026, 12, 7, 6, 0, tzinfo=timezone.utc),
        duration_ms=dur, duration_kind=kind,
        subject_type="web", subject_name=name, subject_title="A",
        meta={"url": "https://a.com/"}, profile="chrome:Default",
    )


def test_flush_and_dedup():
    db = tempfile.mktemp(suffix=".db")
    w = EventWriter(db)
    assert w.flush([_ev("e1"), _ev("e2")]) == 2
    assert w.flush([_ev("e1")]) == 0  # (source,event_id) 幂等
    import sqlite3
    con = sqlite3.connect(db)
    assert con.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 2
    row = con.execute("SELECT subject_name, meta_json FROM events WHERE event_id='e1'").fetchone()
    assert row[0] == "a.com"
    assert "url" in row[1]


def test_same_event_id_diff_source_not_deduped():
    db = tempfile.mktemp(suffix=".db")
    w = EventWriter(db)
    e1 = _ev("e1")
    e2 = Event(source="window-agent", event_id="e1", ts=e1.ts, duration_ms=1,
               subject_type="app", subject_name="Code.exe")
    assert w.flush([e1, e2]) == 2  # 幂等键含 source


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
