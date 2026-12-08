"""任务注册表 + 统一执行器（结构化输出、缓存、闸门、降级、provenance）。

**核心契约**：`run_task` 永不抛异常——LLM 未启用 / 被闸门拒绝 / 不可用 / 输出不合 schema
一律返回 `TaskResult(ok=False, degraded=...)`，调用方据此回落规则（"降级不阻塞"）。
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, ValidationError

from .cache import Cache, NullCache
from .gate import Gate
from .types import LlmClient, LlmUnavailable, Message


@dataclass(frozen=True)
class Provenance:
    """派生结果的出处：可重算、可对比、可回滚。"""

    task: str
    version: int
    model: str
    input_hash: str
    cached: bool
    created_at: str


@dataclass(frozen=True)
class TaskSpec:
    name: str
    version: int
    system: str
    user_template: str  # 用 {payload_json} 占位
    input_model: type[BaseModel]
    output_model: type[BaseModel]
    level: str = "L1"  # 送闸门的采集挡位
    max_tokens: int | None = None
    temperature: float | None = None
    max_chars: int | None = None  # 任务级外发字符上限（缺省用策略的 data_policy.max_chars）


@dataclass(frozen=True)
class TaskResult:
    ok: bool
    output: BaseModel | None = None
    provenance: Provenance | None = None
    degraded: str | None = None  # ok=False 时的降级原因


class TaskRegistry:
    """任务名 → TaskSpec。`with_` 返回新实例（不污染共享注册表）。"""

    def __init__(self, specs: dict[str, TaskSpec] | None = None) -> None:
        self._specs: dict[str, TaskSpec] = dict(specs or {})

    def register(self, spec: TaskSpec) -> None:
        old = self._specs.get(spec.name)
        if old is not None and old.version == spec.version:
            raise ValueError(f"task {spec.name} v{spec.version} already registered")
        self._specs[spec.name] = spec

    def with_(self, spec: TaskSpec) -> "TaskRegistry":
        new = TaskRegistry(self._specs)
        new.register(spec)
        return new

    def get(self, name: str) -> TaskSpec:
        try:
            return self._specs[name]
        except KeyError:
            raise KeyError(f"unknown task: {name}") from None

    def names(self) -> list[str]:
        return sorted(self._specs)


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def cache_key(spec: TaskSpec, model: str, payload_json: str) -> str:
    return _sha256(f"{spec.name}|{spec.version}|{model}|{payload_json}")


def _schema_hint(model: type[BaseModel]) -> str:
    """把输出模型的 JSON Schema 注入 system prompt。

    试验结论：只靠任务 prompt 描述形状，模型常把字段放错层（如把 subject_name 放到顶层），
    schema 校验才会报错——既慢又白费一次修复重试。故统一由执行器给出权威形状。
    """
    return (
        "\n\n输出必须是符合以下 JSON Schema 的 JSON 对象，不要输出任何多余字段或解释：\n"
        + json.dumps(model.model_json_schema(), ensure_ascii=False)
    )


def _parse(text: str, model: type[BaseModel]) -> tuple[BaseModel | None, str]:
    raw = text.strip()
    if raw.startswith("```"):  # 容忍模型包代码围栏
        raw = raw.strip("`")
        raw = raw.split("\n", 1)[1] if "\n" in raw else raw
        raw = raw.rsplit("```", 1)[0]
    try:
        data: Any = json.loads(raw)
    except ValueError as e:
        return None, f"not-json: {e}"
    try:
        return model.model_validate(data), ""
    except ValidationError as e:
        return None, f"schema: {e.errors()[0].get('msg', 'invalid')}"


def run_task(
    spec: TaskSpec,
    payload: dict | BaseModel,
    *,
    client: LlmClient | None,
    gate: Gate,
    cache: Cache | None = None,
) -> TaskResult:
    """跑一个任务；任何失败都降级为 `ok=False`（不抛）。"""
    # 注意：不能用 `cache or NullCache()`——空缓存实现了 __len__，falsy，会被静默换成 NullCache
    cache = NullCache() if cache is None else cache
    try:
        model_in = (
            payload if isinstance(payload, BaseModel) else spec.input_model.model_validate(payload)
        )
    except ValidationError as e:
        return TaskResult(False, degraded=f"bad-input: {e.errors()[0].get('msg', 'invalid')}")

    payload_json = model_in.model_dump_json()
    decision = gate.check(
        spec.level, spec.user_template.format(payload_json=payload_json), spec.max_chars
    )
    if not decision.allowed:
        return TaskResult(False, degraded=f"gate:{decision.reason}")

    model_name = getattr(client, "model", "") if client is not None else ""
    key = cache_key(spec, model_name, payload_json)
    input_hash = _sha256(payload_json)
    now = datetime.now(timezone.utc).isoformat()

    cached = cache.get(key)
    if cached is not None:
        out, _ = _parse(cached, spec.output_model)
        if out is not None:  # 缓存脏了则当未命中
            return TaskResult(
                True, out, Provenance(spec.name, spec.version, model_name, input_hash, True, now)
            )

    if client is None:
        return TaskResult(False, degraded="llm-disabled")

    messages = [Message("system", spec.system + _schema_hint(spec.output_model)), Message("user", decision.text)]
    tokens = 0
    out: BaseModel | None = None
    err = ""
    try:
        for attempt in range(2):  # 第二次为"修复"尝试
            comp = client.complete(
                messages,
                json_mode=True,
                max_tokens=spec.max_tokens,
                temperature=spec.temperature,
            )
            tokens += comp.total_tokens
            if comp.finish_reason == "length":
                # 推理模型把预算吃在 reasoning 上、content 为空；再修一次也没用，直接降级
                return TaskResult(False, degraded=f"truncated:max_tokens={spec.max_tokens or 'cfg'}")
            out, err = _parse(comp.text, spec.output_model)
            if out is not None:
                break
            messages = messages + [
                Message("assistant", comp.text),
                Message("user", f"上一次输出不符合 schema（{err}）。只输出符合 schema 的 JSON，不要解释。"),
            ]
    except LlmUnavailable as e:
        return TaskResult(False, degraded=f"llm-unavailable: {e}")
    finally:
        gate.budget.record(tokens)

    if out is None:
        return TaskResult(False, degraded=f"schema-invalid: {err}")

    cache.set(key, out.model_dump_json())
    return TaskResult(
        True, out, Provenance(spec.name, spec.version, model_name, input_hash, False, now)
    )
