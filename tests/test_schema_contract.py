# -*- coding: utf-8 -*-
"""Schema 契约测试：守护表结构/字段/约束与 docs/数据库Schema.md 一致，防乱改。"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from core import db as dbm

EXPECTED_EVENTS = ["id", "source", "event_id", "ts", "duration_ms", "duration_kind",
                   "subject_type", "subject_name", "subject_title", "meta_json",
                   "profile", "received_at"]
NOTNULL_EVENTS = {"source", "ts", "received_at"}
EXPECTED_REPORTS = ["day", "status", "narrative", "facts_json", "origin",
                    "created_at", "updated_at", "frozen_at"]
NOTNULL_REPORTS = {"status", "created_at", "updated_at"}  # day 靠 PK 判定（SQLite 文本 PK 的 notnull 标志为 0）


def _fresh():
    db = tempfile.mktemp(suffix=".db")
    con = dbm.connect(db)      # 打开即 ensure_schema
    return con


def test_schema_version_is_1():
    con = _fresh()
    assert dbm.schema_version(con) == 1
    con.close()


def test_events_columns():
    con = _fresh()
    info = {r[1]: r for r in con.execute("PRAGMA table_info(events)")}
    assert list(info.keys()) == EXPECTED_EVENTS
    for col in NOTNULL_EVENTS:
        assert info[col][3] == 1, f"{col} 应为 NOT NULL"
    assert info["id"][5] == 1  # pk
    con.close()


def test_reports_columns():
    con = _fresh()
    info = {r[1]: r for r in con.execute("PRAGMA table_info(reports)")}
    assert list(info.keys()) == EXPECTED_REPORTS
    for col in NOTNULL_REPORTS:
        assert info[col][3] == 1, f"{col} 应为 NOT NULL"
    assert info["day"][5] == 1  # day 主键
    con.close()


def test_unique_index_and_idempotent_migrate():
    db = tempfile.mktemp(suffix=".db")
    con = dbm.connect(db)
    idx = {r[1] for r in con.execute("PRAGMA index_list(events)")}
    assert "uq_events_eid" in idx
    con.close()
    # 再次连接（迁移幂等，不报错、版本不变）
    con2 = dbm.connect(db)
    assert dbm.schema_version(con2) == 1
    con2.close()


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
