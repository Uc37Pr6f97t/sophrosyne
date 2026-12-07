"""数据库连接与迁移（schema 版本管理）。

- 建表/改表统一走 `src/core/migrations/NNNN_*.sql`，按 `PRAGMA user_version` 顺序应用；
- `connect()` 打开连接并确保 schema 就绪（幂等）；业务模块不再写 `CREATE TABLE`；
- schema 变更须：新增迁移文件 + 更新 docs/数据库Schema.md + 变更记忆(数据库迁移) + 过契约测试。
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"


def ensure_schema(con: sqlite3.Connection) -> int:
    """应用所有未执行的迁移，返回当前 schema 版本号。"""
    current = con.execute("PRAGMA user_version").fetchone()[0]
    applied = current
    for f in sorted(MIGRATIONS_DIR.glob("*.sql")):
        stem = f.name.split("_", 1)[0]
        if not stem.isdigit():
            continue
        ver = int(stem)
        if ver <= current:
            continue
        con.executescript(f.read_text(encoding="utf-8"))
        con.execute(f"PRAGMA user_version={ver}")
        con.commit()
        applied = ver
    return applied


def schema_version(con: sqlite3.Connection) -> int:
    return con.execute("PRAGMA user_version").fetchone()[0]


def connect(db_path: str | Path) -> sqlite3.Connection:
    """打开连接（WAL + busy_timeout）并确保 schema 就绪。"""
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(db_path))
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA busy_timeout=5000")
    ensure_schema(con)
    return con
