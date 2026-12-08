"""openai-compatible 客户端（唯一 provider 实现）。

只用标准库 `urllib`（不新增依赖）；传输层以 `transport` 可注入，便于测试与将来换 httpx。
新增 provider = 新增一个实现 `LlmClient` 端口的类，本文件与消费方都不动（OCP）。
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Callable, Sequence

from appconfig import LlmCfg
from .types import Completion, LlmUnavailable, Message

# (url, headers, body, timeout_s) -> 解析后的 JSON dict
Transport = Callable[[str, dict, dict, float], dict]


def urllib_transport(url: str, headers: dict, body: dict, timeout_s: float) -> dict:
    req = urllib.request.Request(
        url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:  # noqa: S310 (本地/自配端点)
            raw = resp.read()
    except urllib.error.HTTPError as e:
        raise LlmUnavailable(f"http {e.code}", retryable=e.code in (429, 500, 502, 503, 504)) from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise LlmUnavailable(f"network: {e}", retryable=True) from e
    try:
        return json.loads(raw.decode("utf-8"))
    except ValueError as e:
        raise LlmUnavailable("bad json response") from e


class OpenAICompatClient:
    """实现 `LlmClient` 端口。密钥只从环境变量读，且**从不写入日志**。"""

    def __init__(
        self,
        cfg: LlmCfg,
        *,
        transport: Transport = urllib_transport,
        retries: int = 2,
        backoff_s: float = 0.5,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._cfg = cfg
        self._transport = transport
        self._retries = max(0, int(retries))
        self._backoff = max(0.0, float(backoff_s))
        self._sleep = sleep

    @property
    def model(self) -> str:
        return self._cfg.model

    @property
    def enabled(self) -> bool:
        return self._cfg.enabled

    # ── 端口实现 ──
    def complete(
        self,
        messages: Sequence[Message],
        *,
        json_mode: bool = False,
        max_tokens: int | None = None,
        temperature: float | None = None,
    ) -> Completion:
        body: dict = {
            "model": self._cfg.model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "max_tokens": max_tokens or self._cfg.max_tokens,
            "temperature": self._cfg.temperature if temperature is None else temperature,
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        data = self._post("/chat/completions", body)
        try:
            choice = data["choices"][0]
            text = choice["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as e:
            raise LlmUnavailable("unexpected chat response shape") from e
        usage = data.get("usage") or {}
        return Completion(
            text=text,
            model=data.get("model") or self._cfg.model,
            total_tokens=int(usage.get("total_tokens") or 0),
            finish_reason=str(choice.get("finish_reason") or ""),
            raw=data,
        )

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        data = self._post("/embeddings", {"model": self._cfg.model, "input": list(texts)})
        try:
            return [list(item["embedding"]) for item in data["data"]]
        except (KeyError, TypeError) as e:
            raise LlmUnavailable("unexpected embeddings response shape") from e

    # ── 内部 ──
    def _post(self, path: str, body: dict) -> dict:
        url = self._cfg.base_url.rstrip("/") + path
        headers = {"Content-Type": "application/json"}
        key = self._cfg.api_key()
        if key:
            headers["Authorization"] = f"Bearer {key}"
        last: LlmUnavailable | None = None
        for attempt in range(self._retries + 1):
            try:
                return self._transport(url, headers, body, self._cfg.timeout_s)
            except LlmUnavailable as e:
                last = e
                if not e.retryable or attempt >= self._retries:
                    raise
                self._sleep(self._backoff * (2 ** attempt))
        raise last or LlmUnavailable("unreachable")
