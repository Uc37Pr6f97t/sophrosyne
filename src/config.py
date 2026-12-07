"""数据化配置：改配置不改代码。"""
from __future__ import annotations

import os
from pathlib import Path

from pydantic import BaseModel, Field


class CollectorConfig(BaseModel):
    # ── 双缓冲 / 落库 ──
    buffer_capacity: int = Field(512, ge=16)
    flush_interval_s: float = Field(2.0, gt=0)
    db_path: Path = Path("data/db/sophrosyne.db")

    # ── 保留策略 ──
    retention_days: int = 60  # 原始事件保留天数；过期归档后删除

    # ── 扩展接收端（localhost WebSocket + token）──
    ws_host: str = "127.0.0.1"
    ws_port: int = 8765
    # token 从环境变量读取；默认给开发值，部署时必须覆盖
    ws_token: str = Field(
        default_factory=lambda: os.environ.get("SOPHROSYNE_WS_TOKEN", "dev-token")
    )

    # ── MCP 取出接口（streamable-http，localhost）──
    mcp_host: str = "127.0.0.1"
    mcp_port: int = 8766
    mcp_token: str = Field(
        default_factory=lambda: os.environ.get("SOPHROSYNE_MCP_TOKEN", "dev-token")
    )
