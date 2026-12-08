# MCP 服务文档

> 本文说明本项目的 MCP 取出层**怎么写的、怎么跑、怎么接**。
> 角色：**服务 = 数据平台**，通过 MCP 把「数据取出/报告存取」暴露给**智能体（MCP 客户端）**；叙事/日报由 agent 生成，服务不内嵌 LLM。

## 1. 概览与数据流

```
智能体(MCP 客户端) ──HTTP + Bearer──▶ MCP 服务(127.0.0.1:8766/mcp) ──▶ SQLite(events / reports)
        ▲                                     │  tools: query_events / aggregate / get_report / list_days / put_report
        └───────────── 返回事实/明细/报告 ◀────┘
```

- 传输：**streamable-http**（MCP 官方传输之一），路径 `/mcp`；
- 协议版本：**mcp 2.x**（SDK 里 `FastMCP` 已更名为 `MCPServer`）；
- 鉴权：**Bearer token**（`Authorization: Bearer <token>`）+ 仅绑 `127.0.0.1`；
- 与接入服务共用同一个 `data/db/sophrosyne.db`（WAL，读不影响写）。

## 2. 实现文件与技术栈

| 文件 | 作用 |
|---|---|
| `src/summarize/mcp_server.py` | `build_server()` 定义工具；`_BearerTokenMiddleware` 鉴权；`build_app()` 组装 ASGI app |
| `src/mcp_service.py` | 入口：`uvicorn.run(build_app(...))` 起服务 |
| `src/summarize/service.py` | 工具背后的数据接口 `Service` 类（构造注入 `db_path` + `report_cfg`） |
| `src/appconfig.py` + `config/config.json` | MCP 端 host/port/token 在 JSON 的 `server.mcp` 段；由 `load_mcp_runtime()` 加载校验并注入 |
| `tools/mcp_agent.py` | 演示「agent 侧」如何用 Bearer 连接并调用（fetch / put） |
| `tools/mcp_client_test.py` | 最小客户端（列工具 + 调 aggregate/get_report） |

依赖：`mcp>=2`、`uvicorn`（见 `requirements.txt`）。

## 3. 工具清单（对外契约）

| 工具 | 参数 | 返回 | 说明 |
|---|---|---|---|
| `query_events` | `source?`,`subject?`,`ts_from?`,`ts_to?`,`limit?=200` | `list[dict]` | 原始事件（含 meta：url/description/headings/text…） |
| `aggregate` | `ts_from`,`ts_to`,`group_by?=subject` | `dict` | 确定性事实；`group_by ∈ subject/subject_type/source/hour` |
| `get_report` | `day` | `dict? ` | 某天报告（含 `facts_json`）；无则 `None` |
| `list_days` | — | `list[str]` | 有事件数据的日期(UTC) |
| `put_report` | `day`,`narrative`,`origin?=agent` | `bool` | 回写日报；`frozen` 不可覆盖 |

**aggregate 返回结构**：
```json
{ "ts_from","ts_to","group_by",
  "total_ms","attention_ms","event_count",
  "groups":[{"key","total_ms","attention_ms","count"}, ...],
  "by_hour_ms":[24 个整数] }
```

**query_events 单条**：
```json
{ "id","source","event_id","ts","duration_ms","duration_kind",
  "subject_type","subject_name","subject_title",
  "meta":{"url","description","headings","selection","text"...},"profile" }
```

**get_report 返回**：`{day,status(working|frozen),narrative,facts_json,origin,created_at,updated_at,frozen_at}`

## 4. 运行

```bash
# 单独启动 MCP 服务（localhost:8766）
python src/mcp_service.py
# 或由托盘统一托管（推荐；托盘同时管接入服务与 MCP 服务）
双击 桌面上的 启动托盘.vbs
```
启动日志：`MCP server: http://127.0.0.1:8766/mcp （token on）`。

## 5. 客户端如何接

在支持 MCP 的客户端（Claude Desktop / 各类 agent 框架等）里，把本服务登记为一个 **streamable-http** server，并带上 Bearer 头。**格式因客户端而异**，核心是 `url` + `Authorization` 头：

```json
{
  "mcpServers": {
    "sophrosyne": {
      "url": "http://127.0.0.1:8766/mcp",
      "headers": { "Authorization": "Bearer dev-token" }
    }
  }
}
```

