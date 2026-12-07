"""职责：原始行 → 规范化事件。零 I/O，纯函数，可独立单测。

不变量（spike 实测结论，2026-12-07）：
- visit_duration 单位是微秒，转毫秒入库；
- 同秒多帧 visit（一次导航拆主 frame + 子 frame）：按 visit_time 聚合，
  取 duration 最大的代表行（主 frame 有真实时长，子 frame≈0）；
- 内部页面（chrome:// 等）整体排除；
- transition 原始值透传（解码留给下游分类层）。
"""
from __future__ import annotations

from datetime import datetime, timezone
from urllib.parse import urlsplit

from core.events import Event

_WEBKIT_TO_UNIX_S = 11644473600  # 冻结区常数，spike 实测确认


def _is_private_host(host: str) -> bool:
    """判断内网/本机主机名（RFC1918 + loopback）。172 段仅 16~31 才是私网。"""
    if host in ("localhost", "127.0.0.1", "::1"):
        return True
    if host.startswith("192.168.") or host.startswith("10."):
        return True
    if host.startswith("172."):
        parts = host.split(".")
        if len(parts) >= 2 and parts[1].isdigit() and 16 <= int(parts[1]) <= 31:
            return True
    return False


def _is_internal(
    url: str, exclude_schemes: tuple[str, ...], exclude_localhost: bool = True
) -> bool:
    try:
        scheme = urlsplit(url).scheme.lower()
    except ValueError:
        return True
    if scheme in exclude_schemes:
        return True
    if scheme in ("http", "https") and exclude_localhost:
        host = (urlsplit(url).hostname or "").lower()
        if _is_private_host(host):
            return True
    return False


def rows_to_events(
    rows: list,
    *,
    browser: str,
    profile: str,
    exclude_schemes: tuple[str, ...] = (),
    exclude_localhost: bool = True,
) -> list[Event]:
    """RawVisit 列表 → Event 列表（过滤 + 同秒聚合 + 单位换算）。"""
    schemes = exclude_schemes
    # 同秒多帧聚合：visit_time 相同的行取一条代表（duration 最大者）
    groups: dict[int, list] = {}
    for r in rows:
        groups.setdefault(r.visit_time_us, []).append(r)
    events: list[Event] = []
    for _ts_us, group in groups.items():
        rep = max(group, key=lambda r: r.duration_us)  # 主 frame：真实时长
        if _is_internal(rep.url, schemes, exclude_localhost):
            continue
        ts = datetime.fromtimestamp(
            rep.visit_time_us / 1_000_000 - _WEBKIT_TO_UNIX_S, tz=timezone.utc
        )
        events.append(
            Event(
                source="browser",
                ts=ts,
                url=rep.url,
                domain=(urlsplit(rep.url).hostname or "").lower(),
                title=rep.title,
                duration_ms=round(rep.duration_us / 1000),
                transition=rep.transition,
                profile=f"{browser}:{profile}",
                visit_id=rep.visit_id,
            )
        )
    return events
