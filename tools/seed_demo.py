# -*- coding: utf-8 -*-
"""生成演示数据（浏览器 + App 多源）到 data/db/sophrosyne.db，供 MCP/聚合联调。"""
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from core.events import Event
from core.writer import EventWriter


def _ev(eid, src, ts, name, title, dur, stype="web", kind="attention"):
    return Event(source=src, event_id=eid, ts=datetime.fromisoformat(ts),
                 duration_ms=dur, duration_kind=kind, subject_type=stype,
                 subject_name=name, subject_title=title,
                 meta={"url": f"https://{name}/"} if stype == "web" else {})


def main() -> None:
    db = "data/db/sophrosyne.db"
    Path("data").mkdir(exist_ok=True)
    evs = [
        _ev("s1", "browser-ext", "2026-12-07T06:00:00+00:00", "github.com", "GitHub", 600_000),
        _ev("s2", "browser-ext", "2026-12-07T06:30:00+00:00", "docs.python.org", "Python Docs", 1_200_000),
        _ev("s3", "browser-ext", "2026-12-07T07:00:00+00:00", "bilibili.com", "Bilibili", 45_000, kind="wallclock"),
        _ev("s4", "window-agent", "2026-12-07T07:30:00+00:00", "Code.exe", "main.py", 300_000, stype="app"),
    ]
    n = EventWriter(db).flush(evs)
    print("seeded", n)


if __name__ == "__main__":
    main()
