"""MCP 服务骨架：把 service.py 的取数/存取接口暴露给智能体（MCP 客户端）。

说明：本模块只定义工具清单与处理函数，不依赖 mcp 包即可 import。
真正启动 MCP server 需安装 `mcp`（官方 SDK）；未安装时 build_server() 抛清晰错误。
transport 建议 streamable-http（localhost），鉴权同 WS token 环境变量。
"""
from __future__ import annotations

from summarize import service

# 工具签名（对外契约，见 CONTRACT §2.4）
TOOL_SPECS = [
    {"name": "query_events", "params": ["source?", "subject?", "ts_from?", "ts_to?", "limit?"],
     "desc": "查询原始事件"},
    {"name": "aggregate", "params": ["ts_from", "ts_to", "group_by?"],
     "desc": "确定性事实聚合（subject/subject_type/source/hour）"},
    {"name": "get_report", "params": ["day"], "desc": "取日报（含 facts_json）"},
    {"name": "list_days", "params": [], "desc": "列出有数据的日期"},
    {"name": "put_report", "params": ["day", "narrative", "origin?"], "desc": "agent 回写日报"},
]


def build_server(db_path: str):
    """构造 MCP server（需 mcp 包）。返回 server 或抛 RuntimeError。"""
    try:
        from mcp.server.fastmcp import FastMCP  # type: ignore
    except Exception as e:  # 未安装
        raise RuntimeError(
            "未安装 mcp SDK；先 `pip install mcp` 再启动 MCP server。"
        ) from e

    mcp = FastMCP("sophrosyne")

    @mcp.tool()
    def query_events(source: str = "", subject: str = "", ts_from: str = "",
                     ts_to: str = "", limit: int = 200) -> list:
        return service.query_events(db_path, source or None, subject or None,
                                    ts_from or None, ts_to or None, limit)

    @mcp.tool()
    def aggregate(ts_from: str, ts_to: str, group_by: str = "subject") -> dict:
        return service.aggregate_facts(db_path, ts_from, ts_to, group_by)

    @mcp.tool()
    def get_report(day: str) -> dict | None:
        return service.get_report(db_path, day)

    @mcp.tool()
    def list_days() -> list:
        return service.list_days(db_path)

    @mcp.tool()
    def put_report(day: str, narrative: str, origin: str = "agent") -> bool:
        return service.put_report(db_path, day, narrative, origin)

    return mcp
