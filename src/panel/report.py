"""日报生成编排（面板侧）：取数 → 组装 payload（含**确定性增量 delta**）→ 引擎出稿 → 回写 reports。

**职责边界**：本模块只做"取数 + 组装 + 调端口"，不产生叙事（叙事由 `ReportEngine` 产出），
也不算事实（事实来自 SQL 聚合）。LLM 不得自行编造增量数字——`delta` 由本模块按
`上一版 facts_json` vs `当前 facts` 算好再交给引擎。
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Callable

from .ports import DataSource, ReportEngine, ReportWriter

MAX_EVENTS = 60  # 送进 prompt 的事件条数上限（按停留时长取 Top + 首尾）
MAX_TITLE = 80
MAX_DESC = 120


def _local_hm(ts: str, tz_offset_hours: int) -> str:
    try:
        dt = datetime.fromisoformat(ts).astimezone(timezone(timedelta(hours=tz_offset_hours)))
        return dt.strftime("%H:%M")
    except (ValueError, TypeError):
        return ""


def _clip(text: str | None, limit: int) -> str:
    s = (text or "").strip()
    return s if len(s) <= limit else s[:limit] + "…"


def compact_events(rows: list[dict], tz_offset_hours: int) -> list[dict]:
    """把原始事件压成 prompt 友好的列表——**只保留 L1 字段**（域名/标题/描述），绝不带正文。"""
    items = []
    for r in rows:
        meta = r.get("meta") or {}
        dur = int(r.get("duration_ms") or 0)
        items.append(
            {
                "local_time": _local_hm(r.get("ts") or "", tz_offset_hours),
                "subject_name": r.get("subject_name") or "",
                "subject_title": _clip(r.get("subject_title"), MAX_TITLE),
                "description": _clip(meta.get("description"), MAX_DESC),  # L1；不含 text/selection
                "duration_min": round(dur / 60000, 1),
                "_ts": r.get("ts") or "",
            }
        )
    if len(items) <= MAX_EVENTS:
        picked = items
    else:
        by_dur = sorted(items, key=lambda x: -x["duration_min"])[: MAX_EVENTS - 10]
        head = items[:5]
        tail = items[-5:]
        seen, picked = set(), []
        for it in head + by_dur + tail:
            key = (it["_ts"], it["subject_name"], it["subject_title"])
            if key in seen:
                continue
            seen.add(key)
            picked.append(it)
    for it in picked:
        it.pop("_ts", None)
    return picked


def compute_delta(previous: dict | None, facts: dict) -> dict:
    """上一版报告 → 当前事实的**确定性**差异（LLM 只能引用，不得自算）。"""
    cur_total = int(facts.get("total_ms") or 0)
    cur_count = int(facts.get("event_count") or 0)
    cur_subjects = {g.get("key") for g in (facts.get("groups") or []) if g.get("key")}
    if not previous:
        return {"first_version": True, "total_ms": cur_total, "event_count": cur_count}
    try:
        prev = json.loads(previous.get("facts_json") or "{}")
    except (ValueError, TypeError):
        prev = {}
    prev_total = int(prev.get("total_ms") or 0)
    prev_count = int(prev.get("event_count") or 0)
    prev_subjects = {g.get("key") for g in (prev.get("groups") or []) if g.get("key")}
    return {
        "first_version": False,
        "prev_total_ms": prev_total,
        "total_ms": cur_total,
        "added_ms": max(0, cur_total - prev_total),
        "prev_event_count": prev_count,
        "event_count": cur_count,
        "added_events": max(0, cur_count - prev_count),
        "new_subjects": sorted(cur_subjects - prev_subjects)[:20],
        "previous_updated_at": previous.get("updated_at") or "",
    }


def build_payload(day: str, source: DataSource, tz_offset_hours: int) -> dict:
    ts_from, ts_to = source.day_bounds(day)
    facts = source.facts(ts_from, ts_to, "subject")
    rows = source.events(ts_from, ts_to, limit=1000)
    existing = source.report(day)
    return {
        "day": day,
        "facts": facts,
        "events": compact_events(rows, tz_offset_hours),
        "previous_narrative": (existing or {}).get("narrative") or "",
        "delta": compute_delta(existing, facts),
    }


def generate(
    day: str,
    source: DataSource,
    writer: ReportWriter,
    engine: ReportEngine,
    *,
    tz_offset_hours: int = 8,
    md_export: Callable[[str], str | None] | None = None,
) -> dict:
    """生成或**增量更新**某天日报。永不抛：失败以 `ok=False` + `action`/`reason` 返回。"""
    existing = source.report(day)
    if existing and existing.get("status") == "frozen":
        return {"ok": False, "action": "frozen", "reason": "报告已冻结，不可覆盖"}

    payload = build_payload(day, source, tz_offset_hours)
    draft = engine.draft(payload)
    if not (draft.narrative or "").strip():
        return {"ok": False, "action": "empty", "reason": "引擎未产出内容", "degraded": draft.degraded}

    written = writer.put_report(day, draft.narrative, draft.origin)
    if not written:
        return {"ok": False, "action": "refused", "reason": "写入被拒绝（可能已冻结）"}

    md_path = None
    if md_export is not None:
        try:
            md_path = md_export(day)  # 文件是可重建投影；失败不影响 DB
        except Exception:
            md_path = None

    return {
        "ok": True,
        "action": "updated" if existing else "created",
        "origin": draft.origin,
        "degraded": draft.degraded,
        "events_used": len(payload["events"]),
        "delta": payload["delta"],
        "md_path": md_path,
    }
