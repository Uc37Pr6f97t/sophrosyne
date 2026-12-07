# -*- coding: utf-8 -*-
"""寮€鍙戠敤锛氫互 token 鍏抽棴鏂瑰紡鍚姩 MCP server锛堜粎鏈湴鑱旇皟鐢紝鍕跨敤浜庣敓浜э級銆?""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import uvicorn

from summarize.mcp_server import build_app

if __name__ == "__main__":
    uvicorn.run(build_app("data/db/sophrosyne.db", token=""), host="127.0.0.1", port=8766, log_level="warning")
