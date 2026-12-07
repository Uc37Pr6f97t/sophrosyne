# -*- coding: utf-8 -*-
"""打印当前连接配置（来自 config/config.json），供操作者填入扩展弹窗 / MCP 客户端。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from appconfig import load_config

cfg = load_config()

print("=== 扩展弹窗「连接配置」填入 ===")
print(f"  host : {cfg.server.ws.host}")
print(f"  port : {cfg.server.ws.port}")
print(f"  token: {cfg.server.ws.token}")
print("\n=== MCP 客户端配置 ===")
print(f"  url  : http://{cfg.server.mcp.host}:{cfg.server.mcp.port}/mcp")
print(f"  auth : Authorization: Bearer {cfg.server.mcp.token}")
