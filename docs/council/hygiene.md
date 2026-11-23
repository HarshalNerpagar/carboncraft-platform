# Council workstream B: hygiene (2026-11-23)

Branch `council/hygiene-20261123`, based on `rollback/pre-council-20261123` (7991352).
Live actions were taken under the written allow-list. The full timestamped log is on the VPS at
`/root/council-20261123/hygiene/ACTIONS.log`, and backups of everything changed are in `/root/council-20261123/hygiene/backup/` (dir 0700).

Evidence: P3 §7 (engineering agent, watchdog); P4 §1.6, §5–6 (token, backups, disk, metrics table); C3 play 9; C5 Phase 0.

## 1. Summary

| # | Item | Status | Result |
|---|---|---|---|
| 1 | Disarm engineering supervisor | **DONE (live)** | `auto_release` false; DB `customer_pilot.engineering_enabled` false; unit stopped and disabled; 0 claim POSTs since |
| 2 | Secrets permissions | **DONE (live)** | `/root/.ghtok` 0644 → 0600; 15 secret-bearing files under `output/` → 0600; no world-readable file there holds a live secret |
| 3 | Disk reclaim | **DONE (live)** | `/` went from 90% to **81%** (20 GB → **39 GB free**); 19.5 GB reclaimed |
| 4 | watchdog_health_metrics retention | **DONE, space NOT yet reusable** | 8,774,476 rows deleted (9.6M → 822,854). VACUUM ran, but 2 leaked backend transactions block cleanup (§3.4). |
| 5 | Offsite backup diagnosis | **DONE (read-only)** | The offsite host's own workloads filled its disk (99%, 1.1 GB free). Fix options in §4. |
| 6 | Release test gate | code, commit b57f623 | `release-backend.sh` runs `test.sh --changed`; `--skip-tests` is logged loudly |
| 7 | Backups include the repo and pilot state | code, commit b57f623 | git state every tier; full `git bundle --all` in weekly and manual; pilot state every tier except hourly |
| 8 | Wire watchdog retention daily | code, commit b57f623 | APScheduler cron at 21:15 UTC uses `metrics_retention_days` |

## 2. Before and after

| Metric | Before | After |
|---|---|---|
| `/` usage | 86% (29 GB free) at session start. 90% (20 GB free) just before reclaim, after 7 council worktrees were created (~1.3 GB each) | **81% (39 GB free)** |
| Docker build cache | 1.154 GB | 0 |
| Docker images | 129 | 104 (25 aborted or superseded release builds removed; only 47 MiB freed, because the layers are shared) |
| Stale worktrees | 15 non-council worktrees | 1 (`studio`, which has an uncommitted change) |
| `watchdog_health_metrics` rows | 9,597,330 (min Dec 13 2025) | 822,854 (min Oct 24 2026) |
| `watchdog_health_metrics` on disk | 2,530 MB | 2,530 MB. Plain VACUUM never shrinks the file; space is reusable once §3.4 is cleared. |
| Engineering supervisor | active, enabled, `auto_release: true`, `engineering_enabled: true` | inactive, disabled, both false |
| `/root/.ghtok` | 0644 | 0600 |

## 3. Action log summary (UTC, 2026-11-23)

### 3.1 Engineering supervisor (13:31)
- Backups: `backup/mira-engineering.json.orig`; `backup/system_settings_customer_pilot.id1.raw.json`, the full JSON, plus a COPY-escaped copy; `backup/engineering-service.state` (was `enabled`, `active`).
- `/etc/carboncraft/mira-engineering.json`: `auto_release` true → false. There is no `enabled` key. The file is rewritten atomically and stays at mode 0600.
- The DB key was found in code: `customer_pilot_engineering.py:32,55,120` reads `pilot.config()`, which is `system_settings.customer_pilot` for `id=1` (jsonb).
  ```sql
  UPDATE system_settings SET customer_pilot = jsonb_set(customer_pilot, '{engineering_enabled}', 'false'::jsonb, false)
  WHERE id = 1 AND customer_pilot ? 'engineering_enabled';   -- UPDATE 1
  ```
  A diff of the full JSON before and after shows that only `engineering_enabled` changed.
