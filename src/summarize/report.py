"""报告存取 + markdown 投影（服务侧）。

DB 为准，文件是可重建投影；freeze 幂等；frozen 只读（upsert 不覆盖）。
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS reports (
    day        TEXT PRIMARY KEY,
    status     TEXT NOT NULL,          -- working | frozen
    narrative  TEXT,
    facts_json TEXT,
    origin     TEXT,                   -- template | agent
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    frozen_at  TEXT
);
"""


def _con(db_path: str) -> sqlite3.Connection:
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(db_path))
    con.execute("PRAGMA busy_timeout=5000")
    con.executescript(_SCHEMA)
    return con


def upsert(db_path: str, day: str, narrative: str, facts_json: str, origin: str = "template") -> bool:
    """写入/更新报告；frozen 不被覆盖。返回是否写入成功。"""
    now = datetime.now(timezone.utc).isoformat()
    con = _con(db_path)
    try:
        with con:
            cur = con.execute(
                """INSERT INTO reports(day,status,narrative,facts_json,origin,created_at,updated_at,frozen_at)
                   VALUES(?, 'working', ?, ?, ?, ?, ?, NULL)
                   ON CONFLICT(day) DO UPDATE SET
                     narrative=excluded.narrative, facts_json=excluded.facts_json,
                     origin=excluded.origin, updated_at=excluded.updated_at
                   WHERE reports.status != 'frozen'""",
                (day, narrative, facts_json, origin, now, now),
            )
            return cur.rowcount > 0
    finally:
        con.close()


def freeze(db_path: str, day: str) -> bool:
    now = datetime.now(timezone.utc).isoformat()
    con = _con(db_path)
    try:
        with con:
            cur = con.execute(
                "UPDATE reports SET status='frozen', frozen_at=?, updated_at=? "
                "WHERE day=? AND status!='frozen'",
                (now, now, day),
            )
            return cur.rowcount > 0
    finally:
        con.close()


def get(db_path: str, day: str) -> dict | None:
    con = _con(db_path)
    try:
        row = con.execute(
            "SELECT day,status,narrative,facts_json,origin,created_at,updated_at,frozen_at "
            "FROM reports WHERE day=?", (day,)
        ).fetchone()
        if not row:
            return None
        keys = ["day", "status", "narrative", "facts_json", "origin",
                "created_at", "updated_at", "frozen_at"]
        return dict(zip(keys, row))
    finally:
        con.close()


def export_md(db_path: str, day: str, path: str | Path) -> str | None:
    rep = get(db_path, day)
    if not rep:
        return None
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(rep.get("narrative") or "", encoding="utf-8")
    return str(p)
