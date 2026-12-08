"""DataSource 端口的适配器与装饰器（面板 ↔ 既有取数接口）。

- `ServiceDataSource`：把 `summarize.service.Service`（其它模块的公开接口）适配到面板端口。
- `CachedDataSource`：TTL 装饰器（LSP：与被装饰对象同接口），避免同一页面多次重复取数。
"""
from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from typing import Callable

from summarize.aggregate import day_bounds_utc  # 其它模块的公开纯函数
from summarize.service import Service  # 其它模块的公开类

from .ports import DataSource


class ServiceDataSource:
    """面板只读取数：全部经 `Service` 的公开方法，**不新写 SQL**。

    时区与每日起点（`day_start_hour`）缺省从 `service.agg` 读，**跟随 summarize 配置**，
    避免面板与聚合层两处口径。
    """

    def __init__(
        self,
        service: Service,
        tz_offset_hours: int | None = None,
        day_start_hour: int | None = None,
    ) -> None:
        agg = getattr(service, "agg", None)
        self._svc = service
        self._tz = int(tz_offset_hours if tz_offset_hours is not None else getattr(agg, "tz", 8))
        self._start = int(
            day_start_hour if day_start_hour is not None else getattr(agg, "day_start_hour", 0)
        )

    def today(self) -> str:
        """按报表时区与每日起点返回“今天”（起点之前算前一天）。"""
        now = datetime.now(timezone(timedelta(hours=self._tz))) - timedelta(hours=self._start)
        return now.date().isoformat()

    def day_bounds(self, day: str) -> tuple[str, str]:
        return day_bounds_utc(day, self._tz, self._start)

    def facts(self, ts_from: str, ts_to: str, group_by: str = "subject") -> dict:
        return self._svc.aggregate_facts(ts_from, ts_to, group_by)

    def report(self, day: str) -> dict | None:
        return self._svc.get_report(day)

    def events(self, ts_from: str, ts_to: str, limit: int = 500) -> list[dict]:
        return self._svc.query_events(None, None, ts_from, ts_to, int(limit))

    def put_report(self, day: str, narrative: str, origin: str = "agent") -> bool:
        return self._svc.put_report(day, narrative, origin)


class CachedDataSource:
    """给任意 DataSource 加进程内 TTL 缓存（只缓存 facts/report；today/day_bounds 直接透传）。"""

    _MISS = object()  # 区分「未命中」与「命中但值为 None」

    def __init__(
        self,
        inner: DataSource,
        ttl_s: float,
        now: Callable[[], float] = time.monotonic,
    ) -> None:
        self._inner = inner
        self._ttl = float(ttl_s)
        self._now = now
        self._store: dict[tuple, tuple[float, object]] = {}

    def _get(self, key: tuple):
        if self._ttl <= 0:
            return self._MISS
        hit = self._store.get(key)
        if hit is None:
            return self._MISS
        expires, value = hit
        if expires < self._now():
            self._store.pop(key, None)
            return self._MISS
        return value

    def _set(self, key: tuple, value) -> None:
        if self._ttl > 0:
            self._store[key] = (self._now() + self._ttl, value)

    def today(self) -> str:
        return self._inner.today()

    def day_bounds(self, day: str) -> tuple[str, str]:
        return self._inner.day_bounds(day)

    def facts(self, ts_from: str, ts_to: str, group_by: str = "subject") -> dict:
        key = ("facts", ts_from, ts_to, group_by)
        cached = self._get(key)
        if cached is not self._MISS:
            return cached  # type: ignore[return-value]
        value = self._inner.facts(ts_from, ts_to, group_by)
        self._set(key, value)
        return value

    def report(self, day: str) -> dict | None:
        key = ("report", day)
        cached = self._get(key)
        if cached is not self._MISS:
            return cached  # type: ignore[return-value]
        value = self._inner.report(day)
        self._set(key, value)
        return value

    def events(self, ts_from: str, ts_to: str, limit: int = 500) -> list[dict]:
        key = ("events", ts_from, ts_to, int(limit))
        cached = self._get(key)
        if cached is not self._MISS:
            return cached  # type: ignore[return-value]
        value = self._inner.events(ts_from, ts_to, limit)
        self._set(key, value)
        return value

    def put_report(self, day: str, narrative: str, origin: str = "agent") -> bool:
        """写报告后**清空缓存**（报告与其 facts 都变了）。"""
        ok = self._inner.put_report(day, narrative, origin)
        self._store.clear()
        return ok
