# -*- coding: utf-8 -*-
"""椹卞姩鐪熷疄 Chrome 娴忚锛岄獙璇?attention 閲囬泦鈫掓湇鍔♀啋钀藉簱銆?""
import asyncio
import json
import urllib.request

import websockets

PORT = "9335"


def page_ws():
    t = json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json"))
    pages = [x for x in t if x["type"] == "page"]
    return pages[0]["webSocketDebuggerUrl"]


async def main() -> None:
    wsu = page_ws()
    async with websockets.connect(wsu, max_size=None) as w:
        await w.send(json.dumps({"id": 1, "method": "Page.enable"}))

        async def cmd(mid, method, params=None):
            await w.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
            while True:
                m = json.loads(await w.recv())
                if m.get("id") == mid:
                    return m

        async def nav(mid, url):
            await cmd(mid, "Page.bringToFront")
            await cmd(mid + 100, "Page.navigate", {"url": url})

        print("鈫?example.com")
        await nav(10, "https://example.com/")
        await asyncio.sleep(6)
        print("鈫?python.org")
        await nav(20, "https://www.python.org/")
        await asyncio.sleep(6)
        print("鈫?about:blank (finalize)")
        await nav(30, "about:blank")
        await asyncio.sleep(3)
        print("done")


if __name__ == "__main__":
    asyncio.run(main())
