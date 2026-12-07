# 数据服务契约（原 summarize 层）

> 按 `docs/目录规则.md` §5/§6。**架构定位（2026-12-07 重构，A/B/C）**：
> **服务 = 数据平台（入库 / 维护 / 取出）**；**叙事与日报的"智能"外挂到智能体（MCP 客户端）**。
> 服务不内嵌 LLM、不做叙事。事实聚合是确定性 SQL（客观数据，非智能）。
> 原则：**事实只来自 SQL；服务不产叙事；模板基线永远可出；加源不改表（通用事件信封）。**

## 0. 三层职责

```
            ┌───────────── 服务（本仓，数据平台）─────────────┐
 多源生产者 │  接入(WS 通用信封) → events 表(存)              │
 ─────────▶ │  维护(保留期/备份/去重)                         │
 (browser/  │  确定性事实 aggregate(SQL)                       │
  app/...)  │  模板基线报告 template_report(无 LLM)            │
            │  取出 MCP: query_events / aggregate / get_report │
            └───────────────────────┬─────────────────────────┘
                                    │ MCP（工具/资源）
                                    ▼
            ┌───────────── 智能体（MCP 客户端，外部）──────────┐
            │  读 query_events/aggregate → 增量总结 → 叙事日报   │
            │  （LLM 在 agent 侧；增量/游标逻辑也在 agent 侧）    │
            │  可选回写 put_report(day, narrative)              │
            └──────────────────────────────────────────────────┘
```

服务模块：`aggregate.py`（事实）、`template_report.py`（基线）、`report.py`（存取+投影）、`mcp_server.py`（取出接口）。
**不在服务内**：`narrator`（叙事）、`classify`（强分类枚举）、`state`（双游标增量）——属 agent 侧职责，见 §6。

## 1. 通用事件信封（冻结区，加源不改表）

一套 schema 接纳所有来源；公共列 + 源特有字段进 `meta_json`。

> **权威字段规格与迁移规则见 [`docs/数据库Schema.md`](../../docs/数据库Schema.md)**；改结构须新增 `src/core/migrations/NNNN_*.sql` + 更新该文档 + 变更记忆(数据库迁移) + 过 `tests/test_schema_contract.py`。下方为摘要。

```sql
CREATE TABLE events (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  source        TEXT NOT NULL,          -- 'browser-ext' | 'window-agent' | 'ide-agent' | ...
  event_id      TEXT,                   -- 生产者内唯一，幂等键 (source,event_id)
  ts            TEXT NOT NULL,          -- ISO8601 UTC
  duration_ms   INTEGER,                -- 时长（各源都有）
  duration_kind TEXT,                   -- 'attention' | 'wallclock' | ...
  subject_type  TEXT,                   -- 'web' | 'app' | 'doc' | 'terminal' | ...
  subject_name  TEXT,                   -- web=域名 / app=进程或应用名
  subject_title TEXT,                   -- 页面标题 / 窗口标题 / 文档名
  meta_json     TEXT,                   -- 源特有字段（url/transition/pid/file_path...）
  profile       TEXT,                   -- 浏览器 profile / 机器/用户标识
  received_at   TEXT NOT NULL
);
CREATE UNIQUE INDEX uq_events_eid ON events(source, event_id) WHERE event_id IS NOT NULL;
CREATE INDEX idx_events_ts ON events(ts);
CREATE INDEX idx_events_subject ON events(subject_type, subject_name);
```

- `source` 枚举 + 每个 source 的 `meta_json` 字段 schema 在 `transport/protocol.py` 登记（pydantic 按 source 校验）；
- **新增来源** = 新增 source 值 + 该源 meta 校验 + 一个 producer，**不改表、不改接收端**。
- **browser-ext 的 meta（按采集挡位可选）**：`url`（必有）、`transition`、`browser`；`description`（meta 描述，L1+）、`headings`（h1~h3 列表，L1+）、`selection`（选中文本，L1+）、`text`（正文≤3000字，L2）。挡位与敏感域黑名单在扩展选项页配置，命中黑名单强制 L0。

## 2. 模块契约

### 2.1 aggregate（确定性事实，服务侧，纯 SQL）
- **职责**：events → 区间/当日聚合事实。
- **接口**：`aggregate_range(db, ts_from, ts_to, group_by='subject', tz_off_h=8) -> Facts`
  - `group_by` ∈ {subject, subject_type, source, hour}；`subject` 即 subject_name。
