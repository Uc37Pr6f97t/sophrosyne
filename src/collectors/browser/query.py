"""职责：对快照执行增量 SQL 查询（输入 db 路径 + 游标 → 原始行列表）。

接口：
    fetch_new_rows(db_path: Path, cursor_us: int) -> list[RawVisit]

不变量：
- 游标为 WebKit 微秒时间值（int），比对语义 visit_time > cursor；
- 用 > 而非 >=：边界时刻多条记录由下游按 visits.id 幂等去重；
- schema 漂移（缺表/缺列）→ 抛 SchemaDrift，调用方跳过本周期并告警。
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path


class SchemaDrift(RuntimeError):
    """Chrome 版本更新导致 schema 不兼容。"""


@dataclass(frozen=True)
class RawVisit:
    visit_id: int
    visit_time_us: int  # WebKit 微秒
    duration_us: int  # 微秒（实测确认，非毫秒）
    transition: int
    url: str
    title: str


def fetch_new_rows(db_path: Path, cursor_us: int) -> list[RawVisit]:
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        cur = con.cursor()
        try:
            rows = cur.execute(
                """SELECT v.id, v.visit_time, v.visit_duration, v.transition,
                          u.url, u.title
                   FROM visits v JOIN urls u ON u.id = v.url
                   WHERE v.visit_time > ?
                   ORDER BY v.visit_time""",
                (cursor_us,),
            ).fetchall()
        except sqlite3.OperationalError as e:
            raise SchemaDrift(f"visits/urls schema 不兼容: {e}") from e
        return [
            RawVisit(int(r[0]), int(r[1]), int(r[2] or 0), int(r[3]), r[4] or "", r[5] or "")
            for r in rows
        ]
    finally:
        con.close()
