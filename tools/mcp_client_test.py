# -*- coding: utf-8 -*-
"""MCP 联调：连接本地 MCP server，列工具并调用 aggregate/list_days/get_report。

用法：python tools/mcp_client_test.py [http://127.0.0.1:8766/mcp] [token]
"""
import asyncio
import sys

from mcp.client import Client


async def main(url: str) -> None:
    async with Client(url) as c:
        tools = await c.list_tools()
        print("list_tools type:", type(tools).__name__)
        print("list_tools:", tools)
        for name in ("list_days", "aggregate", "get_report"):
            try:
                if name == "list_days":
                    res = await c.call_tool("list_days", {})
                elif name == "aggregate":
                    res = await c.call_tool("aggregate", {
                        "ts_from": "2026-12-06T16:00:00+00:00",
                        "ts_to": "2026-12-07T16:00:00+00:00",
                        "group_by": "subject",
                    })
                else:
                    res = await c.call_tool("get_report", {"day": "2026-12-07"})
                print(f"--- {name} ---")
                print(res)
            except Exception as e:
                print(f"--- {name} ERROR: {e}")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8766/mcp"))
