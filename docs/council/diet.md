# Workstream F: token diet (`diet`), 2026-11-23

Branch `council/diet-20261123` from `rollback/pre-council-20261123`. Backend-only. The three behaviour changes ship
behind `system_settings.customer_pilot` keys, all **off by default**. Off means byte-for-byte today's prompts and
today's supersede. Change 3 (explicit base effort) ships on and changes no behaviour.

## Summary

| # | Change | Flag (default) | Measured saving per week [E] | Status |
|---|---|---|---|---|
| 1 | Base `design_name_index` moves into the cached developer message | `diet.base_index_cached` (false) | **2.9 to 3.4M uncached tokens** moved to cache | built, tested |
| 2 | Our own catalogue and sample photos are never re-attached; they carry a `design_ref` | `diet.skip_own_images` (false) | **2.2 to 2.7M uncached tokens** | built, tested |
| 3 | Base job carries `reasoning_effort: "low"` explicitly | none (ships on) | 0 (no behaviour change) | built, tested |
| 4 | Filler-tolerant supersede: a bare ok/?/emoji no longer kills a running inference | `supersede.filler_tolerant` (false) | about **0.1 to 0.3M**; this is a latency fix, not a token lever | built, tested |
| 5 | Drop owner-only fields from the base schema | none | none | **skipped** (see below) |

Total for 1 and 2: **about 5.1 to 6.1M uncached tokens a week**, about 10% of chat uncached (54.8M this week). At
P4's 0.5 to 0.75 quota points per 1M uncached, which C5 treats as an upper bound, that is **2.5 to 4.6 points a
week**. That is less than C1 and C5 hoped for (C5: "certain plus likely −10 to 15M"). The reasons:
- the index saving ignored the base cache-miss rate (20% this week);
- only about a third of attached images are our own catalogue and sample photos;
- an image costs about 1.5k tokens, not 3.1k.

## Measurements (read-only SQL, `BEGIN READ ONLY`, prod, 7 days to 2026-11-23 13:34 UTC)

Completed chat calls (`customer_pilot_inference_attempts`; owner is `policy_bytes` ≥ 80,000):

| brain | calls | input/call | uncached/call | calls with images | images attached |
|---|---|---|---|---|---|
| base | 2,831 | 27.5k | 11.0k | 1,159 (41%) | 3,453 |
| owner | 894 | 36.6k | 26.3k | 464 (52%) | 1,671 |

Base zero-cache calls this week: **20.1%**. When the cache hits, it covers 20,608 tokens.

**Who sent the attached images.** The worker logs only `image_count`, so I rebuilt each call's attachments. For each
call I took its last 24 messages (40 for owner) before the attempt and applied the selector's exclusions: the guide
thumbnail is dropped and a PDF is never attachable. I then kept the `image_count` most recent image, sticker and
document messages. This matched 79% of base and 75% of owner attached images.

| brain | customer photo | **our catalogue/sample** | our design preview | our payment QR |
|---|---|---|---|---|
| base | 1,001 (37%) | **1,009 (37%)** | 683 (25%) | 33 (1%) |
| owner | 699 (56%) | **260 (21%)** | 260 (21%) | 38 (3%) |
| all | 1,700 (43%) | **1,269 (32%)** | 943 (24%) | 71 (2%) |

- In the same 7 days Mira sent 743 catalogue and sample photo messages: 363 `local:pilot-catalogue-v1-*` and 380
  `local:pilot-sample-*`. **All 743** map to a design id through the new `own_catalogue_images()`. The unmapped own
  media are previews (196), QR images (21), the catalogue PDF (287; never attachable) and 5 staff uploads.
- Customers reply-quoted one of our catalogue or sample photos 62 times. Change 2 keeps the pixels when the
  current burst quotes the photo.
- **Cost of one image.** Base mean input tokens by image count are 23.8k / 28.6k / 31.2k / 33.0k / 35.0k for 0 to 4
  images. Calls with images also have longer contexts. Removing `context_bytes` at 3 to 4 bytes per token leaves
  **about 1.4k to 1.75k tokens per image**. C1's 3.1k included that context growth.

**Supersede.** In 7 days 1,290 runs were cancelled as `newer_inbound`. **488** of them were killed mid-inference (they
had an attempt). I classified the message that superseded each kill with the same rules as `is_filler` (SQL regex
approximation):
- filler: **15 (3%)**;
- filler not answering a question of ours: **11**;
- the killed calls had run for a mean of 9.4 s.

The rest were real messages: "price", a photo, "this type", "bhej do", "3999?" and so on. Filler is a minor cause
of kills. Most kills come from customers typing real follow-ups in bursts.

