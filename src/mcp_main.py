"""MCP 服务入口（streamable-http, localhost）。

运行：python src/mcp_main.py
"""
from __future__ import annotations

import logging

import uvicorn

from appconfig import load_config
from summarize.mcp_server import build_app


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = load_config()
    app = build_app(cfg)
    logging.info(
        "MCP server: http://%s:%d/mcp （token %s）",
        cfg.server.mcp.host, cfg.server.mcp.port, "on" if cfg.server.mcp.token else "off",
    )
    uvicorn.run(app, host=cfg.server.mcp.host, port=cfg.server.mcp.port, log_level="info")


if __name__ == "__main__":
    main()
