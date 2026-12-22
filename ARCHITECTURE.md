# Krikbuzz Live architecture

One Python process serves the website, handles the HTTP contract and publishes live match events. The match ID `demo` is stable. A separate game number distinguishes repeated T20s. Every delivery, including an extra, advances the match-wide sequence exactly once.

## From a delivery to a phone

```mermaid
flowchart TD
    Sim["One simulator per match"] -->|"Every 2.5 seconds"| Engine["T20 scoring engine"]
    UI["Mobile or desktop browser"] -->|"HTTPS"| API["aiohttp routes"]
    API -->|"Admin simulation"| Engine
    Engine -->|"Atomic delivery and settlement"| DB[("SQLite WAL")]
    API <-->|"Auth, picks, chat and reads"| DB
    DB -->|"Committed events in ID order"| Hub["WebSocket hub"]
    Hub -->|"Ordered WSS messages"| UI
    Engine -->|"After broadcast"| AI["Background commentary and recap"]
    AI -->|"Validated changes"| DB
    AI <-->|"Constrained choices"| Model["Configured LLM"]
    API <-->|"Ask and moderation"| Model
    Hub -.->|"Optional event ID"| Redis["Redis Pub/Sub"]
    Redis -.-> Peer["Second hub"]
    DB -->|"Shared event log"| Peer
```

The default deployment uses one instance and a local persistent disk. The optional second instance uses the same host and shared local volume, with its simulator disabled. Each hub checks the event log every 250 ms as a fallback when a Redis notification is missed. Redis carries a wake-up ID. SQLite supplies the ordered payloads. The server trims old event notifications periodically and keeps the underlying delivery log.

1. **Apply the outcome.** The simulator calls the same scoring code as the admin endpoint. A delivery updates the current batting pair, bowling figures, legal balls, wickets, run rate, target and innings status.
2. **Commit before publication.** A write transaction inserts the ball, updates the scorecard, settles or voids picks when appropriate, saves any initial recap and records ordered events. Failure rolls back the transition.
3. **Fan out.** The hub serializes each broadcast once, then queues the same string per socket. Every socket has a single writer. A slow consumer cannot hold the fan-out loop while its socket drains.
4. **Enrich asynchronously.** An immediate local line travels with the ball. The model can later replace it through a separate commentary event keyed by sequence. A late patch cannot increment the score.

## Recovery during live play

```mermaid
sequenceDiagram
    participant F as Fan
    participant H as Hub
    participant D as Database
    participant S as Simulator
    F->>H: Connect with since=120
    H->>H: Subscribe and create queue
    H->>D: Read current sequence
    D-->>H: Cutoff 123
    H->>D: Read 121 through 123 in order
    S->>D: Commit 124
    D-->>H: Event 124
    H->>H: Queue 124
    D-->>H: Replay rows
    H-->>F: 121, 122, 123
    H-->>F: 124
```

A connection subscribes before capturing its cutoff. This closes the race where a ball might otherwise arrive after a history query but before subscription. The sender reads pages of 128 rows up to that cutoff, then drains the queue. It skips duplicates and fills gaps from storage. The browser also checks that each new sequence equals the previous one plus one. A queue at 256 events triggers a close with code 1013. The client backs off and reconnects with its own cursor.

The public HTTP replay has an independent cutoff and streams large ranges as a JSON array. The app keeps up to 360 recent balls for the current game. The dashboard requests extra state and chat synchronization through `details=1`. Chat recovers its latest 50 messages. Commentary updates are stored on the original delivery and can be read through HTTP. The complete ordered replay guarantee applies to deliveries.

## Stored records

The schema lives in [store.py](store.py). Column sets below describe keys and relationships. Only references from a user ID to users are declared SQL foreign keys. Match relationships are enforced by the single-match application.

| Table | Primary key | What it records |
| --- | --- | --- |
| users | id | Unique normalized email, name, salted scrypt password hash and role |
| sessions | digest | Token digest, user ID and expiry in Unix seconds |
| matches | id | Current JSON scorecard, game, innings, target and last sequence |
| balls | match, seq | Game, innings and the persisted delivery payload, including the latest commentary |
| predictions | match, game, innings, over, uid | Bucket, actual runs, points and void flag |
| chat | id | Match, user, moderated text and millisecond timestamp |
| summaries | match, game, innings | Three verified highlights and their source |
| events | id | Ordered notification type, reference and optional JSON payload |

The delivery primary key supports range replay. Separate indexes support current-game reads, recent picks by fan and chat rate checks. Scorecards are materialized during the same transaction as the corresponding ball. The leaderboard sums non-null points and sorts ties by exact hits, display name and user ID.

## Domain rules and trust boundaries

### Scoring and predictions

