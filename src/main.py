"""服务入口：扩展接收端 + 双缓冲 + writer。"""
from __future__ import annotations

import asyncio
import logging

from config import CollectorConfig
from core.double_buffer import DoubleBuffer
from core.events import Event
from core.writer import EventWriter
from transport.receiver import Receiver


async def amain() -> None:
    cfg = CollectorConfig()
    writer = EventWriter(cfg.db_path)
    buf: DoubleBuffer[Event] = DoubleBuffer(
        cfg.buffer_capacity, evict_key=lambda e: e.duration_ms or 0
    )
    receiver = Receiver(cfg, buf, writer)
    await asyncio.gather(receiver.serve(), receiver.flush_loop())


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    asyncio.run(amain())


if __name__ == "__main__":
    main()
