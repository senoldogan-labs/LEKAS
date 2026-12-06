# Connectivity and sync

How the apps reach the daemon, stay in sync, and recover from every break without losing or doubling anything. Each
rule below names the failure it answers; a change to this design updates this file in the same PR.

## The path

```
iPhone / Mac app ── HTTPS (Tailscale serve, tailnet only) ── 127.0.0.1:8790 lekasd
```

- **Tailscale carries the network:** WireGuard encryption, NAT traversal, a stable name
  (`<mac>.<tailnet>.ts.net`), a real TLS certificate through `tailscale serve`, and only the owner's devices on the
  tailnet. LEKAS adds no TLS, VPN or relay of its own.
- **The daemon listens on 127.0.0.1 only.** It never binds 0.0.0.0 or the LAN address. `tailscale serve --bg
  --https=8443 http://127.0.0.1:8790` exposes it to the tailnet alone. On the Mac, the app talks to 127.0.0.1
  directly.
- **Every request carries a paired device's token** (docs: C8, `server/auth.py`), loopback included. Tailscale is the
  wall; the token is the door: local malware on the Mac, or a shared tailnet node, still cannot drive LEKAS.
- **Port 8790.** Dot's daemon still holds 8765 during the overlap, and another local service on the owner's Mac holds 8780. Tailscale serve offers HTTPS only on 443, 8443 and 10000; 443 is Dot's, so LEKAS uses 8443.

## Streams and cursors

- **Run events** have a per-run, gap-free, increasing `seq` (store-assigned). `GET /runs/{id}/events?after=N`
  replays from the store, then follows live, without a gap or a duplicate at the seam. The SSE `id:` is the seq, so
  `Last-Event-ID` resumes too. The client keeps the last seq per open run, drops any event at or below it, and refuses one above
  `lastSeq + 1` (a gap: nothing is folded in, the connection resumes with `?after=lastSeq`), so a skipped event is never papered over.
- **Answer text is batched at the engine, before the store and the wire:** the first text of a turn goes out at once,
  later adjacent pieces merge until 50 ms pass or 2 KB collect, and any other event (status, tool, limit, finished)
  flushes the waiting text first. A fast model so costs a few rows and frames per second, not one per token, and `seq`
  stays gap-free because it is assigned after batching.
- **Replay is paged:** the daemon captures the run's newest seq (its high-water mark), reads the store in pages of 500
  rows by the `(run_id, seq)` index up to it, then drains live events with the same seq dedupe. A long run never
  loads whole. The response carries `X-Lekas-High-Water: <seq>` (-1 for a run with no events): the client has caught
  up once it holds that seq, and missed nothing when the header does not exceed its cursor.
- **The run list** has its own cursor: every change to a run's summary (created, state, title) takes the next value
  of one global `revision`. `GET /changes?after=R` streams summaries changed after R. Global event ids are not used
  for ordering across runs: they are not meaningful between runs.
- **Heartbeat:** every open SSE stream sends a `: ping` comment every 15 s. The client counts a stream silent for 35 s
  as dead and reconnects. A reverse proxy must not buffer: responses carry `Cache-Control: no-cache` and
  `X-Accel-Buffering: no`.
- **Slow readers:** each follower has a bounded queue (1,000 events). A follower that falls behind is closed. It
  reconnects with its cursor and loses nothing, because the store has every event.

## Commands are idempotent

The client may send any command twice: after a timeout, a reconnect, or an app restart.
- `POST /runs` and every other create carries an `Idempotency-Key` (a UUID the client makes when the owner presses
  Send). The same key within 24 h returns the first result. A retried send never starts a second run.
- Stop, approve and delete are idempotent by meaning. Stopping a finished run answers with its current state. Deleting
  a missing memory is a 404, and the client treats it as done.

## The outbox

What the owner sends while the daemon is out of reach waits in a persisted outbox on the device, in order. It is
sent when the daemon answers again, and it survives an app kill. The chat shows such a message as "Gönderilecek" and
never as sent until the daemon returns its run id. The owner can delete a waiting message before it goes.

## Reconnecting

| Event | What the client does |
|---|---|
| Network path becomes usable (NWPathMonitor), app comes to the foreground, Tailscale reconnects | Reconnect at once, no backoff |
| Request timeout, connection reset, 5xx, 502/503 from Tailscale serve, stream silent 35 s | Retry with exponential backoff and full jitter: 0.5 s doubling to 30 s |
| No usable network path | No retries; show "Bağlantı yok"; wait for the path |
| 401 | Stop retrying; show "Bu cihazın bağlantısı kaldırıldı" and offer pairing again |
| 4xx other than 401, 408, 429 | No retry; show the error with its detail |
| 429 | Retry after `Retry-After` |
| Daemon unreachable for more than 60 s | Show "Mac'e ulaşılamıyor" with the time last reached, and the likely cause (Mac asleep, Tailscale off on the phone) |

After any reconnect the client fetches in order:
1. the changes since its revision;
2. each open run's events since its seq;
3. the outbox.

## The Mac side

- **Sleep:** while a run is active, the daemon holds a power assertion (no idle sleep, `IOPMAssertionCreateWithName`)
  and releases it when the last run ends. A closed lid on battery still sleeps. The phone then shows "Mac uyuyor".
- **Daemon restart (update, crash):** streams end. Runs that were running are recorded as interrupted (C3), and
  clients reconnect with their cursors. `GET /health` returns the version and the API contract version. An app built
  for another major contract version says so instead of misreading events.
- **Engine-side network:** the Claude Code CLI retries its own API calls. A step silent past its budget is cut, and
  the run reports it.

## iPhone background

iOS ends streams when the app goes to the background. Coming back runs the reconnect steps above. While the app is in
the background the owner learns of a finished run or a question through push (APNs), not through a stream.

## Tested by

- Server: replay/live seam with events landing during replay; resume by `Last-Event-ID`; heartbeats; a bounded queue
  closing a slow follower; an idempotent `POST /runs` under a duplicate key; the change feed after restarts.
- LekasKit (pure, Linux): the reconnect policy (backoff, jitter bounds, which errors retry), cursor merging and
  dedupe, and the outbox state machine, each driven by a fake clock.
- Live on the owner's devices: a real run streamed through Tailscale serve, cutting Wi-Fi mid-answer, switching to
  cellular, backgrounding the app, and restarting the daemon mid-run. Each must end with the full answer once, and no
  duplicate run.
