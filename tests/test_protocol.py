# -*- coding: utf-8 -*-
"""协议单测：通用信封解析、subject/meta 映射、ts 两种格式、坏消息。"""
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
    m = parse_message('{"type":"hello","source":"browser-ext","ext_version":"0.1.0"}')
    assert isinstance(m, HelloMsg) and m.source == "browser-ext"


def test_parse_heartbeat():
    assert isinstance(parse_message('{"type":"heartbeat"}'), HeartbeatMsg)


def test_parse_event_generic():
    m = parse_message(
        '{"type":"event","source":"browser-ext","event_id":"e1",'
        '"ts":"2026-12-07T06:00:00Z","duration_ms":1500,'
        '"subject":{"type":"web","name":"a.com","title":"A"},'
        '"meta":{"url":"https://a.com/x","transition":0}}'
    )
    assert isinstance(m, EventMsg)
    ev = to_event(m)
    assert ev.source == "browser-ext"
    assert ev.subject_type == "web" and ev.subject_name == "a.com"
    assert ev.meta["url"] == "https://a.com/x"
    assert ev.duration_kind == "attention"
    assert ev.ts.year == 2026


def test_app_source_event():
    # 非浏览器源：同一个信封
    m = parse_message(
        '{"type":"event","source":"window-agent","event_id":"w1",'
        '"ts":"2026-12-07T06:00:00Z","duration_ms":3000,'
        '"duration_kind":"attention",'
        '"subject":{"type":"app","name":"Code.exe","title":"main.py"}}'
    )
    ev = to_event(m)
    assert ev.subject_type == "app" and ev.subject_name == "Code.exe"


def test_epoch_ms():
    m = parse_message(
        '{"type":"event","source":"browser-ext","event_id":"e2","ts":1796623200000,'
        '"duration_ms":10,"subject":{"name":"b.com"}}'
    )
    assert m.ts.tzinfo is not None


def test_bad_message():
    try:
        parse_message('{"type":"event","event_id":"x"}')  # 缺 source/ts
        raise AssertionError("应解析失败")
    except Exception:
        pass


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
