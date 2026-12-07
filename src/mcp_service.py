"""MCP 服务入口（streamable-http, localhost）。

运行：python src/mcp_service.py
"""
from __future__ import annotations

import logging

import uvicorn

from appconfig import load_mcp_runtime
from core.logging import setup_logging
from summarize.mcp_server import build_app


def main() -> None:
    rt = load_mcp_runtime()
    setup_logging("mcp", rt.storage.logs_dir, rt.logging)
    app = build_app(rt)
    logging.info(
        "MCP server: http://%s:%d/mcp （token %s）",
        rt.mcp.host, rt.mcp.port, "on" if rt.mcp.token else "off",
    )
    uvicorn.run(app, host=rt.mcp.host, port=rt.mcp.port, log_level="info", log_config=None)


if __name__ == "__main__":
    main()
