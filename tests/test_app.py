import asyncio
import os
import tempfile
import unittest
from unittest.mock import AsyncMock

from aiohttp import web
from aiohttp.test_utils import AioHTTPTestCase, TestServer

import cricket
from intelligence import REFUSAL
from server import SERVICE, create_app
from store import Store

M = "/api/matches/demo"


class Scoring(unittest.TestCase):
    def test_extra_lock_and_free_hit(self):
        state = cricket.new_match()
        self.assertEqual(cricket.open_window(state)["over"], 1)
        for value in ("Wd", "Nb", "W", "1", "4", "6", "0", "2"):
            b = cricket.apply(state, value, 1)
            self.assertEqual(cricket.open_window(state)["over"], 2)
        self.assertEqual((b["overs"], b["runRate"], b["total"], b["wickets"]), ("1.0", 15, 15, 0))
        self.assertEqual(state["cards"][0]["batters"][1]["runs"], 12)
        self.assertEqual(state["cards"][0]["extras"], 2)

    def test_complete_game_and_continuous_sequence(self):
        state = cricket.new_match()
        for _ in range(120):
            b = cricket.apply(state, "1", 0)
        self.assertEqual(state["target"], 121)
        for _ in range(120):
            b = cricket.apply(state, "1", 0)
        self.assertEqual(state["result"], "Match tied")
        self.assertEqual(cricket.open_window(state), dict(game=2, innings=1, over=1))
        b = cricket.apply(state, "4", 0)
        self.assertEqual((b["seq"], b["game"], b["total"]), (241, 2, 4))

    def test_all_out_and_chase(self):
        state = cricket.new_match()
        for _ in range(10):
            cricket.apply(state, "W", 0)
        self.assertEqual(state["target"], 1)
        self.assertTrue(cricket.apply(state, "Wd", 0)["inningsEnd"])
        self.assertEqual(state["result"], "India win by 10 wickets")

    def test_boundaries_and_points(self):
        self.assertEqual([cricket.bucket(n) for n in (0,5,6,10,11,35)], ["0-5","0-5","6-10","6-10","11+","11+"])
        self.assertEqual([cricket.points(x, "0-5") for x in cricket.BUCKETS], [10,3,0])

    def test_restart_and_event_visibility(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "db")
            db = Store(path)
            b, _ = db.deliver("4")
            db.db.close()
            db = Store(path)
            self.assertEqual(db.balls(b["seq"]-1), [b])
            self.assertEqual(db.deliver("2")[0]["seq"], b["seq"]+1)
            db.db.close()


