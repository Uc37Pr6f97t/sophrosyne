# 需求 S-20261209-01 · 面板接入每日起点 `day_start_hour`

> 提出：summarize 属主（2026-12-09）。目标对象：`panel` 属主。
> 背景：summarize 侧已支持 `config.report.day_start_hour`（0–23，默认 0）。"第 D 天" = 本地 `[D day_start_hour:00, 次日 day_start_hour:00)`。默认 0 = 自然日，行为不变。**面板当前仍按 0 点算**，需接入后 UI/日报页才体现该配置。

## 现状（面板侧日界来源）
- `panel/datasource.py::ServiceDataSource`：
  - `__init__(service, tz_offset_hours)`
  - `today()` = `datetime.now(tz).date()`（本地自然日）
  - `day_bounds(day)` = `day_bounds_utc(day, tz)`（start=0）
- `panel_service.py` 构造：`ServiceDataSource(Service(...), rt.report.tz_offset_hours)`
- 其余（`views/api/metrics/report`）都通过 `source.today()` / `source.day_bounds()` 间接取日界，**不用逐个改**。

## 改动清单（panel 属主照此改，共 2 处 + 1 处可选）

**① `src/panel/datasource.py` — `ServiceDataSource` 增加 `day_start_hour`**
```python
def __init__(self, service: Service, tz_offset_hours: int, day_start_hour: int = 0) -> None:
    self._svc = service
    self._tz = int(tz_offset_hours)
    self._day_start = int(day_start_hour)

def today(self) -> str:
    # 起点语义：把"现在"减去 daily 起点小时再取日期；起点0时等价于原实现
    now = datetime.now(timezone(timedelta(hours=self._tz))) - timedelta(hours=self._day_start)
    return now.date().isoformat()

def day_bounds(self, day: str) -> tuple[str, str]:
    return day_bounds_utc(day, self._tz, self._day_start)
```

**② `src/panel_service.py` — 构造时传入 `day_start_hour`**（约 139 行）
```python
source = ServiceDataSource(Service(rt.storage.db_path, rt.report),
                           rt.report.tz_offset_hours, rt.report.day_start_hour)
```

**③（可选）** `app.py` / `api.py` 的 `tz_offset_hours` 参数只用于本地**时刻显示**（HH:MM），无需改；如想在页面提示"每日起点 08:00"可加一行展示。

## 不改动
- `panel/ports.py` 的 `DataSource` 协议签名（`today()` / `day_bounds(day)`）**保持不变**；`CachedDataSource` 透传逻辑不变；
- `metrics/views/report/api` 里所有 `source.today()`/`source.day_bounds()` 调用**自动继承**；
- DB schema 不变；MCP `aggregate` 由 agent 自行用 `ts_from/ts_to` 算窗口（另在 MCP 文档说明 day 语义）。

## 验收（建议加测试）
1. **起点 8**：本地 `2026-12-09 02:00` → `source.today() == "2026-12-08"`；`source.day_bounds("2026-12-08") == ("2026-12-08T00:00:00+00:00","2026-12-09T00:00:00+00:00")`（tz=+8）；
2. **起点 0**：`today()` 与 day_bounds 与改造前**完全一致**（回归）；
3. 面板"今天"页在凌晨（如 02:00）应显示**前一天**日报并包含该夜班记录。

## 参考
- `src/summarize/CONTRACT.md` §2.1（日界与 `day_bounds_utc(day, off_h, start_h)`）
- `docs/变更记忆.md` 第 59 条「新增每日起点 day_start_hour」
