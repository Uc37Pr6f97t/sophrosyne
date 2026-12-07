"""维护任务：按保留期清理过期原始事件——先归档(jsonl.gz)再删，最后 checkpoint+VACUUM。

安全：归档写成功并关闭后，才删除对应行；归档失败则不动数据库。
"""
from __future__ import annotations

import gzip
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

_COLS = ["id", "source", "event_id", "ts", "duration_ms", "duration_kind",
         "subject_type", "subject_name", "subject_title", "meta_json", "profile", "received_at"]


def purge_old_events(db_path: str, retention_days: int, archive_dir: str) -> tuple[int, str | None]:
    """删除 ts 早于 (now-retention_days) 的事件。返回 (删除条数, 归档文件路径|None)。"""
    Path(archive_dir).mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(db_path), timeout=15)
    con.execute("PRAGMA busy_timeout=8000")
    try:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=retention_days)).isoformat()
        rows = con.execute(
            "SELECT " + ",".join(_COLS) + " FROM events WHERE ts < ? ORDER BY id", (cutoff,)
        ).fetchall()
        if not rows:
            return 0, None

        # ① 先归档（写成功、关闭后，才允许删）
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        apath = Path(archive_dir) / f"events-{stamp}.jsonl.gz"
        with gzip.open(apath, "wt", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(dict(zip(_COLS, r)), ensure_ascii=False) + "\n")

        # ② 删除（归档已落盘）
        ids = [(r[0],) for r in rows]
        with con:
            con.executemany("DELETE FROM events WHERE id=?", ids)

        # ③ 收缩：WAL checkpoint + VACUUM（尽力而为，被占用则跳过）
        try:
            con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        except Exception:
            pass
        try:
            con.execute("VACUUM")
        except Exception:
            pass
        return len(ids), str(apath)
    finally:
        con.close()
