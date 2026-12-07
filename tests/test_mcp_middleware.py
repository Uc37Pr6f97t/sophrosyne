# -*- coding: utf-8 -*-
"""MCP Bearer token 中间件单测（不需要真起 server）。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import asyncio

from summarize.mcp_server import _BearerTokenMiddleware


def _run(headers: dict) -> list:
    sent = []
    called = {"app": False}

    async def app(scope, receive, send):
        called["app"] = True

    async def receive():
        return {"type": "http.request"}

    async def send(msg):
        sent.append(msg)

    scope = {"type": "http",
             "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()]}
    mw = _BearerTokenMiddleware(app, "secret")
    asyncio.run(mw(scope, receive, send))
    sent.append(("app_called", called["app"]))
    return sent


def test_reject_without_token():
    sent = _run({})
    assert any(isinstance(m, dict) and m.get("status") == 401 for m in sent)
    assert ("app_called", False) in sent  # 未放行


def test_reject_wrong_token():
    sent = _run({"authorization": "Bearer wrong"})
    assert any(isinstance(m, dict) and m.get("status") == 401 for m in sent)


def test_allow_correct_token():
    sent = _run({"authorization": "Bearer secret"})
    assert ("app_called", True) in sent  # 放行


if __name__ == "__main__":
    import traceback

    fns = [(k, v) for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = 0
    for name, fn in fns:
        try:
            fn(); print(f"PASS {name}")
        except AssertionError:
            failed += 1; print(f"FAIL {name}"); traceback.print_exc()
    raise SystemExit(1 if failed else 0)
