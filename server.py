"""Krikbuzz Live HTTP contract and simulator. Run with python server.py."""
import argparse
import asyncio
import hashlib
import logging
import os
import re
import secrets
import sqlite3
import time
from collections import defaultdict, deque
from pathlib import Path

from aiohttp import ClientSession, web

import cricket
from hub import Hub, snapshot
from intelligence import Intelligence, abusive
from store import Error, Store, dump

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
SERVICE = web.AppKey("service", object)
DATA = web.RequestKey("data", dict)
routes = web.RouteTableDef()


def json(data, status=200):
    return web.json_response(data, status=status, dumps=dump)


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def hash_password(password, salt=None):
    salt = salt or secrets.token_hex(16)
    result = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=32768, r=8, p=3,
                            maxmem=64*1024*1024, dklen=32)
    return salt + ":" + result.hex()


def field(data, key, size):
    value = data.get(key)
    if not isinstance(value, str) or not (1 <= len(value.strip()) <= size) or any(ord(c) < 32 for c in value):
        raise Error(400, f"Enter a valid {key} (up to {size} characters).")
    return value.strip()


class Service:
    def __init__(self, config):
        self.config = config
        self.store = Store(config.get("DB_PATH", "data/krikbuzz.db"), config.get("SEED") != "0")
        self.hub = Hub(self.store, config.get("REDIS_URL"))
        self.hasher = asyncio.Semaphore(2)
        self.requests = defaultdict(deque)
        self.ai = None

    def throttle(self, key, maximum, seconds):
        now = time.monotonic()
        if len(self.requests) > 5000:
            self.requests = defaultdict(deque, {k:v for k,v in self.requests.items() if v and v[-1] > now-60})
        queue = self.requests[key]
        while queue and queue[0] <= now - seconds:
            queue.popleft()
        if len(queue) >= maximum:
            raise Error(429, "Too many requests. Try again shortly.")
        queue.append(now)

    def user(self, request):
        scheme, _, token = request.headers.get("Authorization", "").partition(" ")
        if scheme.lower() == "bearer" and token:
            row = self.store.one("""SELECT id,email,name,role FROM users JOIN sessions ON uid=id
                                   WHERE digest=? AND expires>?""", (digest(token), int(time.time())))
            if row:
                return dict(row)
        raise Error(401, "Sign in to continue.")

    async def password(self, value, salt=None):
        async with self.hasher:
            return await asyncio.to_thread(hash_password, value, salt)

    async def setup_admin(self):
        email = self.config.get("ADMIN_EMAIL", "").strip().lower()
        password = self.config.get("ADMIN_PASSWORD")
        if not email and not password:
            return
        if not email or not password or len(password) < 12:
            raise RuntimeError("Set both ADMIN_EMAIL and a 12+ character ADMIN_PASSWORD.")
        row = self.store.one("SELECT role FROM users WHERE email=?", (email,))
        if row:
            if row["role"] != "admin":
                raise RuntimeError("Admin address already belongs to a fan. Choose a new address.")
            return
        encoded = await self.password(password)
        self.store.sql("INSERT INTO users VALUES(?,?,?,?, 'admin')",
                       (secrets.token_hex(12), email, "Match admin", encoded))

    def advance(self, outcome):
        ball, state = self.store.deliver(outcome)
        self.hub.notify()
        if self.ai.enabled:
            self.hub.spawn(self.enhance(ball))
            if ball["inningsEnd"]:
                self.hub.spawn(self.recap(state))
        return ball

    async def enhance(self, ball):
        cached = self.ai.cached_commentary(ball)
        line = cached or await self.ai.commentary(ball)
        if line:
            self.store.commentary(ball["seq"], line, "model_cache" if cached else "model")
            self.hub.notify()

    async def recap(self, state):
        inn = state["innings"]
        lines = await self.ai.summary(state["cards"][inn-1])
        if lines:
            with self.store.tx():
                self.store.summary(state["game"], inn, lines, "model")
            self.hub.notify()

    async def simulator(self):
        interval = max(.1, min(2.7, float(self.config.get("BALL_INTERVAL", "2.5"))))
        while True:
            await asyncio.sleep(interval)
            try:
                self.advance(cricket.roll())
            except Exception:
                logging.exception("Delivery failed. Retrying next tick.")

    async def lifecycle(self, app):
        await self.setup_admin()
        async with ClientSession() as session:
            self.ai = Intelligence(session, self.config, self.store)
            if self.hub.redis:
                self.hub.spawn(self.hub.listen())
            self.hub.spawn(self.hub.catchup())
            if self.config.get("SIMULATOR", "1") != "0":
                self.hub.spawn(self.simulator())
            try:
                yield
            finally:
                await self.hub.stop()
                self.store.db.close()


