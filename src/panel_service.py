"""前台面板入口（panel_service.py）：只读面板，绑 127.0.0.1:8767。

运行：python src/panel_service.py
本文件是**组合根**：装配配置、既有取数接口（Service）、LLM 能力层与面板应用。
面板与 LLM 层之间只经 `SubjectNamer` 端口解耦，胶水写在下面的 `LlmSubjectNamer`。
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

import uvicorn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from appconfig import load_panel_runtime  # noqa: E402  配置唯一入口
from core.logging import setup_logging  # noqa: E402  其它模块的公开接口
from llm import (  # noqa: E402
    Budget,
    Gate,
    InMemoryCache,
    LlmCfg,
    NullCache,
    OpenAICompatClient,
    TaskRegistry,
    default_registry,
    run_task,
)
from panel import CachedDataSource, ServiceDataSource, build_app  # noqa: E402
from summarize.service import Service  # noqa: E402  其它模块的公开接口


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


def build_namer(cfg: LlmCfg) -> LlmSubjectNamer | None:
    """按配置装配命名器；未启用则返回 None（面板不依赖 LLM 也能跑）。"""
    if not cfg.enabled:
        return None
    return LlmSubjectNamer(
        default_registry(),
        OpenAICompatClient(cfg),
        Gate(cfg.data_policy, Budget(cfg.daily_token_budget)),
        InMemoryCache() if cfg.cache else NullCache(),
    )


def main() -> None:
    rt = load_panel_runtime()
    setup_logging("panel", rt.storage.logs_dir, rt.logging)

    source = ServiceDataSource(Service(rt.storage.db_path, rt.report), rt.report.tz_offset_hours)
    if rt.panel.cache_ttl_s > 0:
        source = CachedDataSource(source, rt.panel.cache_ttl_s)  # type: ignore[assignment]
    namer = build_namer(rt.llm)

    app = build_app(rt.panel, source, namer=namer)
    logging.info(
        "Panel: %s （只读；token %s；llm %s）",
        rt.panel.base_url,
        "on" if rt.panel.token else "off",
        "on" if namer else "off",
    )
    uvicorn.run(app, host=rt.panel.host, port=rt.panel.port, log_level="info", log_config=None)


if __name__ == "__main__":
    main()
