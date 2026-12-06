# browser 采集器契约

> 冻结区：Event schema、双缓冲语义、游标推进语义的改动须先更新 docs/目录规则.md。

## 模块归属

| 模块 | 职责 | 归属 | 不变量 |
|---|---|---|---|
| profiles.py | 枚举 profile 目录 | 本包 | 只扫 Default/Profile*，不读内容 |
| snapshot.py | 锁安全复制快照 | 本包 | stateless；调用方负责删除临时文件 |
| query.py | 增量 SQL 查询 | 本包 | `visit_time > cursor`（> 非 >=）；schema 漂移抛 SchemaDrift |
| normalize.py | 原始行→Event | 本包 | 零 I/O 纯函数；duration 微秒→毫秒；同秒聚合取 duration 最大代表；transition 原始值透传 |
| collector.py | 编排周期 | 本包 | 游标推进与 events 入库同一事务；flush 失败游标不动；默认 buffer 满时按 duration_ms 驱逐（丢短停留） |

## 共享依赖

- `core/events.py`：Event schema（冻结区）
- `core/double_buffer.py`：双缓冲（冻结区语义：active/flushing 交换、满按 evict_key 驱逐，None 时退化为 FIFO）

## 已知限制

1. 系统时钟回拨 → 新记录 visit_time 可能低于游标，漏采；告警后人工重置游标
2. 同秒聚合以 duration 最大者为代表；极端情况下同秒不同 URL 会折叠（可接受）
3. Chrome 写入延迟数秒~数十秒，周期 <15s 无收益
4. flush 线程化为预留扩展点，当前同周期 swap+drain
5. **visit_duration 语义是"页面保持打开"而非"人在看"**（后台标签页照常计时）——报告措辞用"页面停留"；"真实浏览"判断需窗口采集器（source 字段已预留融合）
6. 满时驱逐丢的是"短停留事件"——"高频短停 = 扫读"行为模式会丢失（接受；多信号参与度分由分类层基于已入库事件计算）
