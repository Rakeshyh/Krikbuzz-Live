# Krikbuzz Live

A mobile-first match centre for a simulated India vs Australia T20. The Python server owns the score, one SQLite database, every prediction and every broadcast. Open the same address in two tabs to watch the same match.

## Run on Windows

Install [Python 3.12](https://www.python.org/downloads/) with the Windows launcher. Extract the entire ZIP. Double-click **START_WINDOWS.cmd** inside the project and open [the match](http://127.0.0.1:8000). The first run needs an internet connection for pip. Keep the terminal open. Ctrl+C stops the server.

The equivalent PowerShell commands from the project directory are below. They avoid PowerShell activation policy issues.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe server.py --host 127.0.0.1
```

On macOS or Linux, use Python 3.12 and run the following commands.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python server.py --host 127.0.0.1
```

No Node installation is required. The browser uses plain JavaScript and native WebSockets. The optional package.json only provides a preview command. The server creates data/krikbuzz.db automatically. On a new database it seeds 173 simulated deliveries to open during a chase. Set SEED=0 before the first start for a fresh toss-free game. Australia always bats first.

**A plain start uses local rules. Enable a real model before evaluation.** The demo still works without credentials. Local commentary, stat lookup, abuse filters and summaries are labelled separately. See [deployment and AI setup](DEPLOY.md) for local Ollama, Gemini, Docker, Redis and public hosting.

## Verify

Use a second PowerShell window in the project directory. The first two commands create isolated databases and can run with the app stopped. The third command checks an already running local server.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe verify_live.py --balls 10
.\.venv\Scripts\python.exe verify_live.py http://127.0.0.1:8000
```

The live test opens 50 sockets, checks consecutive sequences, measures server timestamp to client receipt, disconnects, waits for three deliveries and compares replay to HTTP before accepting the next live delivery. The latency check assumes synchronized clocks. Run against your deployed URL from another network before submitting. The test exits on a gap or delay of at least one second. A public test uses the actual demo without adding fake users.

## Five-minute product check

1. Open two tabs before signing in. Create a fan in one tab. Use an email you control, a display name and a new password of 8–128 characters. Signup ignores a supplied role.
2. Choose a bucket and press **Lock prediction**. A sign-in prompt preserves the selection only while that window is open. After signing in, verify the over and press Lock. Check **My predictions** and the leaderboard after the predicted over ends.
3. Open **Fan chat** in both tabs. Send a friendly message. Check that “you idiot” is rejected. Send five accepted messages in a fresh 10-second window and observe a 429 on the sixth.
4. Ask “Who is the top scorer?” and compare the result against both innings. Ask “Who will win tomorrow?” to see the refusal. The answer carries the sequence it used.
5. Load the page once on localhost or HTTPS. Let the service worker install. Disconnect just one browser, reload, and inspect the cached scorecard. Restore the network to resume. See the sequence in the footer. The mic appears on browsers supporting speech recognition. The bell requests browser notifications for wickets while a tab is connected. Closed-browser Web Push is outside this build.

## API contract

The match ID is demo. JSON writes use Content-Type application/json. Authenticated routes require an Authorization header containing Bearer followed by the token. Public reads avoid login latency. All timestamps are Unix milliseconds.

| Method and path | Payload or result |
| --- | --- |
| GET /api/health | {"status":"ok"} |
| POST /api/auth/signup | {email,password,name} returns {token,user} |
| POST /api/auth/login | {email,password} returns {token,user} |
| POST /api/auth/logout | Bearer and {} revoke the current token |
| GET /api/matches | {matches} with seq and nextPrediction |
| GET /api/matches/demo/state | Current scorecard, recent game balls, chat, rankings, summaries, prediction window and model status |
| GET /api/matches/demo/balls?since=100 | {balls} contains every stored delivery after 100 in order |
| WS /ws?matchId=demo&since=100 | Replay after 100, then live events. Omit since to start at the live edge |
| POST /api/matches/demo/predictions | Bearer and {innings,over,bucket}. Optional game prevents stale picks across loops |
| GET /api/matches/demo/predictions | Bearer returns the fan’s latest 50 picks |
| GET /api/matches/demo/leaderboard | {leaderboard} contains up to 100 fans with settled picks |
| GET /api/matches/demo/chat | {messages} contains the latest 50 accepted messages |
| POST /api/matches/demo/chat | Bearer and {text} up to 280 characters |
| POST /api/matches/demo/ask | {question} returns {answer,seq,source} |
| POST /api/matches/demo/simulate | Admin Bearer advances one random delivery |

A delivery includes type=ball, seq, game, innings, over, ball, legal, outcome, runs, wicket, batter, bowler, total, wickets, overs, legalBalls, runRate, commentary and timestamp. The over field is one-based. The display label 7.3 means the third ball of over eight. Illegal deliveries repeat the next legal ball label. Only seq uniquely identifies a delivery within demo. Filter incoming messages by type. Other types are commentary, leaderboard, chat and summary. Clients requesting details=1 also get state and sync for the full dashboard.

Error responses use an error string. Invalid fields return 400, expired or missing credentials 401, fan simulation 403, missing match 404, duplicate or locked picks 409, abuse 422 and rate limits 429. If configured moderation cannot return a valid decision, chat fails closed with 503.

## Implementation map

| File | Responsibility |
| --- | --- |
| cricket.py | Pure scoring, legal balls, strike changes, free hits, two innings and prediction windows |
| store.py | WAL database, uniqueness, atomic settlements, durable events and replay |
| hub.py | One bounded queue and sender per socket, replay boundary, fan-out and optional Redis notifications |
| server.py | HTTP, auth, timer, asynchronous model calls and lifecycle |
| intelligence.py | Moderation, constrained commentary, recap selection and trusted answer rendering |
| static/ | Responsive app, self-hosted fonts, PWA manifest and service worker |
| tests/test_app.py | Deterministic scoring, HTTP, real sockets, mock AI and two-hub tests |
| verify_live.py and verify_ai.py | Repeatable performance and live provider checks |

## Decisions worth defending

**Recovery.** The simulator commits a ball, a scorecard snapshot, any points and an event in one transaction. A socket joins its bounded queue before the server reads the latest committed sequence H. A single sender replays (since, H] in ascending pages, then drains queued live events. It ignores duplicates and fetches missing ranges. The browser advances its cursor only for contiguous balls. Slow consumers are disconnected at 256 queued events and can reconnect with their cursor. Sequence numbers persist across games and restarts. A WS replay returns every ball. The UI retains a rolling 360-ball view for the current game.

**Scoring.** Six legal balls complete an over. A wide or no-ball adds one extra and does not advance the over. The simulator models bowled wickets, no bat runs on no-balls and no run-outs, byes or rain adjustments. A no-ball activates a free hit. Strike changes on odd runs and at over completion. Overs are display notation. Run rate equals six times runs divided by legal deliveries.

**Prediction fairness.** Query nextPrediction at submission time. Use bucket strings 0-5, 6-10 or 11+. The first delivery locks the over even if illegal. A write transaction serializes the window check with the ball writer. A unique key across match, game, innings, over and user closes the concurrent-request race. Completed overs award 10 for an exact range, 3 for a neighbouring range and 0 otherwise. Predictions on incomplete or unplayed overs are void. Scores accumulate across demo games. Ties sort by exact hits, then name and ID.

**AI boundaries.** Model I/O happens after ball fan-out. A deterministic line is immediately available. The model composes a result-specific sentence and optional score suffix from verified choices. The server accepts exact allowed output, stores it and emits a commentary patch keyed by seq. The seed history uses local lines. The model can classify a question into a known intent. Only local scorecard computations supply names and numbers. Unsupported questions get a refusal. This limits expressiveness and leaves intent-classification errors possible. Three recap highlights are selected from verified facts. Chat runs an abuse filter, then model moderation when configured. A second rate check inside the transaction prevents simultaneous approvals bypassing the rolling limit.

**Scaling.** One simulator and a local disk suit this demo. At 100,000 clients, budget file descriptors, memory, event-loop fan-out and bandwidth first. A 1 KB broadcast sent 100,000 times every 2.5 seconds is about 40 MB/s before TLS, full snapshots or chat. Move to small score deltas, many socket workers, an elected sequencer per match, partitioned durable storage and Redis wake-ups. Use shared quotas, bounded queues, replay pages, reconnect jitter and cached leaderboard reads. Measure p95 and p99 lag, dropped sockets, queue depth, replay volume, disk use and provider failures. A 50-client result cannot establish 100,000-client capacity.

**Operational limits.** SQLite writes are synchronous and single-writer. Full snapshots are convenient for this demo and expensive at scale. Historical balls grow indefinitely, so provision storage, backup and partition before long-term operation. Request throttles for sign-in and questions are process-local and use the peer address. Behind a proxy, enforce trusted rate limits at the edge. Model availability, browser speech support and device notification permissions vary.

The demo uses fictional play with real player names. It does not report a real fixture. Stadium art was generated for this project. Inter is redistributed under the SIL Open Font License in static/OFL.txt.