- `systemctl stop` and `systemctl disable carboncraft-mira-engineering.service`: it is now inactive and disabled. It has no reverse dependencies besides `multi-user.target`, and no other unit, timer or cron references it. The backend logs show 0 `engineering/claim` calls since the stop (it was polling 180 times an hour).

### 3.2 Secrets (13:35)
- `chmod 600`: `/root/.ghtok` (was 644) and `/root/.git-credentials` (already 600, empty file).
- I scanned `output/` (`secscan.py`) for patterns only; no values were printed. 136 files had secret-like patterns. All `ghp_`, Meta `EAA…` and `refresh_token` hits were **already 0600**.
- None of the world-readable hits contained a value from the live `.env` or from any running container's environment (I compared values against hashes). They were source-code copies, test-DB URLs and old website env files.
- I still set the following to 0600 (prior modes are in `backup/modes-before-chmod.txt`):
  - `homepage-transfer-video-20261007/source/.env.local` (has `RAZORPAY_KEY_SECRET`/`WEBSITE_API_KEY` fields; not the live values);
  - 2× `metalexpress-pickup-production-20261010/website-release/*/DEPLOY.md`;
  - 12 `run-tests.py`/`test-upgrade.py` scripts that embed test-DB passwords.
- Nothing was moved or deleted.
- **GitHub tokens on the box** (prefix and location only):

  | Token | Type | Where | Used by |
  |---|---|---|---|
  | A | `ghp_` classic PAT | `/root/.ghtok` (now 0600) | `release-backend.sh:165` pushes rollback tags to `gh` |
  | B | `ghp_` classic PAT | `/opt/carboncraft/.env` `GITHUB_TOKEN` (0600), plus 2 copies in `output/*/environment.rollback.private` (0600) | `scripts/deploy.sh` (legacy). No running container receives it. |
  | C | `gho_` OAuth (gh CLI) | `/root/.config/gh/hosts.yml` (0600) | `gh` CLI |

### 3.3 Disk (13:36–13:41)
- (a) `docker builder prune -f`: 1.154 GB.
- (b) Images. Rules applied:
  - not used by any container (running or stopped);
  - ID, short ID, digest or ref not found in `output/releases/*.json`;
  - no `rollback` tag.
  - Extra-conservative, also kept: anything referenced by `output/**/compose*|rollback*` files, `:latest`, and Dockerfile `FROM` bases.

  This gave 26 candidates (the list is in `image-candidates.txt` and the log). I removed 25 by ID without `-f`: aborted or superseded `rel-*` builds from Oct 27, Nov 2 and Nov 3, and 4 Oct 4 ad-hoc tags. I kept `node:22-bookworm-slim` by choice. This freed only 47 MiB, because release images are overlays on one chain.
- (c) Worktrees. Removed 14 with `git worktree remove`; their branches are kept. All were clean per `status --porcelain`, and each tip is an ancestor of `rollback/pre-council-20261123` or of a `gh/` remote branch:
  - `d02-website-20260914`, `ig-dm`, `mira-alerts`, `mira-facts`, `mira-multicard`, `mira-room`, `mira2`, `mira2-flow`, `mira2-learning`, `mira2-review`, `mira2-unstuck`, `mira2-video`, `test-speed`, `xau-usd-trader-20260914`.

  This freed 18.3 GB. Kept: `studio` (dirty), all `council-*` worktrees, and `/opt/carboncraft-catalogue-outreach`. I ran `git fetch gh` and `git fetch origin` (remote-tracking refs only) first.

