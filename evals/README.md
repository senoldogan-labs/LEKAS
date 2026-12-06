# Live eval scenarios

Run with `uv run lekasd eval --daemon http://127.0.0.1:8790 --scenarios evals/ [--tag browser] [--repeat 3] --out report.json [--baseline old.json]`.
Exit code: 0 when every run passed every check and nothing regressed, 1 when a check failed or a scenario regressed
against the baseline, 2 when the daemon is unreachable.

**The memory scenarios must run against a daemon on a throwaway `LEKAS_HOME`.** `memory-remember` saves the codeword
`turquoise-47` to the daemon's memory and `memory-recall` asks for it in a second run; both would otherwise write to
the owner's real memory. Scenarios run one at a time, in file-name order (`memory_1_*` before `memory_2_*`).

`{fixtures}` in a prompt becomes the `file://` URL of `tests/fixtures/browser`. The turn and time limits are first
guesses: baseline them live, then tighten.
