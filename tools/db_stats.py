# -*- coding: utf-8 -*-
import sqlite3
import os


def sz(x):
    return "%.1f KB" % (os.path.getsize(x) / 1024) if os.path.exists(x) else "-"


p = "data/db/sophrosyne.db"
print("db:", sz(p), "| wal:", sz(p + "-wal"), "| shm:", sz(p + "-shm"))
con = sqlite3.connect(p)
n = con.execute("SELECT COUNT(*) FROM events").fetchone()[0]
tot = con.execute("SELECT COALESCE(SUM(LENGTH(meta_json)),0) FROM events").fetchone()[0]
avg = tot // max(n, 1)
print("events:", n, "| meta_json 平均:", avg, "字节/行")
print("按天:", con.execute("SELECT substr(ts,1,10) d, COUNT(*) FROM events GROUP BY d").fetchall())
con.close()
