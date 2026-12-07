# -*- coding: utf-8 -*-
import os
import sqlite3

p = "data/db/sophrosyne.db"
print("db exists:", os.path.exists(p))
if os.path.exists(p):
    con = sqlite3.connect(p)
    print("events:", con.execute("SELECT COUNT(*) FROM events").fetchone()[0])
    print("by source:", con.execute("SELECT source,COUNT(*) FROM events GROUP BY source").fetchall())
    print("event_ids:", [r[0] for r in con.execute("SELECT event_id FROM events LIMIT 5")])
    try:
        print("reports:", con.execute("SELECT COUNT(*) FROM reports").fetchone()[0])
    except Exception as e:
        print("reports: none", e)
    con.close()
