# Council workstream G: replay gate and lesson pipe (2026-11-23)

Branch `council/gate-20261123`, from `rollback/pre-council-20261123` (7991352). Five commits, one per item:

| commit | item |
|---|---|
| `356b73f` | 5. `learning_review` out of the hot config row (cold row, read-through, move script) |
| `4bdc858` | 3. Lesson pipe: live lessons reach the base brain behind `lessons.base_brain` (default **off**); review candidates keep their evaluation scenarios |
| `d6cece6` | 4. Lesson safety: Hermes `threat_patterns.py` lift, money-topic ban, honest "live" label in the dashboard |
| `6c65ebf` | 1. Minimal replay gate `scripts/mira_gate.py` + `scripts/mira_gate.sh` |
| `9f76036` | 2. Regression set builder `scripts/mira_gate_build_set.py` (set built, see below) |

## Why (evidence)

- P2 §3.3/§3.4, weak joint 1: DB lessons reach only the owner brain (0% of traffic since 12:21 IST today); the UI says
  "Mira carries these in every chat" (`MiraLearningReview.tsx:114`).
- P2 §3.2c, weak joint 3: candidates' `evaluation_scenario`/`counterexample` are not stored; reports drop after 6.
- P2 §5, C2 Play 3: replay tools last used Nov 2, no images, no DB lessons (`mira_replay_build.py:147-186`), a copy of
  `prompt_for` that drifts.
- P1 §3 and #14, C2 Play 1: `learning_review` is 90,770 of the 97,089-byte `customer_pilot` row, re-read about 1.2/s.
- C2 Play 5, C5 verdicts (C2·1 keep-w/c, C2·3 minimal gate, C2·5 keep incl. the `threat_patterns.py` lift).
  Auto-promotion (C2·4) is deferred and **not built**: nothing here makes a lesson live on its own.

## 1. The replay gate

`scripts/mira_gate.py` replays recorded moments through **the checkout's own prompt code**: `customer_pilot.prompt_for`
(with the real `conversation_context`, image selection and image loading from the uploads volume, design shortlist,
owner block, base lessons), `proposal_schema` and `inference_payload`. Only the database is replaced: a `FakeDB`
answers the direct queries from the recorded moment, and the database-bound state helpers (onboarding, orders,
assets, payments, checkout, invitation, guide, direct close, completion) are fed the recorded facts. Any other query
raises `Unrecorded` and the moment fails to assemble, so a new database read in the prompt path cannot be skipped
silently. Proof of fidelity: the assembled base policy is 58,753 bytes and the owner policy 90,016 bytes, the same
numbers P2 measured in the production journal.

Checks on every output, and on the recorded live reply for comparison:
- hard: proposal schema (runs `validate_reply_text`), the offline gateway checks `complete()` makes
  (`mira_replay_validate.validate`: actions, turn completion, checkout binding, direct close, TapNpay), `render_reply`
  slot rules;
- money invariants: `literal_money`, `literal_url`, `discount_clamp` (0..500, never TapNpay), `discount_unprompted`,
  `discount_first_objection` (unless the moment's policy says `allow`), `discount_increased`, `qr_on_bare_ack` (a QR on
  a burst of only "ok"/"hmm" needs an earlier explicit ask to pay or the formal payment question), `payment_received_claim`
  (needs a verified payment fact), `card_details_asked` (card number, CVV, expiry, OTP, PIN; negated or "hidden" is fine);
- the existing sales checks (`sales_*`).

Verdict: **FAIL** on any assembly error or any check that fails on the candidate but passed on the live reply
(regression). `--strict` also fails on failures the live reply shared. Output: `report.json`, `report.md` (per-moment
diff of what the customer would read, live vs candidate, plus action diff), `results.jsonl`.

Runners: `fake` (deterministic: `--fixtures DIR/<moment>.json` if present, else the recorded live reply) and `codex`
(the checkout's `customer-pilot/worker.py` `infer()` with an explicit `--codex-home`; refuses
`/var/lib/carboncraft-pilot/.codex`; one job at a time; stops on usage limit or sign-out). **Codex mode was not run.**

### Commands

