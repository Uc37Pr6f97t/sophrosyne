"""职责：localhost WebSocket 接收端（通用信封）。

鉴权(token) → 解析信封 → 规范化 → 双缓冲 → 定时批量落盘。
配置经构造注入（ws_cfg / flush_interval_s / ext_policy），不读全局。
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from urllib.parse import parse_qs, urlparse

import websockets
from websockets.asyncio.server import ServerConnection

from core.double_buffer import DoubleBuffer
from core.events import Event
from core.writer import EventWriter
from transport.protocol import (
    PROTOCOL_VERSION,
    EventMsg,
    HeartbeatMsg,
    HelloMsg,
    parse_message,
    to_event,
)

log = logging.getLogger(__name__)


class Receiver:
    def __init__(self, ws_cfg, flush_interval_s: float, ext_policy: dict,
                 buffer: DoubleBuffer[Event], writer: EventWriter) -> None:
        self.ws = ws_cfg
        self.flush_interval_s = flush_interval_s
        self.ext_policy = ext_policy
        self.buffer = buffer
        self.writer = writer
        self.connected = 0
        self.last_heartbeat: float | None = None
        self.stats = {"events": 0, "msg_errors": 0, "rejected": 0}

    async def _handler(self, ws: ServerConnection) -> None:
        token = (parse_qs(urlparse(ws.request.path).query).get("token") or [""])[0]
        if token != self.ws.token:
            self.stats["rejected"] += 1
            log.warning("拒绝连接：token 无效")
            await ws.close(code=1008, reason="bad token")
            return

        self.connected += 1
        source = "unknown"
        log.info("生产者已连接（在线 %d）", self.connected)
        try:
            async for raw in ws:
                try:
                    msg = parse_message(raw)
                except Exception as e:
                    self.stats["msg_errors"] += 1
                    log.warning("消息解析失败: %s", e)
                    await ws.send('{"type":"error","msg":"bad message"}')
                    continue

                if isinstance(msg, HelloMsg):
                    source = msg.source
                    log.info("hello: source=%s ver=%s", msg.source, msg.ext_version)
                    ack = {"type": "ack", "hello": True, "v": PROTOCOL_VERSION,
                           "ext_config": self.ext_policy}
                    await ws.send(json.dumps(ack))
                elif isinstance(msg, HeartbeatMsg):
                    self.last_heartbeat = time.time()
                    await ws.send('{"type":"ack"}')
                elif isinstance(msg, EventMsg):
                    self.buffer.push(to_event(msg))
                    self.stats["events"] += 1
                    await ws.send('{"type":"ack","n":1}')
        except websockets.ConnectionClosed:
            pass
        finally:
            self.connected -= 1
            log.info("生产者断开（在线 %d）", self.connected)

    async def serve(self) -> None:
        async with websockets.serve(self._handler, self.ws.host, self.ws.port):
            log.info("WS 接收端启动 ws://%s:%d", self.ws.host, self.ws.port)
            await asyncio.Future()

    async def flush_loop(self) -> None:
        """定时把缓冲批量落盘。失败保留批次下轮重试（不丢数据）。"""
        pending: list[Event] = []
        while True:
            await asyncio.sleep(self.flush_interval_s)
            batch = self.buffer.take_all()
            if batch:
                pending.extend(batch)
            if not pending:
                continue
            try:
                n = self.writer.flush(pending)
                log.info("flush %d 条（去重后入库 %d），dropped=%d",
                         len(pending), n, self.buffer.dropped)
                pending = []
            except Exception:
                log.exception("flush 失败，保留 %d 条下轮重试", len(pending))

    def is_online(self) -> bool:
        return self.connected > 0 or (
            self.last_heartbeat is not None and time.time() - self.last_heartbeat < 60
        )
