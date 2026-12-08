"""页面与 HTMX 片段路由（服务端渲染外壳）。

- 页面（`/`、`/day/{day}`、`/viz`、`/knowledge`）：Jinja2 外壳 + 首屏数据，图表由
  `static/js/panel.js` 调 `/api/*` 渲染。
- 片段（`/partials/*`）：**可丢弃视图层**，允许与模板强耦合，不进契约文档。
"""
from __future__ import annotations

from datetime import date

from starlette.responses import HTMLResponse, Response
from starlette.routing import Route
from starlette.templating import Jinja2Templates

from .api import resolve_range
from appconfig import PanelCfg
from .metrics import build_days, day_summary, shift_day, top_groups
from .ports import DataSource, SubjectNamer


def build_view_routes(
    cfg: PanelCfg,
    source: DataSource,
    namer: SubjectNamer | None,
    templates: Jinja2Templates,
    *,
    report_enabled: bool = False,
) -> list[Route]:
    def _day_payload(day: str) -> dict:
        facts = source.facts(*source.day_bounds(day), "subject")
        return {
            "day": day,
            "summary": day_summary(facts),
            "groups": top_groups(facts, cfg.top_n),
            "report": source.report(day),
        }

    def _named(groups: list[dict]) -> tuple[list[dict], bool]:
        names: dict[str, str] = {}
        if namer is not None and groups:
            items = [
                {"subject_name": g["key"], "sample_titles": [], "total_ms": g["total_ms"]} for g in groups
            ]
            names = namer.name(items) or {}
        for g in groups:
            g["display_name"] = names.get(g["key"]) or g["key"]
        return groups, bool(names)

    def overview(request) -> Response:
        today = source.today()
        payload = _day_payload(today)
        week = build_days(source, shift_day(today, -6), today)
        return templates.TemplateResponse(
            request=request,
            name="overview.html",
            context={"page": "overview", "today": today, "week": week, **payload},
        )

    def day_page(request) -> Response:
        day = request.path_params["day"]
        try:
            date.fromisoformat(day)
        except ValueError:
            return HTMLResponse("bad day（应为 YYYY-MM-DD）", status_code=400)
        return templates.TemplateResponse(
            request=request,
            name="day.html",
            context={
                "page": "day",
                "prev_day": shift_day(day, -1),
                "next_day": shift_day(day, 1),
                "today": source.today(),
                "report_enabled": report_enabled,
                **_day_payload(day),
            },
        )

    def viz(request) -> Response:
        try:
            f, t = resolve_range(
                source, cfg, request.query_params.get("from"), request.query_params.get("to")
            )
        except ValueError:
            f, t = shift_day(source.today(), -(cfg.default_range_days - 1)), source.today()
        return templates.TemplateResponse(
            request=request,
            name="viz.html",
            context={
                "page": "viz",
                "from": f,
                "to": t,
                "cal_from": shift_day(t, -(cfg.calendar_days - 1)),
                "top_n": cfg.top_n,
                "default_range_days": cfg.default_range_days,
                "calendar_days": cfg.calendar_days,
                "today": source.today(),
            },
        )

    def knowledge(request) -> Response:
        return templates.TemplateResponse(
            request=request,
            name="knowledge.html",
            context={"page": "knowledge", "today": source.today()},
        )

    # ── HTMX 片段（可丢弃视图层）──
    def partial_top_list(request) -> Response:
        try:
            f, t = resolve_range(
                source, cfg, request.query_params.get("from"), request.query_params.get("to")
            )
        except ValueError:
            return HTMLResponse("bad range", status_code=400)
        group_by = request.query_params.get("group_by", "subject")
        facts = source.facts(source.day_bounds(f)[0], source.day_bounds(t)[1], group_by)
        groups, named = _named(top_groups(facts, cfg.top_n))
        return templates.TemplateResponse(
            request=request,
            name="partials/top_list.html",
            context={"from": f, "to": t, "groups": groups, "named": named},
        )

    return [
        Route("/", overview, methods=["GET"]),
        Route("/day/{day}", day_page, methods=["GET"]),
        Route("/viz", viz, methods=["GET"]),
        Route("/knowledge", knowledge, methods=["GET"]),
        Route("/partials/top-list", partial_top_list, methods=["GET"]),
    ]
