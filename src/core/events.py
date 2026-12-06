"""事件契约：采集器与 writer 之间的唯一数据结构。

两个采集器（browser / window）产出统一 schema，writer 只认这个。
schema 变更属冻结区，需先更新 docs/目录规则.md。
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Event:
    """规范化事件。所有时间均为 UTC。

    Attributes:
        source: "browser" | "window"（预留）
        ts: 事件时间
        url: 原始 URL（window 源为空）
        domain: 主机名
        title: 页面标题
        duration_ms: 停留时长（window 源为会话时长）
        transition: 原始 transition 值（window 源为 0）
        profile: 浏览器 profile 名（window 源为空）
        visit_id: 源记录 id，用于幂等去重（window 源为空）
    """

    source: str
    ts: datetime
    url: str
    domain: str
    title: str
    duration_ms: int
    transition: int
    profile: str
    visit_id: int
