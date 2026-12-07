# -*- coding: utf-8 -*-
"""维护任务单测：过期事件先归档(jsonl.gz)再删，近期保留。"""
import gzip
import json
import os
import sqlite3
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from core.events import Event
from core.writer import EventWriter
from core.maintenance import purge_old_events


def test_purge_archive_then_delete():
    db = tempfile.mktemp(suffix=".db")
    w = EventWriter(db)
    old = datetime.now(timezone.utc) - timedelta(days=70)
    new = datetime.now(timezone.utc)
    w.flush([
        Event(source="x", event_id="old1", ts=old, duration_ms=1000, subject_name="a.com"),
        Event(source="x", event_id="new1", ts=new, duration_ms=1000, subject_name="b.com"),
    ])
    arch = tempfile.mkdtemp()
    n, path = purge_old_events(db, 60, arch)
    assert n == 1, n
    assert path and os.path.exists(path)
    with gzip.open(path, "rt", encoding="utf-8") as f:
        lines = [json.loads(l) for l in f]
    assert any(x["event_id"] == "old1" for x in lines)  # 已归档

    con = sqlite3.connect(db)
    ids = [r[0] for r in con.execute("SELECT event_id FROM events")]
    con.close()
    assert "new1" in ids and "old1" not in ids  # 近期留、过期删


def test_purge_noop_when_none_old():
    db = tempfile.mktemp(suffix=".db")
    EventWriter(db).flush([Event(source="x", event_id="n1", ts=datetime.now(timezone.utc),
                                 duration_ms=1, subject_name="b.com")])
    n, path = purge_old_events(db, 60, tempfile.mkdtemp())
    assert n == 0 and path is None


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
