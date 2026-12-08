"""面板应用组装（`build_app`）。

**对外公开接口**：`build_app(cfg, source, *, namer=None, version=...) -> ASGI app`。
依赖全部注入（配置 / DataSource / SubjectNamer），本模块不 import `summarize`、不 import `llm`，
也不读文件——组合根（`src/panel_service.py`）负责接线（DIP）。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

from appconfig import PanelCfg
from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.responses import HTMLResponse, JSONResponse
from starlette.routing import Mount
from starlette.staticfiles import StaticFiles
from starlette.templating import Jinja2Templates

from .api import build_api_routes
from .ports import DataSource, ReportEngine, ReportWriter, SubjectNamer
from .security import SecurityMiddleware, allowed_hosts
from .views import build_view_routes

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
STATIC_DIR = Path(__file__).resolve().parent / "static"


def _duration(ms) -> str:
    """毫秒 → 中文时长（"页面停留"口径，不带评判词）。"""
    ms = int(ms or 0)
    if ms < 60_000:
        return f"{ms // 1000} 秒"
    minutes = ms // 60_000
    if minutes < 60:
        return f"{minutes} 分"
    return f"{minutes // 60} 小时 {minutes % 60} 分"


def _minutes(ms) -> float:
    return round(int(ms or 0) / 60_000, 1)


def _error_response(request, exc: Exception):
    status = getattr(exc, "status_code", 500)
    detail = getattr(exc, "detail", None) or "服务器内部错误"
    if request.url.path.startswith("/api/"):
        return JSONResponse({"error": str(detail)}, status_code=status)
    return HTMLResponse(f"<h1>{status}</h1><p>{detail}</p>", status_code=status)


def build_app(
    cfg: PanelCfg,
    source: DataSource,
    *,
    namer: SubjectNamer | None = None,
    version: str = "0.1.0",
    writer: ReportWriter | None = None,
    engine: ReportEngine | None = None,
    tz_offset_hours: int = 8,
    md_export: Callable[[str], str | None] | None = None,
) -> object:
    """组装面板 ASGI 应用（已包安全中间件）。

    `writer` + `engine` 同时给齐才开放 `POST /api/day/{day}/report`（日报开关）；
    缺省则该端点返回 503、页面不显示开关。
    """
    templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
    templates.env.filters["duration"] = _duration
    templates.env.filters["minutes"] = _minutes

    app = Starlette(
        routes=[Mount("/static", app=StaticFiles(directory=str(STATIC_DIR)), name="static")]
        + build_api_routes(
            cfg,
            source,
            namer,
            version=version,
            writer=writer,
            engine=engine,
            tz_offset_hours=tz_offset_hours,
            md_export=md_export,
        )
        + build_view_routes(cfg, source, namer, templates, report_enabled=engine is not None)
    )
    app.add_exception_handler(HTTPException, _error_response)
    app.add_exception_handler(Exception, _error_response)

    return SecurityMiddleware(
        app,
        allowed_hosts=allowed_hosts(cfg),
        csrf_header=cfg.csrf_header,
        token=cfg.token,
    )


__all__ = ["build_app", "TEMPLATES_DIR", "STATIC_DIR", "json"]
