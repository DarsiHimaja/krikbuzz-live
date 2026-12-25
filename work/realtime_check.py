"""Measure delivery latency on a running local match centre."""
import asyncio
import json
import statistics
import time
import httpx
import websockets

async def main():
    async with httpx.AsyncClient() as client:
        match = (await client.get("http://127.0.0.1:8000/api/matches")).json()[0]
    seq = match["state"]["seq"]
    ready = asyncio.Event()
    count = 0

    async def fan():
        nonlocal count
        async with websockets.connect(f"ws://127.0.0.1:8000/ws?matchId=demo&since={seq}") as ws:
            count += 1
            if count == 50:
                ready.set()
            await ready.wait()
            async with asyncio.timeout(12):
                while True:
                    event = json.loads(await ws.recv())
                    if event["type"] == "ball" and event["seq"] > seq:
                        return time.time() - event["emitted_at"]

    delays = await asyncio.gather(*(fan() for _ in range(50)))
    print(f"50 clients: median {statistics.median(delays):.3f}s, max {max(delays):.3f}s")
    async with websockets.connect(f"ws://127.0.0.1:8000/ws?matchId=demo&since={max(0, seq-2)}") as ws:
        replay = []
        async with asyncio.timeout(5):
            while len(replay) < min(2, seq):
                event = json.loads(await ws.recv())
                if event["type"] == "ball":
                    replay.append(event["seq"])
        print("Reconnect replay:", replay)

asyncio.run(main())
