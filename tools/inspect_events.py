# -*- coding: utf-8 -*-
import sqlite3

con = sqlite3.connect("data/db/sophrosyne.db")
rows = con.execute(
    "SELECT ts, subject_name, subject_title, duration_ms, duration_kind FROM events ORDER BY ts"
).fetchall()
print(f"{'鏈湴鏃堕棿':<22} {'涓讳綋':<22} {'鏃堕暱':>8}  {'鍙ｅ緞':<10} 鏍囬")
for ts, name, title, dur, kind in rows:
    # ts 瀛?UTC锛岃浆鏈湴 +08
    from datetime import datetime, timedelta, timezone

    lt = datetime.fromisoformat(ts).astimezone(timezone(timedelta(hours=8))).strftime("%m-%d %H:%M:%S")
    print(f"{lt:<22} {(name or '')[:22]:<22} {dur/1000:>7.1f}s  {kind:<10} {(title or '')[:40]}")
con.close()
