# -*- coding: utf-8 -*-
"""妯℃嫙鐢熶骇鑰咃細楠岃瘉 鐢熶骇鑰呪啋鏈嶅姟鈫掕惤搴擄紙閫氱敤淇″皝锛夈€傛棤鐪熷疄娴忚鍣ㄦ椂鐢ㄣ€?
鐢ㄦ硶锛歱ython tools/fake_extension_client.py [ws://127.0.0.1:8765/?token=dev-token]
"""
import asyncio
import json
import sys

import websockets

URL = "ws://127.0.0.1:8765/?token=dev-token"


def ev(eid, ts, name, title, dur, source="browser-ext", stype="web", url=None):
    return {
        "type": "event", "source": source, "event_id": eid, "ts": ts,
        "duration_ms": dur, "duration_kind": "attention",
        "subject": {"type": stype, "name": name, "title": title},
        "meta": {"url": url or f"https://{name}/", "transition": 0}, "profile": "Default",
    }


async def main(url: str) -> None:
    async with websockets.connect(url) as ws:
        await ws.send(json.dumps({"type": "hello", "source": "browser-ext", "ext_version": "0.2.0", "v": 2}))
        print("hello ack:", await ws.recv())
        events = [
            ev("e1", "2026-12-07T06:00:00Z", "github.com", "GitHub", 600_000),
            ev("e2", "2026-12-07T06:10:00Z", "docs.python.org", "Python Docs", 1_200_000),
            ev("e3", "2026-12-07T06:30:00Z", "bilibili.com", "Bilibili", 45_000),
            # 闈炴祻瑙堝櫒婧愶紝鍚屼竴淇″皝
            ev("w1", "2026-12-07T07:00:00Z", "Code.exe", "main.py", 300_000,
               source="window-agent", stype="app", url=""),
        ]
        for e in events:
            await ws.send(json.dumps(e))
            print("event ack:", await ws.recv())
        # 閲嶅 e1 楠岃瘉骞傜瓑
        await ws.send(json.dumps(ev("e1", "2026-12-07T06:00:00Z", "github.com", "GitHub", 600_000)))
        print("dup ack:", await ws.recv())
        await ws.send(json.dumps({"type": "heartbeat"}))
        print("heartbeat ack:", await ws.recv())


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else URL))
