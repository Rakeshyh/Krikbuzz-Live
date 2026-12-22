"""Small, indexed SQLite store. All state transitions finish before any await."""
import json
import random
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

import cricket
from intelligence import fallback, highlights

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS users(
 id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL, name TEXT NOT NULL,
 password TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('admin','fan')));
CREATE TABLE IF NOT EXISTS sessions(
 digest TEXT PRIMARY KEY, uid TEXT REFERENCES users, expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS matches(id TEXT PRIMARY KEY, state TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS balls(
 match TEXT, seq INTEGER, game INTEGER, innings INTEGER, payload TEXT NOT NULL,
 PRIMARY KEY(match,seq));
CREATE INDEX IF NOT EXISTS game_balls ON balls(match,game,seq);
CREATE TABLE IF NOT EXISTS predictions(
 match TEXT, uid TEXT REFERENCES users, game INTEGER, innings INTEGER, over INTEGER,
 bucket TEXT CHECK(bucket IN ('0-5','6-10','11+')), points INTEGER, actual INTEGER,
 void INTEGER DEFAULT 0, PRIMARY KEY(match,game,innings,over,uid));
CREATE INDEX IF NOT EXISTS my_picks ON predictions(match,uid,game);
CREATE TABLE IF NOT EXISTS chat(
 id INTEGER PRIMARY KEY, match TEXT, uid TEXT REFERENCES users, text TEXT, timestamp INTEGER);
CREATE INDEX IF NOT EXISTS chat_rate ON chat(match,uid,timestamp);
CREATE TABLE IF NOT EXISTS summaries(
 match TEXT, game INTEGER, innings INTEGER, payload TEXT, PRIMARY KEY(match,game,innings));
CREATE TABLE IF NOT EXISTS events(
 id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, ref INTEGER, payload TEXT);
"""


def now():
    return time.time_ns() // 1_000_000


def dump(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


class Error(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message


class Store:
    def __init__(self, path, seed=True):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, isolation_level=None, timeout=0.4)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.sql = self.db.execute
        with self.tx():
            if not self.one("SELECT 1 FROM matches"):
                state = cricket.new_match()
                self.sql("INSERT INTO matches VALUES('demo',?)", (dump(state),))
                if seed:
                    rng = random.Random(36)
                    # Deterministic opening history, scored using the same engine as live play.
                    for i in range(173):
                        self._write_ball(state, cricket.roll(rng.choices), now() - (173-i)*2500, False)
                    self.sql("UPDATE matches SET state=?", (dump(state),))

    @contextmanager
    def tx(self):
        self.sql("BEGIN IMMEDIATE")
        try:
            yield
            self.sql("COMMIT")
        except BaseException:
            self.sql("ROLLBACK")
            raise

    def one(self, query, args=()):
        return self.sql(query, args).fetchone()

    def rows(self, query, args=()):
        return [dict(r) for r in self.sql(query, args)]

    def state(self):
        return json.loads(self.one("SELECT state FROM matches WHERE id='demo'")[0])

    def balls(self, since, until=2**63-1, limit=-1):
        return [json.loads(r[0]) for r in self.sql(
            "SELECT payload FROM balls WHERE match='demo' AND seq>? AND seq<=? ORDER BY seq LIMIT ?",
            (since, until, limit))]

    def recent(self, game, limit=360):
        return [json.loads(r[0]) for r in self.sql(
            "SELECT payload FROM balls WHERE match='demo' AND game=? ORDER BY seq DESC LIMIT ?", (game, limit))][::-1]

    def leaderboard(self):
        return self.rows("""SELECT uid AS userId, name, sum(points) AS points, count(*) AS predictions,
            sum(points=10) AS correct FROM predictions JOIN users ON uid=users.id
            WHERE match='demo' AND points IS NOT NULL GROUP BY uid
            ORDER BY points DESC, correct DESC, name, uid LIMIT 100""")

    def history(self, uid):
        return self.rows("""SELECT game,innings,over,bucket,actual,points,void FROM predictions
            WHERE match='demo' AND uid=? ORDER BY game DESC,innings DESC,over DESC LIMIT 50""", (uid,))

    def messages(self):
        return self.rows("""SELECT chat.id,uid AS userId,name,text,timestamp FROM chat JOIN users ON users.id=uid
            WHERE match='demo' ORDER BY chat.id DESC LIMIT 50""")[::-1]

    def summaries(self, game):
        return [json.loads(row[0]) for row in self.sql(
            "SELECT payload FROM summaries WHERE match='demo' AND game=? ORDER BY innings", (game,))]

    def event(self, kind, ref=0, payload=None):
        self.sql("INSERT INTO events(kind,ref,payload) VALUES(?,?,?)",
                 (kind, ref, dump(payload) if payload is not None else None))

    def cursor(self):
        return self.one("SELECT coalesce(max(id),0) FROM events")[0]

    def predict(self, uid, data):
        if data.get("bucket") not in cricket.BUCKETS or any(type(data.get(k)) is not int for k in ("innings","over")):
            raise Error(400, "Use integer innings and over, and a valid runs bucket.")
        with self.tx():
            window = cricket.open_window(self.state())
            if any(data.get(k) != window[k] for k in ("innings", "over")) or data.get("game", window["game"]) != window["game"]:
                raise Error(409, "That window has closed. Pick the next open over.")
            try:
                self.sql("INSERT INTO predictions(match,game,innings,over,uid,bucket) VALUES('demo',?,?,?,?,?)",
                         (window["game"], window["innings"], window["over"], uid, data["bucket"]))
            except sqlite3.IntegrityError:
                raise Error(409, "Your prediction for this over is already locked.")
        return dict(window, bucket=data["bucket"], points=None)

    def check_rate(self, uid):
        if self.one("SELECT count(*) FROM chat WHERE match='demo' AND uid=? AND timestamp>?", (uid, now()-10000))[0] >= 5:
            raise Error(429, "Five messages in ten seconds. Please wait a moment.")

    def chat(self, user, text):
        with self.tx():
            self.check_rate(user["id"])
            ts = now()
            row = self.sql("INSERT INTO chat(match, uid, text, timestamp) VALUES('demo',?,?,?)",
                           (user["id"], text, ts))
            msg = dict(id=row.lastrowid, userId=user["id"], name=user["name"], text=text, timestamp=ts)
            self.event("chat", payload=msg)
        return msg

    def deliver(self, outcome):
        with self.tx():
            state = self.state()
            ball = self._write_ball(state, outcome, now(), True)
            self.sql("UPDATE matches SET state=? WHERE id='demo'", (dump(state),))
            if ball["seq"] % 100 == 0:
                self.sql("DELETE FROM events WHERE id < ?", (self.cursor()-5000,))
        return ball, state

    def _write_ball(self, state, outcome, ts, live):
        ball = cricket.apply(state, outcome, ts)
        ball.update(commentary=fallback(ball), source="local")
        game, inn, over = ball["game"], ball["innings"], ball["over"]
        self.sql("INSERT INTO balls VALUES('demo',?,?,?,?)", (ball["seq"], game, inn, dump(ball)))
        if live:
            self.event("ball", ball["seq"])
        if ball["overEnd"]:
            runs = ball["overRuns"]
            actual = cricket.bucket(runs)
            for pick in cricket.BUCKETS:
                self.sql("""UPDATE predictions SET points=?,actual=? WHERE match='demo' AND game=? AND innings=?
                    AND over=? AND bucket=? AND points IS NULL AND void=0""",
                    (cricket.points(pick, actual), runs, game, inn, over, pick))
            if live:
                self.event("leaderboard")
        if ball["inningsEnd"]:
            self.sql("""UPDATE predictions SET void=1 WHERE match='demo' AND game=? AND innings=? AND points IS NULL""",
                     (game, inn))
            self.summary(game, inn, highlights(state["cards"][inn-1])[:3], "local", live)
        return ball

    def summary(self, game, inn, lines, source, live=True):
        item = dict(game=game, innings=inn, highlights=lines, source=source)
        self.sql("INSERT OR REPLACE INTO summaries VALUES('demo',?,?,?)", (game, inn, dump(item)))
        if live:
            self.event("summary", payload=item)

    def commentary(self, seq, line, source="model"):
        with self.tx():
            self.sql("""UPDATE balls SET payload=json_set(payload,'$.commentary',?,'$.source',?)
                        WHERE match='demo' AND seq=?""", (line, source, seq))
            self.event("commentary", seq, dict(seq=seq, commentary=line, source=source))

