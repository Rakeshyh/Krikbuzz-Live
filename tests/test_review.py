import unittest
from aiohttp import ClientSession
from aiohttp.test_utils import TestServer

from review_demo import create_review
from server import SERVICE


class ReviewLogins(unittest.IsolatedAsyncioTestCase):
    async def test_temporary_roles_and_isolation(self):
        app, accounts = create_review()
        async with TestServer(app) as server, ClientSession() as http:
            self.assertFalse(app[SERVICE].ai.enabled)
            self.assertIsNone(app[SERVICE].hub.redis)
            for email, password in accounts.items():
                body = {"email": email, "password": password}
                async with http.post(server.make_url("/api/auth/login"), json=body) as r:
                    self.assertEqual(200, r.status)
                    data = await r.json()
                role = email.split("@")[0]
                self.assertEqual(role, data["user"]["role"])
                headers = {"Authorization": "Bearer " + data["token"]}
                async with http.post(server.make_url("/api/matches/demo/simulate"), headers=headers) as r:
                    self.assertEqual(200 if role == "admin" else 403, r.status)
        second, fresh = create_review()
        async with TestServer(second) as server, ClientSession() as http:
            for email, password in accounts.items():
                self.assertNotEqual(password, fresh[email])
                async with http.post(server.make_url("/api/auth/login"),
                                     json={"email":email, "password":password}) as r:
                    self.assertEqual(401, r.status)
