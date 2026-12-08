"""面板安全中间件（纯 ASGI）。

三道防护（P1 只读，但写防护现在就位，避免以后改架构）：
1. **Host 白名单** —— 防 DNS rebinding（任何网页都能 fetch 127.0.0.1，必须校验 Host）。
2. **CSRF 头** —— 非安全方法必须带自定义头（跨站"简单请求"带不上自定义头）。
3. **可选 token** —— `panel.token` 非空时要求 `?token=` 或 `X-Sophrosyne-Token`（先按空处理）。

不做 CORS（不返回 `Access-Control-Allow-Origin`）。
"""
from __future__ import annotations

import json
from urllib.parse import parse_qs

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def allowed_hosts(cfg) -> set[str]:
    """按配置生成 Host 头白名单（防 DNS rebinding）：主机名与 主机名:端口 两种形式。"""
    hosts = {cfg.host, "127.0.0.1", "localhost", "[::1]"}
    out: set[str] = set()
    for h in hosts:
        out.add(h.lower())
        out.add(f"{h.lower()}:{cfg.port}")
    return out


class SecurityMiddleware:
    def __init__(self, app, *, allowed_hosts: set[str], csrf_header: str, token: str = "") -> None:
        self._app = app
        self._allowed = {h.lower() for h in allowed_hosts}
        self._csrf_name = csrf_header
        self._csrf = csrf_header.lower()
        self._token = token or ""

    async def __call__(self, scope, receive, send) -> None:
        if scope.get("type") != "http":
            await self._app(scope, receive, send)
            return
        headers = {k.decode().lower(): v.decode() for k, v in (scope.get("headers") or [])}
        if headers.get("host", "").lower() not in self._allowed:
            await self._deny(send, 403, "forbidden host")
            return
        if scope.get("method", "GET").upper() not in SAFE_METHODS:
            if not headers.get(self._csrf):
                await self._deny(send, 403, f"missing {self._csrf_name} header")
                return
        if self._token:
            qs = parse_qs(scope.get("query_string", b"").decode("utf-8", "ignore"))
            supplied = (qs.get("token") or [""])[0] or headers.get("x-sophrosyne-token", "")
            if supplied != self._token:
                await self._deny(send, 401, "bad token")
                return
        await self._app(scope, receive, send)

    @staticmethod
    async def _deny(send, status: int, reason: str) -> None:
        body = json.dumps({"error": reason}, ensure_ascii=False).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": status,
                "headers": [
                    (b"content-type", b"application/json; charset=utf-8"),
                    (b"content-length", str(len(body)).encode()),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})
