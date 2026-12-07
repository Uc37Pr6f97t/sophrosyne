# summarize 层契约

> 按 `docs/目录规则.md` §5：本文件定义 summarize 层各模块的**职责 / 对外接口 / 不变量 / 错误与降级语义 / 依赖**。
> 实现可自由演进，但**不变量与冻结区（§6）改动前必须先改本文件 + 目录规则**。
> 原则：**编排薄、逻辑纯；事实只来自 SQL 聚合，LLM 只产叙事文本。**

## 0. 数据流

```
events ──aggregate──▶ DayFacts(当日事实, 只读SQL, 全量重算)
   │                        │
   │ (delta: ts>narrative_cursor)
   ▼                        ▼
classify(domain→类别)   ┌── narrator(旧叙事 + delta摘要 + facts) ──▶ 新叙事文本
                        │        (可降级 TemplateNarrator)
                        ▼
                  state(事务): UPSERT reports(working) + 推进 narrative_cursor
                        │
                   freeze(21:00/EOD) → status=frozen（只读）
                        ▼
                  report.export_md → 文件投影 / 推送
```

分层与职责边界：
- **事实层**（aggregate）：只读 events，纯 SQL/Python，**全量重算、无累积误差**；
- **叙事层**（narrator + state）：增量合并，**旧原始事件不进 LLM**，只喂滚动叙事 + delta；
- **事实永远不来自 LLM**——避免叙事漂移污染数据面。

## 1. 模块清单与归属

| 模块 | 文件 | 状态 | 归属 |
|---|---|---|---|
| 聚合 | `aggregate.py` | 已实现 | 本层 |
| 分类 | `classify.py` | 待建 | 本层 |
| 叙事 | `narrator.py` | 待建 | 本层 |
| 状态机 | `state.py` | 待建（**高风险，冻结区**） | 本层 |
| 报告 | `report.py` | 待建 | 本层 |

## 2. 模块契约

### 2.1 aggregate（已实现，回填契约）
- **职责**：events → 当日事实 `DayFacts`。
- **接口**：`aggregate_day(db_path, day: str|date, off_h=8, top_n=20) -> DayFacts`
- **输入**：`events` 表（只读）。
- **输出**：`DayFacts`（`to_dict()` 可 JSON 化：total_attention_ms / total_page_open_ms / visit_count / distinct_domains / by_domain / by_hour_ms / first_ts / last_ts）。
- **不变量**：只把 `duration_kind=="attention"` 计入 `total_attention_ms`；`page_open` 单列不混入；东八区固定 +08:00 切日（无 DST）；**纯函数无状态、每次全量重算幂等**。
- **错误**：空表/无数据 → 返回零值 `DayFacts`（不抛）；DB 不可读 → 抛，调用方中止本轮。
- **依赖**：无（sqlite3 只读）。

### 2.2 classify（待建）
- **职责**：域名 → 类别标签（work / learning / social / entertainment / tool / unknown）。
- **接口**：`classify_domains(domains: list[str], rules: CategoryRules) -> dict[str, str]`
- **输入**：域名列表 + 数据化规则（`config/categories.json`）。
- **不变量**：纯函数；**规则命中优先，未命中标 `unknown`（不报错、不依赖 LLM）**；同域名映射稳定；类别枚举固定（扩展类别需改本契约）。
- **错误**：规则文件缺失/损坏 → 全部 `unknown`，不抛。
- **依赖**：无。

### 2.3 narrator（待建）
- **职责**：把（旧滚动叙事 + delta 摘要 + 当日事实）→ 新滚动叙事**文本**。
- **接口**：`Narrator.update(prev: str | None, delta: DeltaSummary, facts: DayFacts) -> str`
- **实现**：
  - `TemplateNarrator`（无 LLM，默认可用，降级兜底）；
  - `LlmNarrator`（可插拔，需凭证）。
- **不变量**：输出纯文本；**只产叙事，不产事实**；LLM 实现必须设超时 + 输出清洗；同一输入应产出语义一致结果。
- **错误/降级**：LLM 超时/报错 → **降级 TemplateNarrator 兜底，报告照出**。
- **依赖**：LLM provider（可为空）。

### 2.4 state（待建，**高风险 / 冻结区**）
- **职责**：维护增量总结状态；每次消费新事件 → 更新叙事 + 推进游标（**事务原子**）。
- **持久化**（表结构见 §4）：
  - `summarizer_state(day, narrative_cursor, rolling_narrative, degrade, updated_at)`
  - `reports(day, status, narrative, facts_json, template_ver, created_at, updated_at, frozen_at)`