### 3.4 Metrics retention (13:45–13:58)
- Backups:
  - a hard link, at no extra space, of the pre-delete full backup `backup/pre-retention-full-backup_20261123_190002.tar.gz`; its `postgres.dump` has all 9.6M rows;
  - an hourly rollup (count, avg, min, max per component, metric and hour) of the deleted rows: `backup/watchdog_metrics_hourly_rollup_pre_20261024.csv.gz` (1.9 MB, 147k rows).
- Delete, with a fixed cutoff of `2026-10-24 13:44:37+00`:
  - 20k rows per batch by ctid through `ix_watchdog_health_metrics_recorded_at`;
  - each batch is its own transaction with `statement_timeout=5s` and `lock_timeout=2s`, then a 0.5 s pause;
  - abort if a batch takes more than 5 s.
- v1 ran 266 batches (5.32M rows). Batch time crept from 0.2 s to 2 s because it re-walked dead index entries, so I stopped it between batches. v2, with a moving lower bound, ran 174 batches (3.45M rows).
- Total: **8,774,476**, which exactly matches the pre-count. The slowest batch took 2.99 s. There were 0 aborts and 0 lock waiters at any checkpoint.
- `VACUUM (ANALYZE)`:
  - The first try failed instantly with no effect. Parallel index vacuum needs about 200 MB of DSM, but the postgres container has `/dev/shm` = 64 MB (already 42 MB used).
  - The retry, `VACUUM (ANALYZE, VERBOSE, PARALLEL 0)`, still a plain VACUUM, succeeded, but reported **"0 removed, 8,774,476 dead but not yet removable"**.
- **Cause: 2 leaked production transactions.** Two `carboncraft_backend` (172.18.0.5) connections are `idle in transaction` (`ClientRead`) after `SELECT agents…`:
  - pid 1779079, open since 11:37 UTC;
  - pid 1795282, open since 12:10 UTC.

  They pin the cluster-wide xmin horizon, so **no table in the DB can be vacuumed**. `idle_in_transaction_session_timeout` is 0. I did not terminate them, because that is outside the allow-list.

  Note: `pg_dump` only dumps live rows, so the hourly and daily backups shrink from the next run regardless.

## 4. Offsite backup diagnosis (read-only)

- **Path:** cron `0 * * * *` (hourly), and the daily, weekly and monthly runs, call `scripts/backup.sh`, which calls `sync_to_offsite`, which calls `/opt/carboncraft/scripts/backup-offsite.sh`.
  - That script rsyncs `daily`, `weekly`, `monthly` and `manual` with `--delete` to `root@167.86.114.152:/opt/carboncraft-offsite` (the MetalExpress VPS), using the root ed25519 key.
  - Before syncing it refuses if remote `/` is at least `REMOTE_MAX_USE_PCT=85`.
- **Why it fails:**
  - The remote disk is **72 GB, 99% used, 1.1 GB free**.
  - The CarbonCraft mirror there is only 14.7 GB: daily 2.4 GB/6 files, weekly 6.5 GB/1, monthly 5.8 GB/1, so its newest daily is Nov 9.
  - The rest is the MetalExpress host's own work: `/srv/experiment-room` 13 GB (`renders` 5.5 GB, `productions` 3.1 GB), `/home/xroom` 16 GB (`sutra-wt` 6.4 GB, `.t3` 3.8 GB), `/usr` 9.7 GB, docker build cache 2.7 GB, `/tmp` 2.3 GB.
  - The first refusal was Oct 30 (86%). The last success was Nov 10 12:01. There are 584 `OFFSITE SYNC FAILED` lines.
