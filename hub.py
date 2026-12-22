"""Durable event order, optional Redis wake-ups, and bounded per-peer writes."""
import asyncio
import json
import logging
from contextlib import suppress

from aiohttp import web

import cricket
from store import dump


def snapshot(store):
    state = store.state()
    return dict(type="state", match=state, window=cricket.open_window(state),
                summaries=store.summaries(state["game"]))


class Hub:
    def __init__(self, store, url=None):
        self.store = store
        self.cursor = store.cursor()
        self.peers = {}
        self.redis = None
        self.tasks = set()
        if url:
            import redis.asyncio as redis
            self.redis = redis.from_url(url, socket_connect_timeout=1, socket_timeout=2)

    def spawn(self, coro):
        task = asyncio.create_task(coro)
        self.tasks.add(task)
        task.add_done_callback(self.finished)
        return task

    def finished(self, task):
        self.tasks.discard(task)
        if not task.cancelled() and task.exception():
            logging.error("Background job failed", exc_info=task.exception())

    def fan(self, data, detailed=False):
        wire = dump(data)
        for ws, (queue, wants_details) in list(self.peers.items()):
            if detailed and not wants_details:
                continue
            if queue.full():
                # A slow socket resumes from its last confirmed client cursor.
                del self.peers[ws]
                self.spawn(ws.close(code=1013, message=b"Reconnect with since"))
            else:
                queue.put_nowait((data["type"], data.get("seq", 0), wire))

    def drain(self):
        """Redis carries no authoritative data. Read committed events strictly by ID."""
        rows = self.store.rows("SELECT * FROM events WHERE id>? ORDER BY id", (self.cursor,))
        changed = False
        for row in rows:
            kind = row["kind"]
            if kind == "ball":
                self.fan(self.store.balls(row["ref"]-1, row["ref"])[0])
                changed = True
            elif kind == "leaderboard":
                self.fan(dict(type=kind, leaderboard=self.store.leaderboard()))
            else:
                self.fan(dict(type=kind, **json.loads(row["payload"])))
            self.cursor = row["id"]
        if changed and any(detail for _, detail in self.peers.values()):
            self.fan(snapshot(self.store), True)

    def notify(self):
        self.drain()
        if self.redis:
            self.spawn(self.publish())

    async def publish(self):
        try:
            await self.redis.publish("krikbuzz:demo", str(self.cursor))
        except Exception:
            logging.warning("Redis publish failed. Database catch-up remains active.")

    async def listen(self):
        while True:
            try:
                async with self.redis.pubsub() as sub:
                    await sub.subscribe("krikbuzz:demo")
                    async for event in sub.listen():
                        if event["type"] == "message":
                            self.drain()
            except Exception:
                logging.warning("Reconnecting Redis subscriber")
                await asyncio.sleep(1)

    async def catchup(self):
        while True:
            await asyncio.sleep(.25)
            self.drain()

    async def connect(self, request, since, ai):
        ws = web.WebSocketResponse(heartbeat=20, max_msg_size=2048, compress=False)
        await ws.prepare(request)
        queue = asyncio.Queue(256)
        details = request.query.get("details") == "1"
        # No await between subscribing and reading the high-water mark.
        self.peers[ws] = (queue, details)
        initial = snapshot(self.store)
        cut = initial["match"]["seq"]

        async def write():
            last = cut if since is None else since
            try:
                while last < cut:
                    page = self.store.balls(last, cut, 128)
                    if not page:
                        break
                    for ball in page:
                        await ws.send_str(dump(ball))
                        last = ball["seq"]
                    await asyncio.sleep(0)
                if details:
                    await ws.send_str(dump(initial))
                    await ws.send_str(dump(dict(type="sync", ai=ai.last, chat=self.store.messages(),
                                                leaderboard=self.store.leaderboard())))
                while True:
                    kind, seq, wire = await queue.get()
                    if kind == "ball":
                        if seq <= last:
                            continue
                        while seq > last + 1:
                            for ball in self.store.balls(last, seq-1, 128):
                                await ws.send_str(dump(ball))
                                last = ball["seq"]
                        last = seq
                    await ws.send_str(wire)
            except (ConnectionError, RuntimeError, TimeoutError):
                await ws.close()

        writer = self.spawn(write())
        try:
            async for _ in ws:
                # Read-only socket. All mutations pass through the authenticated API.
                await ws.close(code=1008, message=b"Use HTTP for writes")
        finally:
            self.peers.pop(ws, None)
            writer.cancel()
            with suppress(asyncio.CancelledError):
                await writer
        return ws

    async def shutdown(self):
        await asyncio.gather(*(ws.close(code=1001) for ws in list(self.peers)), return_exceptions=True)

    async def stop(self):
        tasks = list(self.tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if self.redis:
            await self.redis.aclose()

