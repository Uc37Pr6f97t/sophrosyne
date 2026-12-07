# -*- coding: utf-8 -*-
"""dump events 表原样（调试用）。"""
import json
import sqlite3
from datetime import datetime, timedelta, timezone

DB = "data/db/sophrosyne.db"
tz = timezone(timedelta(hours=8))
con = sqlite3.connect(DB)

print("=== 表结构 events ===")
for r in con.execute("PRAGMA table_info(events)"):
    print(f"  {r[1]:<14} {r[2]}")

print("\n=== 原始记录 ===")
hdr = f"{'id':>3} | {'本地时间':<16} | {'主体':<20} | {'时长':>6} | {'kind':<9} | meta"
print(hdr)
for rid, ts, name, dur, kind, mj in con.execute(
    "SELECT id,ts,subject_name,duration_ms,duration_kind,meta_json FROM events ORDER BY id"
):
    lt = datetime.fromisoformat(ts).astimezone(tz).strftime("%m-%d %H:%M:%S")
    m = json.loads(mj) if mj else {}
    flags = "+".join([k for k in ("url", "description", "headings", "text") if m.get(k)]) or "-"
    print(f"{rid:>3} | {lt:<16} | {(name or '')[:20]:<20} | {dur/1000:>5.1f}s | {kind:<9} | {flags}")
con.close()
