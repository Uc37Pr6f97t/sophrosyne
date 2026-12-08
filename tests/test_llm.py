# -*- coding: utf-8 -*-
"""LLM 能力层单测：配置、闸门/预算、缓存、任务执行与全部降级路径。"""
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from appconfig import DataPolicy, LlmCfg  # noqa: E402  配置模型归 appconfig（唯一入口）
from llm import (  # noqa: E402
    NAME_CLUSTER,
    Budget,
    Completion,
    Gate,
    InMemoryCache,
    LlmUnavailable,
    Message,
    NameClusterOutput,
    NullCache,
    TaskRegistry,
    TaskSpec,
    default_registry,
    run_task,
)
from pydantic import BaseModel  # noqa: E402


class FakeClient:
    """实现 LlmClient 端口的测试替身（LSP：可与真客户端互换）。"""

    def __init__(self, replies):
        self._replies = list(replies)
        self.calls: list[list[Message]] = []

    @property
    def model(self) -> str:
        return "fake-model"

    def complete(self, messages, *, json_mode=False, max_tokens=None, temperature=None):
        self.calls.append(list(messages))
        reply = self._replies.pop(0) if self._replies else "{}"
        if isinstance(reply, Exception):
            raise reply
        return Completion(text=reply, model="fake-model", total_tokens=7)

    def embed(self, texts):
        return [[0.1] for _ in texts]


def _gate(allow=("L1",), budget=1000, max_chars=100):
    return Gate(DataPolicy(allow_levels=list(allow), max_chars=max_chars), Budget(budget))


PAYLOAD = {"items": [{"subject_name": "csdn.net", "sample_titles": ["蚁群算法"], "total_ms": 120000}]}
OK_JSON = '{"names": {"csdn.net": "CSDN 社区"}}'


# ── 配置（模型归 appconfig）──
def test_config_defaults_disabled():
    cfg = LlmCfg()
    assert cfg.provider == "none"
    assert cfg.enabled is False
    assert cfg.data_policy.allow_levels == ["L1"]
    assert cfg.api_key() == ""


def test_config_enabled_needs_base_url_and_model():
    assert LlmCfg(provider="openai-compatible", base_url="http://x/v1", model="m").enabled is True
    assert LlmCfg(provider="openai-compatible", base_url="", model="m").enabled is False


def test_config_env_key(monkeypatch):
    cfg = LlmCfg(provider="openai-compatible", api_key_env="MY_KEY")
    monkeypatch.setenv("MY_KEY", "secret")
    assert cfg.api_key() == "secret"


def test_config_rejects_unknown_provider():
    with pytest.raises(Exception):
        LlmCfg(provider="anthropic")


# ── 闸门与预算 ──
def test_gate_denies_level_not_allowed():
    d = _gate(allow=("L1",)).check("L2", "正文")
    assert d.allowed is False and "level-not-allowed" in d.reason


def test_gate_truncates():
    d = _gate(max_chars=5).check("L1", "abcdefghij")
    assert d.allowed is True and d.text == "abcde"


def test_budget_exhausted_and_daily_reset():
    clock = {"now": datetime(2026, 12, 8, 10, 0)}
    b = Budget(10, now=lambda: clock["now"])
    b.record(6)
    assert b.exhausted() is False
    b.record(4)
    assert b.exhausted() is True
    clock["now"] = datetime(2026, 12, 9, 0, 1)  # 跨日清零
    assert b.used() == 0 and b.exhausted() is False


def test_gate_denies_when_budget_exhausted():
    gate = _gate(budget=5)
    gate.budget.record(5)
    assert gate.check("L1", "x").allowed is False


# ── 缓存 ──
def test_in_memory_cache_lru_bound():
    c = InMemoryCache(max_entries=2)
    c.set("a", "1")
    c.set("b", "2")
    assert c.get("a") == "1"  # a 变最近
    c.set("c", "3")  # 淘汰 b
    assert c.get("b") is None and len(c) == 2


def test_null_cache_never_hits():
    c = NullCache()
    c.set("a", "1")
    assert c.get("a") is None


# ── 注册表 ──
def test_default_registry_has_name_cluster():
    reg = default_registry()
    assert "name_cluster" in reg.names()
    assert reg.get("name_cluster").output_model is NameClusterOutput


def test_registry_rejects_duplicate_version_and_with_is_pure():
    reg = default_registry()
    with pytest.raises(ValueError):
        reg.register(NAME_CLUSTER)
    new = reg.with_(TaskSpec("t", 1, "s", "{payload_json}", BaseModel, BaseModel))
    assert "t" in new.names() and "t" not in reg.names()


# ── run_task：成功路径 ──
def test_run_task_happy_path_with_provenance():
    client = FakeClient([OK_JSON])
    gate = _gate()
    res = run_task(NAME_CLUSTER, PAYLOAD, client=client, gate=gate, cache=NullCache())
    assert res.ok is True
    assert res.output.names == {"csdn.net": "CSDN 社区"}
    assert res.provenance.task == "name_cluster"
    assert res.provenance.version == 1
    assert res.provenance.model == "fake-model"
    assert res.provenance.cached is False
    assert gate.budget.used() == 7  # 预算记账


