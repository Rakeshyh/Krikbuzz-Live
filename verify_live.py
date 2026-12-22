"""Exercise a local or deployed match using only the public HTTP/WS contract."""
import argparse
import asyncio
import math
import time
import tempfile
from pathlib import Path

import aiohttp
from aiohttp.test_utils import TestServer


async def verify(base, count=50, samples=5):
    base = base.rstrip("/")
    uri = base.replace("https://", "wss://").replace("http://", "ws://")
    path = base + "/api/matches/demo"
    async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(limit=count+12)) as client:
        async def get(path):
            async with client.get(path) as r:
                r.raise_for_status()
                return await r.json()

        assert await get(base+"/api/health") == {"status":"ok"}
        latest = (await get(base+"/api/matches"))["matches"][0]["seq"]

        async def connect(since):
            return await client.ws_connect(f"{uri}/ws?matchId=demo&since={since}")

        async def collect(ws, last, n):
            seen = []
            while len(seen) < n:
                msg = await asyncio.wait_for(ws.receive_json(), 7)
                if msg["type"] != "ball":
                    continue
                elapsed = time.time_ns()/1e6 - msg["timestamp"]
                assert msg["seq"] == last+1, (last, msg["seq"])
                last += 1
                seen.append((last, elapsed, msg["timestamp"]))
            return seen

        sockets = await asyncio.gather(*(connect(latest) for _ in range(count)))
        start = (await get(base+"/api/matches"))["matches"][0]["seq"]
        if start > latest:
            await asyncio.gather(*(collect(s, latest, start-latest) for s in sockets))
        results = await asyncio.gather(*(collect(ws, start, samples) for ws in sockets))
        for ws in sockets:
            await ws.close()
        sequences = [x[0] for x in results[0]]
        assert all([x[0] for x in row] == sequences for row in results)
        delays = sorted(x[1] for row in results for x in row)
        gaps = [b[2]-a[2] for a,b in zip(results[0], results[0][1:])]
        print(f"{count} sockets x {samples} balls = {len(delays)} ordered messages, seq {sequences[0]}–{sequences[-1]}.")
        print(f"Clock-based latency p95 {delays[math.ceil(.95*len(delays))-1]:.1f} ms, max {max(delays):.1f} ms.")
        print(f"Max ball interval {max(gaps,default=0)} ms.")
        cursor = sequences[-1]
        async with await connect(cursor) as witness:
            missed = await collect(witness, cursor, 3)
        history = (await get(path+f"/balls?since={cursor}"))["balls"]
        async with await connect(cursor) as resumed:
            replay = await collect(resumed, cursor, len(history)+1)
        assert [x[0] for x in replay[:-1]] == [x["seq"] for x in history]
        assert replay[-1][0] == history[-1]["seq"]+1
        print(f"Disconnect: {len(history)} missed, replay matched HTTP, then live seq {replay[-1][0]}.")
        assert max(gaps,default=0) <= 3000, "Simulator gap >3s"
        assert min(delays) >= -5 and max(delays) < 1000, "Check clock sync and latency"


async def run(args):
    if args.url:
        await verify(args.url, args.clients, args.balls)
    else:
        from server import create_app
        with tempfile.TemporaryDirectory() as temp:
            app = create_app({"DB_PATH":str(Path(temp)/"test.db")})
            async with TestServer(app, host="127.0.0.1") as server:
                await verify(str(server.make_url("/")), args.clients, args.balls)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("url", nargs="?", help="Deployed HTTPS base URL. Omit for an isolated local server.")
    parser.add_argument("--clients", type=int, default=50)
    parser.add_argument("--balls", type=int, default=5)
    asyncio.run(run(parser.parse_args()))

