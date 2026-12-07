"""职责：localhost WebSocket 接收端。鉴权 → 解析 → 规范化 → 双缓冲 → 定时批量落盘。

安全：仅绑 127.0.0.1 + 连接 URL 里带 token（config.ws_token）。
健康：维护 connected 计数与 last_heartbeat，供"扩展是否在线"查询。
"""
from __future__ import annotations

import asyncio
import logging
import time
from urllib.parse import parse_qs, urlparse

import websockets
from websockets.asyncio.server import ServerConnection

from config import CollectorConfig
from core.double_buffer import DoubleBuffer
from core.events import Event
from core.writer import EventWriter
from transport.protocol import (
    EventMsg,
    HeartbeatMsg,
    HelloMsg,
    parse_message,
    to_event,
)

log = logging.getLogger(__name__)


class Receiver:
    def __init__(
        self, config: CollectorConfig, buffer: DoubleBuffer[Event], writer: EventWriter
    ) -> None:
        self.config = config
        self.buffer = buffer
        self.writer = writer
        self.connected = 0
        self.last_heartbeat: float | None = None
        self.stats = {"events": 0, "msg_errors": 0, "rejected": 0}

    async def _handler(self, ws: ServerConnection) -> None:
        # 鉴权：从握手 URL query 取 token
        token = (parse_qs(urlparse(ws.request.path).query).get("token") or [""])[0]
        if token != self.config.ws_token:
            self.stats["rejected"] += 1
            log.warning("拒绝连接：token 无效")
            await ws.close(code=1008, reason="bad token")
            return

        self.connected += 1
        browser = "unknown"
        log.info("扩展已连接（在线 %d）", self.connected)
        try:
            async for raw in ws:
                try:
                    msg = parse_message(raw)
                except Exception as e:  # 协议错误不杀连接
                    self.stats["msg_errors"] += 1
                    log.warning("消息解析失败: %s", e)
                    await ws.send('{"type":"error","msg":"bad message"}')
                    continue

                if isinstance(msg, HelloMsg):
                    browser = msg.browser
                    log.info("hello: browser=%s ver=%s", msg.browser, msg.ext_version)
                    await ws.send('{"type":"ack","hello":true,"v":1}')
                elif isinstance(msg, HeartbeatMsg):
                    self.last_heartbeat = time.time()
                    await ws.send('{"type":"ack"}')
                elif isinstance(msg, EventMsg):
                    self.buffer.push(to_event(msg, browser))
                    self.stats["events"] += 1
                    await ws.send('{"type":"ack","n":1}')
        except websockets.ConnectionClosed:
            pass
        finally:
            self.connected -= 1
            log.info("扩展断开（在线 %d）", self.connected)

    async def serve(self) -> None:
        async with websockets.serve(
            self._handler, self.config.ws_host, self.config.ws_port
        ):
            log.info(
                "WS 接收端启动 ws://%s:%d", self.config.ws_host, self.config.ws_port
            )
            await asyncio.Future()  # 常驻

    async def flush_loop(self) -> None:
        """定时把缓冲批量落盘。失败保留批次下轮重试（不丢数据）。"""
        pending: list[Event] = []
        while True:
            await asyncio.sleep(self.config.flush_interval_s)
            batch = self.buffer.take_all()
            if batch:
                pending.extend(batch)
            if not pending:
                continue
            try:
                n = self.writer.flush(pending)  # 同线程同步写（连接在主线程创建）
                log.info("flush %d 条（去重后入库 %d），dropped=%d",
                         len(pending), n, self.buffer.dropped)
                pending = []
            except Exception:
                log.exception("flush 失败，保留 %d 条下轮重试", len(pending))

    def is_online(self) -> bool:
        """扩展在线判断：有连接，或 60s 内有心跳。"""
        return self.connected > 0 or (
            self.last_heartbeat is not None and time.time() - self.last_heartbeat < 60
        )
