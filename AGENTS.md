# LEKAS

An always-on autonomous agent for one owner, on macOS and iOS only. Python daemon `lekasd` (`src/lekas`) and one
SwiftUI app for Mac and iPhone (`apple/`). Design: [docs/architecture.md](docs/architecture.md).

## Commands

```bash
uv sync                                        # setup
uv run ruff format --check src tests scripts   # format
uv run ruff check src tests scripts            # lint
uv run basedpyright                            # types (strict)
uv run lint-imports                            # layer boundaries
uv run python scripts/limits.py                # file/function size, no defaults in core
uv run pytest -n 2 -m "not macos"              # tests (the owner's Mac is small: -n 2-4 locally)
uv run lekasd openapi > openapi.json           # refresh the API contract after an API change
swift test --package-path apple/LekasKit       # Swift package (also runs on Linux in CI)
```

Every test and every `lekasd` you run uses a throwaway `LEKAS_HOME` (tests enforce it).

## Rules

The product is the core list in docs/architecture.md. Everything below is checked by a tool unless it says
otherwise.

Scope
- A new capability needs an issue with who asked and how we will know it works, and the owner's yes. At most two
  `feat` PRs are open at once (CI).
- Done means it works on the owner's real Mac or iPhone, with a run id or screenshot on the issue. Merged is not
  done. PRs say `Refs #n`, not `Closes #n` (prose; the owner closes).
- Delete what a change replaces in the same PR. CI writes the net line count into the job summary.

Code
- Files ≤ 400 lines, functions ≤ 60 lines, complexity ≤ 10 (limits.py, ruff).
- `lekas.core` is pure: no I/O, no other LEKAS layer, no default parameter values (lint-imports, limits.py).
  Side effects live in thin adapters at the edge.
- Strict types: no `Any`, no untyped dict/list, typed models for structured data (basedpyright strict).
- One function, one job; no boolean mode flags (ruff FBT). No silent fallbacks, no blanket excepts (ruff BLE, S110).
  Raise specific errors with the request, status and body in the message.
- Repo text is English. Every UI string is Turkish-first in the app's string catalog.
- `apple/LekasKit` imports no SwiftUI, AppKit, UIKit, Combine, os or Foundation networking: it must build on Linux
  (CI). Platform code lives in the app targets.
- Changes to lists, streaming or animation state their measured cost (hitches, CPU, memory) on a real device (prose).

Tests
- Tests run on Linux by default. A test that needs a real Mac is marked `@pytest.mark.macos`; it runs nightly and on
  the owner's Mac before a deploy.
- Real calls beat mocks; fakes only at adapter boundaries. Unit tests only for pure functions.
- A flaky test is quarantined the same day with a date and an issue, and fixed or deleted within a week.

Flow
- One item = one branch = one PR, ≤ 400 changed lines without generated files, Conventional Commit title (CI).
- Open the PR, then `gh pr merge --auto --squash --delete-branch`. The merge queue merges it when `ci` is green.
- Never push to main, never force-push (ruleset). No co-author or generated-by lines.
- A red main is fixed first: revert the breaking PR, then fix forward.
- Deploys to the owner's Mac and iPhone happen at most twice a day, from a green main.

Owner-only paths (CODEOWNERS; also need an independent security review): `.github/`, `AGENTS.md`, the updater and
its launchd plist, entitlements/Info.plist/signing, the sandbox profile, approvals and payments, auth and pairing,
the vault, database migrations.

## Gotchas

- Agents never run the macOS `security` command or touch the real Keychain: a missing keychain path silently falls
  back to the owner's login keychain.
- Chrome started by LEKAS needs `--use-mock-keychain`, or the owner sees "Keychain Not Found" with a reset button.
- Claude Code runs: strip `ANTHROPIC_API_KEY` (or it bills the key, not the plan), pass `setting_sources=[]`, pin the
  CLI. The owner's account switcher kills `claude ... stream-json` processes: SIGTERM on every run in the same second
  is that, not a LEKAS bug.
- Never put destructive command strings in a heredoc or shell probe; write such test cases to files. Run probes in a
  fresh `mktemp -d`.
- The owner's Mac has 10 cores and 17 GB: at most one Xcode build or simulator at a time; delete derived data after.
- Never quit TextEdit in a test (its restore sheet can delete the owner's documents).
