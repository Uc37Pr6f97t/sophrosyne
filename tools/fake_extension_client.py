# -*- coding: utf-8 -*-
"""模拟扩展客户端：验证 扩展→服务→落库 链路（无真实浏览器时用）。

用法：python tools/fake_extension_client.py [ws://127.0.0.1:8765/?token=dev-token]
"""
import asyncio
import json
import sys

import websockets


async def main(url: str) -> None:
    async with websockets.connect(url) as ws:
        await ws.send(json.dumps(
            {"type": "hello", "browser": "chrome", "ext_version": "0.1.0", "v": 1}
        ))
        print("hello ack:", await ws.recv())

        events = [
            ("e1", "2026-12-07T06:00:00Z", "https://github.com/", "GitHub", 600_000),
            ("e2", "2026-12-07T06:10:00Z", "https://docs.python.org/", "Python Docs", 1_200_000),
            ("e3", "2026-12-07T06:30:00Z", "https://bilibili.com/", "Bilibili", 45_000),
        ]
        for eid, ts, url_, title, dur in events:
            await ws.send(json.dumps({
                "type": "event", "event_id": eid, "ts": ts, "url": url_,
                "title": title, "transition": 0, "duration_ms": dur,
                "duration_kind": "attention", "profile": "Default",
            }))
            print("event ack:", await ws.recv())

        # 重复发一条，验证服务端幂等（event_id 去重）
        await ws.send(json.dumps({
            "type": "event", "event_id": "e1", "ts": "2026-12-07T06:00:00Z",
            "url": "https://github.com/", "title": "GitHub", "transition": 0,
            "duration_ms": 600_000, "duration_kind": "attention", "profile": "Default",
        }))
        print("dup ack:", await ws.recv())

        await ws.send(json.dumps({"type": "heartbeat"}))
        print("heartbeat ack:", await ws.recv())


if __name__ == "__main__":
    url = sys.argv[1] if len(sys.argv) > 1 else "ws://127.0.0.1:8765/?token=dev-token"
    asyncio.run(main(url))
