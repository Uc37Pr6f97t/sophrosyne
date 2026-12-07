"""生产者 ↔ 服务 的消息协议 v2（通用事件信封，JSON over WebSocket）。

一套信封、多源共用：
  hello    : {type, source, ext_version, v}
  event    : {type, source, event_id, ts, duration_ms, duration_kind,
              subject:{type,name,title}, meta:{...}, profile}
  heartbeat: {type}

source 例：'browser-ext'（subject.type='web'，meta.url/transition）；
将来 'window-agent'（subject.type='app'，meta.window_title...）。接收端只认信封。
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field, TypeAdapter, field_validator

from core.events import Event

PROTOCOL_VERSION = 2


class Subject(BaseModel):
    type: str = ""     # web | app | doc | terminal ...
    name: str = ""     # 域名 / 进程名 / 文档名
    title: str = ""    # 页面标题 / 窗口标题


class HelloMsg(BaseModel):
    type: Literal["hello"]
    source: str = "unknown"
    ext_version: str = ""
    v: int = PROTOCOL_VERSION


class HeartbeatMsg(BaseModel):
    type: Literal["heartbeat"]


class EventMsg(BaseModel):
    type: Literal["event"]
    source: str
    event_id: str
    ts: datetime
    duration_ms: int = 0
    duration_kind: str = "attention"
    subject: Subject = Field(default_factory=Subject)
    meta: dict[str, Any] = Field(default_factory=dict)
    profile: str = ""

    @field_validator("ts", mode="before")
    @classmethod
    def _parse_ts(cls, v):
        if isinstance(v, (int, float)):
            return datetime.fromtimestamp(v / 1000, tz=timezone.utc)
        return v


AnyMsg = HelloMsg | EventMsg | HeartbeatMsg
_ADAPTER: TypeAdapter = TypeAdapter(AnyMsg)


def parse_message(raw: str | bytes) -> AnyMsg:
    return _ADAPTER.validate_json(raw)


def to_event(msg: EventMsg) -> Event:
    """协议消息 → 内部通用 Event 契约。"""
    return Event(
        source=msg.source,
        event_id=msg.event_id,
        ts=msg.ts,
        duration_ms=msg.duration_ms,
        duration_kind=msg.duration_kind,
        subject_type=msg.subject.type,
        subject_name=msg.subject.name,
        subject_title=msg.subject.title,
        meta=msg.meta,
        profile=msg.profile,
    )
