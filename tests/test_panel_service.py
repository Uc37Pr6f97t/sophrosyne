# -*- coding: utf-8 -*-
"""组合根 panel_service.py 的装配单测（守护：入口能 import、命名器按配置装配）。

背景：配置模型从 `llm` 移到 `appconfig` 时，入口曾因 `from llm import LlmCfg` 起不来，
而当时的单测都没 import 这个入口 → 回归没被抓住。本文件就是那条护栏。
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from appconfig import LlmCfg  # noqa: E402
import panel_service  # noqa: E402


def test_entry_imports():
    assert callable(panel_service.main)
    assert callable(panel_service.build_namer)
    assert panel_service.LlmSubjectNamer is not None


def test_namer_none_when_llm_disabled():
    assert panel_service.build_namer(LlmCfg()) is None  # provider=none → 不装配
    assert panel_service.build_namer(LlmCfg(provider="openai-compatible", base_url="", model="m")) is None


def test_namer_built_when_enabled():
    namer = panel_service.build_namer(
        LlmCfg(provider="openai-compatible", base_url="http://127.0.0.1:3425/v1", model="m")
    )
    assert namer is not None
    assert namer.name([]) is None  # 空输入：任务输入校验失败 → 降级返回 None（不抛）


def test_namer_degrades_when_unreachable():
    """端点不可达时必须降级（不抛），面板回落原名。"""
    namer = panel_service.build_namer(
        LlmCfg(
            provider="openai-compatible",
            base_url="http://127.0.0.1:1/v1",  # 必然连不上
            model="m",
            timeout_s=1.0,
        )
    )
    out = namer.name([{"subject_name": "csdn.net", "sample_titles": [], "total_ms": 1}])
    assert out is None


# ── 日报引擎（总是装配；LLM 未启用也能出模板基线）──
def test_report_engine_always_built_and_falls_back_to_template():
    engine = panel_service.build_report_engine(LlmCfg())  # provider=none
    draft = engine.draft(
        {
            "day": "2026-12-08",
            "facts": {
                "ts_from": "a",
                "ts_to": "b",
                "group_by": "subject",
                "total_ms": 120_000,
                "attention_ms": 120_000,
                "event_count": 2,
                "groups": [{"key": "csdn.net", "total_ms": 120_000, "attention_ms": 120_000, "count": 2}],
                "by_hour_ms": [0] * 24,
            },
            "events": [],
            "previous_narrative": "",
            "delta": {"first_version": True},
        }
    )
    assert draft.origin == "template"
    assert draft.degraded == "llm-disabled"
    assert "2026-12-08" in draft.narrative and "csdn.net" in draft.narrative


def test_md_export_returns_none_without_report(tmp_path):
    export = panel_service.make_md_export(str(tmp_path / "t.db"), str(tmp_path / "reports"))
    assert export("2026-12-08") is None  # 无报告 → None（不抛）
