"""接入服务入口（server.py）：扩展接收端 + 双缓冲 + writer。配置由 load_ws_runtime() 注入。"""
from __future__ import annotations

import asyncio
import logging

from appconfig import load_ws_runtime
from core.double_buffer import DoubleBuffer
from core.events import Event
from core.writer import EventWriter
from transport.receiver import Receiver


async def amain() -> None:
    rt = load_ws_runtime()
    writer = EventWriter(rt.storage.db_path)
    buf: DoubleBuffer[Event] = DoubleBuffer(
        rt.storage.buffer_capacity, evict_key=lambda e: e.duration_ms or 0
    )
    receiver = Receiver(rt.ws, rt.storage.flush_interval_s, rt.extension.policy(), buf, writer)
    await asyncio.gather(receiver.serve(), receiver.flush_loop())


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    asyncio.run(amain())


if __name__ == "__main__":
    main()
