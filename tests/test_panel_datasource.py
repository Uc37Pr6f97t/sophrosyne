# -*- coding: utf-8 -*-
"""面板取数适配器与纯函数指标单测（真实临时 SQLite + 公开接口 Service）。"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from appconfig import ReportCfg  # noqa: E402  其它模块的公开模型
from core import db as dbm  # noqa: E402  其它模块的公开接口（建表）
from panel.datasource import CachedDataSource, ServiceDataSource  # noqa: E402
from panel.metrics import (  # noqa: E402
    build_weekday_hour,
    day_row,
    iter_days,
    shift_day,
    top_groups,
)
from summarize.service import Service  # noqa: E402  其它模块的公开类


def _seed(db_path: str) -> None:
    con = dbm.connect(db_path)
    with con:
        for ts, dur, name in (
            ("2026-12-08T06:00:00+00:00", 60_000, "csdn.net"),  # 东八区 14 点
            ("2026-12-08T06:30:00+00:00", 30_000, "runoob.com"),
            ("2026-12-07T23:00:00+00:00", 90_000, "csdn.net"),  # 东八区 12-08 07 点
        ):
            con.execute(
                "INSERT INTO events(source,event_id,ts,duration_ms,duration_kind,subject_type,"
                "subject_name,subject_title,meta_json,profile,received_at) "
                "VALUES('browser-ext',?,?,?,'attention','web',?,'t','{}','p',?)",
                (f"e-{ts}", ts, dur, name, ts),
            )
    con.close()


def _source(db_path: str) -> ServiceDataSource:
    return ServiceDataSource(Service(db_path, ReportCfg()), ReportCfg().tz_offset_hours)


def test_service_data_source_reads_via_public_api():
    with tempfile.TemporaryDirectory() as d:
        db = str(Path(d) / "t.db")
        _seed(db)
        src = _source(db)

        assert len(src.today()) == 10 and src.today()[4] == "-"
        assert src.day_bounds("2026-12-08") == (
            "2026-12-07T16:00:00+00:00",
            "2026-12-08T16:00:00+00:00",
        )

        facts = src.facts(*src.day_bounds("2026-12-08"), "subject")
        assert facts["event_count"] == 3  # 跨时区边界：07 点那条也归 12-08
        assert facts["attention_ms"] == 180_000
        assert len(facts["by_hour_ms"]) == 24
        assert facts["by_hour_ms"][14] == 90_000 and facts["by_hour_ms"][7] == 90_000
        assert src.report("2026-12-08") is None


def test_cached_data_source_ttl():
    calls = {"n": 0}

    class Counting:
        def today(self):
            return "2026-12-08"

        def day_bounds(self, day):
            return (day, day)

        def facts(self, ts_from, ts_to, group_by="subject"):
            calls["n"] += 1
            return {"total_ms": 1}

        def report(self, day):
            calls["n"] += 1
            return None

    clock = {"t": 0.0}
    cached = CachedDataSource(Counting(), ttl_s=10, now=lambda: clock["t"])
    cached.facts("a", "b")
    cached.facts("a", "b")
    assert calls["n"] == 1  # 命中
    clock["t"] = 11.0
    cached.facts("a", "b")
    assert calls["n"] == 2  # 过期重取
    cached.report("2026-12-08")
    cached.report("2026-12-08")
    assert calls["n"] == 3
    assert cached.today() == "2026-12-08" and cached.day_bounds("x") == ("x", "x")


def test_cached_data_source_disabled_when_ttl_zero():
    calls = {"n": 0}

    class Counting:
        def today(self):
            return "2026-12-08"

        def day_bounds(self, day):
            return (day, day)

        def facts(self, ts_from, ts_to, group_by="subject"):
            calls["n"] += 1
            return {}

        def report(self, day):
            return None

    cached = CachedDataSource(Counting(), ttl_s=0)
    cached.facts("a", "b")
    cached.facts("a", "b")
    assert calls["n"] == 2


def test_service_data_source_day_start_hour():
    """每日起点（S-20261209-01）：起点前算前一天；面板切日与 summarize 一致。"""
    with tempfile.TemporaryDirectory() as d:
        db = str(Path(d) / "t.db")
        _seed(db)
        src = ServiceDataSource(Service(db, ReportCfg()), 8, 8)  # 起点 8 点

        assert src.day_bounds("2026-12-08") == (
            "2026-12-08T00:00:00+00:00",  # 本地 12-08 08:00
            "2026-12-09T00:00:00+00:00",  # 本地 12-09 08:00
        )
        # 12-08（本地 08:00→次日 08:00）只含两条 14:00/14:30 的事件；本地 07:00 那条归 12-07
        assert src.facts(*src.day_bounds("2026-12-08"), "subject")["event_count"] == 2
        assert src.facts(*src.day_bounds("2026-12-07"), "subject")["event_count"] == 1
        from datetime import datetime, timedelta, timezone

        expect = (datetime.now(timezone(timedelta(hours=8))) - timedelta(hours=8)).date().isoformat()
        assert src.today() == expect


def test_service_data_source_defaults_follow_aggregator():
    """不显式传参时从 `service.agg` 读时区与起点（跟随 summarize 配置）。"""
    with tempfile.TemporaryDirectory() as d:
        db = str(Path(d) / "t.db")
        _seed(db)
        cfg = ReportCfg(day_start_hour=8)
        src = ServiceDataSource(Service(db, cfg))
        assert src.day_bounds("2026-12-08")[0] == "2026-12-08T00:00:00+00:00"  # 本地 08:00 起点


def test_cached_data_source_caches_none_results():
    calls = {"n": 0}

    class NoneReport:
        def today(self):
            return "2026-12-08"

        def day_bounds(self, day):
            return (day, day)

        def facts(self, ts_from, ts_to, group_by="subject"):
            return {}

        def report(self, day):
            calls["n"] += 1
            return None  # 无报告也要缓存住

    cached = CachedDataSource(NoneReport(), ttl_s=10, now=lambda: 0.0)
    assert cached.report("2026-12-08") is None
    assert cached.report("2026-12-08") is None
    assert calls["n"] == 1


# ── 纯函数指标 ──
def test_iter_days_and_shift():
    assert iter_days("2026-12-01", "2026-12-03") == ["2026-12-01", "2026-12-02", "2026-12-03"]
    assert iter_days("2026-12-01", "2026-12-01") == ["2026-12-01"]
    try:
        iter_days("2026-12-03", "2026-12-01")
        raise AssertionError("应当抛 ValueError")
    except ValueError:
        pass
    assert shift_day("2026-03-01", -1) == "2026-02-28"


def test_day_row_active_and_blank_hours():
    by_hour = [0] * 24
    by_hour[3] = 1000
    row = day_row("2026-12-08", {"total_ms": 1000, "attention_ms": 500, "event_count": 1, "by_hour_ms": by_hour})
    assert row["weekday"] == 1  # 2026-12-08 是周二
    assert row["active_hours"] == 1 and row["blank_hours"] == 23
    assert len(row["by_hour"]) == 24 and len(row["by_hour_attention"]) == 24
    assert row["by_hour_attention"] == [0] * 24  # 未提供 attention 桶 → 全 0


def test_day_row_tolerates_short_by_hour():
    row = day_row("2026-12-08", {"by_hour_ms": [1, 2]})
    assert len(row["by_hour"]) == 24 and row["active_hours"] == 2


def test_build_weekday_hour_accumulates_by_weekday():
    def _row(day, hour, total, att):
        by = [0] * 24
        by[hour] = total
        att_by = [0] * 24
        att_by[hour] = att
        return day_row(day, {"by_hour_ms": by, "by_hour_attention_ms": att_by})

    rows = [
        _row("2026-12-07", 5, 1000, 400),  # 周一 5 点
        _row("2026-12-14", 5, 2000, 600),  # 周一 5 点
        _row("2026-12-08", 9, 3000, 100),  # 周二 9 点
    ]
    out = build_weekday_hour(rows)  # 默认 attention
    assert out["metric"] == "attention"
    assert out["matrix"][0][5] == 1000  # 周一累计 400+600
    assert out["matrix"][1][9] == 100
    assert out["max_ms"] == 1000
    assert out["weekdays"][0] == "周一"

    total = build_weekday_hour(rows, key="by_hour")
    assert total["metric"] == "total"
    assert total["matrix"][0][5] == 3000 and total["max_ms"] == 3000


def test_top_groups_limit_and_defaults():
    facts = {"groups": [{"key": "a", "total_ms": 2, "attention_ms": 1, "count": 1},
                        {"key": "b", "total_ms": 1, "attention_ms": 0, "count": 2}]}
    assert [g["key"] for g in top_groups(facts, 1)] == ["a"]
    assert top_groups({}, 5) == []
    assert top_groups({"groups": [{"key": "x"}]}, 5)[0]["total_ms"] == 0


def test_sqlite_connect_is_public_and_creates_schema():
    with tempfile.TemporaryDirectory() as d:
        db = str(Path(d) / "t.db")
        con = dbm.connect(db)
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        con.close()
        assert {"events", "reports"} <= tables