class Contract(AioHTTPTestCase):
    async def get_application(self):
        return create_app(dict(DB_PATH=":memory:", SIMULATOR="0", SEED="0",
                               ADMIN_EMAIL="ops@example.org", ADMIN_PASSWORD="local-only-admin"))

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.service = self.app[SERVICE]
        self.signup = dict(email="fan@example.org", password="Test-password", name="Rakesh", role="admin")
        reply = await self.client.post("/api/auth/signup", json=self.signup)
        self.identity = await reply.json()
        self.headers = dict(Authorization="Bearer "+self.identity["token"])

    async def post(self, route, data=None):
        return await self.client.post(M+route, json=data or {}, headers=self.headers)

    async def test_roles_and_login(self):
        self.assertEqual(self.identity["user"]["role"], "fan")
        self.assertNotIn("password", self.identity["user"])
        self.assertEqual((await self.post("/simulate")).status, 403)
        self.assertEqual((await self.client.post(M+"/simulate")).status, 401)
        self.assertEqual((await self.client.post("/api/auth/login", json=dict(self.signup, password="incorrect"))).status, 401)
        self.assertEqual((await self.client.post("/api/auth/signup", json=self.signup)).status, 409)
        cred = dict(email="ops@example.org", password="local-only-admin")
        admin = await (await self.client.post("/api/auth/login", json=cred)).json()
        h = dict(Authorization="Bearer "+admin["token"])
        self.assertEqual((await self.client.post(M+"/simulate", headers=h)).status, 200)
        await self.client.post("/api/auth/logout", headers=h, json={})
        self.assertEqual((await self.client.post(M+"/simulate", headers=h)).status, 401)

    async def test_competing_predictions_and_live_points(self):
        window = dict(innings=1, over=1, bucket="6-10")
        pair = await asyncio.gather(*(self.post("/predictions", window) for _ in range(2)))
        self.assertEqual(sorted(x.status for x in pair), [200,409])
        self.assertEqual((await self.post("/predictions", dict(window, bucket="9"))).status, 400)
        ws = await self.client.ws_connect("/ws?matchId=demo&since=0")
        self.service.advance("Wd")
        self.assertEqual((await self.post("/predictions", window)).status, 409)
        self.assertEqual((await self.post("/predictions", dict(window, over=2))).status, 200)
        for _ in range(6):
            self.service.advance("1")
        for i in range(7):
            self.assertEqual((await ws.receive_json())["seq"], i+1)
        result = await ws.receive_json()
        self.assertEqual(result["leaderboard"][0]["points"], 10)
        board = await (await self.client.get(M+"/leaderboard")).json()
        self.assertEqual(board["leaderboard"], result["leaderboard"])
        await ws.close()

    async def test_incomplete_over_void(self):
        for _ in range(10):
            self.service.advance("W")
        await self.post("/predictions", dict(innings=2, over=1, bucket="0-5"))
        self.service.advance("1")
        row = self.service.store.history(self.identity["user"]["id"])[0]
        self.assertTrue(row["void"])
        self.assertIsNone(row["points"])
        self.assertEqual(len(self.service.store.summaries(1)[0]["highlights"]), 3)

    async def test_moderation_chat_and_rolling_limit(self):
        ws = await self.client.ws_connect("/ws?matchId=demo&since=0")
        self.assertEqual((await self.post("/chat", {"text":"you idiot"})).status, 422)
        for i in range(5):
            self.assertEqual((await self.post("/chat", {"text":f"Go India {i}!"})).status, 200)
            self.assertEqual((await ws.receive_json())["type"], "chat")
        self.assertEqual((await self.post("/chat", {"text":"Again!"})).status, 429)
        self.assertEqual(len(self.service.store.messages()), 5)
        await ws.close()

    async def test_grounded_answer_refusal_and_invalid_model_output(self):
        self.service.advance("6")
        for q in ("Who is the top scorer?", "Highest scorer?"):
            answer = await (await self.post("/ask", {"question":q})).json()
            self.assertIn("Travis Head with 6", answer["answer"])
        for q in ("Who will win?", "What is the weather?", "What is 55 * 20?", "Who won the toss?"):
            self.assertEqual((await (await self.post("/ask", {"question":q})).json())["answer"], REFUSAL)
        self.service.ai.complete = AsyncMock(return_value="The total is 999")
        answer = await (await self.post("/ask", {"question":"current score"})).json()
        self.assertNotIn("999", answer["answer"])
        self.assertIsNone(await self.service.ai.commentary(self.service.store.recent(1)[0]))

    async def test_model_http_and_nonblocking_ball(self):
        waiting = asyncio.Event()
        async def provider(request):
            body = await request.json()
            prompt = body["messages"][0]["content"]
            if "commentary" in prompt:
                await waiting.wait()
                value = "Six! Over the rope."
            elif "Moderate" in prompt:
                value = "BLOCK"
            elif "recap" in prompt:
                value = "[0, 3, 1]"
            else:
                value = "top"
            return web.json_response({"choices":[{"message":{"content":value}}]})
        model = web.Application()
        model.router.add_post("/chat/completions", provider)
        async with TestServer(model) as test:
            ai = self.service.ai
            ai.url = str(test.make_url("/chat/completions"))
            ai.enabled = True
            ws = await self.client.ws_connect("/ws?matchId=demo&since=0")
            self.service.advance("6")
            self.assertEqual((await asyncio.wait_for(ws.receive_json(), 1))["type"], "ball")
            waiting.set()
            patch = await asyncio.wait_for(ws.receive_json(), 1)
            self.assertEqual(patch["commentary"], "Six! Over the rope.")
            self.assertEqual(self.service.store.balls(0)[0]["source"], "model")
            self.assertEqual((await self.post("/chat", dict(text="model test"))).status, 422)
            answer = await (await self.post("/ask", dict(question="who is ahead in batting?"))).json()
            self.assertEqual(answer["source"], "model")
            self.assertEqual(len(await ai.summary(self.service.store.state()["cards"][0])), 3)
            await ws.close()

    async def test_replay_race_and_large_http(self):
        for _ in range(520):
            self.service.advance("1")
        ws = await self.client.ws_connect("/ws?matchId=demo&since=2")
        self.service.advance("2")
        seqs = []
        while len(seqs) < 519:
            item = await asyncio.wait_for(ws.receive_json(), 2)
            if item["type"] == "ball":
                seqs.append(item["seq"])
        http = await (await self.client.get(M+"/balls?since=2")).json()
        self.assertEqual(seqs, list(range(3,522)))
        self.assertEqual([x["seq"] for x in http["balls"]], seqs)
        self.assertEqual((await self.client.get(M+"/balls?since=-1")).status, 400)
        self.assertEqual((await self.client.get("/api/matches/other/balls")).status, 404)
        await ws.close()