- **Fix options** (founder chooses; the box belongs to another workload):
  1. **Free at least 11 GB on 167.86.114.152** so it drops below 85%: `docker builder prune -f` (2.7 GB), clear `/tmp/qa1` and similar (~1 GB), `journalctl --vacuum-size=100M`, and archive or delete `experiment-room/renders` and stale `sutra-wt` worktrees. Then run `/opt/carboncraft/scripts/backup-offsite.sh` by hand on the CarbonCraft VPS and check for `SUCCESS` in `/opt/carboncraft/logs/backup-offsite.log`. This is quick, but it will refill.
  2. **Recommended: add a dedicated target.**
     - A Hetzner Storage Box BX11 (1 TB, about €4/month) or Backblaze B2 (about $6/TB/month), with restic or rclone and encryption.
     - Keep the key in a password manager, off both VPSes.
     - Point `backup-offsite.sh` at it, or add it as a second target.
     - This also fixes the plaintext `.env` that currently ships unencrypted.
  3. Do **not** raise `REMOTE_MAX_USE_PCT`. That would fill the MetalExpress box to 100% and break it.
  4. Add a push alert on `OFFSITE SYNC FAILED`. Workstream E (sentinels) should own this; today it only goes to a log file.
- Size note: after item 4 the DB dumps shrink a lot, since the metrics were 71% of the DB. Item 7 adds about 2.5 GB to each weekly archive (git bundle), which means about 5 GB more on the offsite mirror. Size the new target with that in mind.

## 5. Code changes (commit b57f623)

### 5.1 `scripts/release-backend.sh`: test gate (item 6)
- The new `TESTS` stage comes right after the preflight git check, before the rollback tag, build or cutover. It runs `scripts/test.sh --root /opt/carboncraft --changed`.
  - The default base is the merge-base with the newest `output/releases/*.json` `git_sha`, i.e. the live release.
  - Throwaway DBs only.
- If `test.sh` exits 1 (new failures not in `backend/tests/KNOWN_FAILURES.txt`), the release dies with exit 3. If it exits 2 (runner could not run), the release also dies with exit 3. The output goes to `/tmp/release-tests-<ts>.out`.
- `--skip-tests` prints a banner on stderr and appends `ts slug sha user tests=SKIPPED` to `output/releases/skipped-tests.log`.
- The manifest gains `"tests": "passed"|"skipped"`. That is additive; `--rollback` and `test_tools.release_sha` only read `services`, `before`, `git_sha` and `released_at`.
- The help range was updated (`2,25p`).
- Note: today `--changed` selects 81 files, because the base is `eba86cd` and the committed Nov 3 live code counts as changed. Expect several minutes per release.

### 5.2 `scripts/backup.sh` (item 7)
- `backup_git_state` runs in every tier and writes:
  - `git-head.txt`: HEAD, branch, and `status --porcelain` with `output/` and `backups/` excluded (both are not git-ignored). It runs with `GIT_OPTIONAL_LOCKS=0`, so it never takes `index.lock`.
  - `git-uncommitted.diff`: `diff --binary HEAD`.
- `INCLUDE_GIT_BUNDLE`: weekly and manual tiers add `repo.bundle`, a full `git bundle create --all` followed by `bundle verify`, about 2.5 GB.
  - An incremental bundle (`--not --remotes`) measured 1.36 GB because of many unpushed local branches, so neither kind fits hourly or daily.
- `INCLUDE_PILOT_STATE`: every tier except hourly adds `pilot-state.tar.gz` (55 MB measured). That is `/var/lib/carboncraft-pilot` without `design-previews`, `.codex/generated_images`, `.codex/{tmp,plugins,cache}` or `studio-cache`. It includes `.codex/auth.json`, `usage-receipts`, `subscription-health.json`, `bridge-token`, `work` and `design-work`.
  - tar exit 1 ("file changed as we read it") counts as success.
- The manifest is v1.2 with `git` and `pilot_state` components. `restore.sh` ignores unknown files; restore by hand: `git clone repo.bundle`, `git apply git-uncommitted.diff`, `tar xzf pilot-state.tar.gz -C /var/lib/carboncraft-pilot`. Prefer a fresh Codex sign-in over restoring an old `auth.json`, because of refresh-token rotation.
- `MAX_TOTAL_GB=20` is unchanged. With bundles, the cap trims older hourly and daily archives sooner; the newest of each tier is always kept. Consider 28 GB, now that 39 GB is free.

