"""JSON API —— **稳定契约**（图表与未来任何客户端都走这里；`/partials/*` 才是可丢弃视图层）。

全部只读；全部只经 `DataSource` 端口取数（实现见 `datasource.py`，最终落到 `Service`）。
端点是普通 Starlette `Route`（同步函数 → 线程池执行），统一返回 `JSONResponse`。
"""
from __future__ import annotations

from datetime import date, timedelta

from starlette.responses import JSONResponse
from starlette.routing import Route

from appconfig import PanelCfg
from .metrics import build_days, build_weekday_hour, day_summary, top_groups
from .ports import DataSource, SubjectNamer

GROUP_BY = ("subject", "subject_type", "source", "hour")


def _bad(msg: str, status: int = 400) -> JSONResponse:
    return JSONResponse({"error": msg}, status_code=status)


def resolve_range(source: DataSource, cfg: PanelCfg, frm: str | None, to: str | None) -> tuple[str, str]:
    """缺省 = 最近 `default_range_days` 天（止于今天，按报表时区）。"""
    today = date.fromisoformat(source.today())
    to_d = date.fromisoformat(to) if to else today
    from_d = date.fromisoformat(frm) if frm else to_d - timedelta(days=cfg.default_range_days - 1)
    if from_d > to_d:
        raise ValueError("from 晚于 to")
    return from_d.isoformat(), to_d.isoformat()


def build_api_routes(
    cfg: PanelCfg,
    source: DataSource,
    namer: SubjectNamer | None = None,
    *,
    version: str = "0.1.0",
) -> list[Route]:
    def health(request) -> JSONResponse:
        return JSONResponse({"status": "ok", "version": version, "llm_namer": namer is not None})

    def days(request) -> JSONResponse:
        try:
            f, t = resolve_range(
                source, cfg, request.query_params.get("from"), request.query_params.get("to")
            )
            rows = build_days(source, f, t)
        except ValueError as e:
            return _bad(str(e))
        return JSONResponse({"from": f, "to": t, "unit": "ms", "days": rows})

    def heatmap(request) -> JSONResponse:
        try:
            f, t = resolve_range(
                source, cfg, request.query_params.get("from"), request.query_params.get("to")
            )
            rows = build_days(source, f, t)
        except ValueError as e:
            return _bad(str(e))
        return JSONResponse({"from": f, "to": t, **build_weekday_hour(rows)})

    def range_(request) -> JSONResponse:
        group_by = request.query_params.get("group_by", "subject")
        if group_by not in GROUP_BY:
            return _bad(f"group_by 必须是 {GROUP_BY} 之一")
        try:
            f, t = resolve_range(
                source, cfg, request.query_params.get("from"), request.query_params.get("to")
            )
            limit = int(request.query_params.get("limit") or cfg.top_n)
        except ValueError as e:
            return _bad(str(e))
        facts = source.facts(source.day_bounds(f)[0], source.day_bounds(t)[1], group_by)
        groups = top_groups(facts, limit)

        names: dict[str, str] = {}
        if request.query_params.get("named", "0") in ("1", "true") and namer is not None and groups:
            items = [
                {"subject_name": g["key"], "sample_titles": [], "total_ms": g["total_ms"]} for g in groups
            ]
            names = namer.name(items) or {}
        for g in groups:
            g["display_name"] = names.get(g["key"]) or g["key"]

        return JSONResponse(
            {
                "from": f,
                "to": t,
                "group_by": group_by,
                "total_ms": int(facts.get("total_ms") or 0),
                "attention_ms": int(facts.get("attention_ms") or 0),
                "event_count": int(facts.get("event_count") or 0),
                "named": bool(names),
                "groups": groups,
            }
        )

    def day_detail(request) -> JSONResponse:
        day = request.path_params["day"]
        try:
            date.fromisoformat(day)
        except ValueError:
            return _bad("day 必须是 YYYY-MM-DD")
        facts = source.facts(*source.day_bounds(day), "subject")
        return JSONResponse(
            {
                "day": day,
                "summary": day_summary(facts),
                "facts": facts,
                "report": source.report(day),
            }
        )

    return [
        Route("/api/health", health, methods=["GET"]),
        Route("/api/days", days, methods=["GET"]),
        Route("/api/heatmap", heatmap, methods=["GET"]),
        Route("/api/range", range_, methods=["GET"]),
        Route("/api/day/{day}", day_detail, methods=["GET"]),
    ]
