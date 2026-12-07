# -*- coding: utf-8 -*-
"""通过 CDP Extensions.loadUnpacked 以编程方式加载未打包扩展。

前提：Chrome 以 --remote-debugging-port + --enable-unsafe-extension-debugging 启动。
用法：python tools/load_ext_unpacked.py <port> <ext_path>
"""
import asyncio
import json
import sys
import urllib.request

import websockets


async def main(port: str, ext_path: str) -> None:
    ver = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version"))
    wsu = ver["webSocketDebuggerUrl"]
    print("browser ws:", wsu)
    async with websockets.connect(wsu, max_size=None) as w:
        await w.send(json.dumps({
            "id": 1, "method": "Extensions.loadUnpacked",
            "params": {"path": ext_path},
        }))
        while True:
            m = json.loads(await w.recv())
            if m.get("id") == 1:
                print("result:", json.dumps(m, ensure_ascii=False))
                break


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], sys.argv[2]))