### 5.3 `watchdog/app/main.py` (item 8)
- `prune_old_metrics()` deletes `HealthMetric` rows older than `settings.metrics_retention_days` (`config.py:204`, default 30). It works in batches of 20,000 by id, ordered by `recorded_at`, each batch its own transaction with a 0.5 s pause, and logs the count.
- It is registered in the existing `AsyncIOScheduler` as a cron job at 21:15 UTC (02:45 IST, clear of the backup times), with `max_instances=1`, `coalesce` and a 1 h misfire grace.

## 6. Tests

- Backend `scripts/test.sh --root …/council-hygiene --changed -j 2`: see §6.1. The branch changes no backend code, so the selection (81 files) is the shared council baseline.
- Watchdog prune: run in the real `carboncraft-watchdog:latest` image with the branch `app/` mounted, against a throwaway DB `hyg_wd_*_customer_pilot_test`, which was dropped afterwards. The docker client was stubbed; no socket was mounted.
  - Seeded 25 rows at 31–55 days old and 10 recent rows, with the batch forced to 7.
  - Result: 25 deleted over 4 batches, 10 kept, 0 old left; a second run was a no-op. **PASS.**
- APScheduler 3.10.4 in the image accepts the job (`cron[hour='21', minute='15']`).
- `backup.sh` functions were tested in a harness, not the full script, so no real backup or offsite sync ran:
  - the light git state against the live checkout worked, with no index writes;
  - the bundle path against a throwaway repo worked, and the bundle clones;
  - `pilot-state.tar.gz` came to 55 MB, contains `auth.json`, receipts and health, and has 0 images;
  - a missing pilot dir only warns;
  - 0 ERROR lines.
- `bash -n` passes on both scripts.

### 6.1 Backend baseline result
- `--changed -j 2` (81 files, run `t11231928496083`, 1861 s while other agents were also testing): **2034 passed, 2 failed, 0 skipped**.
  - The two failures were both in `test_customer_pilot_handback_integration_postgres.py`: `test_cancelled_inference_is_recovered_once_after_human_idle` and `test_private_reviewed_reply_does_not_create_temporary_human_control`.
- These are **not caused by this branch**. `git diff rollback/pre-council-20261123 HEAD -- backend customer-pilot` is empty.
- Rerunning that file alone (`-j 1`) gave **30 passed, 0 failed**. So they are load- or timing-sensitive flakes in the shared baseline.
- **Impact on the new release gate:** under heavy box load these two can fail a release. Rerun the release, or run that file alone to confirm. Use `--skip-tests` (logged) only as a last resort. Consider adding them to `KNOWN_FAILURES.txt` with reason "flaky under load", or fixing their timing.

## 7. Deploy steps (orchestrator)

1. **Live items 1–5 need no deploy.**
2. **Unblock vacuum, which is urgent because it blocks vacuum of every table:**
   ```sql
   -- confirm they are still idle-in-transaction from the backend, then:
   SELECT pid, now()-xact_start, state FROM pg_stat_activity WHERE state = 'idle in transaction' AND xact_start < now() - interval '10 min';
   SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE state = 'idle in transaction' AND xact_start < now() - interval '10 min' AND client_addr = '172.18.0.5';
   VACUUM (ANALYZE, PARALLEL 0) watchdog_health_metrics;   -- expect "8774476 removed"
   ```
   Then make it permanent: `ALTER ROLE carboncraft SET idle_in_transaction_session_timeout = '15min';` (new sessions only). Also find the leaking endpoint: it holds a session after `SELECT agents…` and is probably a streaming or long-poll route with `Depends(get_db)`.
3. **Release script and backups (items 6–7):** merge `council/hygiene-20261123` into the main checkout. Both scripts run from `/opt/carboncraft/scripts`, and no restart is needed.
   - Verify: `scripts/release-backend.sh --help | grep skip-tests`. The next release runs the gate.
   - After tonight's 20:30 IST daily: `tar xzf …/daily/latest.tar.gz -O --wildcards '*/manifest.json'` should show `"git": true, "pilot_state": true`.
