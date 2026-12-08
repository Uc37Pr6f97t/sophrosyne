# -*- coding: utf-8 -*-
"""openai-compatible 客户端单测：请求形状、密钥头、重试、embed、异常形状。"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from appconfig import LlmCfg  # noqa: E402  配置模型归 appconfig
from llm import LlmUnavailable, Message, OpenAICompatClient  # noqa: E402


def _cfg(**kw):
    base = dict(provider="openai-compatible", base_url="http://x/v1/", model="m")
    base.update(kw)
    return LlmCfg(**base)


def _ok(content="hi", tokens=12):
    return {
        "model": "m",
        "choices": [{"message": {"content": content}}],
        "usage": {"total_tokens": tokens},
    }


def test_complete_request_shape_and_parse():
    seen = {}

    def transport(url, headers, body, timeout):
        seen.update(url=url, headers=headers, body=body, timeout=timeout)
        return _ok()

    client = OpenAICompatClient(_cfg(timeout_s=7.0), transport=transport)
    comp = client.complete([Message("system", "s"), Message("user", "u")], json_mode=True, max_tokens=50)

    assert seen["url"] == "http://x/v1/chat/completions"  # 尾部斜杠已归一
    assert seen["timeout"] == 7.0
    assert seen["body"]["model"] == "m"
    assert seen["body"]["max_tokens"] == 50
    assert seen["body"]["response_format"] == {"type": "json_object"}
    assert seen["body"]["messages"] == [
        {"role": "system", "content": "s"},
        {"role": "user", "content": "u"},
    ]
    assert "Authorization" not in seen["headers"]  # 无密钥则不带
    assert comp.text == "hi" and comp.total_tokens == 12 and comp.model == "m"


def test_api_key_from_env_becomes_bearer(monkeypatch):
    monkeypatch.setenv("SOPHROSYNE_LLM_KEY", "secret")
    seen = {}

    def transport(url, headers, body, timeout):
        seen.update(headers=headers)
        return _ok()

    OpenAICompatClient(_cfg(), transport=transport).complete([Message("user", "u")])
    assert seen["headers"]["Authorization"] == "Bearer secret"


def test_retry_on_retryable_then_success():
    calls = {"n": 0}
    slept = []

    def transport(url, headers, body, timeout):
        calls["n"] += 1
        if calls["n"] == 1:
            raise LlmUnavailable("network: boom", retryable=True)
        return _ok("second")

    client = OpenAICompatClient(_cfg(), transport=transport, retries=2, backoff_s=0.1, sleep=slept.append)
    assert client.complete([Message("user", "u")]).text == "second"
    assert calls["n"] == 2 and slept == [0.1]


def test_no_retry_on_non_retryable():
    calls = {"n": 0}

    def transport(url, headers, body, timeout):
        calls["n"] += 1
        raise LlmUnavailable("http 401")

    client = OpenAICompatClient(_cfg(), transport=transport, retries=3, sleep=lambda _: None)
    with pytest.raises(LlmUnavailable):
        client.complete([Message("user", "u")])
    assert calls["n"] == 1


def test_retry_exhausted_raises():
    calls = {"n": 0}

    def transport(url, headers, body, timeout):
        calls["n"] += 1
        raise LlmUnavailable("http 503", retryable=True)

    client = OpenAICompatClient(_cfg(), transport=transport, retries=2, sleep=lambda _: None)
    with pytest.raises(LlmUnavailable):
        client.complete([Message("user", "u")])
    assert calls["n"] == 3  # retries + 1


def test_unexpected_shape_raises_unavailable():
    client = OpenAICompatClient(_cfg(), transport=lambda *a: {"oops": 1})
    with pytest.raises(LlmUnavailable):
        client.complete([Message("user", "u")])


def test_embed_parses_vectors():
    seen = {}

    def transport(url, headers, body, timeout):
        seen.update(url=url, body=body)
        return {"data": [{"embedding": [0.1, 0.2]}, {"embedding": [0.3, 0.4]}]}

    out = OpenAICompatClient(_cfg(), transport=transport).embed(["a", "b"])
    assert seen["url"] == "http://x/v1/embeddings"
    assert seen["body"]["input"] == ["a", "b"]
    assert out == [[0.1, 0.2], [0.3, 0.4]]


def test_embed_bad_shape_raises():
    client = OpenAICompatClient(_cfg(), transport=lambda *a: {"data": [{"nope": 1}]})
    with pytest.raises(LlmUnavailable):
        client.embed(["a"])
