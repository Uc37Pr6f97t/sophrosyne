# -*- coding: utf-8 -*-
"""面板安全中间件单测：Host 白名单、CSRF 头、可选 token。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from appconfig import PanelCfg  # noqa: E402  配置模型归 appconfig
from panel import allowed_hosts, build_app  # noqa: E402
from starlette.testclient import TestClient  # noqa: E402

from test_panel_api import FakeSource  # noqa: E402  同目录测试替身


def _app(**kw):
    return build_app(PanelCfg(**kw), FakeSource())


def test_allowed_hosts_pass():
    for base in ("http://127.0.0.1:8767", "http://localhost:8767"):
        assert TestClient(_app(), base_url=base).get("/api/health").status_code == 200


def test_foreign_host_rejected():
    r = TestClient(_app(), base_url="http://evil.example").get("/api/health")
    assert r.status_code == 403
    assert r.json()["error"] == "forbidden host"


def test_csrf_header_required_for_unsafe_methods():
    c = TestClient(_app(), base_url="http://127.0.0.1:8767")
    without = c.post("/api/health")
    assert without.status_code == 403
    assert "X-Sophrosyne-CSRF" in without.json()["error"]
    with_header = c.post("/api/health", headers={"X-Sophrosyne-CSRF": "1"})
    assert with_header.status_code == 405  # 过了安全层，只是没有 POST 路由


def test_safe_methods_do_not_need_csrf():
    c = TestClient(_app(), base_url="http://127.0.0.1:8767")
    assert c.get("/api/health").status_code == 200
    assert c.head("/api/health").status_code == 200


def test_token_empty_means_no_token_check():
    c = TestClient(_app(token=""), base_url="http://127.0.0.1:8767")
    assert c.get("/api/health").status_code == 200


def test_token_enforced_when_configured():
    c = TestClient(_app(token="abc"), base_url="http://127.0.0.1:8767")
    assert c.get("/api/health").status_code == 401
    assert c.get("/api/health?token=abc").status_code == 200
    assert c.get("/api/health", headers={"X-Sophrosyne-Token": "abc"}).status_code == 200


def test_custom_port_and_extra_hosts():
    """白名单只比主机名（端口忽略）；`extra_hosts` 追加（如 Tailscale Serve 域名）。"""
    cfg = PanelCfg(port=9001, extra_hosts=["laptop.tail1234.ts.net"])
    hosts = allowed_hosts(cfg)
    assert "127.0.0.1" in hosts and "laptop.tail1234.ts.net" in hosts
    assert "127.0.0.1:9001" not in hosts  # 端口被忽略
    assert cfg.base_url == "http://127.0.0.1:9001"
    assert (
        TestClient(build_app(cfg, FakeSource()), base_url="http://laptop.tail1234.ts.net:9999")
        .get("/api/health")
        .status_code
        == 200
    )


def test_report_post_needs_csrf_header():
    c = TestClient(_app(), base_url="http://127.0.0.1:8767")
    assert c.post("/api/day/2026-12-08/report").status_code == 403
    assert c.post("/api/day/2026-12-08/report", headers={"X-Sophrosyne-CSRF": "1"}).status_code == 503