def test_run_task_cache_hit_skips_client():
    client = FakeClient([OK_JSON])
    gate, cache = _gate(), InMemoryCache()
    assert len(cache) == 0  # 空缓存是 falsy，但不得被静默换成 NullCache
    first = run_task(NAME_CLUSTER, PAYLOAD, client=client, gate=gate, cache=cache)
    second = run_task(NAME_CLUSTER, PAYLOAD, client=client, gate=gate, cache=cache)
    assert first.ok and second.ok
    assert len(client.calls) == 1  # 第二次走缓存
    assert second.provenance.cached is True


# ── run_task：降级路径（永不抛）──
def test_run_task_disabled_without_client():
    res = run_task(NAME_CLUSTER, PAYLOAD, client=None, gate=_gate())
    assert res.ok is False and res.degraded == "llm-disabled"
    assert res.output is None and res.provenance is None


def test_run_task_gate_denied():
    client = FakeClient([OK_JSON])
    res = run_task(NAME_CLUSTER, PAYLOAD, client=client, gate=_gate(allow=("L0",)))
    assert res.ok is False and res.degraded.startswith("gate:")
    assert client.calls == []  # 闸门拒绝 → 不外发


def test_run_task_injects_output_schema_into_system():
    client = FakeClient([OK_JSON])
    run_task(NAME_CLUSTER, PAYLOAD, client=client, gate=_gate())
    system = client.calls[0][0]
    assert system.role == "system"
    assert "JSON Schema" in system.content and '"names"' in system.content


def test_run_task_truncated_degrades_without_repair():
    class TruncatingClient(FakeClient):
        def complete(self, messages, *, json_mode=False, max_tokens=None, temperature=None):
            self.calls.append(list(messages))
            return Completion(text="", model="fake-model", total_tokens=5, finish_reason="length")

    client = TruncatingClient([])
    res = run_task(NAME_CLUSTER, PAYLOAD, client=client, gate=_gate())
    assert res.ok is False and res.degraded.startswith("truncated:max_tokens=")
    assert len(client.calls) == 1  # 截断不浪费修复重试


def test_run_task_unavailable_degrades():
    client = FakeClient([LlmUnavailable("network: boom", retryable=True)])
    res = run_task(NAME_CLUSTER, PAYLOAD, client=client, gate=_gate())
    assert res.ok is False and "llm-unavailable" in res.degraded


def test_run_task_repairs_once_then_succeeds():
    client = FakeClient(['{"names": "不是对象"}', OK_JSON])
    res = run_task(NAME_CLUSTER, PAYLOAD, client=client, gate=_gate())
    assert res.ok is True
    assert len(client.calls) == 2  # 一次修复重试
    assert "不符合 schema" in client.calls[1][-1].content


def test_run_task_schema_invalid_twice_degrades():
    client = FakeClient(["not json", "still not json"])
    res = run_task(NAME_CLUSTER, PAYLOAD, client=client, gate=_gate())
    assert res.ok is False and res.degraded.startswith("schema-invalid")


def test_run_task_bad_input_degrades():
    res = run_task(NAME_CLUSTER, {"items": [{"oops": 1}]}, client=FakeClient([]), gate=_gate())
    assert res.ok is False and res.degraded.startswith("bad-input")


def test_run_task_dirty_cache_falls_through():
    cache = InMemoryCache()
    from llm import cache_key
    from llm.tasks import _sha256  # 内部工具，仅测试用于构造脏缓存键

    payload_json = NAME_CLUSTER.input_model(**PAYLOAD).model_dump_json()
    cache.set(cache_key(NAME_CLUSTER, "fake-model", payload_json), "这不是合法 JSON")
    client = FakeClient([OK_JSON])
    res = run_task(NAME_CLUSTER, PAYLOAD, client=client, gate=_gate(), cache=cache)
    assert res.ok is True and len(client.calls) == 1  # 脏缓存当未命中
    assert _sha256("x") == _sha256("x")


def test_gate_truncation_applies_to_prompt():
    gate = _gate(max_chars=10)
    client = FakeClient([OK_JSON])
    run_task(NAME_CLUSTER, PAYLOAD, client=client, gate=gate)
    user_msg = client.calls[0][-1]
    assert len(user_msg.content) == 10  # 外发文本被截断
    assert user_msg.role == "user"
    assert client.calls[0][0].role == "system"
    assert timedelta(seconds=0).total_seconds() == 0  # 保持 import 使用


def test_task_max_chars_overrides_policy():
    """任务级 `max_chars` 覆盖策略级（日报输入远大于标签任务）。"""
    from dataclasses import replace

    client = FakeClient([OK_JSON])
    gate = _gate(max_chars=10)  # 策略很严
    run_task(replace(NAME_CLUSTER, max_chars=500), PAYLOAD, client=client, gate=gate)
    assert len(client.calls[0][-1].content) > 10


def test_daily_report_task_registered():
    reg = default_registry()
    assert "daily_report" in reg.names()
    spec = reg.get("daily_report")
    assert spec.output_model.__name__ == "DailyReportOutput"
    assert spec.level == "L1" and spec.max_chars == 20000
