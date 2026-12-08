# 日省 · Sophrosyne

> 个人每日工作回顾服务：采集浏览器/应用使用 → 入库 → 确定性事实聚合 → 智能体(MCP)取数 → 生成日报。
> 名字取自《论语》"吾日三省吾身" 与希腊语 σωφροσύνη（自省之德）。

**定位**：服务只是**数据平台**（入库/维护/取出）；"智能"（叙事/日报）外挂到 **MCP 客户端（智能体）**。事实层与省察层不内嵌 LLM；仅提供**可选、默认关闭**的加工层底座（`src/llm/`，产出为派生、可降级、可重算）。

## 架构

```
Edge/Chrome 扩展 ──WS(token)──▶ 接入服务(:8765) ──▶ SQLite(events, WAL)
   (attention + 多挡位内容)                              │
                                          确定性聚合 aggregate(SQL)
                                                        │
               智能体 ◀──MCP(:8766, Bearer)── MCP 服务 ──┘
                 └─ query_events / aggregate / get_report / put_report

               浏览器 ◀──HTTP(:8767, 只读)── 面板服务 ──┘
                 └─ /api/* JSON 稳定契约 · 概览 / 日报 / 可视化
```

- **attention** = 标签可见 ∩ 窗口有焦点 ∩ 非空闲（后台标签不误计）；
- **多挡位内容**：L0 仅元数据 / L1(默认) 描述+小标题+选中 / L2 +正文；域名黑名单（含子域）强制 L0；
- **日报两层**：事实层(SQL，可信) + 叙事层(agent)；模板基线可在无 agent 时兜底。

## 目录结构

```
sophrosyne/
├─ src/            # Python 服务：core / transport / summarize / llm / panel / main.py / server.py / mcp_service.py / panel_service.py
├─ extension/      # MV3 浏览器扩展（采集 + 弹窗控制 + 选项）
├─ tests/          # 单元测试
├─ tools/          # 开发/联调/诊断脚本
├─ docs/           # 目录规则.md(规则) · 通信流程.md(数据流) · 冻结待定.md(决策台账) · 配置说明/Schema/MCP
├─ config/         # config.example.json(入库模板+默认值) · config.json(运营改，不入库)
├─ data/           # 运行数据（不入库）：db/(SQLite) · logs/(日志) · reports/(日报)
└─ requirements.txt · requirements-dev.txt
```

## 快速开始

1. **依赖**：`python -m pip install -r requirements.txt`
2. **装扩展**：浏览器打开 `chrome://extensions`（Edge: `edge://extensions`）→ 开发者模式 → 加载已解压 → 选 `extension/` 目录。
   注：Chrome/Edge 137+ 禁用命令行 `--load-extension`，只能用这种方式手动加载（或用 `tools/load_ext_unpacked.py` + CDP 编程加载）。
3. **启动服务**：双击 `启动托盘.vbs`（Windows 托盘，无黑窗；已可配开机自启）——顶层入口 `main.py` 托管「接入 `server.py` + MCP `mcp_service.py` + 面板 `panel_service.py`」三子进程。
4. **用**：点扩展图标 → 开关 / 挡位 / 黑名单；右键托盘图标 → 状态 / 打开数据目录 / 打开今日报告 / **打开面板** / 重启 / 清理过期数据。
   面板地址：**http://127.0.0.1:8767**（只读；LLM 默认关闭）。

## 配置

- **服务端配置**：编辑 `config/config.json`（首次自动从 `config.example.json` 生成；`config.json` 不入库）。启动时由 `src/appconfig.py` 加载并 pydantic 校验——**按进程各取所需**（`load_ws_runtime` / `load_mcp_runtime` / `load_tray_runtime` / `load_panel_runtime`，互不因无关配置写错而起不来）。新增参数只改 JSON + 配置模型 + 组装处，业务代码不动。
- **扩展连接**（host / port / token）：点扩展图标 → 弹窗「连接配置」填写；`python tools/show_config.py` 打印当前值照填。
- **扩展采集策略/上限**（阈值、内容长度等）：连上后由服务端 **hello ack 下发**，不用手改扩展。
- **面板 / LLM**：`panel` 段（端口 8767、token、CSRF 头、缓存与区间默认值）与 `llm` 段（`provider` 默认 `none`）。启用步骤见 [`docs/配置说明.md`](docs/配置说明.md) §6；密钥只走环境变量 `SOPHROSYNE_LLM_KEY`，**不写配置文件**。

## 数据与隐私

- 全部**本地**运行，token 鉴权（`SOPHROSYNE_WS_TOKEN` / `SOPHROSYNE_MCP_TOKEN`）；
- 原始 `events` 保留 **60 天**，过期**归档为 `data/db/archive/events-*.jsonl.gz` 后删除**（并 VACUUM）；`reports` 永久；
- 内容分挡位采集，敏感域名（邮箱/银行/支付等）黑名单强制不采。

## 文档

| 文档 | 内容 |
|---|---|
| [`docs/目录规则.md`](docs/目录规则.md) | 工作区规则、模块归属、契约台账 |
| [`docs/通信流程.md`](docs/通信流程.md) | 全链路数据流（采集→落库→MCP→日报） |
| [`docs/配置说明.md`](docs/配置说明.md) | 配置字段、各进程加载、如何新增参数 |
| [`docs/数据库Schema.md`](docs/数据库Schema.md) | 表结构权威规范、字段维护、迁移规则 |
| [`docs/MCP.md`](docs/MCP.md) | MCP 取出层：实现方式/工具/客户端接入/排错 |
| [`src/summarize/CONTRACT.md`](src/summarize/CONTRACT.md) | 数据服务契约（事件信封 / 聚合 / MCP 接口 / 冻结区） |
| [`src/panel/CONTRACT.md`](src/panel/CONTRACT.md) | 前台面板契约（HTTP 契约 / 安全 / 不变量 / 已知限制） |
| [`src/llm/CONTRACT.md`](src/llm/CONTRACT.md) | LLM 能力层契约（端口 / 不变量 / 降级 / 已知限制） |
| [`docs/冻结待定.md`](docs/冻结待定.md) | 跨会话决策台账：冻结项 / 已定 / 待定 / 对其它模块的需求（**只追加**） |
| [`extension/README.md`](extension/README.md) | 扩展安装、挡位与黑名单说明 |

> 变更记忆（`docs/变更记忆.md`）为**本地文件，不纳入 git**（含工作笔记与本机数据，避免公开）。

## 技术栈
Python 3.11+ · pydantic · SQLite(WAL) · websockets · mcp 2.x(streamable-http) · uvicorn · pystray · starlette + jinja2(面板) · ECharts + htmx(本地 vendor) · MV3 扩展(JS)