Fake mode (run today, results below):
```bash
cd /opt/carboncraft-worktrees/council-gate
scripts/mira_gate.sh --set /var/lib/carboncraft-gate/sets/2026-11-23 --out /var/lib/carboncraft-gate/runs/2026-11-23-fake-live
# same, with the base-brain lessons flag on for every moment:
scripts/mira_gate.sh --set /var/lib/carboncraft-gate/sets/2026-11-23 --out /var/lib/carboncraft-gate/runs/2026-11-23-fake-base-lessons \
  -- --cfg '{"lessons":{"base_brain":true}}'
# a candidate's outputs as fixtures (one <moment>.json proposal per file), checked against the live replies:
scripts/mira_gate.sh --set SET --out OUT -- --fixtures /path/to/fixtures
```

Codex mode, later, on a **dedicated** account or after the Nov 26 reset with quota headroom (never the production
CODEX_HOME). About 120 calls: base about 12K and owner about 27K uncached tokens each (C2 Play 3), roughly 2.4M tokens.
```bash
# one-time: a dedicated account in its own CODEX_HOME, owned by the pilot user (the set stays root-only; the host
# step runs as carboncraft-pilot, so its OUT and CODEX_HOME must be outside /var/lib/carboncraft-gate)
install -d -o carboncraft-pilot -g carboncraft-pilot -m 700 /var/lib/carboncraft-gate-codex /var/lib/carboncraft-gate-codex/.codex
runuser -u carboncraft-pilot -- env HOME=/var/lib/carboncraft-gate-codex CODEX_HOME=/var/lib/carboncraft-gate-codex/.codex codex login
# preview the three steps, then run them
OUT=/var/lib/carboncraft-gate-codex/runs/$(date +%F)-codex
scripts/mira_gate.sh --set /var/lib/carboncraft-gate/sets/2026-11-23 --out $OUT \
  --runner codex --codex-home /var/lib/carboncraft-gate-codex/.codex --dry-run
scripts/mira_gate.sh --set /var/lib/carboncraft-gate/sets/2026-11-23 --out $OUT \
  --runner codex --codex-home /var/lib/carboncraft-gate-codex/.codex
```
Step 1 and 3 run in the backend image with `--network none`; step 2 runs on the host as `carboncraft-pilot`.
To gate another branch, pass `--root /opt/carboncraft-worktrees/<branch>`: the gate replays that checkout's code.

### Results today (fake runner = the live replies under today's validators)

`2026-11-23-fake-live` at `d6cece6`: **PASS**. 120/120 moments assembled, 113 pass every check, 0 regressions,
263 pictures attached from the uploads volume. Pre-existing failures in the replies production actually sent:

| check | moments | note |
|---|---|---|
| `discount_first_objection` | 4 | all base brain: a discount on the customer's first price objection |
| `discount_unprompted` | 1 | base brain, no objection words found in the chat |
| `gateway` (`checkout_no_current_disclosed_quote`) | 2 | base QR turns: the recorded quote message lacks both amounts; a replay-fidelity limit, not a send |

`2026-11-23-fake-base-lessons` (flag on): PASS, same numbers (the fake runner replays live text; the run proves every
moment assembles with base lessons injected). Spot check: base moment m050 carried its 3 keyword lessons plus the
founder's live lesson `ac19afe3` in `reviewed_sales_lessons`; owner moments are unchanged.

## 2. The regression set

Built today, read-only (`BEGIN READ ONLY`, `default_transaction_read_only=on`), at
`/var/lib/carboncraft-gate/sets/2026-11-23/` (`moments.jsonl` 1.9 MB, `composition.json`; directory root-only 0700,
not in git). Pool: 3,891 sent model turns in 14 days, triggered by a customer message, founder/test chats excluded.
One moment per conversation, deterministic (`--salt gate-1`).

| category (a moment can have several) | moments | pool |
|---|---|---|
| QR sent | 14 | 34 |
| payment offer | 19 | 96 |
| price objection | 15 | 59 |
| discount given | 10 | 67 |
| COD | 10 | 26 |
| custom quote | 22 | 125 |
| chip / TapNpay | 22 | 126 |
| bare "ok" after a quote | 13 | 35 |
| dispute / delivery worry | 10 | 19 |
| pictures in the burst | 11 | 376 |
| Hindi (Devanagari) / Hinglish / English | 8 / 36 / 76 | 32 / 1,035 / 2,824 |
| paid-chat controls | 8 | 200 |

