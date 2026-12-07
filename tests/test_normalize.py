# -*- coding: utf-8 -*-
"""normalize 单测：锁死 spike 实测结论（微秒单位、同秒多帧、内部页过滤）。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from collectors.browser.normalize import rows_to_events, _is_internal
from core.events import Event


def _row(vid, ts_us, dur_us, trans, url, title="t"):
    from collectors.browser.query import RawVisit

    return RawVisit(vid, ts_us, dur_us, trans, url, title)


def test_microseconds_to_milliseconds():
    rows = [_row(1, 13200000000000000, 1_500_000, 0, "https://a.com/x", "A")]
    evs = rows_to_events(rows, browser="chrome", profile="Default")
    assert len(evs) == 1
    assert evs[0].duration_ms == 1500  # 1.5s 微秒 → 1500ms


def test_same_second_aggregate_takes_main_frame():
    # 主 frame duration 有值，子 frame=0（spike 实测 Edge 样例）
    rows = [
        _row(1, 13200000000000000, 0, 0, "https://a.com/x", "A"),  # 子 frame
        _row(2, 13200000000000000, 30_000_000, 0, "https://a.com/x", "A"),  # 主 frame 30s
    ]
    evs = rows_to_events(rows, browser="chrome", profile="Default")
    assert len(evs) == 1
    assert evs[0].duration_ms == 30_000
    assert evs[0].visit_id == 2  # 代表行是主 frame


def test_internal_pages_filtered():
    schemes = ("chrome", "edge", "about", "devtools", "chrome-extension", "file")
    rows = [
        _row(1, 13200000000000000, 1000, 0, "chrome://settings/", "Settings"),
        _row(2, 13200000000000001, 1000, 0, "https://work.com/", "Work"),
    ]
    evs = rows_to_events(
        rows, browser="edge", profile="Default", exclude_schemes=schemes
    )
    assert [e.domain for e in evs] == ["work.com"]


def test_localhost_filtered_by_default():
    schemes = ("chrome", "edge", "about", "devtools", "chrome-extension", "file")
    rows = [_row(1, 13200000000000000, 1000, 0, "http://localhost:3000/api", "Dev")]
    assert (
        rows_to_events(
            rows, browser="chrome", profile="Default", exclude_schemes=schemes
        )
        == []
    )
    evs = rows_to_events(
        rows,
        browser="chrome",
        profile="Default",
        exclude_schemes=schemes,
        exclude_localhost=False,
    )
    assert len(evs) == 1


def test_webkit_timestamp_conversion():
    rows = [_row(1, 13200000000000000, 0, 1, "https://a.com/", "A")]
    evs = rows_to_events(rows, browser="chrome", profile="Default")
    # 13200000000000000 us → unix 1555526400 → 2019-10-20（常数 11644473600 正确）
    assert evs[0].ts.year == 2019


def test_private_ip_range():
    # 172.16~31 是私网，172.15/172.32 是公网
    assert _is_internal("http://172.16.0.5/", (), True)
    assert _is_internal("http://172.31.255.254/", (), True)
    assert not _is_internal("http://172.15.0.1/", (), True)
    assert not _is_internal("http://172.32.0.1/", (), True)
    assert _is_internal("http://192.168.1.1/", (), True)
    assert not _is_internal("https://8.8.8.8/", (), True)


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
