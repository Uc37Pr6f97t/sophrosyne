"""配置加载（唯一入口）：从 JSON 文件读取并校验为强类型对象。

- 运营修改 `config/config.json`（不入库；首次缺失时从 `config.example.json` 复制生成）；
- 代码不再读全局/环境，而是由 composition root（main/mcp_main/tray_app）加载后**注入**给组件；
- 新增参数：在 JSON 与对应模型加字段 → 组装处多传一处，业务逻辑不动（OCP）。
"""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

from pydantic import BaseModel, Field


class WsCfg(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8765
    token: str = "dev-token"


class McpCfg(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8766
    token: str = "dev-token"


class ServerCfg(BaseModel):
    ws: WsCfg = Field(default_factory=WsCfg)
    mcp: McpCfg = Field(default_factory=McpCfg)


class StorageCfg(BaseModel):
    db_path: str = "data/db/sophrosyne.db"
    archive_dir: str = "data/db/archive"
    logs_dir: str = "data/logs"
    reports_dir: str = "data/reports"
    buffer_capacity: int = 512
    flush_interval_s: float = 2.0
    retention_days: int = 60


class ReportCfg(BaseModel):
    tz_offset_hours: int = 8
    aggregate_top_n: int = 50
    template_top_n: int = 10


class TrayCfg(BaseModel):
    lock_port: int = 8799
    supervisor_interval_s: int = 5
    purge_interval_h: int = 24


class ExtensionCfg(BaseModel):
    min_segment_ms: int = 1000
    partial_flush_ms: int = 60000
    heartbeat_min: float = 0.5
    idle_s: int = 60
    max_desc: int = 400
    max_headings: int = 10
    max_text: int = 3000
    max_sel: int = 400

    def policy(self) -> dict:
        """hello ack 下发给扩展的策略/上限（不含用户偏好）。"""
        return {
            "min_segment_ms": self.min_segment_ms,
            "partial_flush_ms": self.partial_flush_ms,
            "heartbeat_min": self.heartbeat_min,
            "idle_s": self.idle_s,
            "max_desc": self.max_desc,
            "max_headings": self.max_headings,
            "max_text": self.max_text,
            "max_sel": self.max_sel,
        }


class AppConfig(BaseModel):
    server: ServerCfg = Field(default_factory=ServerCfg)
    storage: StorageCfg = Field(default_factory=StorageCfg)
    report: ReportCfg = Field(default_factory=ReportCfg)
    tray: TrayCfg = Field(default_factory=TrayCfg)
    extension: ExtensionCfg = Field(default_factory=ExtensionCfg)


DEFAULT_PATH = "config/config.json"


def load_config(path: str | os.PathLike | None = None) -> AppConfig:
    """读取并校验配置。路径优先级：显式参数 > 环境变量 SOPHROSYNE_CONFIG > config/config.json。"""
    p = Path(path or os.environ.get("SOPHROSYNE_CONFIG") or DEFAULT_PATH)
    example = p.parent / "config.example.json"
    if not p.exists() and example.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(example, p)
    if not p.exists():
        raise FileNotFoundError(f"配置文件不存在：{p}（请参考 {example}）")
    data = json.loads(p.read_text(encoding="utf-8"))
    return AppConfig(**data)