- **不变量**：只读 events；**纯函数、每次全量重算、无累积误差**；attention 口径按 duration_kind 过滤（不混算）；东八区固定 +08:00 切日。
- **错误**：无数据→零值 Facts；DB 不可读→抛。
- **依赖**：无。

### 2.2 template_report（模板基线，服务侧，无 LLM）
- **职责**：Facts → 纯事实 markdown 日报（兜底基线，agent 不在线也能看）。
- **接口**：`render_template(day, facts: Facts, tags: dict|None) -> str`
- **不变量**：不调用任何 LLM/网络；输出确定性（同输入同输出）；只陈述事实不做解读。
- **错误**：facts 为空 → 输出"今日无数据"。
- **依赖**：aggregate 的 Facts。

### 2.3 report（存取 + 投影，服务侧）
- **职责**：报告持久化（working/frozen）+ md 文件投影。
- **接口**：`upsert(db, day, narrative, facts_json, origin)` / `freeze(db, day)` / `export_md(db, day, path)` / `get(db, day)`。
  - `origin` ∈ {template, agent}，标示报告来源。
- **不变量**：**DB 为准，文件是可重建投影**；freeze 幂等；frozen 不被 upsert 覆盖（除非显式 unfreeze）；agent 回写与模板基线同表同键（origin 区分）。
- **错误**：导出失败不影响 DB。
- **依赖**：无。

### 2.4 mcp_server（取出接口，服务侧）
- **职责**：把数据以 MCP 工具/资源暴露给智能体。
- **接口（MCP tools）**：
  - `query_events(source?, subject?, ts_from?, ts_to?, limit=200) -> rows`
  - `aggregate(ts_from, ts_to, group_by) -> Facts`
  - `get_report(day) -> {day,status,narrative,facts_json,origin}`
  - `list_days() -> [day...]`
  - `put_report(day, narrative, origin='agent') -> ok`（agent 回写）
- **资源**：`report://{day}` 只读。
- **不变量**：只读为主；写仅 `put_report`；不触发任何 LLM。
- **依赖**：aggregate / report。

## 3. 对外结构（供小程序/其他客户端）

`get_report(day)` 结构同 §2.4；`facts_json` 用 Facts 结构（by subject/type/hour）；小程序图表用 facts，叙事给人看。

## 4. 错误矩阵

| 故障 | 行为 |
|---|---|
| aggregate 查询失败 | 抛，调用方中止，不写状态 |
| 报告文件导出失败 | 不影响 DB；下次重建 |
| MCP 请求参数非法 | 返回错误，不写库 |
| agent 回写与 frozen 冲突 | 拒绝（frozen 只读） |

## 5. 冻结区声明

以下改动须先改本契约 + `docs/目录规则.md`：
- §1 通用事件信封 schema；
- 「事实只来自 SQL、服务不产叙事」的分层；
- `report.status`(working→frozen→只读) 与 `origin` 语义；
- MCP 工具签名（对外契约）。

## 6. agent 侧职责（协议约定，非服务实现）

服务不强制、只约定：
1. **增量总结**：agent 自行维护游标/滚动叙事（可存于 agent 侧或经 `put_report` 存档），服务只提供 query/aggregate；
2. **叙事生成**：LLM 在 agent 侧，输入取自 `query_events + aggregate`，输出经 `put_report` 回写；
3. **分类**：服务**不设固定枚举**；events 存原始 subject；服务可提供可选 `config/tags.json` 规则标签作为 **hint**，agent 自由归类；
4. **日报兜底**：agent 不在线时，服务 `template_report` 的基线报告仍可看。

## 7. 待定项

1. `work_log`（用户手记工作内容）：表结构 + 录入通道（快捷键 / agent 经 MCP 写）——单独契约；
2. 保留期策略：**已定**——原始 `events` 保留 **60 天**，过期先归档为 `data/db/archive/events-*.jsonl.gz` 再删除；`reports` 永久；清理后 `wal_checkpoint` + `VACUUM`；
3. MCP transport（stdio / streamable-http）与鉴权；
4. `config/tags.json` 标签格式。
