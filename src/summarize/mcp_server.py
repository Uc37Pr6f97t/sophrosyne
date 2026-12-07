"""MCP 服务：把 service.py 的数据接口暴露给智能体（mcp 2.x，streamable-http）。

工具（对外契约见 CONTRACT §2.4）：
  query_events / aggregate / get_report / list_days / put_report
鉴权：Bearer token（config.mcp_token，环境变量 SOPHROSYNE_MCP_TOKEN）；仅绑 localhost。
"""
from __future__ import annotations

TOOL_SPECS = [
    {"name": "query_events", "params": ["source?", "subject?", "ts_from?", "ts_to?", "limit?"]},
    {"name": "aggregate", "params": ["ts_from", "ts_to", "group_by?"]},
    {"name": "get_report", "params": ["day"]},
    {"name": "list_days", "params": []},
    {"name": "put_report", "params": ["day", "narrative", "origin?"]},
]


def build_server(db_path: str):
    """构造 mcp 2.x MCPServer（需 mcp>=2）。"""
    from mcp.server.mcpserver import MCPServer
    from summarize import service

    server = MCPServer(
        name="sophrosyne",
        version="0.1.0",
        instructions="日省数据服务：查询原始事件、确定性事实聚合、日报存取。",
    )

    @server.tool()
    def query_events(source: str = "", subject: str = "", ts_from: str = "",
                     ts_to: str = "", limit: int = 200) -> list:
        """查询原始事件（按 source/subject/时间过滤）。"""
        return service.query_events(db_path, source or None, subject or None,
                                    ts_from or None, ts_to or None, limit)

    @server.tool()
    def aggregate(ts_from: str, ts_to: str, group_by: str = "subject") -> dict:
        """确定性事实聚合。group_by ∈ subject/subject_type/source/hour。"""
        return service.aggregate_facts(db_path, ts_from, ts_to, group_by)

    @server.tool()
    def get_report(day: str) -> dict | None:
        """取某天报告（含 facts_json）；无则 None。"""
        return service.get_report(db_path, day)

    @server.tool()
    def list_days() -> list:
        """列出有事件数据的日期(UTC)。"""
        return service.list_days(db_path)

    @server.tool()
    def put_report(day: str, narrative: str, origin: str = "agent") -> bool:
        """回写某天日报（frozen 不可覆盖）。"""
        return service.put_report(db_path, day, narrative, origin)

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


def build_app(db_path: str, host: str = "127.0.0.1", token: str = ""):
    """构造 Starlette app（streamable-http），可选 Bearer token。"""
    server = build_server(db_path)
    app = server.streamable_http_app(host=host)
    if token:
        app = _BearerTokenMiddleware(app, token)
    return app
