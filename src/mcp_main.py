"""MCP 服务入口（streamable-http, localhost）。

运行：python src/mcp_main.py
"""
from __future__ import annotations

import logging

import uvicorn

from config import CollectorConfig
from summarize.mcp_server import build_app


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = CollectorConfig()
    app = build_app(str(cfg.db_path), host=cfg.mcp_host, token=cfg.mcp_token)
    logging.info(
        "MCP server: http://%s:%d/mcp （token %s）",
        cfg.mcp_host, cfg.mcp_port, "on" if cfg.mcp_token else "off",
    )
    uvicorn.run(app, host=cfg.mcp_host, port=cfg.mcp_port, log_level="info")


if __name__ == "__main__":
    main()