- **接口**：`incremental_summarize(db, day, narrator: Narrator) -> SummaryResult`
- **流程（契约级）**：
  1. `delta = events WHERE 当天 AND ts > narrative_cursor`
  2. `facts = aggregate_day(db, day)`（**全量重算**，不依赖叙事）
  3. `delta` 微不足道且无新工作记录 → **跳过 narrator**，仅按需更新事实
  4. `narrative = narrator.update(prev_narrative, delta摘要, facts)`（失败→降级）
  5. **事务**：`UPSERT reports(narrative, facts_json, status=working)` + 推进 `narrative_cursor` + 写 `rolling_narrative`，**同一事务提交**
- **不变量（冻结区）**：
  1. **游标只在事务成功提交后推进**；失败不推进 → 下轮重试，**不丢不重**；
  2. 事实层**每次全量重算**（无累积误差）；叙事层**增量合并**（旧原始事件不进 LLM）；
  3. 一天一个 `working` 报告；`frozen` 后只读（除非显式 unfreeze）；
  4. 降级成功 = 视为成功（游标推进，标 `degrade=true`），避免每轮卡在 LLM 上；
  5. 幂等：同 delta 重跑，游标/事实一致（叙事措辞可变）。
- **错误**：见 §5 错误矩阵。
- **依赖**：aggregate、narrator。**不直接依赖 classify**（分类供叙事/报告层使用）。

### 2.5 report（待建）
- **职责**：报告持久化（working/frozen）+ markdown 文件投影。
- **接口**：`upsert_working(db, day, narrative, facts_json, template_ver)` / `freeze(db, day)` / `export_md(db, day, path)` / `get_report(db, day)`。
- **不变量**：**DB 为准，文件是可重建投影**（文件丢了可从 DB 重建）；`freeze` 幂等；`frozen` 报告不被 `upsert_working` 覆盖；md 文件名以日期为键。
- **错误**：导出失败不影响 DB 状态（下次重建）。
- **依赖**：无。

## 3. 对外输出契约（供 MCP / 小程序）

`get_report(day) -> {day, status, narrative, facts_json, template_ver, updated_at, frozen_at}`
- `facts_json` 沿用 `DayFacts.to_dict()` 结构；小程序的图表用它，叙事给人看。

## 4. 数据表（冻结区，迁移需先改本契约）

```sql
CREATE TABLE summarizer_state (
  day TEXT PRIMARY KEY,
  narrative_cursor TEXT,          -- ISO UTC，已叙事处理到的最大 ts
  rolling_narrative TEXT,
  degrade INTEGER DEFAULT 0,
  updated_at TEXT NOT NULL);

CREATE TABLE reports (
  day TEXT PRIMARY KEY,
  status TEXT NOT NULL,           -- working | frozen
  narrative TEXT,
  facts_json TEXT,
  template_ver TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  frozen_at TEXT);
```

## 5. 错误矩阵

| 故障点 | 行为 |
|---|---|
| aggregate 查询失败 | 抛，本轮中止，**不写任何状态** |
| narrator(LLM) 超时/报错/输出异常 | 降级 TemplateNarrator；降级成功→游标推进 + `degrade=true` |
| DB 事务失败 | 回滚；游标不动；下轮重试 |
| 进程崩溃 | 重启后按 `narrative_cursor` 续跑；事实层重算幂等 |
| 报告文件导出失败 | 不影响 DB；下次重建 |

## 6. 冻结区声明

以下改动属冻结区，**须先改本契约 + `docs/目录规则.md` 再动代码**：
- 双游标语义、游标推进的事务原子性；
- 「事实只来自 SQL、LLM 只产叙事」的分层；
- `reports.status` 状态机（working→frozen→只读）；
- §4 表结构。

## 7. 待定项（实现前需拍板）

1. **叙事清零 vs 跨天延续**：默认按天清零，周报从聚合事实生成（不靠叙事接力）；
2. **工作记录（work_log）**：表结构 + 录入通道（快捷键 / agent 双通道）尚未设计，state 的 `delta` 预留合并点；
3. **LLM provider 与凭证**：远程 API 先行，本地模型后置；
4. **类别枚举与规则文件格式**（classify 落地前定）。
