# -*- coding: utf-8 -*-
"""配置加载单测：从 JSON 读、校验、字段可达、缺文件回退示例。"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from appconfig import (
    AppConfig,
    load_config,
    load_mcp_runtime,
    load_panel_runtime,
    load_tray_runtime,
    load_ws_runtime,
)


def test_load_example():
    root = Path(__file__).resolve().parents[1]
    cfg = load_config(root / "config" / "config.example.json")
    assert isinstance(cfg, AppConfig)
    assert cfg.server.ws.port == 8765
    assert cfg.storage.retention_days == 60
    assert cfg.report.tz_offset_hours == 8
    assert cfg.extension.policy()["max_text"] == 3000


def test_per_consumer_loaders():
    root = Path(__file__).resolve().parents[1]
    ex = root / "config" / "config.example.json"
    ws = load_ws_runtime(ex)
    assert ws.ws.port == 8765 and ws.storage.buffer_capacity == 512 and ws.extension.policy()["idle_s"] == 60
    mc = load_mcp_runtime(ex)
    assert mc.mcp.port == 8766 and mc.report.tz_offset_hours == 8
    tr = load_tray_runtime(ex)
    assert tr.tray.lock_port == 8799 and tr.storage.retention_days == 60
    # ISP：各 runtime 不暴露无关段
    assert not hasattr(ws, "report") and not hasattr(mc, "tray") and not hasattr(tr, "mcp")


def test_panel_runtime_loader():
    """面板进程：panel + llm + storage + report + logging；默认不启用 LLM。"""
    root = Path(__file__).resolve().parents[1]
    ex = root / "config" / "config.example.json"
    pn = load_panel_runtime(ex)
    assert pn.panel.host == "127.0.0.1" and pn.panel.port == 8767
    assert pn.panel.csrf_header == "X-Sophrosyne-CSRF" and pn.panel.token == ""
    assert pn.llm.provider == "none" and pn.llm.enabled is False
    assert pn.llm.data_policy.allow_levels == ["L1"]
    assert pn.report.tz_offset_hours == 8 and pn.storage.db_path.endswith("sophrosyne.db")
    # ISP：不暴露无关段
    assert not hasattr(pn, "tray") and not hasattr(pn, "extension") and not hasattr(pn, "mcp")


def test_panel_runtime_reads_json_sections():
    root = Path(__file__).resolve().parents[1]
    data = json.loads((root / "config" / "config.example.json").read_text(encoding="utf-8"))
    data["panel"]["port"] = 9001
    data["llm"] = {
        "provider": "openai-compatible",
        "base_url": "http://127.0.0.1:11434/v1",
        "model": "qwen",
        "data_policy": {"allow_levels": ["L0", "L1"], "max_chars": 500},
    }
    tmp = Path(tempfile.mkdtemp()) / "config.json"
    tmp.write_text(json.dumps(data), encoding="utf-8")
    pn = load_panel_runtime(tmp)
    assert pn.panel.port == 9001 and pn.panel.base_url == "http://127.0.0.1:9001"
    assert pn.llm.enabled is True and pn.llm.data_policy.max_chars == 500


def test_llm_cfg_fail_fast():
    from appconfig import LlmCfg
    from pydantic import ValidationError

    assert LlmCfg().provider == "none"
    try:
        LlmCfg(provider="anthropic")  # 未知 provider → 启动即报错
        raise AssertionError("应拒绝未知 provider")
    except ValidationError:
        pass
    try:
        LlmCfg(data_policy={"allow_levels": ["L9"]})  # 未知挡位 → 报错
        raise AssertionError("应拒绝未知挡位")
    except ValidationError:
        pass


def test_json_edit_reflected():
    root = Path(__file__).resolve().parents[1]
    data = json.loads((root / "config" / "config.example.json").read_text(encoding="utf-8"))
    data["storage"]["retention_days"] = 30
    data["extension"]["max_sel"] = 200
    tmp = Path(tempfile.mkdtemp()) / "config.json"
    tmp.write_text(json.dumps(data), encoding="utf-8")
    cfg = load_config(tmp)
    assert cfg.storage.retention_days == 30
    assert cfg.extension.policy()["max_sel"] == 200


def test_logging_level_validation():
    from appconfig import LoggingCfg
    from pydantic import ValidationError

    assert LoggingCfg(level="info").level == "INFO"   # 大小写归一
    assert LoggingCfg().level == "INFO"
    try:
        LoggingCfg(level="INF")                       # 非法 → 报错（fail-fast）
        raise AssertionError("应拒绝非法 level")
    except ValidationError:
        pass


def test_missing_copies_example():
    d = Path(tempfile.mkdtemp())
    (d / "config.example.json").write_text(
        (Path(__file__).resolve().parents[1] / "config" / "config.example.json").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    cfg = load_config(d / "config.json")  # 不存在 → 从 example 复制
    assert (d / "config.json").exists()
    assert cfg.server.mcp.port == 8766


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
