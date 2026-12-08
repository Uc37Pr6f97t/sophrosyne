# 数据库 Schema 规范（权威）

> 本文件是数据库表结构的**单一事实源**。任何建表/改表都必须：
> ① 新增迁移 `src/core/migrations/NNNN_*.sql`；② 更新本文件；③ 变更记忆记一条（类别「数据库迁移」）；④ 通过 `tests/test_schema_contract.py` 契约测试。**四者缺一视为违规（冲突覆盖）。**
> 消费者（聚合/MCP/工具/agent）**只经 `Service` / MCP 工具**取数，不直连库乱查乱改。

## 版本
- 当前 schema 版本：`PRAGMA user_version = 1`（迁移文件 `src/core/migrations/0001_init.sql`）
- 连接/迁移实现：`src/core/db.py`（`connect()` 打开即 `ensure_schema()`，幂等）

## 字段维护规则
- **只增优先**（additive）：加字段优先；破坏性变更走 `expand → 回填 → contract` 分次迁移；
- **弃用留窗口**：先标 `deprecated`（双写/兼容），后续迁移再删；不直接删列；
- **命名**：snake_case；时间统一 ISO‑8601 **UTC** 存 TEXT；时长 `_ms`；
- **属主/引用**：每字段登记属主(owner)与消费者，改动前通知；
- **幂等/可回滚**：迁移脚本幂等（`IF NOT EXISTS` 等），迁移前备份 db、事务内执行；
- SQLite 改/删列需"建新表→拷数据→改名"；复杂变更单开迁移并在此登记。

---

## 表 `events`（原始事件，属主 core/writer）

| 字段           | 类型    |可空| 约束/说明                                                 | 状态    |
|---------------|---------|----|----------------------------------------------------------|--------|
| id            | INTEGER | 否 | 主键 自增                                                 | active |
| source        | TEXT    | 否 | 来源：`browser-ext`/`window-agent`…                       | active |
| event_id      | TEXT    | 是 | 生产者内唯一，幂等键 `(source,event_id)`                   | active |
| ts            | TEXT    | 否 | ISO‑8601 UTC                                             | active |
| duration_ms   | INTEGER | 是 | 时长(毫秒)                                                | active |
| duration_kind | TEXT    | 是 | `attention`/`wallclock`/`page_open`…                     | active |
| subject_type  | TEXT    | 是 | `web`/`app`/`doc`/`terminal`…                            | active |
| subject_name  | TEXT    | 是 | 域名 / 进程名                                             | active |
| subject_title | TEXT    | 是 | 页面标题 / 窗口标题                                       | active |
| meta_json     | TEXT    | 是 | 源特有字段 JSON：url/description/headings/selection/text… | active |
| profile       | TEXT    | 是 | 浏览器 profile / 机器标识                                 | active |
| received_at   | TEXT    | 否 | 入库时间(ISO UTC)                                         | active |

索引：
- `uq_events_eid` UNIQUE(source,event_id) WHERE event_id IS NOT NULL（幂等）
- `idx_events_ts` (ts)；`idx_events_subject` (subject_type, subject_name)

消费者：`aggregate`（按 subject/hour 聚合）、`service.query_events`、MCP `query_events`。

## 表 `reports`（日报，属主 summarize/report）

|    字段    | 类型  |可空|      约束/说明        |  状态 |
|------------|------|----|----------------------|--------|
| day        | TEXT | 否 | 主键 `YYYY-MM-DD`    | active |
| status     | TEXT | 否 | `working` / `frozen` | active |
| narrative  | TEXT | 是 | 日报正文(markdown)    | active |
| facts_json | TEXT | 是 | 当日聚合事实 JSON     | active |
| origin     | TEXT | 是 | `template`（无LLM基线）/ `agent`（LLM叙事，含服务内面板LLM或外部agent回写） | active |
| created_at | TEXT | 否 | 创建时间              | active |
| updated_at | TEXT | 否 | 更新时间              | active |
| frozen_at  | TEXT | 是 | 冻结时间；非空=只读    | active |

消费者：`report`（存取/冻结/投影）、MCP `get_report`/`put_report`、小程序。

## 变更台账（本表结构变更历史）
| 版本 |    迁移    |         变更          |    日期    |
|------|-----------|-----------------------|------------|
|   1  | 0001_init | 初始 events + reports | 2026-12-08 |
