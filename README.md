# Krikbuzz Live

A mobile-first match centre for a simulated India vs Australia T20. The Python server owns the score, one SQLite database, every prediction and every broadcast. Open the same address in two tabs to watch the same match.

## Feature status

[Architecture and data model](ARCHITECTURE.md) · [Environment example](.env.example) · [Deployment](DEPLOY.md) · [Test log](TEST_RESULTS.txt)

| Area | Implementation and verification |
| --- | --- |
| Auth and roles | Fan registration, revocable bearer sessions and admin-only simulation. Both roles tested locally |
| Live scoring | Simulated T20 delivery every 2.5 seconds with illegal deliveries, strike changes, innings transitions and a continuous sequence |
| WebSockets | 50 local clients received all 500 test messages in order. Max local delay 5.9 ms. Three missed balls replayed before live delivery resumed |
| Predictions | Unique picks, window locking, 10/3/0 scoring and live rankings. Duplicate submissions tested |
| Chat | Per-user sliding window and abuse rejection. Configured LLM moderation fails closed if no decision is available |
| AI | Commentary, question classification, moderation and three highlights implemented. Provider tests use a controlled HTTP endpoint in CI. Verify the live model separately |
| UI and offline | Responsive scorecard, keyboard controls, loading and reconnect states. Offline refresh tested in Chrome |
| Optional features | Two-hub catch-up tested without Redis. Live Redis deployment still needs verification. Voice depends on browser support. Wicket alerts require a connected browser tab |

The [test log](TEST_RESULTS.txt) reports local measurements. A hosted deployment should be measured separately.

## Run on Windows

Install [Python 3.12](https://www.python.org/downloads/) with the Windows launcher. Clone the repository or extract a source archive. Double-click **START_WINDOWS.cmd** inside the project and open [the match](http://127.0.0.1:8000). The first run needs an internet connection for pip. Keep the terminal open. Ctrl+C stops the server.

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

## Test logins

The public scoreboard and question box work before login. On a hosted instance, select **Sign in** and then **Create an account** to register a new fan with a unique address. This keeps reviewers’ picks separate. Only an operator can provision a hosted admin.

For an isolated review of both roles, run the following command after installing dependencies.

```powershell
.\.venv\Scripts\python.exe review_demo.py
```

Open [the isolated review match](http://127.0.0.1:8010) and choose **Sign in**. The command prints two newly generated passwords in the local terminal. Use different browser windows for the two roles.

| Role | Test login | Password | Verification |
| --- | --- | --- | --- |
| Fan | fan@example.test | Generated at startup | Submit a prediction and confirm simulation returns 403 |
| Admin | admin@example.test | Generated at startup | Log in through the API and confirm simulation returns 200 |

This review server binds only to loopback, uses an in-memory database and runs in local rules mode. Stop with Ctrl+C to discard its accounts. It leaves the normal server on port 8000, the saved match and real credentials untouched. [The role test](tests/test_review.py) checks both logins, both authorization decisions and password invalidation after restart.

## Environment and live AI

Use [.env.example](.env.example) as a template for Docker Compose. Native Python reads environment variables from the launching terminal. Restart the server in the configured terminal after changing them. The regular demo works without a key. A live AI demonstration needs an enabled provider.

| Variable | Default and purpose |
| --- | --- |
| AI_MODEL, AI_KEY | Empty. Supply a model ID and provider key privately. Run verify_ai.py first |
| AI_URL | Gemini OpenAI-compatible chat endpoint. Override with a trusted full completions URL for a different provider |
| AI_PROFILE | Defaults to `gemini-free` for the built-in Gemini endpoint and `standard` for custom endpoints. Select `gemini-free` to limit a custom endpoint too |
| AI_TIMEOUT | Four seconds for regular calls. Background innings recaps have a separate 12-second timeout |
| ADMIN_EMAIL, ADMIN_PASSWORD | Empty. Set both for initial server-side provisioning. Password must have at least 12 characters |
| DB_PATH | data/krikbuzz.db for native Python. The Docker deployment writes under /data/krikbuzz |
| SIMULATOR, BALL_INTERVAL, SEED | Defaults are 1, 2.5 and 1. Disable simulation on secondary instances only |
| REDIS_URL | Optional broker for two instances sharing one local volume |
| HOST, PORT | Default to 0.0.0.0 and 8000. Use --host 127.0.0.1 for local-only work |

See [the provider setup](DEPLOY.md) for secure PowerShell prompts, the local model option and the public test command. The default Gemini profile caps this server at 12 requests per rolling minute and 440 per rolling day. Other clients using the same project still consume its quota. The `standard` profile can send about 34,560 commentary requests per day at this simulator speed.

### Gemini free profile

Set `AI_MODEL=gemini-3.1-flash-lite` and supply `AI_KEY` privately on the host. A free API tier and sufficient project quota must be checked separately. The app stores its usage counters in the match database. The caps are 60 commentary, 80 recap, 100 question and 200 moderation attempts per rolling 24 hours. Background work can use four requests per minute and one recap per 18 minutes. Failed requests count too.

Each delivery gets an immediate verified local line. The first accepted model line for an outcome, innings and phase supplies a phrase choice for up to 24 hours. Repeated contexts reuse that selection, filling in the current players and totals. The feed distinguishes fresh model output (`model`), AI templates (`model_cache`) and local lines (`local`). This trades a fresh model call on every ball for lower API usage. Missing quota leaves local commentary, recaps and supported scorecard answers in place. If a configured moderator cannot check a message, the API returns 503. Manual `verify_ai.py` calls are separate from the server budget.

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
| tests/ | Scoring, HTTP, real sockets, mock AI, two-hub recovery and reviewer role checks |
| review_demo.py | Disposable local test logins on port 8010 |
| verify_live.py and verify_ai.py | Repeatable performance and live provider checks |

## AI usage log

| Date | Tool and task | Scope and checks |
| --- | --- | --- |
| 22 Dec 2026 | ChatGPT / Codex, initial implementation | Generated the initial full-stack application, simulator, persistence, realtime hub, language integration, responsive client, deployment configuration and automated tests from the challenge brief. Local API and socket tests exercised the generated code |
| 22 Dec 2026 | Image generation and visual review | Generated the stadium background. Checked the dashboard in a desktop browser and at three phone widths. Tested a refresh with the server stopped |
| 22 Dec 2026 | Gemini API, local verification | The initial provider run passed five of six checks. The highlights request timed out. The follow-up change gives recaps 12 seconds and validates a fenced JSON response. A controlled delayed HTTP test passed. A post-fix live-provider result is not included in the test log |
| 22 Dec 2026 | ChatGPT / Codex, review preparation | Prepared the architecture notes, generated disposable local review accounts, added role isolation tests and reran the local verification suite |
| 22 Dec 2026 | ChatGPT / Codex, Gemini quota controls | Added persistent request limits and reusable wording, with tests covering current-ball facts, restarts, moderation and replay |

**Runtime use.** The configured model receives delivery facts, submitted questions or moderated chat text according to the task. Local code computes the statistics and validates model output. The provider cannot write the database directly. No API key is needed for the deterministic test suite. The [architecture document](ARCHITECTURE.md) describes exactly which data is used and what happens when a call fails.

## Credits and limits

This simulated fixture uses real player names and fictional play. The stadium artwork was generated for this project. Inter is redistributed under the [SIL Open Font License](static/OFL.txt). See [architecture and trade-offs](ARCHITECTURE.md) for the scope of the scoring rules, single-host storage, recovery and capacity assumptions.
