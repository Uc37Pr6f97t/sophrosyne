# -*- coding: utf-8 -*-
"""打印某天聚合事实 + 去重事件主题（生成日报前的取数快照）。"""
import json
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from summarize import aggregate

DB = "data/db/sophrosyne.db"
DAY = sys.argv[1] if len(sys.argv) > 1 else "2026-12-07"
tz = timezone(timedelta(hours=8))

f = aggregate.aggregate_range(DB, *aggregate.day_bounds_utc(DAY), group_by="subject")
print("=== 汇总 ===")
print("total_min=%.1f attention_min=%.1f events=%d" % (f.total_ms / 60000, f.attention_ms / 60000, f.event_count))
for g in f.groups:
    print("  %-24s %6.1f min  %d 次" % (g["key"], g["total_ms"] / 60000, g["count"]))
print("hours:", [(i, round(ms / 60000, 1)) for i, ms in enumerate(f.by_hour_ms) if ms > 0])

print("=== 事件主题 ===")
con = sqlite3.connect(DB)
seen = set()
for ts, name, title, dur, mj in con.execute(
    "SELECT ts,subject_name,subject_title,duration_ms,meta_json FROM events ORDER BY ts"
):
    m = json.loads(mj) if mj else {}
    if (name, title) in seen:
        continue
    seen.add((name, title))
    lt = datetime.fromisoformat(ts).astimezone(tz).strftime("%H:%M")
    print(f"{lt} | {name} | {(title or '')[:30]} | {dur/1000:.0f}s | {(m.get('description') or '')[:60]}")
con.close()