### Savings arithmetic and assumptions

1. **Index.**
   - Size: 8,977 B, about 2.2k to 2.6k tokens.
   - Today it is uncached on the ~66% of base calls with a non-empty shortlist (P1 §4; not re-measured, since the
     journal does not record it).
   - With the flag it is cached except on zero-cache calls (20%).
   - Saved: (0.66 − 0.20) × 2,831 × 2.2k to 2.6k = **2.9 to 3.4M uncached a week**.
   - Cached input rises by about 0.8 × 2,831 × 2.4k ≈ 5.4M, which is near-free against quota (C5 §3.2).
   - Assumption: the provider caches the longest common prefix, so the hit grows from 20,608 to about 23k tokens.
     The verification SQL below checks this.
2. **Own images.**
   - 1,269 matched a week × 1.29 (scaled to all 5,124 attached images) ≈ 1,630; less ≤62 quoted ≈ 1,570 a week.
   - × 1.4k to 1.75k tokens = **2.2 to 2.7M uncached a week**.
   - Images sit in the user message, so they are always uncached.
   - The text reference is about 25 tokens; I ignore it.
   - Not counted: fewer image-carrying calls should also cut model latency.
3. **Effort.** No change: the worker already defaults a base job to `low` (`worker.py:196-201`).
4. **Filler.**
   - About 11 to 15 avoided kills a week.
   - Each saves one restarted call: base about 11k uncached, owner about 26k. That is about **0.1 to 0.3M a week**,
     plus the prefill of the killed call, which is unmetered.
   - The real benefit: those customers get their answer about 10 s plus a debounce sooner, and the owner brain's
     starvation counter climbs less.

**Not built, for the founder or orchestrator to decide.** Applying change 2 to **design previews** would save another
~1,200 images a week × 1.4k to 1.75k ≈ **1.7 to 2.1M**. Customers do comment on previews ("change the font"), so this
needs the customer-image caption work C5 deferred.

## Files changed

| Commit | Files |
|---|---|
| 1 `diet.base_index_cached` | `backend/app/services/customer_pilot_prompt.py` (`diet()`, base branch of `inference_payload`), `backend/app/services/customer_pilot.py` (`prompt_for` sets `_base_index_cached`), `backend/tests/test_customer_pilot_flow.py` |
| 2 `diet.skip_own_images` | `backend/app/services/customer_pilot_image_selection.py` (`own_catalogue` parameter), `backend/app/services/customer_pilot_context.py` (`own_catalogue_images()`, `design_ref`), tests in `test_customer_pilot_image_selection.py` and `test_customer_pilot_flow.py` |
| 3 explicit base effort | `customer_pilot_prompt.py` (`BASE_REASONING_EFFORT`), `customer_pilot.py` (claim: owner detection by `lessons_version`), `backend/app/api/customer_pilot.py` (typing indicator: owner detection by `prompt_version`), tests in `test_customer_pilot_flow.py`, `test_customer_pilot_lessons.py`, `test_customer_pilot_owner_brain.py`, `test_mira_replay_build.py`, plus the docstring of `scripts/mira_replay_build.py` |
| 4 `supersede.filler_tolerant` | `backend/app/services/customer_pilot_flow.py` (`is_filler`, `filler_tolerated`, `filler_covered`), `customer_pilot.py` (`record_inbound`, claim), `backend/app/services/mira_desk.py` (`filler_covered` is not "unanswered"), `test_customer_pilot_flow.py` |
| 5 replay tooling | `scripts/mira_replay_build.py` (`--diet`, `--filler-pairs`), `scripts/mira_replay_run.py` (`--codex-home`), `backend/tests/test_mira_replay_build.py` |
| 6 handoff | `docs/council/diet.md` |

### How each change works

1. **Index.**
   - `prompt_for` (base, not read-only) adds the private marker `_base_index_cached` when the flag is on.
   - `inference_payload` pops the marker, drops `design_name_index` from the user message, and appends
     `design_index_block()` after the links tail. That is the same function and header the owner brain uses, and the
     index is complete whenever it fits the budget; it fits by about 54 KB.
   - The developer message carries no per-chat data. A test asserts it is identical across two conversations: one
     pure, one through real `prompt_for` with two DB conversations.
   - Flag off: no marker, so the code path is unchanged.