4. **Watchdog (item 8):** overlay on the current image. The running code matches the repo exactly (21 files), so this ships only this diff.
   ```bash
   cd /opt/carboncraft
   docker tag carboncraft-watchdog:latest carboncraft-watchdog:rollback-pre-retention-20261123
   printf 'FROM carboncraft-watchdog:rollback-pre-retention-20261123\nCOPY app/ /app/app/\n' | docker build -t carboncraft-watchdog:latest -f - watchdog
   docker compose up -d --no-deps --no-build watchdog
   docker logs --since 2m carboncraft_watchdog | grep -i "scheduler started"
   ```
   Verify the next morning: `docker logs carboncraft_watchdog | grep "Pruned old health metrics"`.
   Watchdog rollback: `docker tag carboncraft-watchdog:rollback-pre-retention-20261123 carboncraft-watchdog:latest && docker compose up -d --no-deps --no-build watchdog`.

## 8. Verification queries

```sql
BEGIN READ ONLY;
SELECT customer_pilot->'engineering_enabled' FROM system_settings WHERE id=1;            -- false
SELECT count(*), min(recorded_at) FROM watchdog_health_metrics;                          -- ~823k, >= now()-30d
SELECT n_dead_tup FROM pg_stat_user_tables WHERE relname='watchdog_health_metrics';     -- ~0 after step 7.2
SELECT count(*) FROM pg_stat_activity WHERE state='idle in transaction' AND xact_start < now()-interval '15 min'; -- 0
COMMIT;
```
Shell checks: `systemctl is-active carboncraft-mira-engineering` should print inactive; `stat -c %a /root/.ghtok` should print 600; `df -h /`.

## 9. Rollback

- Engineering:
  1. `cp -p /root/council-20261123/hygiene/backup/mira-engineering.json.orig /etc/carboncraft/mira-engineering.json`
  2. `UPDATE system_settings SET customer_pilot = jsonb_set(customer_pilot,'{engineering_enabled}','true'::jsonb,false) WHERE id=1;`
  3. `systemctl enable --now carboncraft-mira-engineering.service`

  This is not recommended.
- Modes: re-apply `backup/modes-before-chmod.txt`, e.g. `chmod 644 /root/.ghtok`. This is not recommended.
- Worktrees: `git worktree add /opt/carboncraft-worktrees/<n> <branch>`. All branches still exist.
- Images: the removed ones were unreferenced; rebuild only if wanted.
- Metrics: restore from `backup/pre-retention-full-backup_20261123_190002.tar.gz` (`pg_restore -t watchdog_health_metrics --data-only` into a scratch DB, then copy rows). The hourly rollup CSV is also available.
- Code: revert b57f623. For the watchdog, `docker tag carboncraft-watchdog:rollback-pre-retention-20261123 carboncraft-watchdog:latest && docker compose up -d --no-deps --no-build watchdog`.

## 10. Recommendations: not done, outside the allow-list

1. **Watchdog `docker.sock` and the dead Claude repair path.** Document only; I made no change.
   - In `docker-compose.yml`, in the `watchdog.volumes` block:
     - Remove `- /root/.claude:/root/.claude:ro` and `- /opt/carboncraft:/opt/carboncraft:ro`. They are only used by Level 2; keep the `backups` mount.
     - Remove the `WATCHDOG_CLAUDE_*` env lines.
   - Level 2 (`healing/level_two.py:220-240` execs `claude_cli_path`) then fails fast, as it does today, because `/root/.claude/local/claude` is absent. A cleaner change is a `level_two_enabled: bool = False` field in `config.py` that `healing_engine.py` checks before escalating.
   - `/var/run/docker.sock:ro` is still root-equivalent; `:ro` does not restrict the API. Level 1 only needs `containers.get` and `restart` (`docker_health.py:99,261`). Replace the socket with a `tecnativa/docker-socket-proxy` sidecar (`CONTAINERS=1 POST=1 ALLOW_RESTARTS=1`, everything else 0) and set `DOCKER_HOST=tcp://docker-proxy:2375`, changing `docker_health.py:53` to `docker.from_env()`.
   - Deploy with the same overlay plus `docker compose up -d watchdog`.
