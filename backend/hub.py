"""Wake local WebSocket readers and optionally relay events through Redis."""
import asyncio
import contextlib
import logging
import os

class Hub:
    def __init__(self):
        self.version = 0
        self.condition = asyncio.Condition()
        self.redis = None
        self.listener = None
        self.connected = 0

    async def start(self):
        self.condition = asyncio.Condition()
        self.version = 0
        url = os.getenv("REDIS_URL")
        if url:
            from redis.asyncio import from_url
            self.redis = from_url(url, socket_connect_timeout=3)
            self.listener = asyncio.create_task(self.listen())

    async def wake(self):
        async with self.condition:
            self.version += 1
            self.condition.notify_all()

    async def publish(self):
        await self.wake()
        if self.redis:
            try:
                await self.redis.publish("krikbuzz:demo", "changed")
            except Exception:
                logging.exception("Redis publication failed; database polling remains active")

    async def wait(self, version):
        async with self.condition:
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(self.condition.wait_for(lambda: self.version != version), .7)

    async def listen(self):
        while True:
            try:
                async with self.redis.pubsub() as sub:
                    await sub.subscribe("krikbuzz:demo")
                    async for event in sub.listen():
                        if event["type"] == "message":
                            await self.wake()
            except asyncio.CancelledError:
                raise
            except Exception:
                logging.exception("Redis listener disconnected")
                await asyncio.sleep(2)

    async def stop(self):
        if self.listener:
            self.listener.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self.listener
        if self.redis:
            await self.redis.aclose()

hub = Hub()