@web.middleware
async def middleware(request, handler):
    try:
        if request.match_info.get("id", "demo") != "demo":
            raise Error(404, "Match not found.")
        if request.method == "POST":
            if request.path.endswith("/simulate"):
                request[DATA] = {}
            else:
                try:
                    data = await request.json()
                    if not isinstance(data, dict):
                        raise ValueError()
                    request[DATA] = data
                except (ValueError, UnicodeError, web.HTTPBadRequest):
                    raise Error(400, "Expected a JSON object.")
        resp = await handler(request)
    except Error as e:
        resp = json({"error":e.message}, e.status)
    except sqlite3.OperationalError:
        logging.exception("Storage unavailable")
        resp = json({"error":"Storage is busy. Try again."}, 503)
    if not resp.prepared:
        resp.headers.update({
            "X-Content-Type-Options":"nosniff", "Referrer-Policy":"no-referrer",
            "Content-Security-Policy":"default-src 'self'; connect-src 'self' ws: wss:; img-src 'self' data:; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'; frame-ancestors 'self'",
            "Cache-Control":"no-store" if request.path.startswith("/api/") else "no-cache",
        })
    return resp


@routes.get("/api/health")
async def health(request):
    return json({"status":"ok"})


@routes.post("/api/auth/signup")
@routes.post("/api/auth/login")
async def auth(request):
    srv = request.app[SERVICE]
    srv.throttle(("auth", request.remote), 60, 60)
    store = srv.store
    data = request[DATA]
    email = field(data, "email", 254).lower()
    password = data.get("password")
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email) or not isinstance(password, str) or not 8 <= len(password) <= 128:
        raise Error(400, "Use a valid email and a password of 8–128 characters.")
    if request.path.endswith("signup"):
        name = field(data, "name", 40)
        if abusive(name):
            raise Error(422, "Choose a respectful display name.")
        encoded = await srv.password(password)
        uid = secrets.token_hex(12)
        try:
            store.sql("INSERT INTO users VALUES(?,?,?,?, 'fan')", (uid, email, name, encoded))
        except sqlite3.IntegrityError:
            raise Error(409, "That email is already registered. Sign in instead.")
    else:
        found = store.one("SELECT * FROM users WHERE email=?", (email,))
        stored = found["password"] if found else "00"*16 + ":" + "00"*32
        guess = await srv.password(password, stored.split(":")[0])
        if not secrets.compare_digest(stored, guess) or not found:
            raise Error(401, "Email or password is incorrect.")
        uid = found["id"]
    user = dict(store.one("SELECT id,email,name,role FROM users WHERE id=?", (uid,)))
    token = secrets.token_urlsafe(32)
    ts = int(time.time())
    store.sql("DELETE FROM sessions WHERE expires<=?", (ts,))
    store.sql("INSERT INTO sessions VALUES(?,?,?)", (digest(token), uid, ts+7*86400))
    return json(dict(token=token, user=user))


@routes.post("/api/auth/logout")
async def logout(request):
    srv = request.app[SERVICE]
    srv.user(request)
    srv.store.sql("DELETE FROM sessions WHERE digest=?", (digest(request.headers["Authorization"].split()[1]),))
    return json(dict(status="ok"))


@routes.get("/api/matches")
async def matches(request):
    state = request.app[SERVICE].store.state()
    current = state["cards"][state["innings"]-1]
    return json({"matches":[dict(id="demo", name="India vs Australia", status="live",
                                innings=state["innings"], game=state["game"], seq=state["seq"],
                                over=current["legal"]//6+int(current["started"]),
                                score={k:current[k] for k in ("team","runs","wickets","overs","runRate")},
                                nextPrediction=cricket.open_window(state))]})


@routes.get("/api/matches/{id}/state")
async def full(request):
    srv = request.app[SERVICE]
    store = srv.store
    with store.tx():
        state = snapshot(store)
        state.update(balls=store.recent(state["match"]["game"]), chat=store.messages(),
                     leaderboard=store.leaderboard(), ai=srv.ai.last)
    return json(state)


