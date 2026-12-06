# Architecture

LEKAS is an always-on autonomous agent for one owner. It runs on the owner's Mac and is used from the Mac and an
iPhone. No other platform is a target. The bar is a plain, fast, result-first chat: a live one-line status, short
streamed answers, real work done, proof shown.

## Non-negotiables

- **Computer use:** see the screen and drive any Mac app (ScreenCaptureKit, Accessibility, CGEvent; AppleScript
  where an app has it).
- **Browser use:** Playwright driving Chrome.
- **Speed:** budgets measured by benchmarks in the repo, run nightly on the Mac: time to the first status line,
  first streamed token, screenshot→action step, browser open→first action, app cold start, chat scroll hitches.

## Shape

```
iPhone app ─┐                               ┌─ Claude Agent SDK → Claude Code (pinned)   engine
            ├─ HTTPS + SSE ─── lekasd ──────┤    built-ins: Bash, Read, Edit, Grep, Web
Mac app   ──┘   (openapi.json)  (Python)    └─ LEKAS MCP server (in-process): browser, computer use, memory,
                                                 schedules, vault, mail, notify, ask-owner
```

- **Daemon `lekasd`:** Python 3.13, uv, FastAPI, Pydantic, SQLite, structlog; a launchd user agent on the Mac.
  `lekas.core` holds pure models and decisions; adapters hold every side effect.
- **Engine:** the Claude Agent SDK driving a pinned Claude Code CLI on the owner's Claude plan. LEKAS writes no agent
  loop of its own. Claude Code's built-in tools do shell, files and web, with its sandbox on. LEKAS's own tools reach
  it as one in-process MCP server. `can_use_tool` gates only payments. When the plan limit hits, work waits for
  `resetsAt`. A CLI upgrade is a PR whose CI runs a smoke run. If plan terms change, a written runbook moves the
  engine to an API key.
- **Reliability:** a step that stays silent is cut, the network is checked, and runs resume after a daemon restart.
- **Apps:** one SwiftUI app for macOS and iOS. `apple/LekasKit` holds the platform-free parts (models generated from
  `openapi.json`, the SSE parser, view-state reducers) and is tested on Linux. The network transport is Darwin-only
  behind a protocol. The phone reaches the Mac over Tailscale with a token from first pairing; APNs for push.
  Reconnecting, cursors, idempotent commands and the outbox: docs/connectivity.md.
- **Contract:** FastAPI's OpenAPI schema is committed as `openapi.json`; a test fails when it drifts from the code.

## Core v1

1. One chat: streamed answers, live status line, an A/B/C card only when a wrong guess would waste real work.
2. Runs with a record the owner can open: steps, tools, cost, proof.
3. Tools: Claude Code built-ins, browser use, computer use, mail (IMAP/SMTP), vault logins.
4. Schedules and watchers.
5. Memory with provenance.
6. Payment approvals (Face ID or passkey yes, every mode). Nothing else asks.
7. Push to the iPhone and Mac notifications.
8. Settings: model choice, phone link, permissions.

v1 is done when a real job application runs end to end on the owner's Mac (browser, vault, files, schedule) and a
morning mail brief arrives on the phone.

Parked until usage asks for them: meetings, trading, social posts, iMessage, voice, video, travel, payment
execution, a self-improvement loop, team bots, plugins, a second engine. Dot's live data (2026-11-29..12-06, 1467
runs, 30,062 tool calls) showed zero use of most of these.

## Decisions and their reviews (2026-12-06)

Two independent reviews (architecture red-team; CI and rules) agreed with changes, folded in above:
- Use Claude Code's built-ins instead of re-wrapping shell/files/web; Dot's bridge for them made its runner 2,385
  lines. Own reducer loop and own verify machinery dropped.
- LekasKit is Linux-testable only for pure code: URLSession streaming exists only on Apple platforms.
- A SwiftUI chat on the Mac is unproven: the first work item is a spike (200-turn chat with code blocks and tables
  streamed at ~50 tok/s, scroll-back, selection) measured on the real Mac and iPhone. If it stutters, answers render
  in TextKit 2 views.
- Repo in an organization for the merge queue; one always-running `ci` check that aggregates path-picked jobs.
- Open dissent: agents push as the owner for now (owner's choice), so "agents cannot bypass rules" and
  "owner-only paths" rely on the agents following AGENTS.md until a GitHub App identity is added.
