# 数据服务契约（summarize 层）

> 归属：**大肥鱼**。按 `docs/目录规则.md` §4/§6。
> **架构定位（2026-12-08 更新，依据 S-20261208-25）**：服务 = 数据平台 + 可选加工层（LLM）+ 前台面板。
> **叙事有两条并存的路**（见 §6）；**本 summarize 层本身不调用 LLM**——只提供确定性事实 / 报告存取 / 模板基线，LLM 能力在 `src/llm/`、由面板编排。
> 原则：**事实只来自 SQL；LLM 产出为派生；模板基线永远可出；加源不改表。**

## 0. 分层

```
采集 → events(存) → aggregate(确定性事实,SQL) ─┬─▶ MCP 取出 query_events/aggregate/get_report/put_report
                                              └─▶ 面板显现（get_report / facts / ECharts）
叙事（两条并存，均落 reports 表，均不入 events）：
  ① 服务内可选 LLM：面板日报开关 → panel/report.generate → PanelReportEngine(llm|template) → Service.put_report(origin=agent|template)
  ② 外部智能体：MCP query_events/aggregate → 自写叙事 → put_report(origin=agent)
```

本层模块：`aggregate.py`（事实）/ `template_report.py`（无 LLM 基线）/ `report.py`（存取 + md 投影）/ `service.py`（MCP 数据接口）/ `mcp_server.py`（mcp2 取出）。
**本层不内嵌 LLM**：LLM/叙事由上层（`src/llm/` + `src/panel/`）产出后经本层落库。

## 1. 通用事件信封（冻结区，加源不改表）

一套 schema 接纳所有来源；公共列 + 源特有字段进 `meta_json`。

> **权威字段规格与迁移规则见 [`docs/数据库Schema.md`](../../docs/数据库Schema.md)**；改结构须新增 `src/core/migrations/NNNN_*.sql` + 更新该文档 + 变更记忆(数据库迁移) + 过 `tests/test_schema_contract.py`。下方为摘要。

```sql
CREATE TABLE events (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  source        TEXT NOT NULL,          -- 'browser-ext' | 'window-agent' | 'ide-agent' | ...
  event_id      TEXT,                   -- 生产者内唯一，幂等键 (source,event_id)
  ts            TEXT NOT NULL,          -- ISO8601 UTC
  duration_ms   INTEGER,
  duration_kind TEXT,                   -- 'attention' | 'wallclock' | ...
  subject_type  TEXT,                   -- 'web' | 'app' | 'doc' | 'terminal' | ...
  subject_name  TEXT,                   -- web=域名 / app=进程或应用名
  subject_title TEXT,
  meta_json     TEXT,                   -- 源特有字段(url/transition/pid/description/headings/text...)
  profile       TEXT,
  received_at   TEXT NOT NULL
);
CREATE UNIQUE INDEX uq_events_eid ON events(source, event_id) WHERE event_id IS NOT NULL;
CREATE INDEX idx_events_ts ON events(ts);
CREATE INDEX idx_events_subject ON events(subject_type, subject_name);
```

- **加源不改表**：新增来源 = 新增 `source` 值 + 该源 `meta` 校验 + 一个 producer。
- **browser-ext 的 meta（按采集挡位可选）**：`url`（必有）、`transition`、`browser`；`description`/`headings`/`selection`（L1+）、`text`（正文≤3000字，L2）。挡位与敏感域黑名单在扩展选项页配置。

## 2. 模块契约

### 2.1 aggregate（确定性事实，纯 SQL）
- **接口**：`aggregate_range(db_path, ts_from, ts_to, group_by="subject", off_h=8, limit=50) -> Facts`；`day_bounds_utc(day, off_h=8, start_h=0)`；`group_by ∈ {subject, subject_type, source, hour}`
- **日界**：「第 D 天」= 本地 `[D day_start_hour:00, 次日 day_start_hour:00)`；`start_h=0` 为自然日，`start_h=8` 使夜班凌晨归前一天
- **注入**：`Aggregator(report_cfg)` 持有 `tz_offset_hours` / `day_start_hour` / `aggregate_top_n`，方法 `day_bounds(day)` / `range(db, from, to, group_by)`（组合根创建后下传，无全局）
- **不变量**：只读 events；纯函数、每次全量重算、无累积误差；attention 口径按 `duration_kind` 过滤；时区按配置（默认 +08:00）切日
- **分桶口径**：`by_hour_ms` = 全部事件时长；`by_hour_attention_ms` = 仅 attention（纯前台停留，S-20261208-17 已提供；面板切换由 panel 属主处理）
- **已知限制**：日×小时矩阵 `matrix()` 未实现（S-20261208-10）

