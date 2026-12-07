"""数据化配置：**唯一配置源**（pydantic-settings）。

来源优先级：环境变量(SOPHROSYNE_*) / .env / 默认值。
分组：paths · buffer · retention · ws · mcp · report · tray · ext(下发给扩展的策略/上限)。
业务参数应改这里或环境变量，代码里不再写死字面量。
"""
from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="SOPHROSYNE_", env_file=".env", extra="ignore"
    )

    # ── 路径 ──
    data_dir: Path = Path("data")
    db_path: Path = Path("data/db/sophrosyne.db")
    archive_dir: Path = Path("data/db/archive")
    logs_dir: Path = Path("data/logs")
    reports_dir: Path = Path("data/reports")

    # ── 双缓冲 / 落库 ──
    buffer_capacity: int = 512
    flush_interval_s: float = 2.0

    # ── 保留策略 ──
    retention_days: int = 60

    # ── WS 接入端（生产者：浏览器扩展）──
    ws_host: str = "127.0.0.1"
    ws_port: int = 8765
    ws_token: str = "dev-token"

    # ── MCP 取出端（消费者：智能体）──
    mcp_host: str = "127.0.0.1"
    mcp_port: int = 8766
    mcp_token: str = "dev-token"

    # ── 报告 ──
    tz_offset_hours: int = 8          # 切日/小时桶的时区（东八区，无 DST）
    aggregate_top_n: int = 50
    template_top_n: int = 10

    # ── 托盘 ──
    lock_port: int = 8799
    supervisor_interval_s: int = 5
    purge_interval_h: int = 24

    # ── 下发给扩展的策略/上限（不含 enabled/level/denylist 等用户偏好）──
    ext_min_segment_ms: int = 1000
    ext_partial_flush_ms: int = 60000
    ext_heartbeat_min: float = 0.5
    ext_idle_s: int = 60
    ext_max_desc: int = 400
    ext_max_headings: int = 10
    ext_max_text: int = 3000
    ext_max_sel: int = 400

    def ext_policy(self) -> dict:
        """hello ack 下发给扩展的策略/上限。"""
        return {
            "min_segment_ms": self.ext_min_segment_ms,
            "partial_flush_ms": self.ext_partial_flush_ms,
            "heartbeat_min": self.ext_heartbeat_min,
            "idle_s": self.ext_idle_s,
            "max_desc": self.ext_max_desc,
            "max_headings": self.ext_max_headings,
            "max_text": self.ext_max_text,
            "max_sel": self.ext_max_sel,
        }


# 兼容旧名（少量旧引用）
CollectorConfig = Settings
# 进程内单例（只读一次环境/文件）
settings = Settings()