2. **Images.**
   - `own_catalogue_images()` maps every media reference our catalogue and sample photos are sent under to
     `{design_id, name}`. These are the spellings `customer_pilot_asset_context.registry` already uses.
   - With the flag on, `select_image_candidates` omits a non-customer message with such a reference unless the
     current burst quotes it. Its descriptor gets `media_status: not_attached_not_needed_this_turn`, which the
     CONTEXT policy line already tells the model is a deliberate omission, "do not announce a vision limitation".
     It also gets `design_ref`.
   - The policy text is untouched, so the cached prefix is unchanged.
   - Customer photos, previews, QR images and staff uploads behave as before.
3. **Effort.**
   - Base `inference_payload` returns `reasoning_effort: "low"`. That covers chat, the staff private reply and the
     receipt reader, which all used the worker default `low` before.
   - Two places used "has `reasoning_effort`" to mean "owner brain": the claim (which stamps `_brain: owner`) and the
     claim route (which starts the typing indicator). They now test `'lessons_version' in job` and
     `prompt_version == customer_pilot_brain.VERSION`. Both are owner-only.
   - A test proves a base claim stays `_brain`-less and starts no typing indicator.
4. **Filler.**
   - `record_inbound` calls `flow.filler_tolerated()` before `cancel_pending`. All of these must hold:
     - the flag is exactly `true`;
     - the message is a plain unquoted text, not delayed and not a button reply;
     - `is_filler()` accepts it: ≤24 characters, ≤3 words, every word from `FILLER_WORDS`, everything else spaces,
       `?.!,` or emoji, and digits or other scripts reject it;
     - exactly one live run, which is `running` at the current revision, answers a customer message and carries no
       `PLAIN_ONLY`, recovery, retry or filler marker;
     - our last text line does **not** end in an ask (`ends_in_ask`). After our question, "ok" or 👍 may be the
       answer, so today's supersede stays;
     - it is **not** a payment acceptance while a payment offer stands.
   - If all hold, the running inference is left alone. The filler gets its own run, queued with
     `_filler_after: <running run id>`, at the same revision.
   - At claim, the filler run waits while that run is live. It is closed as `cancelled/filler_covered` once that run
     ends `sent`; the answer went out after the filler arrived. If that run ends any other way (failed, no_reply,
     cancelled), the filler run goes through the normal path (debounce, deterministic ack, model) and answers the
     turn itself, so nothing is dropped.
   - A later real message supersedes both as today.
   - `mira_desk` counts `filler_covered` like `newer_inbound`, not as unanswered.

### Item 5 skipped

`thinking` and `chip_cleared` sit on `PilotProposal` and `OwnerPilotProposal` subclasses it. Both are optional. The
base schema is not generated separately, so dropping them means restructuring the class hierarchy. Workstream C's
commit `eec83f6`, "Apply the TapNpay chip check to the base brain too (chip_check.base_brain, default on)", reads
`chip_cleared` from base runs (`customer_pilot_payments.py:585-588`). Removing it would break C. Revisit after C
merges. At most this saves about 300 schema bytes a call.

## Tests

- Baseline before any change, the same 9 files: **501 passed, 0 failed** (`run t11231909141899`).
- After commit 1, flow, prompt, prompt_budget and lessons: 181 passed, 0 failed.
- After commit 2, flow, image_selection, postgres, chip_reference and final_safety: all pass. The flow file has 122.
- After commit 3, `--changed` (84 files, 2,084 tests) found 3 failures, all tests asserting "base jobs carry no
  effort", which is the intended change. I updated those three (`test_customer_pilot_owner_brain.py` ×2,
  `test_mira_replay_build.py` ×1). Rerun of the 4 touched files: 403 passed, 0 failed.
- After commit 4, flow, postgres, whatsapp_inbound_reliability and final_safety: **289 passed, 0 failed**. These
  include 35 `is_filler` cases and 7 Postgres supersede scenarios.
- After commit 5, `test_mira_replay_build.py`: 12 passed.
- **Final `--changed` on the head (commits 1 to 5): 84 files, 2,128 passed, 0 failed, 0 skipped. No new failures**
  (`run t11232025168325`).
- `backend/tests/KNOWN_FAILURES.txt` is untouched. No new failures.

## Deploy steps (orchestrator)

1. Merge `council/diet-20261123` and release the backend (`scripts/release-backend.sh <slug>`). There are no worker,
   service or migration changes, and the worker files are untouched.
2. Change 3 is live on release. Verify with V1.
3. Flip the flags one at a time, at least 24 h apart: 1, then 2, then 4. All three are reversible with one SQL
   statement each, and there is no service restart; `config()` re-reads the row on every claim.

