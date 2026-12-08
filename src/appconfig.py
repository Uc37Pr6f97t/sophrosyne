"""配置加载（唯一入口）：从 JSON 读取 → 强类型校验。

接口隔离（ISP）：
- 每个进程只加载/校验**自己用到的那几段**配置，避免因无关段写错而起不来：
  · load_ws_runtime()    → server.py（接入服务）：server.ws + storage + extension
  · load_mcp_runtime()   → mcp_service.py（MCP 取出）：server.mcp + storage + report
  · load_tray_runtime()  → main.py（托盘/守护）：tray + storage
  · load_panel_runtime() → panel_service.py（前台面板）：panel + llm + storage + report
  · load_config()        → 完整 AppConfig（仅工具/测试用）
- 默认值统一来自 config/config.example.json（单一来源），用户 config.json 与之深合并。
- 新增参数：example.json + 对应模型加字段；用到它的 loader 多取一处；业务逻辑不动。
- **本文件是配置的唯一入口**：功能模块只从这里取配置模型（如 `PanelCfg`/`LlmCfg`），不得自行读 config.json。
"""
from __future__ import annotations

import json
import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, field_validator

DEFAULT_PATH = "config/config.json"


# ── 配置模型（纯 schema）──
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
    # 每日起点（0–23，默认 0=自然日）。设 8 则"某天"= 当地 08:00→次日 08:00，夜班凌晨归前一天。
    day_start_hour: int = Field(0, ge=0, le=23)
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


class LoggingCfg(BaseModel):
    # 阈值语义：设为 INFO 则 INFO 及以上都输出；非法值启动即报错（fail-fast）
    level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    count: int = 5          # 每模块轮转份数（module.log_1..N，写满循环覆盖最老）
    max_bytes: int = 5_242_880  # 每份日志大小上限（字节，默认 5MB）

    @field_validator("level", mode="before")
    @classmethod
    def _upper(cls, v):
        return v.upper() if isinstance(v, str) else v


class PanelCfg(BaseModel):
    """前台面板（只读，独立子进程）。安全逻辑（Host 白名单等）在 `panel/security.py`。"""

    host: str = "127.0.0.1"
    port: int = 8767
    extra_hosts: list[str] = Field(default_factory=list)  # 额外允许的 Host（如 Tailscale Serve 的 tailnet 域名）
    token: str = ""  # 先按空：安全靠 Host 白名单 + CSRF 头 + 只绑 127.0.0.1
    csrf_header: str = "X-Sophrosyne-CSRF"
    cache_ttl_s: float = 30.0  # 取数缓存 TTL（<=0 关闭）
    default_range_days: int = 30
    calendar_days: int = 90
    top_n: int = 10

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"


class DataPolicy(BaseModel):
    """LLM 外发闸门策略：哪些采集挡位的内容允许外发、单次上限多少字符。"""

    allow_levels: list[Literal["L0", "L1", "L2"]] = Field(default_factory=lambda: ["L1"])
    max_chars: int = 3000


class LlmCfg(BaseModel):
    """LLM 能力层（加工层底座）。默认 `provider: none`——不启用即无 LLM。"""

    provider: Literal["none", "openai-compatible"] = "none"
    base_url: str = ""
    model: str = ""
    api_key_env: str = "SOPHROSYNE_LLM_KEY"  # 只存**环境变量名**，绝不存密钥本身
    timeout_s: float = 30.0
    max_tokens: int = 1024
    temperature: float = 0.0
    daily_token_budget: int = 200_000
    cache: bool = True
    data_policy: DataPolicy = Field(default_factory=DataPolicy)

    @property
    def enabled(self) -> bool:
        return self.provider != "none" and bool(self.base_url) and bool(self.model)

    def api_key(self) -> str:
        """按 `api_key_env` 从环境读密钥；未设置返回空串（本地 Ollama 可无密钥）。"""
        return os.environ.get(self.api_key_env, "")


