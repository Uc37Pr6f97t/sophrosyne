# 日省 · Sophrosyne

> 个人每日工作回顾服务：采集浏览器/应用使用 → 入库 → 确定性事实聚合 →（面板 / MCP）取出 → 生成日报。
> 名字取自《论语》"吾日三省吾身" 与希腊语 σωφροσύνη（自省之德）。

**定位**：本地**数据平台**（入库 / 维护 / 取出 / 确定性事实聚合）+ **可选的内嵌 LLM 叙事**。
日报叙事有**两条并存的路**：

1. **服务内嵌 LLM**（`src/llm/` + 面板「日报开关」）：可选、默认 `provider: none`；产出为派生、可降级、可重算；
2. **外部智能体经 MCP**（`query_events` / `aggregate` / `get_report` / `put_report`）自行聚合生成。

事实**永远**来自 SQL 聚合；LLM 只写叙事文本，不改事实。

## 架构

```
Edge/Chrome 扩展 ──WS(token)──▶ 接入服务(:8765) ──▶ SQLite(events, WAL)
   (attention + 多挡位内容)                              │
                                          确定性聚合 aggregate(SQL)
                                                        │
        ┌───────────────────────┬───────────────────────┴────────────────────┐
        │                       │                                            │
  MCP 服务(:8766, Bearer)   面板服务(:8767, 本地)                    LLM 能力层(可选)
        │                       │  /api/* JSON 稳定契约                 name_cluster / daily_report
   外部智能体                  │  概览 · 日报 · 可视化                       │
        └── put_report ────────┴── 日报开关 ──▶ reports 表 ◀── 叙事/模板兜底 ─┘
```

- **attention** = 标签可见 ∩ 窗口有焦点 ∩ 非空闲（后台标签不误计）；
- **多挡位内容**：L0 仅元数据 / L1(默认) 描述+小标题+选中 / L2 +正文；域名黑名单（含子域）强制 L0；
- **日报两层**：事实层（SQL，可信）+ 叙事层（服务内 LLM 或外部 agent）；LLM 不可用时**模板基线**兜底（只陈述事实）。

## 功能现状

| 能力 | 状态 |
|---|---|
| 浏览器采集（attention + L0/L1/L2 + 黑名单 + 弹窗控制） | ✅ 已上线 |
| 接入（WS + token + 双缓冲 + 幂等落库） | ✅ |
| 存储治理（迁移版本化 / 60 天保留 + 归档 / 日志轮转） | ✅ |
| 确定性事实聚合（subject / type / source / hour） | ✅ |
| MCP 取出层（5 工具 + Bearer） | ✅ |
| 前台面板（概览 / 日报 / 可视化 / 知识占位；ECharts 5 图） | ✅ |
| 面板**日报开关**（无报告生成首版、有报告增量更新、frozen 拒绝） | ✅ |
| LLM 能力层（openai-compatible、任务注册、缓存、隐私闸门、预算、provenance） | ✅ |
| 托盘守护（三子进程 + 自动重启 + 开机自启） | ✅ |
| 其余未完成项 | ⏳ 见文末 **TODO** |

## 目录结构

```
sophrosyne/
├─ src/            # core / transport / summarize / llm / panel + main.py(托盘) server.py mcp_service.py panel_service.py
├─ extension/      # MV3 浏览器扩展（采集 + 弹窗控制 + 选项）
├─ tests/          # 单元测试（pytest）
├─ tools/          # 开发/联调/诊断脚本
├─ docs/           # 目录规则 · 目录结构 · 通信流程 · 配置说明 · 数据库Schema · MCP · 冻结待定(决策台账)
├─ config/         # config.example.json(入库模板+默认值) · config.json(运营改，不入库)
├─ data/           # 运行数据（不入库）：db/(SQLite) · logs/(日志) · reports/(日报)
├─ spike/          # 验证性脚本
└─ requirements.txt · requirements-dev.txt
```

## 快速开始

