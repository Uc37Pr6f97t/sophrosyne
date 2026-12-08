# 模块契约：panel（前台面板）

> 归属：**pi/minimax-m4**（2026-12-08 新建）。按 `docs/目录规则.md` §5。
> 定位：**只读显现层**——承载可交互报告（待意图线解冻）、数据可视化、知识显现（待接入）。

## 1. 职责

- 服务端渲染页面外壳（Jinja2）+ HTMX 局部刷新 + ECharts 图表（本地 vendor，无 CDN）。
- 提供 **JSON API 稳定契约**（`/api/*`）与**可丢弃视图层**（`/partials/*`）。
- 只读显现：不写库；配置由 `appconfig.load_panel_runtime()` 注入（**不自行读 config.json**）。
- 提供安全中间件（Host 白名单 / CSRF 头 / 可选 token）。
- 提供日报生成编排（`panel/report.py`）：取数 → 组装 payload（含**确定性增量 delta**）→ 引擎出稿 → 回写 reports。

## 2. 对外接口（公开 API）

| 接口 | 说明 |
|---|---|
| `build_app(cfg, source, *, namer=None, version=...)` | 组装 ASGI 应用（**已包安全中间件**）；依赖全注入 |
| `PanelCfg`（转出自 `appconfig`） | 面板配置模型——**配置唯一入口在 appconfig**（`load_panel_runtime()`） |
| `DataSource` / `SubjectNamer` | 面板依赖的端口（Protocol） |
| `ReportWriter` / `ReportEngine` / `ReportDraft` | 日报写入 / 出稿端口（LLM 与模板兜底由组合根实现） |
| `ServiceDataSource` / `CachedDataSource` | 端口适配器 / TTL 装饰器 |
| `SecurityMiddleware` / `allowed_hosts` / `SAFE_METHODS` | 安全中间件与 Host 白名单 |

### HTTP 契约（稳定）

| 端点 | 返回 |
|---|---|
| `GET /api/health` | `{status, version, llm_namer}` |
| `GET /api/days?from&to` | 逐日事实（含 `by_hour` 24 项、`active_hours`/`blank_hours`） |
| `GET /api/heatmap?from&to` | 星期×小时矩阵（7×24）+ `max_ms` |
| `GET /api/range?from&to&group_by&limit&named` | 区间事实 + `groups[].display_name`（`named=1` 才调 LLM 改名） |
| `GET /api/day/{day}` | `{day, summary, facts, report}` |
| `POST /api/day/{day}/report` | **唯一的写操作**：无报告则生成首版、有报告则增量更新；`{day, ok, action, origin, degraded, delta, md_path}`（`action` ∈ created/updated/frozen/refused/empty/error；frozen/refused → 409，未配引擎 → 503） |
| `GET /partials/top-list?from&to&group_by` | HTML 片段（**可丢弃**，不进契约） |
| `GET /`、`/day/{day}`、`/viz`、`/knowledge` | 页面（SSR 外壳） |

## 3. 不变量（frozen）

1. **只写 `reports`**：面板唯一的写操作是 `POST /api/day/{day}/report`（经 `Service.put_report` 公开接口）；**永不写 `events`、不改事实**。意图/标注写入通道仍未开（等意图线解冻）。
2. **取数单一口径**：只经 `DataSource` → `Service`/`Aggregator`；**面板不新写 SQL**。
3. **不绑实现**：`panel` 不 import `llm`、不 import `summarize`（仅 `datasource.py` 这一个**适配**文件例外，且只用其公开接口）——依赖方向由端口反转（DIP）；**不自行读 config.json**（配置由 appconfig 注入）。
4. **本地优先**：静态资源全部 vendor，页面不引用任何远程脚本。
5. **呈现规则**：不出现分数 / 评级 / 告警色 / streak；用"页面停留 / 记录时长 / 无记录时段"
   等中性措辞；"无记录时段"必须带"不等于未工作"的说明。
6. **安全**：只绑 127.0.0.1；`Host` 白名单；非安全方法须带 `X-Sophrosyne-CSRF`；不设 CORS。

## 4. 依赖

- 运行时：`starlette`、`jinja2`（已加入 `requirements.txt`）；`pydantic`。
- 其它模块（**只调公开接口**）：`summarize.service.Service`、`summarize.aggregate.day_bounds_utc`、`appconfig.PanelCfg`。

## 5. 已知限制

- **N+1**：`/api/days` 与 `/api/heatmap` 按天循环调 `facts`（90 天 = 90 次查询）；已提需求要
  `Aggregator.matrix()`（见 `docs/冻结待定.md`）。当前靠 `CachedDataSource`（TTL 默认 30s）兜住重复取数。
- `by_hour_ms` 是**全部事件**时长（aggregate 未按 `duration_kind` 拆分）→ 热力图口径为"记录时长"，
  不是纯 attention；已提需求。
- 面板 token 先按空处理（依赖 Host 白名单 + CSRF 头 + 只绑 127.0.0.1）；CSRF 目前只校验**存在性**，
  未做每会话令牌。
- 日报叙事由**服务内 LLM** 生成（`origin=agent`），与外部 agent 经 MCP 回写**同表同键**；LLM 不可用时
  回落模板基线（`origin=template`）。增量 delta 由面板按 `上一版 facts_json` vs `当前 facts` 算好，LLM 不得自算。
- 知识页为占位（`KnowledgeSource` 抽象尚未实现）。
- 无鉴权下的"同机其他用户可访问"风险未处理（个人机器场景可接受）。

## 6. 变更留痕

改动本模块须在 `docs/变更记忆.md` 追加记录；改第 2 节 HTTP 契约或第 3 节不变量须先改本文件并记「冲突覆盖」。
