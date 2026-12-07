# -*- coding: utf-8 -*-
"""打印当前连接配置，供操作者填入扩展弹窗 / MCP 客户端。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from config import settings

print("=== 扩展弹窗「连接配置」填入 ===")
print(f"  host : {settings.ws_host}")
print(f"  port : {settings.ws_port}")
print(f"  token: {settings.ws_token}")
print("\n=== MCP 客户端配置 ===")
print(f"  url  : http://{settings.mcp_host}:{settings.mcp_port}/mcp")
print(f"  auth : Authorization: Bearer {settings.mcp_token}")
