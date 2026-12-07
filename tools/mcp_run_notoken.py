# -*- coding: utf-8 -*-
"""开发用：以 token 关闭方式启动 MCP server（仅本地联调用，勿用于生产）。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import uvicorn

from summarize.mcp_server import build_app

if __name__ == "__main__":
    uvicorn.run(build_app("data/sophrosyne.db", token=""), host="127.0.0.1", port=8766, log_level="warning")
