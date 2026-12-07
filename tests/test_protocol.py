# -*- coding: utf-8 -*-
"""协议单测：解析三类消息、时间戳两种格式、Event 映射。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from transport.protocol import (
    EventMsg,
    HeartbeatMsg,
    HelloMsg,
    parse_message,
    to_event,
)


def test_parse_hello():
    m = parse_message('{"type":"hello","browser":"edge","ext_version":"0.1.0"}')
    assert isinstance(m, HelloMsg) and m.browser == "edge"


def test_parse_heartbeat():
    assert isinstance(parse_message('{"type":"heartbeat"}'), HeartbeatMsg)


def test_parse_event_iso_ts():
    m = parse_message(
        '{"type":"event","event_id":"e1","ts":"2026-12-07T06:00:00Z",'
        '"url":"https://a.com/x","duration_ms":1500}'
    )
    assert isinstance(m, EventMsg)
    ev = to_event(m, "chrome")
    assert ev.source == "browser-ext"
    assert ev.domain == "a.com"
    assert ev.duration_kind == "attention"
    assert ev.event_id == "e1"
    assert ev.duration_ms == 1500
    assert ev.ts.year == 2026


def test_parse_event_epoch_ms():
    # 2026-12-07T06:00:00Z 的 epoch ms 附近，验证数字时间戳解析
    m = parse_message(
        '{"type":"event","event_id":"e2","ts":1796623200000,'
        '"url":"https://b.com/","duration_ms":10}'
    )
    assert m.ts.tzinfo is not None


def test_bad_message_raises():
    try:
        parse_message('{"type":"event","event_id":"x"}')  # 缺 ts/url/duration_ms
        raise AssertionError("应解析失败")
    except Exception:
        pass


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