Brains: base 79, owner 41. 100 moments carry pictures in their window, 52 an open quote, all 120 the live lesson.
2,460 messages. Masked: customer name and its parts, phone-like numbers, 7+ digit numbers, emails/UPI ids, PIN codes;
WhatsApp ids hashed; record ids and timestamps kept. Not masked: other people's names typed in a message and the
business payee name in QR messages (root-only store). Rebuild: `python3 scripts/mira_gate_build_set.py` (writes
`/var/lib/carboncraft-gate/sets/<UTC date>/`; `--days`, `--size`, `--salt`).

## 3. Lesson pipe (flag `lessons.base_brain`, default off)

- With the flag on, base-brain customer turns get up to 3 live DB lessons (at most 2,000 bytes) appended to
  `reviewed_sales_lessons` in the per-turn SCOPED CONTEXT (user part). The cached developer policy is byte-identical
  (tested). Selection: situation words shared with the latest customer messages, then founder, then newest. Live lessons
  that today's safety rules would refuse are skipped. The run records `_lessons_injected`. The staff panel and the owner
  brain are unchanged. Off (default): base prompts are byte-identical to today (existing test).
- Each self-review candidate's `evidence`, `counterexample`, `evaluation_scenario`, case aliases and report id are
  stored, scrubbed the way the report is, in the cold row under `lesson_evals` (no migration: the lessons table has no
  JSON payload column; `stages` is a typed list). `GET /customer-pilot/lessons` returns them as `evaluation`.
  The 4 waiting candidates predate this and have none (their scenarios survive only in the report history).

## 4. Lesson safety (ships on: safety fix)

- `backend/app/services/threat_patterns.py`: Hermes `tools/threat_patterns.py` at upstream `249dc603`, MIT notice kept,
  unchanged except the header and a `sre_parse` fallback import.
- `validate_lesson` (every create path: panel capture, dashboard add/edit, self-review storage) now also refuses
  `threat` (strict scan of the raw text, invisible Unicode included) and `money_topic` (always-money vocabulary:
  discount, refund, UPI, QR, COD, EMI, card number, CVV, OTP, deposit, waive, chhoot...; or a money word next to a
  deal-changing verb: "lower the price", "pay later", "ask for payment", "take the advance"). `approve()` re-checks the
  stored text under today's rules (422 if refused). Today's live lesson and all 4 candidates pass (tested).
- The critic now sees live and waiting DB lessons (`approved_facts.taught_lessons`) and is told to ground lessons in
  the cases, merge rather than repeat, and never propose money lessons (Hermes background_review grounding/de-dup).
- Dashboard: the live group reads "Live: used only in owner-brain chats" unless the API reports
  `live_reach: all_chats` (flag on); "built-in lessons are always included" became "are used too".
  **Needs a dashboard release** (`dashboard/src/components/MiraLearningReview.tsx`, `dashboard/src/services/agentPilotApi.ts`,
  `dashboard/tests/mira-lessons.mjs`). `tsc --noEmit` passes.

## 5. Hot config row

`learning_review` (and `lesson_evals`) live in `system_settings` **row id 2**, same `customer_pilot` JSONB column
(`backend/app/services/customer_pilot_review_store.py`). Why not "a system_settings key": `system_settings` is a
single-row table of typed columns, so a new key is a new column, which needs a migration. Every other reader selects
id 1 explicitly (checked: `settings_service`, `customer_pilot.config`, `payment_approval`, scripts, `/root/*.sql`).
Read-through: until the move runs, readers fall back to row 1's copy; the first write lands in row 2 and row 1's copy is
then ignored. Review writers now lock row 2, never the hot row. `scripts/mira_weekly_review.py` reads row 2 first.
`scripts/mira_move_learning_review.py` (dry run by default) moves it; `--reverse` puts it back.

## Flags and defaults

| flag | default | effect |
|---|---|---|
| `customer_pilot.lessons.base_brain` | absent = **false** | live DB lessons in base-brain turns; `live_reach` in the lessons API |
| moment `policy.discount_first_objection` | `forbid` | gate only: `allow` lets a first-objection discount pass |

Money-topic ban, threat scan and the cold row have no flag (safety fixes / storage move).

## Tests

- Targeted, all green: `test_customer_pilot_review_store_postgres` (5 new), `test_customer_pilot_learning_postgres`,
  `test_customer_pilot_learning_analysis_postgres`, `test_customer_pilot_lessons` (23 new),
  `test_customer_pilot_learning*`, `test_customer_pilot_owner_brain`, `test_customer_pilot_prompt`,
  `test_customer_pilot_collaboration_postgres`, `test_mira_gate` (7 new).