1. **依赖**：`python -m pip install -r requirements.txt`（测试另需 `requirements-dev.txt`）
2. **装扩展**：浏览器打开 `chrome://extensions`（Edge: `edge://extensions`）→ 开发者模式 → 加载已解压 → 选 `extension/`。
   注：Chrome/Edge 137+ 禁用命令行 `--load-extension`，只能手动加载（或用 `tools/load_ext_unpacked.py` + CDP 编程加载）。
3. **启动**：双击**桌面**上的 `启动托盘.vbs`（Windows 托盘，无黑窗；已配开机自启；该文件**不入库**）——`main.py` 托管
   「接入 `server.py` + MCP `mcp_service.py` + 面板 `panel_service.py`」三子进程。
4. **用**：
   - 点扩展图标 → 开关 / 挡位 / 黑名单；连接配置在弹窗里填（`python tools/show_config.py` 打印当前值）。
   - 右键托盘图标 → 状态 / 打开数据目录 / 打开今日报告 / **打开面板** / 重启 / 清理过期数据。
   - 面板：**http://127.0.0.1:8767** → 概览 / 日报 / 可视化；日报页有「**日报生成**」开关。
5. **测试**：`python -m pytest -q`

## 面板（:8767）

- 页面：概览 `/` · 日报 `/day/{day}` · 可视化 `/viz` · 知识 `/knowledge`（占位）。
- 图表（ECharts，本地 vendor，无 CDN）：近 90 天日历热力、星期×小时 7×24 热力、Top N、趋势、有记录 vs 无记录时段。
- **日报开关**：无报告 → 生成首版；有报告 → 在上一版基础上**增量更新**（增量数字由面板按 `上一版 facts_json` vs `当前 facts` 算出，LLM 不得自算）；`frozen` → 409 拒绝覆盖；LLM 不可用 → 回落模板基线。
- 安全：只绑 127.0.0.1；`Host` 头白名单（防 DNS rebinding）；写请求须带 `X-Sophrosyne-CSRF` 头；不设 CORS。
- 口径措辞：用「页面停留 / 记录时长 / 无记录时段」，**不出现分数、评级、告警色**；「无记录时段」不等于未工作。

## 配置

- 唯一入口 `config/config.json`（首次自动从 `config.example.json` 生成；`config.json` 不入库），由 `src/appconfig.py` 加载并 pydantic 校验，
  **按进程各取所需**（`load_ws_runtime` / `load_mcp_runtime` / `load_tray_runtime` / `load_panel_runtime`）。
  新增参数 = 改 JSON + 配置模型 + 组装处，业务逻辑不动。
- **扩展连接**（host/port/token）：扩展弹窗填写。**扩展采集策略/上限**：连上后由服务端 hello ack 下发。
- **面板 / LLM**：`panel` 段（端口、token、CSRF 头、缓存与区间默认值）与 `llm` 段（`provider` 默认 `none`）。
  启用 LLM 的步骤见 [`docs/配置说明.md`](docs/配置说明.md) §6；**密钥只走环境变量**（`api_key_env` 指向的变量名），不写配置文件。

## 数据与隐私

- 服务与数据全部**本地**；token 鉴权（WS query / MCP Bearer）。
- 原始 `events` 保留 **60 天**，过期**归档为 `data/db/archive/events-*.jsonl.gz` 后删除**（并 VACUUM）；`reports` 永久。
- 内容分挡位采集，敏感域名（邮箱/银行/支付等）黑名单强制 L0。
- **LLM 外发受闸门约束**：`llm.provider: none`（默认）时**不外发任何内容**；启用后仅外发 `data_policy.allow_levels`
  允许的挡位（默认 L1：域名 + 标题 + 描述，**不含正文**），单次截断到 `max_chars`；密钥与正文不进日志。
  端点可指向本机网关（如 magpie）或云端——**由运营在 `config.json` 自行决定**。

## 文档

