"""服务对外数据接口（供 MCP 层封装）：query_events / aggregate / report 存取。

只做数据读取与报告存取，不含任何智能/LLM。
"""
from __future__ import annotations

import sqlite3

from summarize import aggregate, report


def query_events(
    db_path: str,
    source: str | None = None,
    subject: str | None = None,
    ts_from: str | None = None,
    ts_to: str | None = None,
    limit: int = 200,
) -> list[dict]:
    where, params = [], []
    if source:
        where.append("source = ?"); params.append(source)
    if subject:
        where.append("subject_name = ?"); params.append(subject)
    if ts_from:
        where.append("ts >= ?"); params.append(ts_from)
    if ts_to:
        where.append("ts < ?"); params.append(ts_to)
    sql = ("SELECT id,source,event_id,ts,duration_ms,duration_kind,subject_type,"
           "subject_name,subject_title,meta_json,profile FROM events")
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY ts DESC LIMIT ?"
    params.append(int(limit))
    con = sqlite3.connect(str(db_path))
    con.execute("PRAGMA busy_timeout=5000")
    try:
        con.row_factory = sqlite3.Row
        import json

        rows = []
        for r in con.execute(sql, params).fetchall():
            d = dict(r)
            if d.get("meta_json"):
                try:
                    d["meta"] = json.loads(d["meta_json"])
                except Exception:
                    d["meta"] = {}
            d.pop("meta_json", None)
            rows.append(d)
        return rows
    finally:
        con.close()


def aggregate_facts(db_path: str, ts_from: str, ts_to: str, group_by: str = "subject") -> dict:
    return aggregate.aggregate_range(db_path, ts_from, ts_to, group_by=group_by).to_dict()


def get_report(db_path: str, day: str) -> dict | None:
    return report.get(db_path, day)


def put_report(db_path: str, day: str, narrative: str, origin: str = "agent") -> bool:
    facts = aggregate.aggregate_range(db_path, *aggregate.day_bounds_utc(day)).to_dict()
    import json

    return report.upsert(db_path, day, narrative, json.dumps(facts, ensure_ascii=False), origin)


def list_days(db_path: str) -> list[str]:
    con = sqlite3.connect(str(db_path))
    con.execute("PRAGMA busy_timeout=5000")
    try:
        rows = con.execute(
            "SELECT DISTINCT substr(ts,1,10) FROM events ORDER BY 1"
        ).fetchall()
        return [r[0] for r in rows]
    finally:
        con.close()
