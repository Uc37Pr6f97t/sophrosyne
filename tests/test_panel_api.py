# -*- coding: utf-8 -*-
"""面板 JSON API 与页面单测（用 FakeDataSource/FakeNamer 注入，不碰真实库）。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from appconfig import PanelCfg  # noqa: E402  配置模型归 appconfig
from panel import build_app  # noqa: E402
from panel.ports import ReportDraft  # noqa: E402
from starlette.testclient import TestClient  # noqa: E402

BASE = "http://127.0.0.1:8767"
CSRF = {"X-Sophrosyne-CSRF": "1"}

_DEFAULT_REPORT = {
    "day": "2026-12-08",
    "status": "working",
    "narrative": "测试日报",
    "origin": "agent",
    "updated_at": "2026-12-08T01:00:00+00:00",
    "facts_json": "{}",
}


class FakeSource:
    """实现 DataSource + ReportWriter 端口的测试替身。"""

    def __init__(self, report=_DEFAULT_REPORT):
        self.calls = []
        self.written = []
        self._report = report

    def today(self):
        return "2026-12-08"

    def day_bounds(self, day):
        return (f"{day}T00:00:00+00:00", f"{day}T23:59:59+00:00")

    def facts(self, ts_from, ts_to, group_by="subject"):
        self.calls.append((ts_from, ts_to, group_by))
        by_hour = [0] * 24
        by_hour[10] = 120_000
        by_hour_att = [0] * 24
        by_hour_att[10] = 60_000
        return {
            "ts_from": ts_from,
            "ts_to": ts_to,
            "group_by": group_by,
            "total_ms": 120_000,
            "attention_ms": 60_000,
            "event_count": 3,
            "groups": [
                {"key": "csdn.net", "total_ms": 120_000, "attention_ms": 60_000, "count": 3},
                {"key": "runoob.com", "total_ms": 0, "attention_ms": 0, "count": 1},
            ],
            "by_hour_ms": by_hour,
            "by_hour_attention_ms": by_hour_att,
        }

    def report(self, day):
        return self._report

    def events(self, ts_from, ts_to, limit=500):
        return [
            {
                "ts": "2026-12-08T06:00:00+00:00",
                "subject_name": "csdn.net",
                "subject_title": "标题",
                "duration_ms": 60_000,
                "meta": {"description": "描述"},
            }
        ]

    def put_report(self, day, narrative, origin="agent"):
        self.written.append((day, narrative, origin))
        self._report = {**_DEFAULT_REPORT, "day": day, "narrative": narrative, "origin": origin}
        return True


class FakeEngine:
    def __init__(self, draft=None):
        self._draft = draft or ReportDraft("生成的叙事", "agent")
        self.payloads = []

    def draft(self, payload):
        self.payloads.append(payload)
        return self._draft


class FakeNamer:
    def __init__(self):
        self.calls = []

    def name(self, items):
        self.calls.append(items)
        return {i["subject_name"]: "CSDN 社区" for i in items}


def _client(namer=None, cfg=None, engine=None, source=None):
    src = source or FakeSource()
    return TestClient(
        build_app(cfg or PanelCfg(), src, namer=namer, writer=src, engine=engine), base_url=BASE
    )


# ── API ──
def test_health():
    r = _client().get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"
    assert r.json()["llm_namer"] is False


def test_health_reports_namer():
    assert _client(namer=FakeNamer()).get("/api/health").json()["llm_namer"] is True


def test_days_default_range_and_shape():
    r = _client().get("/api/days")
    body = r.json()
    assert r.status_code == 200
    assert body["from"] == "2026-11-09" and body["to"] == "2026-12-08"  # 默认 30 天
    assert len(body["days"]) == 30
    row = body["days"][0]
    assert row["day"] == "2026-11-09"
    assert row["attention_ms"] == 60_000
    assert len(row["by_hour"]) == 24 and len(row["by_hour_attention"]) == 24
    assert row["active_hours"] == 1 and row["blank_hours"] == 23


def test_days_explicit_range_and_bad_range():
    ok = _client().get("/api/days?from=2026-12-01&to=2026-12-03")
    assert [d["day"] for d in ok.json()["days"]] == ["2026-12-01", "2026-12-02", "2026-12-03"]
    bad = _client().get("/api/days?from=2026-12-09&to=2026-12-01")
    assert bad.status_code == 400 and "error" in bad.json()
    bad2 = _client().get("/api/days?from=not-a-date")
    assert bad2.status_code == 400


def test_heatmap_matrix_shape():
    body = _client().get("/api/heatmap?from=2026-12-01&to=2026-12-08").json()
    assert body["hours"] == list(range(24))
    assert body["weekdays"] == ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
    assert len(body["matrix"]) == 7 and all(len(row) == 24 for row in body["matrix"])
    assert body["metric"] == "attention"  # 默认页面停留口径（S-17 后）
    # 12-01 与 12-08 都是周二 → 周二 10 点累加两次；每天 attention 10 点 = 60000
    assert body["matrix"][1][10] == 120_000
    assert body["max_ms"] == 120_000
    assert sum(sum(r) for r in body["matrix"]) == 8 * 60_000


def test_heatmap_total_metric():
    body = _client().get("/api/heatmap?from=2026-12-01&to=2026-12-08&metric=total").json()
    assert body["metric"] == "total"
    assert body["matrix"][1][10] == 240_000  # 全部事件口径
    assert _client().get("/api/heatmap?metric=nope").status_code == 400


def test_range_groups_and_naming():
    src_client = _client()
    plain = src_client.get("/api/range?from=2026-12-08&to=2026-12-08&limit=1").json()
    assert [g["key"] for g in plain["groups"]] == ["csdn.net"]  # limit 生效
    assert plain["groups"][0]["display_name"] == "csdn.net"  # 未请求改名
    assert plain["named"] is False

    namer = FakeNamer()
    named = _client(namer=namer).get(
        "/api/range?from=2026-12-08&to=2026-12-08&named=1"
    ).json()
    assert named["named"] is True
    assert named["groups"][0]["display_name"] == "CSDN 社区"
    assert namer.calls[0][0]["subject_name"] == "csdn.net"


def test_range_rejects_bad_group_by():
    r = _client().get("/api/range?group_by=nope")
    assert r.status_code == 400


def test_day_detail():
    body = _client().get("/api/day/2026-12-08").json()
    assert body["day"] == "2026-12-08"
    assert body["summary"]["attention_ms"] == 60_000
    assert body["summary"]["active_hours"] == 1
    assert body["facts"]["groups"][0]["key"] == "csdn.net"
    assert body["report"]["narrative"] == "测试日报"


def test_day_detail_bad_day():
    assert _client().get("/api/day/2026-13-99").status_code == 400


# ── 页面与片段 ──
def test_pages_render():
    c = _client()
    for path, marker in (
        ("/", "今日概览"),
        ("/day/2026-12-08", "时段分布"),
        ("/viz", "星期 × 小时"),
        ("/knowledge", "尚未接入"),
    ):
        r = c.get(path)
        assert r.status_code == 200, path
        assert marker in r.text, path


def test_day_page_shows_report_and_bad_day():
    c = _client()
    assert "测试日报" in c.get("/day/2026-12-08").text
    assert c.get("/day/nope").status_code == 400


def test_partial_top_list():
    r = _client().get("/partials/top-list?from=2026-12-08&to=2026-12-08")
    assert r.status_code == 200
    assert "csdn.net" in r.text
    assert _client().get("/partials/top-list?from=x").status_code == 400


def test_static_vendor_served_locally():
    r = _client().get("/static/vendor/htmx.min.js")
    assert r.status_code == 200 and len(r.content) > 10_000


def test_unknown_api_path_returns_json_error():
    r = _client().get("/api/nope")
    assert r.status_code == 404
    assert r.json()["error"]


# ── 日报开关（唯一的写操作）──
def test_report_engine_flag_in_health():
    assert _client().get("/api/health").json()["report_engine"] is False
    assert _client(engine=FakeEngine()).get("/api/health").json()["report_engine"] is True


def test_post_report_creates_then_updates():
    src = FakeSource(report=None)  # 无报告 → 首版
    c = _client(engine=FakeEngine(), source=src)
    r1 = c.post("/api/day/2026-12-08/report", headers=CSRF)
    assert r1.status_code == 200
    assert r1.json()["action"] == "created" and r1.json()["origin"] == "agent"
    r2 = c.post("/api/day/2026-12-08/report", headers=CSRF)  # 已有报告 → 增量更新
    assert r2.status_code == 200 and r2.json()["action"] == "updated"
    assert len(src.written) == 2


def test_post_report_passes_previous_narrative_for_incremental():
    src = FakeSource()  # 默认已有报告
    engine = FakeEngine()
    c = _client(engine=engine, source=src)
    c.post("/api/day/2026-12-08/report", headers=CSRF)
    assert engine.payloads[0]["previous_narrative"] == "测试日报"
    assert engine.payloads[0]["delta"]["first_version"] is False


def test_post_report_frozen_is_conflict():
    src = FakeSource(report={**_DEFAULT_REPORT, "status": "frozen"})
    c = _client(engine=FakeEngine(), source=src)
    r = c.post("/api/day/2026-12-08/report", headers=CSRF)
    assert r.status_code == 409 and r.json()["action"] == "frozen"
    assert src.written == []


def test_post_report_without_engine_503():
    r = _client().post("/api/day/2026-12-08/report", headers=CSRF)
    assert r.status_code == 503 and "未配置日报引擎" in r.json()["error"]


def test_post_report_bad_day_400():
    r = _client(engine=FakeEngine()).post("/api/day/2026-13-99/report", headers=CSRF)
    assert r.status_code == 400


def test_post_report_requires_csrf_header():
    r = _client(engine=FakeEngine()).post("/api/day/2026-12-08/report")
    assert r.status_code == 403 and "X-Sophrosyne-CSRF" in r.json()["error"]


def test_day_page_shows_switch_when_engine_present():
    assert 'id="report-switch"' in _client(engine=FakeEngine()).get("/day/2026-12-08").text
    assert 'id="report-switch"' not in _client().get("/day/2026-12-08").text
