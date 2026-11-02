# Backend tests: how to run them

Use `scripts/test.sh` (repo root). It runs pytest inside the running backend image with **your checkout mounted
read-only**, in up to 4 parallel workers, each with its own throwaway database. Nothing touches production, nothing
is shared with other sessions, and the databases are dropped when the run ends.

```bash
scripts/test.sh --changed                 # tests related to your change (default for small edits)
scripts/test.sh --changed origin/main     # same, against another base
scripts/test.sh tests/test_a.py tests/test_b.py   # explicit files
scripts/test.sh --all                     # everything, 3,250+ tests (about 8 min on the VPS, see budgets)
scripts/test.sh --list --changed          # show what would run and why, do not run
scripts/test.sh --root /opt/carboncraft-worktrees/x --changed   # another worktree (default: cwd's git toplevel)
scripts/test.sh -v tests/test_a.py -- -k name -x                 # -v: tracebacks for new failures; after `--`: pytest args
```

`--changed` compares with the merge-base of HEAD and the git_sha in the newest `output/releases/*.json` manifest
(fallback `HEAD~1`), then selects tests that were changed or that import a changed module, directly or through
`backend/app` imports. Prompt/business data (`customer_pilot_*.json`, `*_brain.py`, `*_prompt.py`) also selects the
prompt, owner_brain, flow, lessons, founder_rulings and policy tests. Heavily shared modules (imported by more than
10 others) select their direct importers only. When unsure, name the files yourself or use `--all`.

## Budgets (what to run when)

| Change | Run | Expected |
|---|---|---|
| Prompt, copy, one-module fix | `--changed` | 1 to 2 min (touching customer_pilot_brain.py: 14 files, 95 s) |
| Several modules, a feature | `--changed`, then the files you touched | 2 to 4 min |
| Money, sending, schema, conftest, release | `--all` | about 8 min |

Do not run the whole suite one file at a time (that was about 52 min): every file paid about 10 s of import cost.
Do not run it with plain pytest in one process either; use the runner so each worker gets its own database.

## Skips

About 30 tests stay skipped on purpose: opt-in suites (growth SQL fixture, Redis socket, phone migration URL). The
summary prints the top skip reasons; a new large skip count usually means a database-name guard no longer matches.

## Results and known failures

The summary lists failing files, then **NEW FAILURES** and **FIXED** separately. Failures listed in
`backend/tests/KNOWN_FAILURES.txt` (one node id per line, `# reason` after it; `file.py::*` for a whole file;
`file.py::<collection>` for an import error) are code bugs we have chosen not to fix inside a test change. The exit code
is non-zero only for NEW failures. When you fix one, delete its line (the runner tells you: "FIXED").

## Rules that keep it valid

- One pytest process per worker runs many files. `conftest.py` re-installs the session event loop around each test
  because `asyncio.run()` (used by a few tests) leaves the thread with no loop; do not remove that fixture.
- Postgres-backed tests only run on a database whose name ends in `_customer_pilot_test` (other suffixes: see the
  `endswith` guards in the test files). The runner creates the right one per file; never point tests at a real DB.
- Each test module should create the schema it needs (`Base.metadata.create_all`) in a fixture and not rely on order.
- Worktrees need nothing special: the runner creates the empty `backend/uploads` the app mounts at import.
