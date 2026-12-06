"""职责：编排采集周期。薄层——只做调度，不含规范化/查询逻辑。

周期流程（冻结区语义）：
    枚举 profile → 复制快照（失败跳过）→ 增量查询 → 规范化 → 双缓冲
    → swap+drain → 事务落盘（events 入库 + 游标推进，原子）

游标推进只在 flush 成功后（同一事务）→ 崩溃不丢不重。
已知限制：系统时钟回拨可能使新记录 visit_time < 游标（漏采），
检测到时告警；人工重置该 profile 游标可恢复。
"""
from __future__ import annotations

import logging
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

from config import CollectorConfig
from core.double_buffer import DoubleBuffer
from core.events import Event
from collectors.browser import normalize, profiles, query, snapshot

log = logging.getLogger(__name__)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS browser_cursors (
    browser TEXT NOT NULL, profile TEXT NOT NULL,
    cursor_us BIGINT NOT NULL, updated_at TEXT NOT NULL,
    PRIMARY KEY (browser, profile));
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL, ts TEXT NOT NULL, url TEXT, domain TEXT,
    title TEXT, duration_ms INTEGER, transition INTEGER,
    profile TEXT, visit_id INTEGER);
"""


class BrowserCollector:
    def __init__(
        self, config: CollectorConfig, buffer: DoubleBuffer[Event] | None = None
    ) -> None:
        self.config = config
        # 默认 buffer：满时按停留时长驱逐（丢短停留 = 大概率分页/跳过）
        self.buffer = buffer or DoubleBuffer[Event](
            config.buffer_capacity,
            evict_key=lambda e: e.duration_ms or 0,
        )
        self._con = sqlite3.connect(config.db_path)
        self._con.executescript(_SCHEMA)
        self._con.commit()

    def run_cycle(self) -> dict[str, int]:
        """跑一个采集周期。返回 {browser:profile: 事件数}。"""
        counts: dict[str, int] = {}
        for bp in profiles.discover(self.config.browsers):
            snap = snapshot.copy_history(bp.history_path)
            if snap is None:
                continue
            try:
                rows = query.fetch_new_rows(snap, self._cursor(bp))
            except query.SchemaDrift as e:
                log.error("schema 漂移，跳过 %s:%s: %s", bp.browser, bp.profile, e)
                snap.unlink(missing_ok=True)
                continue
            finally:
                snap.unlink(missing_ok=True)
            events = normalize.rows_to_events(
                rows,
                browser=bp.browser,
                profile=bp.profile,
                exclude_schemes=self.config.exclude_schemes,
                exclude_localhost=self.config.exclude_localhost,
            )
            for ev in events:
                self.buffer.push(ev)
            batch = self.buffer.swap()
            if batch:
                self._flush(batch)
            key = f"{bp.browser}:{bp.profile}"
            counts[key] = counts.get(key, 0) + len(events)
        return counts

    def run_forever(self) -> None:
        log.info("浏览器采集器启动，周期 %ds", self.config.interval_s)
        while True:
            try:
                counts = self.run_cycle()
                if counts:
                    log.info("采集: %s", counts)
            except Exception:
                log.exception("采集周期异常（继续下一周期）")
            time.sleep(self.config.interval_s)

    # ── 内部 ──

    def _cursor(self, bp) -> int:
        row = self._con.execute(
            "SELECT cursor_us FROM browser_cursors WHERE browser=? AND profile=?",
            (bp.browser, bp.profile),
        ).fetchone()
        return row[0] if row else 0

    def _flush(self, events: list[Event]) -> None:
        """事务：events 入库 + 游标推进，原子。"""
        now = datetime.now(timezone.utc).isoformat()
        per_profile: dict[str, int] = {}
        with self._con:
            self._con.executemany(
                """INSERT INTO events
                   (source, ts, url, domain, title, duration_ms, transition, profile, visit_id)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                [
                    (
                        e.source, e.ts.isoformat(), e.url, e.domain, e.title,
                        e.duration_ms, e.transition, e.profile, e.visit_id,
                    )
                    for e in events
                ],
            )
            for e in events:
                # 游标 = 该 profile 已处理的最大 visit_time（WebKit 微秒）
                us = int(e.ts.timestamp() * 1_000_000) + 11644473600 * 1_000_000
                per_profile[e.profile] = max(per_profile.get(e.profile, 0), us)
            for profile, us in per_profile.items():
                browser, _, prof = profile.partition(":")
                self._con.execute(
                    """INSERT INTO browser_cursors (browser, profile, cursor_us, updated_at)
                       VALUES (?,?,?,?)
                       ON CONFLICT(browser, profile) DO UPDATE
                       SET cursor_us=excluded.cursor_us, updated_at=excluded.updated_at""",
                    (browser, prof, us, now),
                )
