"""前台面板入口（panel_service.py）：面板服务，绑 127.0.0.1:8767。

运行：python src/panel_service.py
本文件是**组合根**：装配配置、既有取数接口（Service）、LLM 能力层与面板应用。
面板与 LLM 层之间只经端口（`SubjectNamer` / `ReportEngine`）解耦，胶水写在下面。
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Callable

import uvicorn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from appconfig import LlmCfg, load_panel_runtime  # noqa: E402  配置唯一入口
from core.logging import setup_logging  # noqa: E402  其它模块的公开接口
from llm import (  # noqa: E402
    Budget,
    Gate,
    InMemoryCache,
    NullCache,
    OpenAICompatClient,
    TaskRegistry,
    default_registry,
    run_task,
)
from panel import CachedDataSource, ServiceDataSource, build_app  # noqa: E402
from panel.ports import ReportDraft  # noqa: E402
from summarize.aggregate import Facts  # noqa: E402  其它模块的公开类型
from summarize.report import export_md  # noqa: E402  其它模块的公开接口（md 投影）
from summarize.service import Service  # noqa: E402  其它模块的公开接口
from summarize.template_report import render_template  # noqa: E402  其它模块的公开接口（基线兜底）


class LlmSubjectNamer:
    """把 `llm` 层的 name_cluster 任务适配到面板的 `SubjectNamer` 端口。

    失败（未启用 / 闸门拒绝 / 不可用 / schema 不符）一律返回 None → 面板回落原名。
    """

    def __init__(
        self,
        registry: TaskRegistry,
        client,
        gate: Gate,
        cache,
        task_name: str = "name_cluster",
    ) -> None:
        self._spec = registry.get(task_name)
        self._client = client
        self._gate = gate
        self._cache = cache

    def name(self, items: list[dict]) -> dict[str, str] | None:
        result = run_task(
            self._spec, {"items": items}, client=self._client, gate=self._gate, cache=self._cache
        )
        if not result.ok:
            logging.info("name_cluster 降级：%s", result.degraded)
            return None
        return dict(result.output.names)


class PanelReportEngine:
    """日报出稿（`ReportEngine` 端口）：先 LLM 叙事，失败/未启用则回落**模板基线**。

    - LLM 成功 → `origin="agent"`（服务内 LLM 叙事）
    - LLM 未启用/降级 → `origin="template"`（`render_template`，只陈述事实、无叙事），并带 `degraded` 原因
    事实永远来自 SQL 聚合；LLM 只写叙事文本。
    """

    def __init__(self, registry: TaskRegistry, client, gate: Gate, cache, top_n: int = 10) -> None:
        self._spec = registry.get("daily_report")
        self._client = client
        self._gate = gate
        self._cache = cache
        self._top_n = top_n

    def draft(self, payload: dict) -> ReportDraft:
        degraded: str | None = None
        if self._client is not None:
            result = run_task(
                self._spec, payload, client=self._client, gate=self._gate, cache=self._cache
            )
            if result.ok:
                return ReportDraft(narrative=result.output.narrative, origin="agent")
            logging.info("daily_report 降级：%s", result.degraded)
            degraded = result.degraded
        else:
            degraded = "llm-disabled"

        facts = Facts(**(payload.get("facts") or {}))
        narrative = render_template(payload.get("day", ""), facts, None, self._top_n)
        return ReportDraft(narrative=narrative, origin="template", degraded=degraded)


def _llm_parts(cfg: LlmCfg):
    """按配置装配 LLM 客户端/闸门/缓存；未启用返回 (None, None, None)。"""
    if not cfg.enabled:
        return None, None, None
    return (
        OpenAICompatClient(cfg),
        Gate(cfg.data_policy, Budget(cfg.daily_token_budget)),
        InMemoryCache() if cfg.cache else NullCache(),
    )


def build_namer(cfg: LlmCfg) -> LlmSubjectNamer | None:
    """按配置装配命名器；未启用则返回 None（面板不依赖 LLM 也能跑）。"""
    client, gate, cache = _llm_parts(cfg)
    if client is None:
        return None
    return LlmSubjectNamer(default_registry(), client, gate, cache)


def build_report_engine(cfg: LlmCfg, top_n: int = 10) -> PanelReportEngine:
    """日报引擎**总是**装配（LLM 未启用时也能出模板基线）。"""
    client, gate, cache = _llm_parts(cfg)
    return PanelReportEngine(default_registry(), client, gate, cache, top_n)


def make_md_export(db_path: str, reports_dir: str) -> Callable[[str], str | None]:
    """md 投影（DB 为准，文件可重建）；失败由调用方吞掉。"""

    def export(day: str) -> str | None:
        return export_md(db_path, day, Path(reports_dir) / f"report_{day}.md")

    return export


def main() -> None:
    rt = load_panel_runtime()
    setup_logging("panel", rt.storage.logs_dir, rt.logging)

    source = ServiceDataSource(
        Service(rt.storage.db_path, rt.report),
        rt.report.tz_offset_hours,
        rt.report.day_start_hour,
    )
    if rt.panel.cache_ttl_s > 0:
        source = CachedDataSource(source, rt.panel.cache_ttl_s)  # type: ignore[assignment]
    namer = build_namer(rt.llm)
    engine = build_report_engine(rt.llm, rt.report.template_top_n)

    app = build_app(
        rt.panel,
        source,
        namer=namer,
        writer=source,
        engine=engine,
        tz_offset_hours=rt.report.tz_offset_hours,
        md_export=make_md_export(rt.storage.db_path, rt.storage.reports_dir),
    )
    logging.info(
        "Panel: %s （token %s；llm %s；日报引擎 on）",
        rt.panel.base_url,
        "on" if rt.panel.token else "off",
        "on" if namer else "off",
    )
    uvicorn.run(app, host=rt.panel.host, port=rt.panel.port, log_level="info", log_config=None)


if __name__ == "__main__":
    main()