class AppConfig(BaseModel):
    server: ServerCfg = Field(default_factory=ServerCfg)
    storage: StorageCfg = Field(default_factory=StorageCfg)
    report: ReportCfg = Field(default_factory=ReportCfg)
    tray: TrayCfg = Field(default_factory=TrayCfg)
    extension: ExtensionCfg = Field(default_factory=ExtensionCfg)
    logging: LoggingCfg = Field(default_factory=LoggingCfg)
    panel: PanelCfg = Field(default_factory=PanelCfg)
    llm: LlmCfg = Field(default_factory=LlmCfg)


# ── 进程各自的窄配置（ISP：只拿自己那段）──
@dataclass
class WsRuntime:
    ws: WsCfg
    storage: StorageCfg
    extension: ExtensionCfg
    logging: LoggingCfg


@dataclass
class McpRuntime:
    mcp: McpCfg
    storage: StorageCfg
    report: ReportCfg
    logging: LoggingCfg


@dataclass
class TrayRuntime:
    tray: TrayCfg
    storage: StorageCfg
    logging: LoggingCfg


@dataclass
class PanelRuntime:
    panel: PanelCfg
    llm: LlmCfg
    storage: StorageCfg
    report: ReportCfg
    logging: LoggingCfg


# ── 加载实现 ──
def _resolve(path: str | os.PathLike | None) -> Path:
    p = Path(path or os.environ.get("SOPHROSYNE_CONFIG") or DEFAULT_PATH)
    example = p.parent / "config.example.json"
    if not p.exists() and example.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(example, p)
    if not p.exists():
        raise FileNotFoundError(f"配置文件不存在：{p}（请参考 {example}）")
    return p


def _deep_merge(base: dict, override: dict) -> dict:
    out = dict(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            out[k] = _deep_merge(base[k], v)
        else:
            out[k] = v
    return out


def _merged_dict(path: str | os.PathLike | None) -> dict:
    p = _resolve(path)
    example = p.parent / "config.example.json"
    defaults = json.loads(example.read_text(encoding="utf-8")) if example.exists() else {}
    user = json.loads(p.read_text(encoding="utf-8"))
    return _deep_merge(defaults, user)


def load_ws_runtime(path=None) -> WsRuntime:
    """main.py：只校验 server.ws + storage + extension。"""
    d = _merged_dict(path)
    return WsRuntime(
        ws=WsCfg(**(d.get("server", {}).get("ws", {}))),
        storage=StorageCfg(**d.get("storage", {})),
        extension=ExtensionCfg(**d.get("extension", {})),
        logging=LoggingCfg(**d.get("logging", {})),
    )


def load_mcp_runtime(path=None) -> McpRuntime:
    """mcp_service.py：只校验 server.mcp + storage + report。"""
    d = _merged_dict(path)
    return McpRuntime(
        mcp=McpCfg(**(d.get("server", {}).get("mcp", {}))),
        storage=StorageCfg(**d.get("storage", {})),
        report=ReportCfg(**d.get("report", {})),
        logging=LoggingCfg(**d.get("logging", {})),
    )


def load_tray_runtime(path=None) -> TrayRuntime:
    """main.py（托盘/守护）：只校验 tray + storage。"""
    d = _merged_dict(path)
    return TrayRuntime(
        tray=TrayCfg(**d.get("tray", {})),
        storage=StorageCfg(**d.get("storage", {})),
        logging=LoggingCfg(**d.get("logging", {})),
    )


def load_panel_runtime(path=None) -> PanelRuntime:
    """panel_service.py（前台面板）：只校验 panel + llm + storage + report + logging。"""
    d = _merged_dict(path)
    return PanelRuntime(
        panel=PanelCfg(**d.get("panel", {})),
        llm=LlmCfg(**d.get("llm", {})),
        storage=StorageCfg(**d.get("storage", {})),
        report=ReportCfg(**d.get("report", {})),
        logging=LoggingCfg(**d.get("logging", {})),
    )


def load_config(path=None) -> AppConfig:
    """完整配置（仅工具/测试用）。"""
    return AppConfig(**_merged_dict(path))
