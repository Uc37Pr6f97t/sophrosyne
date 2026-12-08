"""LLM 能力层（数据平台的"加工层"底座）。

**对外公开接口**（其余均为内部实现，勿直接依赖）：

| 接口 | 用途 |
|---|---|
| `LlmClient` / `Message` / `Completion` / `LlmUnavailable` | provider 无关端口与类型 |
| `OpenAICompatClient` | 唯一 provider 实现（openai-compatible） |
| `Cache` / `InMemoryCache` / `NullCache` | 结果缓存端口与实现 |
| `Gate` / `GateDecision` / `Budget` | 隐私闸门 + 每日预算 |
| `TaskSpec` / `TaskRegistry` / `TaskResult` / `Provenance` / `run_task` | 任务注册与统一执行（永不抛） |
| `NAME_CLUSTER` / `default_registry` | 内置任务（首个：把标识改写成中文短标签） |

配置模型（`LlmCfg` / `DataPolicy`）与加载器（`load_panel_runtime`）归 `appconfig`——**配置唯一入口**。

**不变量**：不写 `events`；不改事实；密钥只从环境变量读且不进日志；
任何失败都降级（`ok=False` + `degraded` 原因），不阻塞调用方。
"""
from .builtin_tasks import (
    DAILY_REPORT,
    NAME_CLUSTER,
    DailyReportInput,
    DailyReportOutput,
    NameClusterInput,
    NameClusterOutput,
    ReportEvent,
    default_registry,
)
from .cache import Cache, InMemoryCache, NullCache
from .client import OpenAICompatClient, Transport, urllib_transport
from .gate import Budget, Gate, GateDecision
from .tasks import Provenance, TaskRegistry, TaskResult, TaskSpec, cache_key, run_task
from .types import Completion, LlmClient, LlmUnavailable, Message

__all__ = [
    "DAILY_REPORT",
    "NAME_CLUSTER",
    "Budget",
    "Cache",
    "Completion",
    "DailyReportInput",
    "DailyReportOutput",
    "Gate",
    "GateDecision",
    "InMemoryCache",
    "LlmClient",
    "LlmUnavailable",
    "Message",
    "NameClusterInput",
    "NameClusterOutput",
    "NullCache",
    "OpenAICompatClient",
    "Provenance",
    "ReportEvent",
    "TaskRegistry",
    "TaskResult",
    "TaskSpec",
    "Transport",
    "cache_key",
    "default_registry",
    "run_task",
    "urllib_transport",
]