### 2.2 template_report（无 LLM 基线）
- **接口**：`render_template(day, facts: Facts, tags: dict|None = None, top_n: int = 10) -> str`
- **不变量**：不调用任何 LLM/网络；输出确定性；只陈述事实不做解读
- **错误**：facts 为空 → 输出"今日无数据"

### 2.3 report（存取 + 投影）
- **接口**：`upsert(db, day, narrative, facts_json, origin)` / `freeze(db, day)` / `export_md(db, day, path)` / `get(db, day)`
- **origin ∈ {`template`, `agent`}**：
  - `agent` = **LLM 叙事**——**涵盖"服务内 LLM"（面板）与"外部 agent 经 MCP 回写"两种来源**；
  - `template` = 无 LLM 时的模板基线（降级兜底）。
- **不变量**：**DB 为准，文件是可重建投影**；`freeze` 幂等；`frozen` 不被 upsert 覆盖；同表同键（day），origin 区分来源
- **错误**：导出失败不影响 DB

### 2.4 service（MCP 数据接口）
- **接口**：`query_events(...)` / `aggregate_facts(ts_from, ts_to, group_by)` / `get_report(day)` / `put_report(day, narrative, origin="agent")` / `list_days()`
- `list_days()` 按配置时区 + **每日起点**切日，与 `day_bounds` 口径一致（S-20261208-18 / day_start_hour）

### 2.5 mcp_server（取出接口）
- **工具**：`query_events` / `aggregate` / `get_report` / `list_days` / `put_report`
- **不变量**：只读为主，写仅 `put_report`；**不触发任何 LLM**（叙事由调用方 agent 自备）
- **传输**：streamable-http，Bearer token

## 3. 对外结构（供小程序/面板/其他客户端）
`get_report(day)` 含 `{day,status,narrative,facts_json,origin,...}`；`facts_json` 用 Facts 结构（by subject/type/hour）；面板/小程序图表用 facts，叙事给人看。

## 4. 错误矩阵
| 故障 | 行为 |
|---|---|
| aggregate 查询失败 | 抛，调用方中止，不写状态 |
| 报告文件导出失败 | 不影响 DB；下次重建 |
| MCP 参数非法 | 返回错误，不写库 |
| 写入与 frozen 冲突 | 拒绝（frozen 只读，面板写入同约束） |

## 5. 冻结区 / 不变量（2026-12-08 修订）
以下为当前不变量，改动须事后留痕（冲突覆盖 + `docs/冻结待定.md` + §6）：
- **事实只来自 SQL**；`aggregate` **永不读**意图/标注（意图线冻结中，见 S-20261208-01）；
- **LLM/叙事产出为派生**：不进 `events` 表、带 provenance（model/prompt_version/input_hash）、可重算、失败即降级；
- `report.status`（working→frozen→只读）frozen **不可覆盖**；`origin` 语义见 §2.3；
- Event schema（§1）+ 迁移四件套（`core/db` + `migrations/` + `数据库Schema.md` + 契约测试）。
- ~~「服务不产叙事」~~ 〔**2026-12-08 被推翻**（S-20261208-25）：服务可产叙事、可内嵌 LLM；仅事实层与省察层不内嵌 LLM〕

## 6. 叙事产出路径（两条并存）
1. **服务内可选 LLM（面板日报开关）**：无报告→生成首版，有报告→**增量更新**；`panel/report.py` 用**确定性 delta**（`compute_delta`）算差异交给引擎，**LLM 不得自算数字**；引擎成功→`origin=agent`，未启用/降级→`render_template` 基线 `origin=template`；
2. **外部智能体**：经 MCP `query_events`/`aggregate` 自取数、自写叙事、`put_report(origin=agent)` 回写。
- 两条路都受"frozen 不可覆盖"约束；都不写 `events`。增量：服务内以 delta 实现，外部由 agent 自管。

## 7. 待定 / 待办（同步 `docs/冻结待定.md`）
- `work_log`（手记）表与录入通道；`config/tags.json` 标签格式；
- S-20261208-10 `Aggregator.matrix()`；S-20261208-17 `by_hour_ms` 按 kind 拆分；S-20261208-18 `list_days` 改 +08:00 切日；S-20261208-19 基线兜底接线；S-20261208-20 `llm_cache` 持久化；
- 保留期策略：**已定**——events 保留 60 天，过期归档 `data/db/archive/events-*.jsonl.gz` 后删除；reports 永久；清理后 `wal_checkpoint`+`VACUUM`。
