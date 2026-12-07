"""职责：把一批 Event 事务性写入 SQLite（幂等）。

- 幂等键：扩展源用 (source, event_id)，旧快照源用 (source, profile, visit_id)；
  两者各一个部分唯一索引 + INSERT OR IGNORE，崩溃/重连不产生重复。
- 与总结器的读模型解耦：writer 只管 events 原始表，聚合/报告另算。
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from core.events import Event

_SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    event_id TEXT,
    ts TEXT NOT NULL,
    url TEXT,
    domain TEXT,
    title TEXT,
    duration_ms INTEGER,
    duration_kind TEXT,
    transition INTEGER,
    profile TEXT,
    visit_id INTEGER,
    received_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_events_event_id
    ON events(source, event_id) WHERE event_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_events_visit
    ON events(source, profile, visit_id)
    WHERE visit_id IS NOT NULL AND visit_id > 0;
CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts);
"""


class EventWriter:
    def __init__(self, db_path: str | Path) -> None:
        self._con = sqlite3.connect(str(db_path))
        self._con.executescript(_SCHEMA)
        self._con.commit()

    def flush(self, events: list[Event]) -> int:
        """批量写入，返回实际插入行数（去重后）。"""
        if not events:
            return 0
        now = datetime.now(timezone.utc).isoformat()
        rows = [
            (
                e.source, e.event_id, e.ts.isoformat(), e.url, e.domain, e.title,
                e.duration_ms, e.duration_kind, e.transition, e.profile,
                e.visit_id, now,
            )
            for e in events
        ]
        with self._con:
            before = self._con.total_changes
            self._con.executemany(
                """INSERT OR IGNORE INTO events
                   (source, event_id, ts, url, domain, title, duration_ms,
                    duration_kind, transition, profile, visit_id, received_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                rows,
            )
            return self._con.total_changes - before

    def close(self) -> None:
        self._con.close()