> token 生产环境请改：`config/config.json` 的 `server.mcp.token`（客户端头里用同一个）。

## 6. 代码要点（怎么写的）

### 6.1 定义 server 与 tool（mcp 2.x）
```python
def build_server(svc):                      # svc = Service(注入 db_path + report_cfg)
    from mcp.server.mcpserver import MCPServer
    server = MCPServer(name="sophrosyne", version="0.1.0", instructions="日省数据服务…")

    @server.tool()
    def aggregate(ts_from: str, ts_to: str, group_by: str = "subject") -> dict:
        """确定性事实聚合。"""
        return svc.aggregate_facts(ts_from, ts_to, group_by)
    # …其余工具同构，函数签名/文档字符串即为 MCP 工具 schema
    return server
```

### 6.2 Bearer 鉴权（ASGI 中间件，简单可靠）
```python
class _BearerTokenMiddleware:
    def __init__(self, app, token): self.app, self.token = app, token
    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http" and self.token:
            h = {k.decode().lower(): v.decode() for k, v in (scope.get("headers") or [])}
            if h.get("authorization") != f"Bearer {self.token}":
                await send({"type":"http.response.start","status":401,"headers":[(b"content-type",b"text/plain")]})
                await send({"type":"http.response.body","body":b"unauthorized"})
                return
        await self.app(scope, receive, send)
```

### 6.3 组装 app + 启动
```python
def build_app(rt):   # rt = McpRuntime(server.mcp + storage + report)
    from summarize.service import Service
    svc = Service(rt.storage.db_path, rt.report)
    app = build_server(svc).streamable_http_app(host=rt.mcp.host)
    return _BearerTokenMiddleware(app, rt.mcp.token) if rt.mcp.token else app

# mcp_service.py
from appconfig import load_mcp_runtime
rt = load_mcp_runtime()
uvicorn.run(build_app(rt), host=rt.mcp.host, port=rt.mcp.port)
```

## 7. 智能体的典型用法

```python
# 伪代码（tools/mcp_agent.py 是完整示例）
session = connect(url, headers={"Authorization": f"Bearer {token}"})
facts   = call("aggregate", {"ts_from": day_from, "ts_to": day_to, "group_by": "subject"})
events  = call("query_events", {"ts_from": day_from, "ts_to": day_to})   # 含 L1 主题
narrative = llm_write(facts, events)          # 叙事在 agent 侧生成（服务不管）
call("put_report", {"day": day, "narrative": narrative, "origin": "agent"})
report  = call("get_report", {"day": day})     # 读回校验
```
`tools/mcp_agent.py` 用法：
```bash
python tools/mcp_agent.py fetch 2026-12-07            # 取事实+明细
python tools/mcp_agent.py put   2026-12-07 报告.md     # 回写日报
```

## 8. 安全与边界

- 仅监听 `127.0.0.1`；请求必须带正确 Bearer token（错/缺→401）；
- **只读为主**，唯一写工具 `put_report`；`frozen` 报告拒绝覆盖；
- 服务不触发任何 LLM；不返回原始页面全文之外的来源系统数据；
- MCP 与接入服务共用 WAL 数据库，读不阻塞写。

## 9. 排错

| 现象 | 原因 / 处理 |
|---|---|
| 启动报 `No module named 'mcp.server.fastmcp'` | 装成了 mcp 2.x；本项目已适配 2.x（`mcp.server.mcpserver.MCPServer`），用本仓代码即可，或 `pip install 'mcp<2'` 用旧版 |
| 客户端 401 | 头里 `Authorization: Bearer <token>` 与服务端 `SOPHROSYNE_MCP_TOKEN` 不一致 |
| 连不上 | 确认 `python src/mcp_service.py` 在跑、端口 8766、路径 `/mcp` |
| 端口占用 | 另一实例（含托盘托管）已在跑；先停托盘或改 `mcp_port` |

## 10. 相关文档
- [`docs/通信流程.md`](通信流程.md) §6 取出与日报
- [`docs/配置说明.md`](配置说明.md) 配置字段 / 各进程加载
- [`src/summarize/CONTRACT.md`](../src/summarize/CONTRACT.md) §2.4 MCP 接口、§4 表结构
- [`README.md`](../README.md) 快速开始