2. **Postgres `/dev/shm` = 64 MB.** Parallel vacuum and any parallel hash or sort that needs DSM fail with "could not resize shared memory segment". Add `shm_size: 1g` to the `postgres` service. That needs a container recreate, so plan a window.
3. **Shrink the table file** after step 7.2 if you want the 2.5 GB back on disk. With about 823k live rows, `VACUUM FULL watchdog_health_metrics` takes an exclusive lock for a few seconds on a table only the watchdog writes. Alternatively use `pg_repack`. Otherwise the freed space is reused for about 10 months of growth.
4. **Remaining disk:**
   - `/root` holds 22 GB, including `.codex` 9.1 GB, `cc_trial_scheduler` 3.8 GB and `mira-image-lab` 2.1 GB.
   - `/var/lib/carboncraft-pilot/.codex/generated_images` is 2.6 GB and `design-previews` 2.5 GB.
   - `output/` is 5.4 GB.
   - The base/rel image chain: about 15.5 GB of unique layers are kept only because every manifest references them. Retiring manifests older than the last 3 releases would allow a real image prune; C3·9 estimates 45%.
5. **The `studio` worktree** has 1 uncommitted change. The founder should commit or discard it, then remove the worktree.
6. **Untracked `docs/research` (460 MB, 2,099 files)** and 4 `Caddyfile.bak-*` in the main checkout are not in git or backups. Commit or ignore them.

## 11. Founder to-do

1. **Rotate GitHub tokens** (§3.2). These are prefixes and paths; I never printed a value.
   - **A** `ghp_` in `/root/.ghtok`: replace with a fine-grained token scoped to `carboncraft-platform` `contents:write` (tags only), at 0600.
   - **B** `ghp_` `GITHUB_TOKEN` in `/opt/carboncraft/.env`, plus 2 copies in `output/*/environment.rollback.private`: revoke it. Only legacy `scripts/deploy.sh` uses it. Delete the copies after revoking.
   - **C** `gho_` in `/root/.config/gh/hosts.yml`: `gh auth refresh`, or log out if unused.
   - Also rotate any Razorpay or website key that was ever in `output/homepage-transfer-video-20261007/source/.env.local` if it was live at some point. It does not match today's live values.
2. **Offsite backups have been down for 13 days.** Pick option 1 (free at least 11 GB on 167.86.114.152 today) and option 2 (a dedicated encrypted target this week), from §4.
3. Approve terminating the 2 leaked backend transactions and setting `idle_in_transaction_session_timeout` (§7.2).
4. Decide on the watchdog `docker.sock` proxy and the Level-2 removal (§10.1), and on `shm_size` (§10.2).

---

## 12. Addendum (2026-11-23, after release 7b00b5e)

### 12.1 Watchdog retention job: DEPLOYED (live)
- **Backups** in `/root/council-20261123/hygiene/backup/watchdog-deploy/`: container inspect, image id `2adbdc2f…`, and `docker-compose.yml`. The old image is also tagged `carboncraft-watchdog:rollback-pre-retention-20261123`.
- **Pre-checks:**
  - The running code vs `/opt/carboncraft/watchdog/app`: only `main.py` differs.
  - The resolved compose env, mounts and network are identical to the running container, compared by hash only. The `docker.sock` mount is unchanged.
