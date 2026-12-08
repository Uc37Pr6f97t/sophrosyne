# -*- coding: utf-8 -*-
"""日报生成编排单测（panel/report.py）：事件精简、增量 delta、生成/更新/冻结/降级路径。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from panel.ports import ReportDraft  # noqa: E402
from panel.report import (  # noqa: E402
    MAX_EVENTS,
    build_payload,
    compact_events,
    compute_delta,
    generate,
)

FACTS = {
    "ts_from": "2026-12-07T16:00:00+00:00",
    "ts_to": "2026-12-08T16:00:00+00:00",
    "group_by": "subject",
    "total_ms": 180_000,
    "attention_ms": 180_000,
    "event_count": 3,
    "groups": [
        {"key": "csdn.net", "total_ms": 120_000, "attention_ms": 120_000, "count": 2},
        {"key": "runoob.com", "total_ms": 60_000, "attention_ms": 60_000, "count": 1},
    ],
    "by_hour_ms": [0] * 24,
}


class FakeSource:
    def __init__(self, facts=None, rows=None, report=None):
        self._facts = facts or FACTS
        self._rows = rows if rows is not None else []
        self._report = report

    def today(self):
        return "2026-12-08"

    def day_bounds(self, day):
        return (f"{day}T00:00:00+00:00", f"{day}T23:59:59+00:00")

    def facts(self, ts_from, ts_to, group_by="subject"):
        return self._facts

    def report(self, day):
        return self._report

    def events(self, ts_from, ts_to, limit=500):
        return self._rows


class FakeWriter:
    def __init__(self, ok=True):
        self.ok = ok
        self.calls = []

    def put_report(self, day, narrative, origin="agent"):
        self.calls.append((day, narrative, origin))
        return self.ok


class FakeEngine:
    def __init__(self, draft):
        self._draft = draft
        self.payloads = []

    def draft(self, payload):
        self.payloads.append(payload)
        return self._draft


def _row(ts, name, title="", desc="", text="正文不应外发", dur=60_000):
    return {
        "ts": ts,
        "subject_name": name,
        "subject_title": title,
        "duration_ms": dur,
        "meta": {"description": desc, "text": text, "selection": "选中文本"},
    }


# ── 事件精简（只留 L1）──
def test_compact_events_keeps_only_l1_fields():
    rows = [_row("2026-12-08T06:30:00+00:00", "csdn.net", "标题", "描述", dur=120_000)]
    out = compact_events(rows, 8)
    assert out == [
        {
            "local_time": "14:30",  # UTC → 东八区
            "subject_name": "csdn.net",
            "subject_title": "标题",
            "description": "描述",
            "duration_min": 2.0,
        }
    ]
    assert "text" not in out[0] and "selection" not in out[0]  # L2 / 选中不外发


def test_compact_events_clips_and_tolerates_bad_ts():
    rows = [_row("not-a-ts", "x", "t" * 200, "d" * 500)]
    out = compact_events(rows, 8)
    assert out[0]["local_time"] == ""
    assert out[0]["subject_title"].endswith("…") and len(out[0]["subject_title"]) == 81
    assert out[0]["description"].endswith("…") and len(out[0]["description"]) == 121


def test_compact_events_caps_and_dedups():
    rows = [_row(f"2026-12-08T{i:02d}:00:00+00:00", f"s{i}", dur=(i + 1) * 1000) for i in range(200)]
    out = compact_events(rows, 8)
    assert len(out) <= MAX_EVENTS
    assert len({(e["local_time"], e["subject_name"]) for e in out}) == len(out)  # 去重
    assert any(e["subject_name"] == "s199" for e in out)  # 高时长被保留


# ── 增量 delta（确定性，LLM 不得自算）──
def test_delta_first_version():
    d = compute_delta(None, FACTS)
    assert d == {"first_version": True, "total_ms": 180_000, "event_count": 3}


def test_delta_incremental():
    prev = {
        "facts_json": '{"total_ms": 60000, "event_count": 1, "groups": [{"key": "csdn.net"}]}',
        "updated_at": "2026-12-08T01:00:00+00:00",
    }
    d = compute_delta(prev, FACTS)
    assert d["first_version"] is False
    assert d["prev_total_ms"] == 60_000 and d["added_ms"] == 120_000
    assert d["prev_event_count"] == 1 and d["added_events"] == 2
    assert d["new_subjects"] == ["runoob.com"]
    assert d["previous_updated_at"].startswith("2026-12-08T01:00")


def test_delta_tolerates_broken_facts_json():
    d = compute_delta({"facts_json": "not json"}, FACTS)
    assert d["first_version"] is False and d["added_ms"] == 180_000


def test_build_payload_carries_previous_narrative():
    src = FakeSource(rows=[_row("2026-12-08T06:00:00+00:00", "csdn.net")],
                     report={"narrative": "上一版", "facts_json": "{}", "status": "working"})
    p = build_payload("2026-12-08", src, 8)
    assert p["day"] == "2026-12-08"
    assert p["previous_narrative"] == "上一版"
    assert p["delta"]["first_version"] is False
    assert len(p["events"]) == 1 and p["facts"]["event_count"] == 3


# ── generate：生成 / 增量更新 / 冻结 / 拒绝 / 空稿 ──
def test_generate_creates_when_absent():
    src, writer = FakeSource(), FakeWriter()
    engine = FakeEngine(ReportDraft("首版叙事", "agent"))
    res = generate("2026-12-08", src, writer, engine, tz_offset_hours=8)
    assert res["ok"] is True and res["action"] == "created" and res["origin"] == "agent"
    assert writer.calls == [("2026-12-08", "首版叙事", "agent")]
    assert res["delta"]["first_version"] is True


def test_generate_updates_incrementally():
    src = FakeSource(report={"narrative": "上一版", "facts_json": "{}", "status": "working"})
    writer, engine = FakeWriter(), FakeEngine(ReportDraft("更新后叙事", "agent"))
    res = generate("2026-12-08", src, writer, engine)
    assert res["ok"] is True and res["action"] == "updated"
    assert engine.payloads[0]["previous_narrative"] == "上一版"  # 增量依据
    assert res["delta"]["first_version"] is False


def test_generate_refuses_frozen():
    src = FakeSource(report={"narrative": "x", "status": "frozen"})
    writer, engine = FakeWriter(), FakeEngine(ReportDraft("新", "agent"))
    res = generate("2026-12-08", src, writer, engine)
    assert res["ok"] is False and res["action"] == "frozen"
    assert writer.calls == [] and engine.payloads == []  # 冻结：不取数不出稿


def test_generate_reports_writer_refusal():
    src, writer = FakeSource(), FakeWriter(ok=False)
    engine = FakeEngine(ReportDraft("x", "agent"))
    res = generate("2026-12-08", src, writer, engine)
    assert res["ok"] is False and res["action"] == "refused"


def test_generate_empty_draft():
    src, writer = FakeSource(), FakeWriter()
    engine = FakeEngine(ReportDraft("   ", "template", "llm-disabled"))
    res = generate("2026-12-08", src, writer, engine)
    assert res["ok"] is False and res["action"] == "empty"
    assert res["degraded"] == "llm-disabled" and writer.calls == []


def test_generate_passes_degraded_and_md_export():
    src, writer = FakeSource(), FakeWriter()
    engine = FakeEngine(ReportDraft("基线", "template", "llm-unavailable: x"))
    seen = []

    def md_export(day):
        seen.append(day)
        return f"/tmp/report_{day}.md"

    res = generate("2026-12-08", src, writer, engine, md_export=md_export)
    assert res["ok"] is True and res["origin"] == "template"
    assert res["degraded"] == "llm-unavailable: x"
    assert res["md_path"].endswith("report_2026-12-08.md") and seen == ["2026-12-08"]


def test_generate_survives_md_export_failure():
    src, writer = FakeSource(), FakeWriter()
    engine = FakeEngine(ReportDraft("x", "agent"))

    def boom(day):
        raise OSError("disk full")

    res = generate("2026-12-08", src, writer, engine, md_export=boom)
    assert res["ok"] is True and res["md_path"] is None  # 投影失败不影响 DB
