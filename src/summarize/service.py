"""服务对外数据接口（供 MCP 层封装）：query_events / aggregate / report 存取。

构造时注入配置（storage/report），不读全局；只做数据读取与报告存取，不含智能/LLM。
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone

from summarize import report
from summarize.aggregate import Aggregator
from core import db as dbm


class Service:
    def __init__(self, db_path: str, report_cfg) -> None:
        self.db = str(db_path)
        dbm.connect(self.db).close()  # 确保 schema 就绪（mcp 单独启动也能建表）
        self.agg = Aggregator(report_cfg)

    def query_events(
        self,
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
        con = sqlite3.connect(self.db)
        con.execute("PRAGMA busy_timeout=5000")
        try:
            con.row_factory = sqlite3.Row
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

    def aggregate_facts(self, ts_from: str, ts_to: str, group_by: str = "subject") -> dict:
        return self.agg.range(self.db, ts_from, ts_to, group_by).to_dict()

    def get_report(self, day: str) -> dict | None:
        return report.get(self.db, day)

    def put_report(self, day: str, narrative: str, origin: str = "agent") -> bool:
        facts = self.agg.range(self.db, *self.agg.day_bounds(day)).to_dict()
        return report.upsert(self.db, day, narrative, json.dumps(facts, ensure_ascii=False), origin)

    def list_days(self) -> list[str]:
        """按配置时区 + 每日起点切日，与 day_bounds 口径一致。"""
        con = sqlite3.connect(self.db)
        con.execute("PRAGMA busy_timeout=5000")
        try:
            delta = int(self.agg.tz) - int(getattr(self.agg, "day_start_hour", 0))
            modifier = f"{delta:+d} hours"  # 本地时间再减每日起点后取日期
            rows = con.execute(
                "SELECT DISTINCT substr(datetime(ts, ?), 1, 10) AS d "
                "FROM events ORDER BY d",
                (modifier,),
            ).fetchall()
            return [r[0] for r in rows]
        finally:
            con.close()
