"""Read-only functional checks for a running Krikbuzz API."""
import argparse
import asyncio
import json
from urllib.parse import urlsplit, urlunsplit
import httpx
import websockets

async def check(origin):
    origin = origin.rstrip("/")
    async with httpx.AsyncClient(base_url=origin, timeout=10) as client:
        async def get(path):
            response = await client.get(path)
            response.raise_for_status()
            return response.json()
        assert (await get("/api/health"))["status"] == "ok"
        match = (await get("/api/matches"))[0]
        card = await get("/api/matches/demo/scorecard")
        analysis = await get("/api/matches/demo/analysis?innings=" + str(card["innings"]))
        assert sum(o["runs"] for o in analysis["overs"]) == card["runs"]
        assert sum(o["legal_balls"] for o in analysis["overs"]) == card["legal_count"]
        pulse = await get("/api/matches/demo/pulse")
        assert pulse["deliveries"] > 0
        assert pulse["last_delivery"] is not None
        await get("/api/matches/demo/leaderboard")
        await get("/api/matches/demo/chat")
        await get("/api/matches/demo/summary")
        response = await client.post("/api/matches/demo/ask", json={"question": "What is the run rate?"})
        response.raise_for_status()
        assert response.json()["answer"]
    seq = match["state"]["seq"]
    parts = urlsplit(origin)
    ws_url = urlunsplit(("wss" if parts.scheme == "https" else "ws", parts.netloc,
                         "/ws", f"matchId=demo&since={max(0, seq-1)}", ""))
    async with websockets.connect(ws_url, open_timeout=10) as ws:
        async with asyncio.timeout(10):
            while True:
                event = json.loads(await ws.recv())
                if event["type"] == "ball":
                    assert event["seq"] == seq
                    break
    print("Passed: health, scorecard, analysis, pulse, chat history, leaderboard, summary, answers and replay.")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--origin", default="http://127.0.0.1:8000")
    asyncio.run(check(parser.parse_args().origin))