class ReplicaRecovery(unittest.IsolatedAsyncioTestCase):
    async def test_two_hubs_catch_up_without_broker(self):
        from aiohttp import ClientSession
        with tempfile.TemporaryDirectory() as tmp:
            cfg = dict(DB_PATH=os.path.join(tmp,"shared.db"), SEED="0", SIMULATOR="0")
            async with TestServer(create_app(cfg)) as first, TestServer(create_app(cfg)) as second:
                async with ClientSession() as http:
                    path = "/ws?matchId=demo&since=0&details=1"
                    async with http.ws_connect(first.make_url(path)) as a, http.ws_connect(second.make_url(path)) as b:
                        for ws in (a,b):
                            self.assertEqual((await ws.receive_json())["type"],"state")
                            self.assertEqual((await ws.receive_json())["type"],"sync")
                        first.app[SERVICE].advance("4")
                        for ws in (a,b):
                            msg = await asyncio.wait_for(ws.receive_json(), 1)
                            self.assertEqual((msg["seq"],msg["total"]), (1,4))
                            self.assertEqual((await ws.receive_json())["match"]["seq"],1)
                        second.app[SERVICE].advance("6")
                        for ws in (a,b):
                            msg = await asyncio.wait_for(ws.receive_json(), 1)
                            self.assertEqual((msg["seq"],msg["total"]), (2,10))


class Grounding(unittest.IsolatedAsyncioTestCase):
    async def test_unavailable_data_never_becomes_match_total(self):
        from intelligence import Intelligence
        ai = Intelligence(None,{})
        s = cricket.new_match()
        b = cricket.apply(s,"6",1)
        for q in ("What is the score of Virat Kohli?", "What was the score in 2011?",
                  "Which captain hit the most runs?", "What is India's score?", "Who won this match?"):
            self.assertEqual((await ai.ask(q,s,b))[0], REFUSAL)
        self.assertIn("6/0", (await ai.ask("What is Australia's score?",s,b))[0])

    async def test_model_timeout_and_unsafe_text_fail_closed(self):
        from intelligence import Intelligence
        ai = Intelligence(None,{"AI_MODEL":"test","AI_URL":"http://localhost"})
        ai.complete = AsyncMock(return_value="")
        self.assertIsNone(await ai.moderate("Nice shot"))
        self.assertFalse(await ai.moderate("Go die"))
        self.assertFalse(await ai.moderate("f.u.c.k you"))
