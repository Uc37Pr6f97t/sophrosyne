"""扩展 ↔ 服务 的消息协议（JSON over WebSocket）。

消息类型：
  hello      扩展连接后首帧：上报浏览器身份
  event      一条浏览事件（含 attention 时长）
  heartbeat  心跳（维持连接、供服务判断扩展在线）

协议版本 v1。字段变更 = 协议演进，需同步 extension/ 与变更记忆。
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, TypeAdapter, field_validator

from core.events import Event

PROTOCOL_VERSION = 1
SOURCE_BROWSER_EXT = "browser-ext"


class HelloMsg(BaseModel):
    type: Literal["hello"]
    browser: str = "unknown"
    ext_version: str = ""
    v: int = PROTOCOL_VERSION


class HeartbeatMsg(BaseModel):
    type: Literal["heartbeat"]


class EventMsg(BaseModel):
    type: Literal["event"]
    event_id: str
    ts: datetime
    url: str
    title: str = ""
    transition: int = 0
    duration_ms: int
    duration_kind: Literal["attention", "page_open"] = "attention"
    profile: str = ""

    @field_validator("ts", mode="before")
    @classmethod
    def _parse_ts(cls, v):
        # 接受 ISO8601 字符串，或 epoch 毫秒整数
        if isinstance(v, (int, float)):
            return datetime.fromtimestamp(v / 1000, tz=timezone.utc)
        return v


AnyMsg = HelloMsg | EventMsg | HeartbeatMsg
_ADAPTER: TypeAdapter = TypeAdapter(AnyMsg)


def parse_message(raw: str | bytes) -> AnyMsg:
    return _ADAPTER.validate_json(raw)


def to_event(msg: EventMsg, browser: str) -> Event:
    """协议消息 → 内部 Event 契约。"""
    domain = (urlsplit(msg.url).hostname or "").lower()
    profile = f"{browser}:{msg.profile}" if msg.profile else browser
    return Event(
        source=SOURCE_BROWSER_EXT,
        ts=msg.ts,
        url=msg.url,
        domain=domain,
        title=msg.title,
        duration_ms=msg.duration_ms,
        transition=msg.transition,
        profile=profile,
        visit_id=None,
        event_id=msg.event_id,
        duration_kind=msg.duration_kind,
    )