```sql
-- 1: base index into the cached prefix
UPDATE system_settings SET customer_pilot = jsonb_set(customer_pilot, '{diet}',
  coalesce(customer_pilot->'diet', '{}'::jsonb) || '{"base_index_cached": true}') WHERE id = 1;
-- 2: stop re-attaching our own catalogue/sample photos
UPDATE system_settings SET customer_pilot = jsonb_set(customer_pilot, '{diet}',
  coalesce(customer_pilot->'diet', '{}'::jsonb) || '{"skip_own_images": true}') WHERE id = 1;
-- 4: filler-tolerant supersede
UPDATE system_settings SET customer_pilot = jsonb_set(customer_pilot, '{supersede}',
  coalesce(customer_pilot->'supersede', '{}'::jsonb) || '{"filler_tolerant": true}') WHERE id = 1;
```

**Rollback.** Set the same key to `false`, or remove it with `customer_pilot #- '{diet,base_index_cached}'`. To
roll back change 3, revert its commit and release.

## Verification after release (read-only)

```sql
-- V1 (change 3): base runs still carry no owner stamp; owner runs still do
SELECT coalesce(proposal->>'_brain','base') brain, count(*) FROM customer_pilot_runs
WHERE created_at > now() - interval '2 hours' AND status IN ('sent','no_reply') GROUP BY 1;

-- V2 (change 1): base calls (policy_bytes now ~67.7k with the index) - cached share and hit size
SELECT (metrics->>'policy_bytes')::int pb, count(*),
  round(avg(((metrics->>'cached_input_tokens')::int = 0)::int)::numeric, 3) zero_cache,
  percentile_disc(0.5) WITHIN GROUP (ORDER BY (metrics->>'cached_input_tokens')::int) p50_cached,
  round(avg((metrics->>'input_tokens')::int - (metrics->>'cached_input_tokens')::int)) uncached_per_call
FROM customer_pilot_inference_attempts
WHERE workload='chat' AND outcome='completed' AND created_at > now() - interval '24 hours'
  AND (metrics->>'policy_bytes')::int < 80000 GROUP BY 1 ORDER BY 2 DESC;
-- expect one base policy size of about 67.7k, p50_cached about 23k (was 20,608), uncached per call down about 1.5k

-- V3 (change 2): images per call and calls with images, base and owner (compare with 1.22 / 41% base, 1.87 / 52% owner)
SELECT CASE WHEN (metrics->>'policy_bytes')::int >= 80000 THEN 'owner' ELSE 'base' END brain, count(*),
  round(avg((metrics->>'image_count')::int), 2) img_per_call,
  round(avg(((metrics->>'image_count')::int > 0)::int)::numeric, 3) share_with_img
FROM customer_pilot_inference_attempts
WHERE workload='chat' AND outcome='completed' AND created_at > now() - interval '24 hours' GROUP BY 1;

-- V3b (change 2 quality): replies admitting they cannot see a picture should not rise
SELECT count(*) FROM customer_pilot_runs WHERE created_at > now() - interval '24 hours' AND status='sent'
  AND proposal->>'reply' ~* '(can''?t|cannot|unable to) see|image (is )?not (visible|available)|photo nahi dikh';

-- V4 (change 4): covered fillers, kills, and any filler run stuck in queued
SELECT status, error, count(*) FROM customer_pilot_runs WHERE created_at > now() - interval '24 hours'
  AND (error IN ('filler_covered','newer_inbound') OR proposal ? '_filler_after') GROUP BY 1,2;
SELECT count(*) stuck FROM customer_pilot_runs WHERE status='queued' AND proposal ? '_filler_after'
  AND created_at < now() - interval '10 minutes';   -- must be 0
```

## No-send replay validation (orchestrator; dedicated account only; never the live Codex home)

These use the existing harness: built in the image with no network and no DB, run as `carboncraft-pilot` via
`worker.infer` only, then validated offline. The base moments are the 86 in `mira2-replay2/in`. `--codex-home` is
new and must point at the **dedicated** account's Codex home, readable by `carboncraft-pilot`. The guard and the
quota brake work as before.

