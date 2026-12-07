# -*- coding: utf-8 -*-
"""鐢熸垚涓€浠戒豢鐪熷伐浣滄棩鏁版嵁锛堟湰鍦?2026-12-07锛屼笢鍏尯锛夊埌 data/db/sophrosyne.db銆?
浠呯敤浜庢紨绀?agent 鐢熸垚鏃ユ姤鐨勫畬鏁存祦绋嬶紙鐪熷疄閲囬泦鏁版嵁鍙﹀瓨锛夈€備細鍏堟竻绌?events/reports銆?"""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from core.events import Event
from core.writer import EventWriter

LOCAL_TZ = timezone(timedelta(hours=8))
DAY = "2026-12-07"

# (鏈湴寮€濮嬫椂闂? 涓讳綋鍚? 鏍囬, 鍒嗛挓, source, subject_type, duration_kind)
PLAN = [
    ("09:05", "github.com", "sophrosyne / Pull requests", 55, "browser-ext", "web", "attention"),
    ("10:05", "docs.python.org", "sqlite3 鈥?Python docs", 30, "browser-ext", "web", "attention"),
    ("10:40", "Code.exe", "sophrosyne/src/core/writer.py", 80, "window-agent", "app", "attention"),
    ("13:30", "stackoverflow.com", "sqlite WAL concurrent read", 25, "browser-ext", "web", "attention"),
    ("14:00", "github.com", "sophrosyne / Commit", 90, "browser-ext", "web", "attention"),
    ("15:35", "bilibili.com", "鎽搁奔涓€涓?, 15, "browser-ext", "web", "attention"),
    ("16:00", "Code.exe", "sophrosyne/src/transport/receiver.py", 70, "window-agent", "app", "attention"),
    ("17:15", "juejin.cn", "MCP 鍗忚瀹炶返", 20, "browser-ext", "web", "attention"),
    ("20:30", "bilibili.com", "鏅氶棿", 40, "browser-ext", "web", "attention"),
    ("21:20", "youtube.com", "Tech talk", 30, "browser-ext", "web", "attention"),
]


def main() -> None:
    Path("data").mkdir(exist_ok=True)
    # 娓呭簱
    import sqlite3

    con = sqlite3.connect("data/db/sophrosyne.db")
    for t in ("events", "reports"):
        con.execute(f"DROP TABLE IF EXISTS {t}")
    con.commit()
    con.close()

    evs = []
    for i, (hhmm, name, title, mins, src, stype, kind) in enumerate(PLAN):
        local = datetime.fromisoformat(f"{DAY}T{hhmm}:00").replace(tzinfo=LOCAL_TZ)
        evs.append(Event(
            source=src, event_id=f"demo-{i}", ts=local,
            duration_ms=mins * 60_000, duration_kind=kind,
            subject_type=stype, subject_name=name, subject_title=title,
            meta={"url": f"https://{name}/"} if stype == "web" else {},
            profile="Default",
        ))
    n = EventWriter("data/db/sophrosyne.db").flush(evs)
    print("seeded", n, "events for", DAY)


if __name__ == "__main__":
    main()
