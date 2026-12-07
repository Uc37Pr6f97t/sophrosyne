# -*- coding: utf-8 -*-
import sqlite3
import json
from datetime import datetime, timedelta, timezone

from summarize import aggregate

DB = "data/db/sophrosyne.db"
f = aggregate.aggregate_range(DB, *aggregate.day_bounds_utc("2026-12-07"), group_by="subject")
print("=== 姹囨€?===")
print("total_min=%.1f attention_min=%.1f events=%d" % (f.total_ms/60000, f.attention_ms/60000, f.event_count))
for g in f.groups:
    print("  %-24s %6.1f min  %d 娆? % (g["key"], g["total_ms"]/60000, g["count"]))
print("hours:", [(i, round(ms/60000,1)) for i, ms in enumerate(f.by_hour_ms) if ms > 0])

print("=== 浜嬩欢涓婚锛堝幓閲?URL锛?==")
con = sqlite3.connect(DB)
seen = set()
tz = timezone(timedelta(hours=8))
for ts, name, title, dur, mj in con.execute(
    "SELECT ts, subject_name, subject_title, duration_ms, meta_json FROM events ORDER BY ts"
):
    m = json.loads(mj) if mj else {}
    url = m.get("url", "")
    key = (name, title)
    if key in seen:
        continue
    seen.add(key)
    lt = datetime.fromisoformat(ts).astimezone(tz).strftime("%H:%M")
    desc = (m.get("description") or "")[:60]
    print(f"{lt} | {name} | {title[:30]} | {dur/1000:.0f}s | {desc}")
con.close()