def cursor(request, default=0):
    raw = request.query.get("since")
    if raw is None:
        return default
    if not re.fullmatch("[0-9]{1,18}", raw):
        raise Error(400, "since must be a non-negative integer.")
    return int(raw)


@routes.get("/api/matches/{id}/balls")
async def balls(request):
    store = request.app[SERVICE].store
    start, end = cursor(request), store.state()["seq"]
    # Small reads use one response. Large replays stream a valid JSON array in pages.
    if end - start <= 512:
        return json({"balls":store.balls(start, end)})
    resp = web.StreamResponse(headers={"Content-Type":"application/json", "Cache-Control":"no-store"})
    await resp.prepare(request)
    await resp.write(b'{"balls":[')
    sep = ""
    while start < end:
        page = store.balls(start, end, 256)
        if not page:
            break
        await resp.write((sep+dump(page)[1:-1]).encode())
        sep, start = ",", page[-1]["seq"]
        await asyncio.sleep(0)
    await resp.write(b"]}")
    await resp.write_eof()
    return resp


@routes.get("/ws")
async def ws(request):
    if request.query.get("matchId") != "demo":
        raise Error(404, "Match not found.")
    srv = request.app[SERVICE]
    since = cursor(request, None)
    if since is not None and since > srv.store.state()["seq"]:
        raise Error(400, "Cursor ahead of the match.")
    return await srv.hub.connect(request, since, srv.ai)


@routes.post("/api/matches/{id}/predictions")
async def predict(request):
    srv = request.app[SERVICE]
    return json(srv.store.predict(srv.user(request)["id"], request[DATA]))


@routes.get("/api/matches/{id}/predictions")
async def history(request):
    srv = request.app[SERVICE]
    return json({"predictions":srv.store.history(srv.user(request)["id"])})


@routes.get("/api/matches/{id}/leaderboard")
async def leaders(request):
    return json({"leaderboard":request.app[SERVICE].store.leaderboard()})


@routes.get("/api/matches/{id}/chat")
async def messages(request):
    return json({"messages":request.app[SERVICE].store.messages()})


@routes.post("/api/matches/{id}/chat")
async def chat(request):
    srv = request.app[SERVICE]
    user = srv.user(request)
    text = field(request[DATA], "text", 280)
    srv.store.check_rate(user["id"])
    allowed = await srv.ai.moderate(text)
    if allowed is None:
        raise Error(503, "Moderation is unavailable. Try again shortly.")
    if not allowed:
        raise Error(422, "Message blocked. Keep the chat respectful.")
    msg = srv.store.chat(user, text)
    srv.hub.notify()
    return json(msg)


@routes.post("/api/matches/{id}/ask")
async def ask(request):
    srv = request.app[SERVICE]
    srv.throttle(("ask", request.remote), 30, 60)
    question = field(request[DATA], "question", 240)
    state = srv.store.state()
    seq = state["seq"]
    last = srv.store.balls(seq-1, seq)[0] if seq else None
    answer, source = await srv.ai.ask(question, state, last)
    return json(dict(answer=answer, seq=seq, source=source))


@routes.post("/api/matches/{id}/simulate")
async def simulate(request):
    srv = request.app[SERVICE]
    if srv.user(request)["role"] != "admin":
        raise Error(403, "Admin access required.")
    srv.throttle(("admin", request.remote), 10, 10)
    return json(srv.advance(cricket.roll()))


@routes.get("/")
@routes.get("/{file}")
async def frontend(request):
    filename = request.match_info.get("file", "index.html")
    if filename.startswith(".") or Path(filename).name != filename or "/" in filename or "\\" in filename or not (STATIC / filename).is_file():
        raise Error(404, "File not found.")
    return web.FileResponse(STATIC / filename)


def create_app(config=None):
    srv = Service(os.environ if config is None else config)
    app = web.Application(middlewares=[middleware], client_max_size=8192)
    app[SERVICE] = srv
    app.cleanup_ctx.append(srv.lifecycle)
    async def close_sockets(app):
        await srv.hub.shutdown()
    app.on_shutdown.append(close_sockets)
    app.add_routes(routes)
    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")))
    parser.add_argument("--host", default=os.environ.get("HOST", "0.0.0.0"))
    args, _ = parser.parse_known_args()
    web.run_app(create_app(), host=args.host, port=args.port, access_log=None)

