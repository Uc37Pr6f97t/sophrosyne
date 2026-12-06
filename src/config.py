"""数据化配置：改配置不改代码。"""
from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, Field


class CollectorConfig(BaseModel):
    # 采集周期（秒）。Chrome 写入有延迟，<15s 无收益
    interval_s: int = Field(30, ge=5)
    # 双缓冲容量（条）
    buffer_capacity: int = Field(512, ge=16)
    # 启用的浏览器
    browsers: list[str] = Field(default_factory=lambda: ["chrome", "edge"])
    # 排除的内部页面 scheme
    exclude_schemes: tuple[str, ...] = (
        "chrome",
        "edge",
        "about",
        "devtools",
        "chrome-extension",
        "file",
    )
    # 排除 localhost / 127.0.0.1 / 内网（开发场景污染）
    exclude_localhost: bool = True
    # 我们的库路径
    db_path: Path = Path("data/sophrosyne.db")
