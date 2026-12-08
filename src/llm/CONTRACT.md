# 模块契约：llm（LLM 能力层）

> 归属：**pi/minimax-m4**（2026-12-08 新建）。按 `docs/目录规则.md` §5。
> 定位：数据平台的**加工层底座**——只提供"安全、可降级、可重算"的调用能力，**不产出业务语义**。

## 1. 职责

- 提供 provider 无关的调用端口（`LlmClient`）与唯一实现（openai-compatible）。
- 提供任务注册表与统一执行器：prompt 模板 + 输入/输出 schema + 版本 + provenance。
- 提供隐私闸门（采集挡位白名单 + 字符上限）与每日 token 预算。
- 提供结果缓存（进程内，键 = 任务名|版本|模型|输入 sha256）。

## 2. 对外接口（公开 API）

| 接口 | 说明 |
|---|---|
| `LlmCfg` / `DataPolicy`（归 `appconfig`） | 配置模型（纯 schema；密钥只存环境变量名） |
| `LlmClient` / `Message` / `Completion` / `LlmUnavailable` | provider 无关端口与类型（`Completion.finish_reason` 用于截断判定） |
| `OpenAICompatClient` | 唯一 provider 实现；`transport` 可注入（测试/将来换 httpx） |
| `Cache` / `InMemoryCache` / `NullCache` | 缓存端口与实现 |
| `Gate` / `GateDecision` / `Budget` | 闸门与预算 |
| `TaskSpec` / `TaskRegistry` / `TaskResult` / `Provenance` / `run_task` | 任务注册与执行 |
| `NAME_CLUSTER` / `DAILY_REPORT` / `default_registry()` | 内置任务：标签改写（只改文案）/ 日报叙事（面板日报开关用） |

**内部（勿依赖）**：`llm.types.as_dict`、`llm.client.urllib_transport` 之外的模块级私有成员、`llm.tasks._parse/_sha256`。

## 3. 不变量（frozen）

1. **不改事实**：本层只读输入、只返回派生结果；**永不写 `events` 表**。
2. **降级不阻塞**：`run_task` 永不抛异常；失败一律 `TaskResult(ok=False, degraded=原因)`。
3. **密钥不落盘、不进日志**：只从 `api_key_env` 指向的环境变量读（未设则不带 `Authorization` 头）。
4. **外发必经闸门**：任何 prompt 文本都要过 `Gate.check(level, text)`；挡位不在白名单或预算耗尽 → 拒绝。
5. **派生可重算**：产出必带 `Provenance(task, version, model, input_hash, cached, created_at)`。
6. **加 provider / 加任务不动消费方**（OCP）：新增实现类 / 新增 `TaskSpec` 注册即可。
7. **形状由执行器给出**：`run_task` 自动把输出模型的 JSON Schema 注入 system prompt——
   只靠任务 prompt 描述形状时，模型常把字段放错层（实测：把 `subject_name` 放顶层），白白浪费一次修复重试。
8. **截断即降级**：`finish_reason == "length"`（推理模型把 `max_tokens` 吃在 reasoning 上、`content` 为空）
   直接降级为 `truncated:max_tokens=…`，**不再浪费修复重试**；调大 `max_tokens` 即可。
9. **任务级限长**：`TaskSpec.max_chars` 覆盖策略级 `data_policy.max_chars`（日报输入远大于标签任务）。

## 4. 依赖

- 仅标准库 + `pydantic`（与项目一致）。**不新增第三方依赖**（HTTP 用 `urllib`）。
- 只依赖 `appconfig` 的**配置模型**（`LlmCfg` / `DataPolicy`）——配置唯一入口；不依赖 `core` / `summarize` / `transport`。
- **不读配置文件、不写数据库**。

## 5. 已知限制

- 缓存是**进程内**的：重启失效、多进程不共享。要落 SQLite 需新增迁移（属冻结区，另提需求）。
- 预算按进程计数，重启清零；不跨进程汇总。
- 只支持 `openai-compatible`（`none` 表示不启用）；结构化输出依赖 `response_format: json_object`，
  个别兼容实现不支持时会在 schema 校验处降级（有 1 次修复重试）。
- `embed()` 已实现但当前无消费方。

## 6. 变更留痕

改动本模块须在 `docs/变更记忆.md` 追加记录；改第 3 节不变量须先改本文件并记「冲突覆盖」。
