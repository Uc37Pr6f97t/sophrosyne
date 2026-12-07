# -*- coding: utf-8 -*-
"""开发用：以 token 关闭方式启动 MCP server（仅本地联调，勿用于生产）。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import uvicorn

from appconfig import load_config
from summarize.mcp_server import build_app

if __name__ == "__main__":
    cfg = load_config()
    cfg.server.mcp.token = ""  # dev: 关闭 token
    uvicorn.run(build_app(cfg), host=cfg.server.mcp.host, port=cfg.server.mcp.port, log_level="warning")
