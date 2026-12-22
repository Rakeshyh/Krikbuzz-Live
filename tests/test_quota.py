import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

import cricket
from intelligence import FreeQuota, Intelligence
from server import SERVICE, create_app
from store import Store


class QuotaTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.store = Store(":memory:", False)
        self.addCleanup(self.store.db.close)
        self.quota = FreeQuota(self.store)

    def test_rolling_allowances_keep_room_for_fans(self):
        with patch("intelligence.time.time", return_value=100000) as clock:
            take = self.quota.reserve
            self.assertTrue(all(take("Commentary") for _ in range(4)))
            self.assertFalse(take("Commentary"))
            self.assertTrue(all(take("Chat moderation") for _ in range(8)))
            self.assertFalse(take("Match question"))
            clock.return_value += 61
            self.assertTrue(take("Innings summary"))
            self.assertFalse(take("Innings summary"))
            self.assertTrue(take("Match question"))
            self.assertFalse(take("Unknown"))
            self.assertEqual(sum(self.quota.DAILY.values()), 440)

    def test_24_hour_windows_survive_restarts(self):
        with tempfile.TemporaryDirectory() as d, patch("intelligence.time.time", return_value=200000) as clock:
            path = Path(d) / "match.db"
            db = Store(path, False)
            quota = FreeQuota(db)
            for _ in range(15):
                for _ in range(4):
                    self.assertTrue(quota.reserve("Commentary"))
                clock.return_value += 61
            db.db.close()
            db = Store(path, False)
            try:
                quota = FreeQuota(db)
                self.assertFalse(quota.reserve("Commentary"))
                self.assertTrue(quota.reserve("Chat moderation"))
                clock.return_value = 200000 + 86401
                self.assertTrue(quota.reserve("Commentary"))
            finally:
                db.db.close()

    async def test_no_cache_poisoning_and_no_unmoderated_chat(self):
        ai = Intelligence(None, {"AI_KEY": "test", "AI_MODEL": "test"}, self.store)
        ball = cricket.apply(cricket.new_match(), "6", 1)
        with patch.object(ai, "complete", AsyncMock(return_value="Score is 999")):
            self.assertIsNone(await ai.commentary(ball))
        self.assertIsNone(ai.cached_commentary(ball))
        with patch.object(ai.quota, "reserve", return_value=False):
            self.assertIsNone(await ai.moderate("Great game"))
            self.assertFalse(await ai.moderate("You idiot"))

    async def test_live_and_replay_use_current_ball_facts(self):
        calls = []
        async def provider(request):
            prompt = json.loads((await request.json())["messages"][1]["content"])
            calls.append(prompt)
            result = prompt["sentences"][0] + prompt["suffixes"][1]
            return web.json_response({"choices": [{"message": {"content": result}}]})

        upstream = web.Application()
        upstream.router.add_post("/generate", provider)
        async with TestServer(upstream) as host:
            app = create_app(dict(AI_URL=str(host.make_url("/generate")), AI_PROFILE="gemini-free",
                                  AI_MODEL="test", DB_PATH=":memory:", SIMULATOR="0", SEED="0"))
            async with TestClient(TestServer(app)) as client:
                service = app[SERVICE]
                socket = await client.ws_connect("/ws?matchId=demo&since=0")
                for outcome, origin in [("4", "model"), ("1", "model"), ("4", "model_cache")]:
                    delivery = service.advance(outcome)
                    self.assertEqual((await socket.receive_json(timeout=2))["type"], "ball")
                    event = await socket.receive_json(timeout=2)
                    self.assertEqual(event["source"], origin)
                    self.assertEqual(event["seq"], delivery["seq"])
                self.assertEqual(len(calls), 2)
                self.assertEqual(event["commentary"], "Four! A boundary for Mitchell Marsh. Australia 9/0.")
                data = await (await client.get("/api/matches/demo/balls?since=2")).json()
                self.assertEqual(data["balls"][0]["source"], "model_cache")
                self.assertEqual(data["balls"][0]["commentary"], event["commentary"])
                ai = service.ai
                self.assertIsNone(ai.cached_commentary(dict(delivery, over=16)))
                self.assertIsNone(ai.cached_commentary(dict(delivery, innings=2)))
                with patch("intelligence.time.time", return_value=10**11):
                    self.assertIsNone(ai.cached_commentary(delivery))
                await socket.close()