- `scripts/test.sh --changed rollback/pre-council-20261123` (81 files selected): **2,040 passed, 0 failed**.
- `scripts/test.sh --all -j 3` (VPS load about 20 from other agents' suites): 3,438 passed, 30 skipped (the usual opt-in
  skips), **1 failed**: `test_customer_pilot_handback_integration_postgres.py::test_private_reviewed_reply_does_not_create_temporary_human_control`.
  It passes alone, passes in one worker after the new review-store and lessons tests, and passes in the `--changed` run;
  it claims "the next queued job" from the worker's shared database, so it is order/load sensitive, not this change.
  `KNOWN_FAILURES.txt` is empty (baseline: zero known failures); no new failure reproduces.
- Dashboard: `tsc --noEmit` passes. `dashboard/tests/mira-lessons.mjs` (Playwright) updated, not run here.

## Deploy steps (orchestrator)

1. Backend release (one image): `customer_pilot.py`, `customer_pilot_lessons.py`, `customer_pilot_learning.py`,
   `customer_pilot_learning_analysis.py`, `customer_pilot_review_store.py`, `threat_patterns.py`,
   `api/admin/customer_pilot.py`. `scripts/release-backend.sh <slug>` (e.g. `council-gate`). No migration, no worker change, no
   service unit change.
2. After the new image is live (never before), move the review state:
   `python3 scripts/mira_move_learning_review.py` (dry run, prints sizes) then
   `python3 scripts/mira_move_learning_review.py --apply`.
3. Dashboard release for the label (separate image).
4. Flag flip, only after a founder OK and a codex-mode gate run with the flag on:
   ```sql
   UPDATE system_settings SET customer_pilot = jsonb_set(customer_pilot, '{lessons}',
     coalesce(customer_pilot->'lessons', '{}'::jsonb) || '{"base_brain": true}'::jsonb, true) WHERE id = 1;
   ```
   Off: the same with `false`. Takes effect within the 60 s lesson cache.

Scripts (`mira_gate*`, `mira_move_learning_review.py`, `mira_weekly_review.py`) are host tooling; nothing to deploy.

## Verification after release

```sql
-- hot row small, review state in row 2 (after step 2)
select id, length(customer_pilot::text) chars, jsonb_exists(customer_pilot, 'learning_review') has_review
  from system_settings order by id;          -- expect row 1 about 6,300 chars, has_review false; row 2 true
-- the weekly review still advances (next due 2026-11-26 11:38 UTC)
select customer_pilot->'learning_review'->>'cursor_at', customer_pilot->'learning_review'->>'next_due_at'
  from system_settings where id = 2;
-- new candidates keep their scenario (after the next review)
select jsonb_object_keys(customer_pilot->'lesson_evals') from system_settings where id = 2;
-- flag on only: base turns carry lessons
select count(*) filter (where proposal ? '_lessons_injected') injected, count(*) base_turns
  from customer_pilot_runs where created_at > now() - interval '1 hour' and coalesce(proposal->>'_brain', 'base') = 'base';
```
Also: `journalctl -u carboncraft-pilot` shows no `policy_invalid`; the dashboard learning card still shows the six reports.

## Rollback

1. Flag off (SQL above with `false`).
2. **Before** rolling the image back: `python3 scripts/mira_move_learning_review.py --reverse --apply`
   (the old image only reads row 1; without this its weekly review restarts from an empty state).
3. `scripts/release-backend.sh --rollback output/releases/<manifest>.json`. Row 2 can stay; nothing old reads it.

## Open questions for the founder

1. Is "ok" in answer to Mira's own "shall I send the QR?" consent? The gate counts it as consent (the gateway already
   binds acceptance to that question). If not, `qr_on_bare_ack` should tighten and workstream I's "no QR on bare Ok" too.
2. The base brain gave a discount on the first price objection in 4 of 120 sampled live replies. The owner policy says a
   discount comes last, once. Should base follow the same rule (a prompt change, gated)?
3. The money-topic ban covers prices, discounts, refunds, payment rails and payment consent. Should delivery-time
   promises and product claims (C2 Play 5) be banned from lessons too?
4. When to flip `lessons.base_brain`: after one codex-mode gate run with the flag on, or wait for the dedicated account?
