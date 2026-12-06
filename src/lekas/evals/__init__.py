"""Live evals, adapter part: run scenarios against a daemon over HTTP and score them with `lekas.core.evals`.

Imports `lekas.core` and httpx only; never the server, engine or store (the daemon is a black box behind its API).
"""
