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
CREATE UNIQUE INDEX IF NOT EXISTS idx_events_profile_visit
    ON events(profile, visit_id) WHERE visit_id IS NOT NULL AND visit_id > 0;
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
                cursor = self._cursor(bp)
                rows = query.fetch_new_rows(snap, cursor)
            except query.SchemaDrift as e:
                log.error("schema 漂移，跳过 %s:%s: %s", bp.browser, bp.profile, e)
                continue
            except sqlite3.DatabaseError as e:
                log.warning("查询失败，跳过 %s:%s: %s", bp.browser, bp.profile, e)
                continue
            finally:
                snap.unlink(missing_ok=True)
            if not rows:
                continue
            # 游标取"原始行"的最大 visit_time（含被过滤/聚合掉的行），精确整数
            # —— 不能用规范化后事件回算：过滤掉的内部页否则永不推进游标（会重扫）
            raw_max_us = max(r.visit_time_us for r in rows)
            events = normalize.rows_to_events(
                rows,
                browser=bp.browser,
                profile=bp.profile,
                exclude_schemes=self.config.exclude_schemes,
                exclude_localhost=self.config.exclude_localhost,
            )
            for ev in events:
                self.buffer.push(ev)
            batch = self.buffer.swap() or []
            self._flush(batch, f"{bp.browser}:{bp.profile}", raw_max_us)
            self.buffer.drain()  # 清 flushing，保证 pending 语义正确
            counts[f"{bp.browser}:{bp.profile}"] = len(events)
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

    def _flush(self, events: list[Event], profile_key: str, cursor_us: int) -> None:
        """事务：events 入库 + 游标推进（精确整数），原子。

        cursor_us 由调用方传入原始行的最大 visit_time（整数），
        不再从 datetime 浮点回算（会丢 µs 精度）；且它来自 raw rows，
        覆盖被过滤/聚合掉的行，避免游标停滞重扫。
        """
        now = datetime.now(timezone.utc).isoformat()
        with self._con:
            if events:
                self._con.executemany(
                    """INSERT OR IGNORE INTO events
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
            browser, _, prof = profile_key.partition(":")
            self._con.execute(
                """INSERT INTO browser_cursors (browser, profile, cursor_us, updated_at)
                   VALUES (?,?,?,?)
                   ON CONFLICT(browser, profile) DO UPDATE
                   SET cursor_us=excluded.cursor_us, updated_at=excluded.updated_at""",
                (browser, prof, cursor_us, now),
            )
