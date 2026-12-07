"""职责：把一批 Event 事务性写入 SQLite（通用事件信封，幂等）。

- events 表：公共列 + meta_json；
- 幂等键：唯一索引 (source, event_id) + INSERT OR IGNORE，重连/重发不重复。
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from core import db as dbm
from core.events import Event


class EventWriter:
    def __init__(self, db_path: str | Path) -> None:
        # 打开连接并确保 schema 就绪（迁移版管理，见 core/db.py + migrations/）
        self._con = dbm.connect(str(db_path))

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
