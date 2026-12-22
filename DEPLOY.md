# Activate AI and deploy

Use one server for the evaluated demo unless you specifically need the two-worker example. Keep the simulator running, the database on persistent storage and the browser on HTTPS. A static file host cannot run this backend.

## 1. Pick one model setup

### Local model with Docker Desktop

Run these commands in the extracted project, with Docker Desktop running in Linux container mode.

```powershell
docker compose -f compose.yaml -f compose.ai.yaml up --build -d
docker compose -f compose.yaml -f compose.ai.yaml logs -f web
```

The first start pulls [Ollama](https://docs.ollama.com/docker) and downloads [qwen2.5:1.5b](https://ollama.com/library/qwen2.5:1.5b). Wait for the pull to finish. Open http://127.0.0.1:8000. In a second terminal run the following model check.

```powershell
docker compose -f compose.yaml -f compose.ai.yaml exec web python verify_ai.py
```

This makes real inference requests on your machine. A small local model can be slow or miss the required format. If the first test fails, allow time for warm-up and repeat it. If the test still fails, use a capable hosted model. The score remains live even during model failure. To stop, run the following command. Leave the volumes intact to retain users and scores.

```powershell
docker compose -f compose.yaml -f compose.ai.yaml down
```

### Hosted Gemini on Windows

Create the virtual environment as described in README.md. Choose an available fast text model in [Google AI Studio](https://aistudio.google.com/) and get an API key. The default URL is the [Gemini chat completions endpoint](https://ai.google.dev/gemini-api/docs/openai). These commands prompt for your model name and key without writing the key into shell history.

```powershell
$env:AI_MODEL = Read-Host 'Gemini model ID'
$secret = Read-Host 'Gemini API key' -AsSecureString
$env:AI_KEY = [System.Net.NetworkCredential]::new('', $secret).Password
.\.venv\Scripts\python.exe verify_ai.py
.\.venv\Scripts\python.exe server.py --host 127.0.0.1
```

Stop the server with Ctrl+C, then close that PowerShell window to discard its environment. Native Python reads environment variables. Compose also loads a local .env file. Never commit secrets. To use another [compatible API](https://docs.ollama.com/api/openai-compatibility), set AI_URL to the full trusted chat completions URL and set AI_MODEL. Set AI_KEY if needed. AI_TIMEOUT is in seconds with a default of 4 and maximum of 12.

**Usage matters.** The built-in Gemini endpoint defaults to the [free profile](README.md#gemini-free-profile). It caps server attempts at 12 per rolling minute and 440 per rolling day. With the standard profile a 2.5-second simulator attempts about 24 commentary calls per minute or 34,560 per full day, plus chat, Q&A and recaps. Review provider limits and set a spending cap before leaving the server running. A configured hosted provider receives delivery fields, question text, and chat text for moderation. Keep email, password and bearer tokens out of chat.

**Confirm AI is active.** Run verify_ai.py. It uses synthetic input to test commentary, intent classification, refusal, both moderation outcomes and three highlights. In the browser, wait for a new delivery with the AI marker. Check the last few entries of the balls array in GET /api/matches/demo/state for source=model. Avoid downloading the full replay history on a long-running server. A source=model_cache patch reuses a prior model selection with new match facts. The first source=local line is expected while inference is pending. Authentication, quota or format failures can leave the local line in place. Model-enabled chat returns 503 on moderation failure. Do not claim live AI on a rules-only run.

## 2. Set up an admin only if needed

Set ADMIN_EMAIL and ADMIN_PASSWORD before starting the server. Choose an unused email and a unique password of 12 or more characters. The server creates this account once. Restarting with a different password does not change the stored account. An existing fan is never promoted automatically. No default admin password is included.

Use normal login, then send the admin token to POST /api/matches/demo/simulate to advance one random ball. The demo already runs every 2.5 seconds. With a fan token the response is 403. With no token it is 401. Never include an admin password in a public repository.

## 3. Prepare a repository

If you already cloned the GitHub project, skip this section. To restore the supplied Git bundle, extract the package and open PowerShell in the folder containing krikbuzz.bundle. The clone creates a separate working tree with the original commit dates. Keep the existing VS Code folder until you have compared any local edits.

```powershell
git clone krikbuzz.bundle krikbuzz-repo
cd krikbuzz-repo
git log --oneline
git status --short --branch
```

Review the code and make your own changes. Follow the employer’s rules on AI assistance. Create an empty repository in your chosen Git host. Use the HTTPS URL of your own repository when prompted.

```powershell
$remote = Read-Host 'Your empty repository HTTPS URL'
git remote set-url origin $remote
git push -u origin main
```

## 4. Deploy the web service

One option is [Render Web Services](https://render.com/docs/web-services), which supports [WebSockets](https://render.com/docs/websocket). The provided [Blueprint](https://render.com/docs/blueprint-spec) requests a paid starter service and a 1 GB persistent disk. Review the price before approving anything. A [persistent disk](https://render.com/docs/disks) is important because the default filesystem can be replaced during a deploy.

1. Connect the repository containing Dockerfile and render.yaml at the root. In Render select New, then Blueprint. Review the web service and disk.
2. Enter AI_MODEL and AI_KEY as secret configuration. The default provider is Gemini. Other compatible hosted providers also require their AI_URL. A local Ollama address on your laptop will not work from the host.
3. Keep one instance. Mount the disk at /data and set DB_PATH=/data/krikbuzz/score.db. The Docker entrypoint creates the directory and drops privileges before serving. Keep SIMULATOR=1 and use /api/health for health checks.
4. Deploy and check the generated HTTPS URL from an incognito window. The same origin serves /, /api and /ws. Verify that your reverse proxy supports WebSocket upgrades. Redeploy once and confirm that seq continues and your previous login works.
5. If using another host, choose an always-on Docker web service with an attached writable volume and WSS. The app reads PORT and binds to all interfaces in the container. A sleeping service may fail the live test.

### Keeping the demo healthy through 31 January 2027

Keep the service running continuously and confirm that the account and project will remain active. Set alerts for downtime, disk usage and API quota. A successful health check establishes HTTP reachability only. To check the simulator as well, read /api/matches twice at least five seconds apart and confirm that matches[0].seq increases.

At a 2.5-second cadence, the simulator writes about 34,560 deliveries per day. A local 18,000-delivery SQLite sample projected roughly 672 MiB for 41 days of ball and event data with commentary patches. This estimate excludes chat, additional users, prediction volume, WAL overhead and backups. Check actual usage regularly and increase disk capacity before it fills. Keep an external backup and test its recovery. At the same cadence the uncapped standard profile may receive about 1.42 million commentary requests over 41 days. Verify the provider quota and budget before enabling continuous AI.

## 5. Verify the actual public URL

From the extracted project with Python dependencies installed, enter your full public HTTPS base URL. Only test a deployment you control. Keep the client and server clocks synchronized.

```powershell
$site = (Read-Host 'Public HTTPS base URL').TrimEnd('/')
Invoke-RestMethod "$site/api/health"
Invoke-RestMethod "$site/api/matches"
.\.venv\Scripts\python.exe verify_live.py $site --clients 50 --balls 10
```

Check 500 ordered messages across 50 clients, no missed deliveries, a sub-second maximum and three or more replayed balls before live traffic. A test on localhost only measures local performance. Also verify sign-up, locking, 422 abuse, leaderboard updates, model-backed answers and reload recovery on the public site.

## Optional two-instance Redis demo

```powershell
docker compose -f compose.yaml -f compose.redis.yaml up --build -d
docker compose -f compose.yaml -f compose.redis.yaml logs -f web second
```

Open http://127.0.0.1:8000 and http://127.0.0.1:8001 together. Compare footer sequences and send a chat message from one to the other. Only the first instance simulates. Each instance reads the shared local SQLite event log in order. Redis publish/subscribe wakes peers immediately. A 250 ms catch-up loop handles missed notifications. To verify Redis specifically, run the command below while play continues. Expect increasing event IDs.

```powershell
docker compose -f compose.yaml -f compose.redis.yaml exec redis redis-cli SUBSCRIBE krikbuzz:demo
```

Both containers must share the same local Docker volume on one host. Avoid network-mounted SQLite for separate hosts. Move the authoritative store to a shared transactional database before scaling across machines. The two-instance fallback test runs without Redis. A live Redis run is an additional integration check.
