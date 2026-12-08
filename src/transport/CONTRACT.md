# 模块契约：transport（接入层）

> **归属：本会话（2026-12-09 认领）**。按 `docs/目录规则.md` §4 模块归属制。
> 定位：**生产者（浏览器扩展 / 未来的 app 采集等）↔ 本地服务** 的接入层——WebSocket + JSON 通用事件信封。
> 不含业务语义：不写 SQL（交 writer）、不产摘要（交 summarize/panel）；只有"收 → 校验 → 规范化 → 入双缓冲 → 批量落盘"。

## 1. 组成与职责

| 文件 | 职责 |
|---|---|
| `protocol.py` | 消息模型（pydantic）+ 解析 + `to_event` 映射为 `core.Event`。**纯函数，无 I/O** |
| `receiver.py` | WS 服务端：token 鉴权、接收分发、双缓冲、定时批量落盘、在线判定 |
| `__init__.py` | 包标记 |

## 2. 对外接口（公开 API）

**protocol.py**
| 符号 | 说明 |
|---|---|
| `PROTOCOL_VERSION` | 协议版本，当前 = **2**；破坏性变更须升版本 |
| `Subject` | `{type,name,title}`（web=域名 / app=进程名 / doc=文档名） |
| `HelloMsg` | `{type:"hello", source, ext_version, v}` |
| `EventMsg` | `{type:"event", source, event_id, ts, duration_ms, duration_kind, subject, meta, profile}` |
| `HeartbeatMsg` | `{type:"heartbeat"}` |
| `parse_message(raw) -> HelloMsg|EventMsg|HeartbeatMsg` | 解析并校验（非法抛异常，调用方转 error 帧） |
| `to_event(msg: EventMsg) -> core.Event` | 协议 → 内部事件契约（subject.* → subject_type/name/title） |

其中 `EventMsg.ts` 支持 **ISO-8601 字符串** 或 **epoch 毫秒整数**（`field_validator(mode="before")` 归一为带时区的 `datetime`）。

**receiver.py**
| 符号 | 说明 |
|---|---|
| `Receiver(ws_cfg, flush_interval_s, ext_policy, buffer, writer)` | 构造注入：`ws_cfg`（host/port/token）、刷盘间隔、下发给扩展的策略、双缓冲、writer |
| `await serve()` | 绑定 `ws_cfg.host:port` 开始监听（常驻） |
| `await flush_loop()` | 每 `flush_interval_s` 取缓冲并批量落盘；失败保留 pending 重试 |
| `is_online() -> bool` | 有连接 或 最近 60s 有心跳 |
| 属性 | `connected`(在线连接数) / `last_heartbeat` / `stats{events,msg_errors,rejected}` |

## 3. 协议（v2 信封，一套多源）

| 方向 | type | 关键字段 | 用途 |
|---|---|---|---|
| 生产者→服务 | `hello` | source, ext_version, v | 连接首帧，声明来源 |
| 生产者→服务 | `event` | source, event_id, ts, duration_ms, duration_kind, subject{}, meta{}, profile | 一条事件（通用信封） |
| 生产者→服务 | `heartbeat` | — | 心跳（供在线判定） |
| 服务→生产者 | `ack` | hello 的 ack 含 **`ext_config`**（下发的采集策略/上限）；其余 `{n:1}` | 确认 |
| 服务→生产者 | `error` | msg | 单帧解析失败（不断连） |

- **一套信封多源共用**：`source` 区分来源（`browser-ext` / 未来 `window-agent`…），接收端**不识别具体源**，只认信封；新增来源不改接收端、不改 events 表（源特有字段进 `meta`）。
- **hello 的 ack 下发 `ext_config`**：内容来自服务端配置 `extension` 段（`min_segment_ms/partial_flush_ms/heartbeat_min/idle_s/max_desc…`），扩展据此调阈值/上限/心跳。

## 4. 不变量（frozen）

1. **鉴权**：token 从握手 URL query 取，与 `ws_cfg.token` 不符 → `stats.rejected++` 并 `close(1008)`，不建立会话；
2. **一套信封多源**：接收端不因 `source` 分支处理业务，只做校验+映射；
3. **幂等不在本层**：事件去重由 `writer` 的 `(source,event_id)` 部分唯一索引 + `INSERT OR IGNORE` 保证；接收端**不重复过滤**；
4. **失败不丢**：`flush` 失败保留 `pending` 下轮重试（**不 drain 丢弃**）；
5. **坏帧不杀连接**：单帧解析失败 → `stats.msg_errors++`、回 `error` 帧、`continue`；
6. **ts 归一**：`EventMsg.ts` 支持 ISO/epoch-ms；**落库统一 UTC** 由 writer 负责（非本层）；
7. 协议版本 = `PROTOCOL_VERSION`，破坏性变更须升版本并同步 `docs/通信流程.md`。

## 5. 依赖与边界

- 依赖：`websockets`、`pydantic`、`core.events`（Event 契约）、`core.double_buffer`、`core.writer`。
- **不依赖**：`summarize` / `panel` / `llm`（接收端不知下游）；`buffer`/`writer` 由组合根（`server.py`）注入。
- 不写 SQL、不产摘要、不做分类。

## 6. 错误 / 状态语义

| 故障 | 行为 |
|---|---|
| token 不符 | `stats.rejected++`，`close(1008)` |
| 坏帧（解析/校验失败） | `stats.msg_errors++`，回 `{"type":"error"}`，继续 |
| flush 抛异常 | `log.exception`，保留 `pending` 下轮重试 |
| 生产者断开 | `connected--`，记日志（不清理 pending） |

## 7. 已知限制

- 状态全在**进程内存**（`connected/last_heartbeat/stats`）：重启清零，不跨进程共享；
- `is_online()` 心跳阈值 **60s 硬编码**（可后续下沉到配置）；
- token 为**共享静态密钥**（多生产者共用），无 per-client 身份 / 单端吊销——如需按客户端隔离或吊销，要引入多 token/鉴权提供方；
- 仅绑 **localhost**、无 TLS（回环）；`ack.v` 固定 `PROTOCOL_VERSION`，**未做版本协商/降级**；
- 背压：`buffer` 有界、按 `duration_ms` 权重驱逐（见 `core/double_buffer.py`）；单帧大小上限依赖 `websockets` 默认。

## 8. 变更留痕

- 改本模块须在 `docs/变更记忆.md` 追加记录；
- 改第 4 节不变量或协议版本 → 记 **冲突覆盖**，并同步 `docs/通信流程.md`。

## 9. 关联文档
- [`docs/通信流程.md`](../../docs/通信流程.md)：全链路时序图（§1 主通信 / §2 采集状态机 / §3 消息类型）。
- [`docs/数据库Schema.md`](../../docs/数据库Schema.md)：事件落点（events 表）。