| 文档 | 内容 |
|---|---|
| [`docs/目录规则.md`](docs/目录规则.md) | 工作区规则、模块归属（硬所有权）、契约演进台账 |
| [`docs/目录结构.md`](docs/目录结构.md) | 目录树与各目录职责 |
| [`docs/通信流程.md`](docs/通信流程.md) | 全链路数据流（采集 → 落库 → MCP / 面板 → 日报） |
| [`docs/配置说明.md`](docs/配置说明.md) | 配置字段、各进程加载、如何新增参数、启用 LLM |
| [`docs/数据库Schema.md`](docs/数据库Schema.md) | 表结构权威规范、字段维护、迁移规则 |
| [`docs/MCP.md`](docs/MCP.md) | MCP 取出层：实现方式 / 工具 / 客户端接入 / 排错 |
| [`docs/冻结待定.md`](docs/冻结待定.md) | 跨会话决策台账：冻结项 / 已定 / 待定 / 对其它模块的需求（**只追加**） |
| [`src/summarize/CONTRACT.md`](src/summarize/CONTRACT.md) | 数据服务契约（事件信封 / 聚合 / MCP 接口 / 冻结区） |
| [`src/panel/CONTRACT.md`](src/panel/CONTRACT.md) | 前台面板契约（HTTP 契约 / 安全 / 不变量 / 已知限制） |
| [`src/llm/CONTRACT.md`](src/llm/CONTRACT.md) | LLM 能力层契约（端口 / 不变量 / 降级 / 已知限制） |
| [`extension/README.md`](extension/README.md) | 扩展安装、挡位与黑名单说明 |

> 变更记忆（`docs/变更记忆.md`）为**本地文件，不纳入 git**（含工作笔记与本机数据，避免公开）。

## 技术栈

Python 3.11+ · pydantic · SQLite(WAL) · websockets · mcp 2.x(streamable-http) · uvicorn · pystray ·
starlette + jinja2（面板）· ECharts + htmx（本地 vendor）· MV3 扩展（JS）

---

## TODO（未完成功能占位）

> 详细决策与归属见 [`docs/冻结待定.md`](docs/冻结待定.md)（条目 ID 可检索）。

**采集**
- [ ] TODO：多源采集——`window-agent` / app / IDE 尚无真实生产者（当前只有 `browser-ext`；schema 与协议已预留，加源不改表）

**意图线（🔴 冻结中，解冻条件见 S-20261208-01）**
- [ ] TODO：意图层（`goals` / `day_intents`）+ 事件标注（`annotations`，不改事实）
- [ ] TODO：晚间一次核对/纠正（报告页可交互）+ 未核对照常出报告
- [ ] TODO：意图-行为差度量（JS 散度 / Kendall τ / onset latency / 碎片度）+ 报告"三问"

**知识**
- [ ] TODO：`KnowledgeSource` 抽象（本地表 / Markdown 目录 / 外部 MCP）+ 知识页（S-20261208-22）

**报告 / MCP**
- [ ] TODO：`report.freeze` 无调用者——`working → frozen` 的冻结时机未定（S-20261208-19 部分）
- [ ] TODO：`Service.list_days()` 按 UTC 切日，与 `day_bounds_utc`(+08:00) 不一致（S-20261208-18）
- [ ] TODO：MCP `report://{day}` 只读资源未实现；`mcp_server.TOOL_SPECS` 与 `main.py._log()` 是死代码
- [ ] TODO：`src/summarize/CONTRACT.md` §5 仍把「服务不产叙事」与 `origin` 语义列为冻结区，需属主同步（S-20261208-24）

**LLM / 面板**
- [ ] TODO：`llm_cache` 落 SQLite（需迁移四件套；当前进程内缓存）（S-20261208-20）
- [ ] TODO：`embed()` 已实现但无消费方
- [ ] TODO：面板 CSRF 仅校验头存在性，未做每会话令牌；`panel.token` 默认为空
- [ ] TODO：`Aggregator.matrix()` 消除面板按天取数的 N+1（S-20261208-10）；`by_hour_ms` 按 `duration_kind` 拆分（S-20261208-17）

**工程**
- [ ] TODO：测试覆盖偏斜——`receiver` / `service` / `report` / `template_report` / MCP 工具层 / 扩展 JS 尚无单测
- [ ] TODO：无 CI；`data/logs/` 下重构前旧文件待清理
