# -*- coding: utf-8 -*-
"""collector 单测：游标精确性、游标跨过滤行推进、幂等入库。"""
import sys
import tempfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from config import CollectorConfig
from collectors.browser.collector import BrowserCollector
from collectors.browser.profiles import BrowserProfile
from collectors.browser.query import RawVisit
from core.events import Event
from datetime import datetime, timezone


def _collector():
    db = tempfile.mktemp(suffix=".db")
    return BrowserCollector(CollectorConfig(db_path=db)), db


def test_flush_exact_cursor_no_float_drift():
    c, _ = _collector()
    c._flush([], "chrome:Default", 13439406793718681)
    cur = c._con.execute(
        "SELECT cursor_us FROM browser_cursors WHERE browser='chrome' AND profile='Default'"
    ).fetchone()
    assert cur[0] == 13439406793718681  # 精确整数，无浮点漂移


def test_cursor_advances_past_filtered_rows():
    """内部页被过滤后，游标仍推进到原始行最大 visit_time，不停滞重扫。"""
    c, _ = _collector()
    snap = tempfile.NamedTemporaryFile(delete=False, suffix=".db")
    snap.close()
    bp = BrowserProfile("chrome", "Default", Path("dummy"))
    rows = [
        RawVisit(1, 13_400_000_000_000_000, 5_000_000, 0, "https://a.com/", "A"),
        RawVisit(2, 13_400_000_000_000_500, 1_000, 0, "chrome://settings/", "S"),  # 内部页，最大时间
    ]
    with mock.patch(
        "collectors.browser.collector.profiles.discover", return_value=[bp]
    ), mock.patch(
        "collectors.browser.collector.snapshot.copy_history",
        return_value=Path(snap.name),
    ), mock.patch(
        "collectors.browser.collector.query.fetch_new_rows", return_value=rows
    ):
        counts = c.run_cycle()
    assert counts == {"chrome:Default": 1}, counts  # 内部页被过滤，只 1 条有效
    cur = c._con.execute(
        "SELECT cursor_us FROM browser_cursors WHERE browser='chrome' AND profile='Default'"
    ).fetchone()
    assert cur[0] == 13_400_000_000_000_500, cur  # 游标推到最大原始行，未停滞


def test_idempotent_insert():
    """同一 visit 重复 flush → INSERT OR IGNORE 只留一条。"""
    c, _ = _collector()
    ev = Event(
        "browser", datetime.now(timezone.utc), "https://a.com/", "a.com",
        "A", 1000, 0, "chrome:Default", 42,
    )
    c._flush([ev], "chrome:Default", 1_000_000)
    c._flush([ev], "chrome:Default", 1_000_001)
    n = c._con.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    assert n == 1, n


if __name__ == "__main__":
    import traceback

    fns = [(k, v) for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = 0
    for name, fn in fns:
        try:
            fn()
            print(f"PASS {name}")
        except AssertionError:
            failed += 1
            print(f"FAIL {name}")
            traceback.print_exc()
    raise SystemExit(1 if failed else 0)
