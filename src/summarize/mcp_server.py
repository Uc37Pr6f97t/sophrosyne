"""MCP 服务：把 Service 的数据接口暴露给智能体（mcp 2.x，streamable-http）。

工具：query_events / aggregate / get_report / list_days / put_report
配置经 AppConfig 注入（build_app(cfg)），不读全局。鉴权：Bearer token（cfg.server.mcp.token）。
"""
from __future__ import annotations

TOOL_SPECS = [
    {"name": "query_events", "params": ["source?", "subject?", "ts_from?", "ts_to?", "limit?"]},
    {"name": "aggregate", "params": ["ts_from", "ts_to", "group_by?"]},
    {"name": "get_report", "params": ["day"]},
    {"name": "list_days", "params": []},
    {"name": "put_report", "params": ["day", "narrative", "origin?"]},
]


def build_server(svc):
    """构造 mcp 2.x MCPServer（svc=Service 实例，已注入配置）。"""
    from mcp.server.mcpserver import MCPServer

    server = MCPServer(
        name="sophrosyne",
        version="0.1.0",
        instructions="日省数据服务：查询原始事件、确定性事实聚合、日报存取。",
    )

    @server.tool()
    def query_events(source: str = "", subject: str = "", ts_from: str = "",
                     ts_to: str = "", limit: int = 200) -> list:
        """查询原始事件（按 source/subject/时间过滤）。"""
        return svc.query_events(source or None, subject or None, ts_from or None, ts_to or None, limit)

    @server.tool()
    def aggregate(ts_from: str, ts_to: str, group_by: str = "subject") -> dict:
        """确定性事实聚合。group_by ∈ subject/subject_type/source/hour。"""
        return svc.aggregate_facts(ts_from, ts_to, group_by)

    @server.tool()
    def get_report(day: str) -> dict | None:
        """取某天报告（含 facts_json）；无则 None。"""
        return svc.get_report(day)

    @server.tool()
    def list_days() -> list:
        """列出有事件数据的日期(UTC)。"""
        return svc.list_days()

    @server.tool()
    def put_report(day: str, narrative: str, origin: str = "agent") -> bool:
        """回写某天日报（frozen 不可覆盖）。"""
        return svc.put_report(day, narrative, origin)

    return server


class _BearerTokenMiddleware:
    """轻量 ASGI 中间件：校验 Authorization: Bearer <token>。"""

    def __init__(self, app, token: str) -> None:
        self.app = app
        self.token = token

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http" and self.token:
            headers = {k.decode().lower(): v.decode() for k, v in (scope.get("headers") or [])}
            if headers.get("authorization") != f"Bearer {self.token}":
                await send({"type": "http.response.start", "status": 401,
                            "headers": [(b"content-type", b"text/plain")]})
                await send({"type": "http.response.body", "body": b"unauthorized"})
                return
        await self.app(scope, receive, send)


def build_app(rt):
    """构造 Starlette app（streamable-http）。rt=McpRuntime（server.mcp + storage + report）。"""
    from summarize.service import Service

    svc = Service(rt.storage.db_path, rt.report)
    app = build_server(svc).streamable_http_app(host=rt.mcp.host)
    token = rt.mcp.token
    return _BearerTokenMiddleware(app, token) if token else app
