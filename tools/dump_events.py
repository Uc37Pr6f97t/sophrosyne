# -*- coding: utf-8 -*-
import sqlite3
import json
from datetime import datetime, timedelta, timezone

DB = "data/db/sophrosyne.db"
tz = timezone(timedelta(hours=8))
con = sqlite3.connect(DB)

print("=== 琛ㄧ粨鏋?events ===")
for r in con.execute("PRAGMA table_info(events)"):
    print(f"  {r[1]:<14} {r[2]}")

print("\n=== 鍘熷璁板綍锛堝叡 %d 琛岋級===" % con.execute("SELECT COUNT(*) FROM events").fetchone()[0])
hdr = f"{'id':>3} | {'鏈湴鏃堕棿':<16} | {'src':<11} | {'涓讳綋':<18} | {'鏍囬':<26} | {'鏃堕暱':>6} | {'kind':<9} | meta"
print(hdr)
print("-" * len(hdr))
for rid, ts, src, name, title, dur, kind, mj in con.execute(
    "SELECT id,ts,source,subject_name,subject_title,duration_ms,duration_kind,meta_json FROM events ORDER BY id"
):
    lt = datetime.fromisoformat(ts).astimezone(tz).strftime("%m-%d %H:%M:%S")
    m = json.loads(mj) if mj else {}
    flags = []
    if m.get("url"): flags.append("url")
    if m.get("description"): flags.append("desc")
    if m.get("headings"): flags.append("heads")
    if m.get("text"): flags.append("text")
    metas = "+".join(flags) or "-"
    print(f"{rid:>3} | {lt:<16} | {src:<11} | {(name or '')[:18]:<18} | {(title or '')[:26]:<26} | {dur/1000:>5.1f}s | {kind:<9} | {metas}")

print("\n=== 涓€鏉″畬鏁?meta_json 绀轰緥锛坕d=鏈€鍚庝竴鏉★級===")
last = con.execute("SELECT meta_json FROM events ORDER BY id DESC LIMIT 1").fetchone()[0]
print(json.dumps(json.loads(last), ensure_ascii=False, indent=2))
con.close()