```bash
W=/opt/carboncraft-worktrees/council-diet; IN=/var/lib/carboncraft-pilot/mira2-replay2/in
R=/var/lib/carboncraft-pilot/diet-replay; CH=/var/lib/carboncraft-pilot/.codex-dedicated   # <- dedicated login
mkdir -p $R/a $R/b $R/f && chown -R carboncraft-pilot: $R && cd $W
# Build. A = today (flags off), B = diet 1 + 2 on, F = filler pairs (diet off)
for m in moments moments2; do
  REPLAY_IN=$IN REPLAY_OUT=$R/a scripts/mira_replay_in_image.sh scripts/mira_replay_build.py --moments /in/$m.jsonl --out /out --append
  REPLAY_IN=$IN REPLAY_OUT=$R/b scripts/mira_replay_in_image.sh scripts/mira_replay_build.py --moments /in/$m.jsonl --out /out --append --diet base_index_cached,skip_own_images
  REPLAY_IN=$IN REPLAY_OUT=$R/f scripts/mira_replay_in_image.sh scripts/mira_replay_build.py --moments /in/$m.jsonl --out /out --append --brains base --filler-pairs
done
# Run (no send; worker.infer only; concurrency 1; quota brake 70%)
for d in a b f; do
  scripts/mira_replay_guard.sh $R/$d &
  runuser -u carboncraft-pilot -- env PYTHONDONTWRITEBYTECODE=1 python3 scripts/mira_replay_run.py \
    --jobs $R/$d --out $R/$d --concurrency 1 --quota-limit 70 --codex-home $CH
  touch $R/$d/DONE
done
# Validate offline with the real gateway checks
for d in a b f; do REPLAY_IN=$R/$d REPLAY_OUT=$R/$d scripts/mira_replay_in_image.sh scripts/mira_replay_validate.py --jobs /in --results /in --out /out; done
```

Pass criteria:
- **1 and 2 (A vs B):**
  - schema_ok and gateway pass rates in B are no worse than A;
  - `cached_input_tokens` on B's second and later base jobs is about 23k, against about 20.6k in A;
  - no B reply says it cannot see a sample;
  - for moments with our sample turns, B's `design_ids` and the designs named in its replies match A's.
  - Note: the harness cannot attach pixels, so A also sees our photos as `not_attached`. This A/B tests the
    `design_ref` wording and the index move, not pixels against text. Pixels against text is checked live by V3b.
- **4 (F):** for each moment with a `-inflight` twin, the in-flight answer must also answer the burst; a human
  compares the two replies. A lost question would show up as a real word in the filler, and `is_filler` rejects
  those. No twin should have a gateway failure that its full-burst job lacks.

**Dry build, done offline today (no model call).** These numbers come from building, without running:

| arm | jobs | `design_ref` turns | base developer bytes | base user-message bytes, mean |
|---|---|---|---|---|
| A (flags off) | 86 base + 86 owner | 0 | 58,753 | 9,955 |
| B (diet 1 and 2 on) | 86 base + 86 owner | 56 base, 58 owner | 68,722, one value for all 86 | 6,021 |

The F build gave **only 1** filler twin. Today's moments rarely end in filler, so for a meaningful check of 4, add
about 20 moments whose burst ends in filler while a reply was pending. Until then, the Postgres tests carry 4.

Budget: A and B are 344 calls (base about 11k uncached, owner about 26k); F is 87 base calls. In all, about 7.5M
uncached tokens, roughly 4 to 6 points of the dedicated account. For half the cost, run A and B with
`--brains base` only.

## Risks

- **Change 1:**
  - The model now sees the full index on every base turn, including the 34% where no design was shortlisted. That is
    the owner brain's behaviour today.
  - A larger cached prefix could miss more if the provider's cache works in fixed blocks. V2 measures this. Flip back
    if `zero_cache` rises or `p50_cached` stays at 20,608.
- **Change 2:**
  - Visual detail of a sample we sent is no longer in front of the model unless the customer quotes it. If a
    customer says "the second one" without quoting, the model relies on `design_ref` names plus captions.
  - V3b and the replay check this.
- **Change 4:**
  - A filler after a real question of ours still supersedes. A filler that changes meaning without an ask (rare)
    is answered by the in-flight reply, which did not see it.
  - The `_filler_after` run waits at claim while the other run is live, so a lease-expired run hands off as today.
    Then the filler run proceeds.
  - The stuck check in V4 must stay 0.
- **Merge conflicts:**
  - Workstream A also edits claim and runtime code in `customer_pilot.py`.
  - My edits are at `record_inbound` (before `cancel_pending(… "newer_inbound")`), the claim candidate loop (before
    `prepare_onboarding`), the claim's owner stamp, and `prompt_for`'s base tail.
  - C reads `chip_cleared` (item 5).

## Open questions for the founder

1. Should design previews also go to text after first viewing? That is about 1.7 to 2.1M a week more, but the model
   would stop seeing the preview it is discussing.
2. Is "ok" or 👍 right after one of our questions an answer? Today's choice is yes, so it still supersedes. Confirm.
3. QR images (about 90 a week re-attached) could go the same way as samples. The payment state is already in the
   context as text.
