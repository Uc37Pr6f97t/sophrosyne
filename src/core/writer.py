"""职责：把一批 Event 事务性写入 SQLite（通用事件信封，幂等）。

- events 表：公共列 + meta_json；
- 幂等键：唯一索引 (source, event_id) + INSERT OR IGNORE，重连/重发不重复。
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from core.events import Event

_SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    source        TEXT NOT NULL,
    event_id      TEXT,
    ts            TEXT NOT NULL,
    duration_ms   INTEGER,
    duration_kind TEXT,
    subject_type  TEXT,
    subject_name  TEXT,
    subject_title TEXT,
    meta_json     TEXT,
    profile       TEXT,
    received_at   TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_events_eid
    ON events(source, event_id) WHERE event_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts);
CREATE INDEX IF NOT EXISTS idx_events_subject ON events(subject_type, subject_name);
"""


class EventWriter:
    def __init__(self, db_path: str | Path) -> None:
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._con = sqlite3.connect(str(db_path))
        # WAL：允许写入进程与 MCP 读取进程并发；busy_timeout 避免瞬时锁冲突
        self._con.execute("PRAGMA journal_mode=WAL")
        self._con.execute("PRAGMA busy_timeout=5000")
        self._con.executescript(_SCHEMA)
        self._con.commit()

    def flush(self, events: list[Event]) -> int:
        """批量写入，返回实际插入行数（去重后）。"""
        if not events:
            return 0
        now = datetime.now(timezone.utc).isoformat()
        rows = [
            (
                e.source, e.event_id,
                e.ts.astimezone(timezone.utc).isoformat(),  # 统一 UTC 存储，保证字符串范围比较正确
                e.duration_ms,
                e.duration_kind, e.subject_type, e.subject_name, e.subject_title,
                json.dumps(e.meta, ensure_ascii=False), e.profile, now,
            )
            for e in events
        ]
        with self._con:
            before = self._con.total_changes
            self._con.executemany(
                """INSERT OR IGNORE INTO events
                   (source, event_id, ts, duration_ms, duration_kind,
                    subject_type, subject_name, subject_title, meta_json, profile, received_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                rows,
            )
            return self._con.total_changes - before

    def close(self) -> None:
        self._con.close()
