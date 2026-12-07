# -*- coding: utf-8 -*-
import sqlite3
import json

con = sqlite3.connect("data/db/sophrosyne.db")
total = con.execute("SELECT COUNT(*) FROM events").fetchone()[0]
withc = con.execute(
    "SELECT COUNT(*) FROM events WHERE meta_json LIKE '%description%' OR meta_json LIKE '%headings%'"
).fetchone()[0]
print("total events:", total, "| 鏈夊唴瀹?description/headings):", withc)
for name, mj, dur in con.execute(
    "SELECT subject_name, meta_json, duration_ms FROM events ORDER BY id DESC LIMIT 6"
).fetchall():
    m = json.loads(mj) if mj else {}
    has = ("description" in m) or ("headings" in m)
    print(("鏈夊唴瀹? if has else "鏃犲唴瀹?), "|", (name or "")[:24], "|", f"{dur/1000:.1f}s", "|", (m.get("description") or "")[:46])
