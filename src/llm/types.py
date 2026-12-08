"""LLM 能力层的公共类型与端口（Protocol）。

本层**不读文件、不依赖具体 provider**：配置由外部注入（`appconfig.LlmCfg`），
provider 由 `LlmClient` 端口抽象（新增 provider = 新增一个实现类，消费方不动，OCP）。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol, Sequence, runtime_checkable


class LlmUnavailable(RuntimeError):
    """LLM 不可用（未启用 / 超时 / 网络 / 协议不符）。

    **契约**：`tasks.run_task` 会捕获它并降级；任何调用方都不得因它让请求失败。
    `retryable=True` 表示可重试（网络抖动 / 429 / 5xx），否则重试无意义（如 401）。
    """

    def __init__(self, msg: str, *, retryable: bool = False) -> None:
        super().__init__(msg)
        self.retryable = retryable


@dataclass(frozen=True)
class Message:
    role: str  # system | user | assistant
    content: str


@dataclass(frozen=True)
class Completion:
    text: str
    model: str
    total_tokens: int = 0
    finish_reason: str = ""  # "stop" | "length" | ...（length = 被 max_tokens 截断，推理模型常见）
    raw: dict = field(default_factory=dict)


@runtime_checkable
class LlmClient(Protocol):
    """provider 无关的最小端口（ISP：只暴露本层真正需要的两个能力）。"""

    @property
    def model(self) -> str: ...

    def complete(
        self,
        messages: Sequence[Message],
        *,
        json_mode: bool = False,
        max_tokens: int | None = None,
        temperature: float | None = None,
    ) -> Completion: ...

    def embed(self, texts: Sequence[str]) -> list[list[float]]: ...


def as_dict(msg: Message) -> dict[str, Any]:
    return {"role": msg.role, "content": msg.content}
