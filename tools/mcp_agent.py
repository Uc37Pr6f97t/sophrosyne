# -*- coding: utf-8 -*-
"""以 MCP 客户端（agent）身份访问本地 Sophrosyne MCP 服务（Bearer token）。

用法：
  python tools/mcp_agent.py fetch <day>            # 取事实(按subject/小时)+明细，打印 JSON
  python tools/mcp_agent.py put <day> <md_file>    # 回写日报 + 导出 md 并打印
"""
import asyncio
import json
import os
import sys

import httpx2
from mcp.client import ClientSession
from mcp.client.streamable_http import streamable_http_client

URL = "http://127.0.0.1:8766/mcp"
TOKEN = os.environ.get("SOPHROSYNE_MCP_TOKEN") or "dev-token"


def _bounds(day: str):
    from datetime import date, datetime, time, timedelta, timezone

    tz = timezone(timedelta(hours=8))
    d = date.fromisoformat(day)
    start = datetime.combine(d, time.min, tzinfo=tz).astimezone(timezone.utc)
    end = (datetime.combine(d, time.min, tzinfo=tz) + timedelta(days=1)).astimezone(timezone.utc)
    return start.isoformat(), end.isoformat()


async def _with_session(fn):
    async with httpx2.AsyncClient(headers={"Authorization": f"Bearer {TOKEN}"}) as hc:
        async with streamable_http_client(URL, http_client=hc) as (read, write):
            async with ClientSession(read, write) as s:
                await s.initialize()
                return await fn(s)


def _text(result):
    try:
        return result.content[0].text
    except Exception:
        return str(result)


async def cmd_fetch(day: str) -> None:
    ts_from, ts_to = _bounds(day)

    async def fn(s):
        by_subject = await s.call_tool("aggregate", {"ts_from": ts_from, "ts_to": ts_to, "group_by": "subject"})
        by_hour = await s.call_tool("aggregate", {"ts_from": ts_from, "ts_to": ts_to, "group_by": "hour"})
        events = await s.call_tool("query_events", {"ts_from": ts_from, "ts_to": ts_to, "limit": 200})
        return by_subject, by_hour, events

    bj, bh, ev = await _with_session(fn)
    print("=== aggregate by subject ===")
    print(_text(bj))
    print("=== aggregate by hour ===")
    print(_text(bh))
    print("=== events (%d) ===" % len(json.loads(_text(ev)) if _text(ev).startswith("[") else []))
    print(_text(ev))


async def cmd_put(day: str, md_file: str) -> None:
    narrative = open(md_file, encoding="utf-8").read()

    async def fn(s):
        r = await s.call_tool("put_report", {"day": day, "narrative": narrative, "origin": "agent"})
        g = await s.call_tool("get_report", {"day": day})
        return r, g

    r, g = await _with_session(fn)
    print("put_report:", _text(r))
    rep = json.loads(_text(g))
    print("saved status:", rep.get("status"), "origin:", rep.get("origin"))
    print("\n===== 日报正文 =====\n")
    print(rep.get("narrative"))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "fetch":
        asyncio.run(cmd_fetch(sys.argv[2]))
    elif cmd == "put":
        asyncio.run(cmd_put(sys.argv[2], sys.argv[3]))
    else:
        print(__doc__)