Six legal balls make an over. A wide or no-ball adds one extra and locks a newly started over immediately. Both leave the legal count unchanged. The first subsequent legal ball after a no-ball is a free hit. The simulator models bowled dismissals. It omits run-outs, byes and bat runs on no-balls. At 7.3 overs, 45 legal deliveries have been bowled. A score of 75 gives a current run rate of 75 × 6 ÷ 45 = 10.00.

Use the one-based `nextPrediction` object returned by the server. The server checks the open window and inserts the pick under the same write lock. A composite primary key prevents duplicates even from two tabs. The browser sends the optional game field to reject stale submissions after a loop. Buckets 0–5, 6–10 and 11+ are ordered. Distances 0, 1 and 2 earn 10, 3 and 0 points. For an over of 12 runs, a 6–10 pick earns 3 points. Picks for unfinished or unplayed overs are void. The sequence and cumulative leaderboard continue across games.

### Authentication and chat

Signup always assigns fan. Only the server can provision an admin. The simulator endpoint checks the stored role on every request. Password hashing runs off the event loop with bounded concurrency. A random bearer token expires in seven days. Its digest is stored in SQLite and logout revokes it. All socket traffic is read-only. User writes use HTTP with server validation.

The chat handler checks the previous ten seconds, performs moderation outside a write transaction, then repeats the count inside the insert transaction. This prevents simultaneous approvals from exceeding the five-message limit. Rejected abuse returns 422. An unavailable configured moderator returns 503. User-controlled text is escaped before rendering.

### Grounded AI

| Task | Input to model | Output accepted by server | Failure behaviour |
| --- | --- | --- | --- |
| Commentary | Delivery fields and permitted phrases | Exact composition from verified options | Keep the local line |
| Ask | Question and names of supported intents | One known key for a computed fact | Use supported local lookup or refuse |
| Chat | Submitted text after local abuse filtering | ALLOW or BLOCK | Reject unresolved moderation with 503 |
| Recap | Five facts computed from the finished innings | Three distinct valid indexes, including the final total | Keep the three local highlights |

An answer records the sequence of its snapshot. Top scorer compares all batting records with balls faced across the innings played, including dismissed players and ties. Model text never supplies a numerical statistic. This leaves a possible intent-classification error. A question about weather, another match or a future winner cannot be answered from the ball log. Background summaries have a separate 12-second timeout. The other model requests default to four seconds.

### Free Gemini quota

The server reserves attempts before sending requests. A short SQLite transaction prunes records older than 24 hours, checks rolling limits and inserts an entry in `ai_calls`. Only a timestamp and task type are stored. Concurrent workers sharing this local file see the same budget. A 429 or an authorization failure pauses new provider calls for 65 seconds on that worker.

The `ai_phrases` table keeps an approved phrase index for each outcome, innings and phase (overs 1–6, 7–15 or 16–20). The index selects a line and optional suffix rendered from the new delivery. Cached patches carry `source=model_cache` on both the live stream and replay. This avoids stale names or scores. Fresh calls have priority only on cache misses. See the [limits and fallback behavior](README.md#gemini-free-profile).

## Trade-offs and growth

| Decision | Benefit for the demo | Limit and next step |
| --- | --- | --- |
| Local SQLite with WAL | Transactional recovery with one durable file set | Synchronous single-writer contention. Use partitioned PostgreSQL for multi-host writes |
| One match sequencer | Simple ordering across innings and games | A stopped simulator stalls play. Elect one fenced writer per match for failover |
| Bounded per-socket queues | A slow phone cannot stall its neighbours | Reconnect storms increase replay load. Add jitter, worker limits and indexed read replicas |
| Dashboard snapshots | Simple scorecard recovery | Large broadcasts. Push compact deltas and use snapshots on reconnect |
| Constrained model choices | Auditable facts and predictable fallbacks | Less varied prose, quota dependence and possible classification mistakes |

At 100,000 simultaneous sockets, first measure file descriptors, memory, queue depth, event-loop lag and network throughput. An illustrative 1 KB event per subscriber every 2.5 seconds already needs about 40 MB/s before TLS, chat and full snapshots. Split connections across workers behind a WebSocket-aware load balancer, move shared writes and throttles off individual workers, cache rankings and isolate replay traffic. Keep one ordered writer per match. Track p95 and p99 delivery lag, replay gaps, dropped connections, disk use and provider failure rates. The local 50-socket result provides no capacity guarantee for that scale.

## Verification

See [test results](TEST_RESULTS.txt), [contract tests](tests/test_app.py), [recap regression tests](tests/test_recap.py) and [temporary account tests](tests/test_review.py). Run [verify_live.py](verify_live.py) against the actual deployed origin with synchronized clocks. Run [verify_ai.py](verify_ai.py) with the provider configuration used by the deployment. Local mock tests establish the application behaviour independently of provider availability.