- **Deploy:** overlay `FROM carboncraft-watchdog:rollback-pre-retention-20261123` + `COPY app/ /app/app/` gives `carboncraft-watchdog:latest` = `47eb2457…`. Then `docker compose up -d --no-deps --no-build watchdog`, which recreated only the watchdog.
- **Verified:**
  - healthy, 0 restarts, `/health` reports `scheduler_running: true`;
  - the log shows `Added job "prune_old_metrics"` (cron 21:15 UTC daily; the first run is tonight);
  - metrics are still being written.
- **Next-day check:** `docker logs carboncraft_watchdog | grep "Pruned old health metrics"`.
- **Rollback:** `docker tag carboncraft-watchdog:rollback-pre-retention-20261123 carboncraft-watchdog:latest && docker compose up -d --no-deps --no-build watchdog`.

### 12.2 Source of the leaked "idle in transaction" sessions: dashboard WebSocket `/ws`
- **Code path:** `backend/app/websocket/routes.py:157` `websocket_endpoint(..., db: AsyncSession = Depends(get_db))`.
  - `authenticate_websocket` calls `db.get(Agent, agent_uuid)` (routes.py ~:98). That emits exactly the observed `SELECT agents.id AS agents_id, agents.email …` and auto-begins a transaction.
  - The handler then sits in `while True: await websocket.receive_text()` for the whole life of the socket.
  - `get_db` (`core/database.py:66`) only commits and closes when the handler returns.
  - So **every open dashboard tab holds one pooled connection idle in transaction until it disconnects**. The loop itself never uses `db`; `check_subscribe_permission` opens its own short session (:78).
- **Evidence:** the Caddy access log (`/data/access-2026-11-23T14-47-16.532.log.gz`) has `GET /ws` on `api-dashboard.carboncraft.in` with status 101:
  - start **11:37:09**, end 15:46:13 (14,944 s), matching pid 1779079 (xact_start 11:37:09.159);
  - start **12:10:39**, end 15:32:50 (12,131 s), matching pid 1795282 (xact_start 12:10:39.708).

  Earlier sockets that day lasted 11–36 minutes, so this happens all day, every day, whenever staff keep the dashboard open.
- **Impact:**
  1. It pins the cluster xmin horizon, so vacuum stalls on every table and tables bloat.
  2. Each open tab holds 1 of the 25 pooled connections per worker, so many tabs can exhaust the pool.
  3. **New interaction with today's `idle_in_transaction_session_timeout = 15min`:** Postgres will now kill the connection under any socket open longer than 15 minutes. The socket keeps working, because the loop does not use `db`. But on disconnect, `get_db`'s `commit()` hits a dead connection and logs an error, and the pool replaces the connection. Expect some dependency-teardown error noise in the backend logs until the fix ships. That is harmless, and much better than the leak.
- **Fix proposal** (backend, not released; small; no behaviour change, so no flag is needed): authenticate with a short-lived session and release it before the socket loop.
  ```python
  # websocket/routes.py
  from app.core.database import async_session_maker   # replaces: from app.core.database import get_db

  @router.websocket("/ws")
  async def websocket_endpoint(websocket: WebSocket, token: Optional[str] = Query(default=None)):
      try:
          async with async_session_maker() as db:      # auth only; closed (rolled back) before the loop
              agent = await authenticate_websocket(websocket, token, db)
      except WebSocketAuthTransient:
          ...unchanged...
  ```
  - `agent.id`, `.name` and `.role` are loaded column attributes. The session factory uses `expire_on_commit=False` and nothing commits, so they stay readable on the detached instance.
  - Grep for any other `Depends(get_db)` on long-lived handlers (SSE, long-poll): none found besides `/ws`.
- **Test to add:** a Postgres test that opens `/ws` with `TestClient.websocket_connect` using a valid cookie, then asserts `pg_stat_activity` has no `idle in transaction` row for the test DB while the socket is still open.
- **Deploy:** a normal `release-backend.sh` (the backend service only), then verify with:
  ```sql
  SELECT count(*) FROM pg_stat_activity WHERE state='idle in transaction' AND now()-xact_start > interval '1 min';  -- 0 while dashboards are open
  ```
