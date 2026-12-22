import asyncio
import unittest
from unittest.mock import AsyncMock

from aiohttp import ClientSession, web
from aiohttp.test_utils import TestServer

import cricket
from intelligence import Intelligence, highlights


class RecapTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        state = cricket.new_match()
        for _ in range(10):
            cricket.apply(state, "W", 1)
        self.card = state["cards"][0]
        self.facts = highlights(self.card)

    async def test_delayed_summary_does_not_change_other_timeouts(self):
        async def provider(request):
            await request.json()
            await asyncio.sleep(1.25)
            return web.json_response({"choices": [{"message": {"content": "[0, 4, 1]"}}]})
        app = web.Application()
        app.router.add_post("/completions", provider)
        async with TestServer(app) as host, ClientSession() as session:
            ai = Intelligence(session, {"AI_TIMEOUT": "1", "AI_MODEL": "test",
                                        "AI_URL": str(host.make_url("/completions"))})
            with self.assertLogs(level="WARNING") as logs:
                summary, moderation = await asyncio.gather(ai.summary(self.card), ai.moderate("Nice shot"))
            self.assertEqual(summary, [self.facts[i] for i in (0, 4, 1)])
            self.assertIsNone(moderation)
            self.assertIn("Chat moderation timed out", logs.output[0])

    async def test_model_format_and_fact_validation(self):
        ai = Intelligence(None, {})
        ai.complete = AsyncMock(return_value="```json\n[0, 2, 3]\n```")
        self.assertEqual(await ai.summary(self.card), [self.facts[i] for i in (0, 2, 3)])
        self.assertEqual(ai.complete.call_args.kwargs["timeout"], 12)
        for output in ("[0,0,2]", "[0,1,78]", "[0,1,true]", "[1,2,3]", "score 999 [0,1,2]"):
            with self.subTest(output=output), self.assertLogs(level="WARNING"):
                ai.complete.return_value = output
                self.assertIsNone(await ai.summary(self.card))
