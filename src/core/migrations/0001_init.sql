-- 0001 初始 schema（v1）
-- 见 docs/数据库Schema.md。所有变更须新增 000N_*.sql，勿改本文件历史语义。

CREATE TABLE IF NOT EXISTS events (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    source        TEXT NOT NULL,
    event_id      TEXT,
    ts            TEXT NOT NULL,              -- ISO-8601 UTC
    duration_ms   INTEGER,
    duration_kind TEXT,                       -- attention | wallclock | page_open ...
    subject_type  TEXT,                       -- web | app | doc | terminal ...
    subject_name  TEXT,                       -- 域名 / 进程名
    subject_title TEXT,
    meta_json     TEXT,                       -- 源特有字段(JSON)：url/description/headings/text...
    profile       TEXT,
    received_at   TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_events_eid
    ON events(source, event_id) WHERE event_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts);
CREATE INDEX IF NOT EXISTS idx_events_subject ON events(subject_type, subject_name);

CREATE TABLE IF NOT EXISTS reports (
    day        TEXT PRIMARY KEY,              -- YYYY-MM-DD
    status     TEXT NOT NULL,                 -- working | frozen
    narrative  TEXT,
    facts_json TEXT,
    origin     TEXT,                          -- template | agent
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    frozen_at  TEXT
);
