# Council workstream J: nightly lost-sale autopsy (2026-11-23)

Branch `council/autopsy-20261123`, from live HEAD `7b00b5e` (council-r1, which has the lesson threat scan and money-topic ban).
New code in `ops/autopsy/`, plus one digest line in `ops/sentinels/`. No backend change, no migration, no flag.

## Summary

Every night at 02:30 IST, the autopsy reads yesterday's (IST) chats that showed buying intent but did not pay, plus up
to 5 paid controls. It masks them and asks Claude Code headless on the founder's subscription where and why each sale was
lost. It then writes a leak table (cause x brain, with the quote value at stake) and stores **at most 2** candidate
lessons. A candidate is stored only when the pattern shows in at least 2 lost chats and no existing lesson already
covers it. Candidates go through the backend's own lessons service, so the threat scan, the money-topic ban and the
duplicate check all apply. Status is `candidate`, never live.

C5's verdict C2·2 asks for the leak table first and candidates second. The prompt says zero candidates is a good answer.
The proof night produced zero.

## Why (evidence)

- C2 Play 2 ("lost-sale autopsy"): the old critic samples 1.4% of chats weekly at low effort, ignores "intent and no
  pay", and mixes brains (P2 §4, §6).
- C5 C2·2 (KEEP-W/C): the weekly leak table comes first and candidates second, with PII scrubbed. The founder overruled C5's
  API-key point: this runs on the subscription through Claude Code, never the API.
- P5 §3 failure taxonomy → fixed cause list: `qr_moment, chip_route, price_objection, custom_preview_silence, cod,
  trust_payee, no_next_step, weak_commitment_qr, voice_note, language_mismatch, delivery_time, other`.
- Hermes `agent/background_review.py`: the prompt asks for grounded facts only ("if unsure leave it out"), a lesson
  written as a fact plus why, one lesson when it is learned twice, add-only, and no bias toward activity.

## How it works

`autopsy.py run` starts as **root** and runs three steps.

| step | runs as | reads | writes |
|---|---|---|---|
| 1 extract | root | prod DB: SELECT only, `BEGIN READ ONLY`, `default_transaction_read_only=on`, 60 s timeout, via `docker exec carboncraft_postgres psql` (same as ops/sentinels) | `runs/<date>/bundle.json` (masked, root:carboncraft-autopsy 0640); `private/<date>.json` (alias → conversation/customer ids, root 0600) |
| 2 analyse | **carboncraft-autopsy** (child process, uid/gid dropped, no supplementary groups, so no docker socket and no DB) | the masked bundle only | `runs/<date>/analysis.json` |
| 3 publish | root | analysis + private map | `reports/<date>.md` + `.json`, `latest.txt`; the candidate check runs in the backend container, read-only unless `--write-candidates` |

- **Token.** Root reads `/etc/carboncraft/claude-autopsy.env` and passes the token to the analyse child **on stdin**,
  never in argv. The child puts it in the `claude` process env only (`CLAUDE_CODE_OAUTH_TOKEN`). `ANTHROPIC_API_KEY`
  is never set. The token was never printed.
- **Claude Code.** `@anthropic-ai/claude-code@2.1.323`, the npm `stable` tag (released Nov 12), installed with npm at
  `/opt/carboncraft-autopsy/claude-code`. It is isolated: Remora's copy and login are not used. Auto-updater, telemetry and
  non-essential traffic are off. HOME is `/var/lib/carboncraft-autopsy/home`.
- **Each call.** `claude -p --model sonnet|opus --output-format json --json-schema <schema> --tools "" --strict-mcp-config
  --setting-sources "" --disable-slash-commands --no-session-persistence --system-prompt <fixed prompt>
  --max-budget-usd 1.5|5`. The `--json-schema` flag is supported by 2.1.323 and was verified working with all tools off. Each
  answer is checked again in code against the schema subset plus semantic rules, such as a lost chat needing a cause, a
  control having none, a candidate needing 2 or more distinct analysed lost chats, and aliases being known. A failed check
  gets **one retry** with the errors attached. After that the chat is marked "unanalysed".
- **Models.** One Sonnet call per chat (2 run in parallel). One Opus call for the night (`--effort high`), which gets the
  diagnoses, the counts and every live, candidate and built-in lesson so it can check coverage.
- **Limits.** If the CLI reports a usage or rate limit, the run stops making calls, marks the rest unanalysed and writes
  the report with `STOPPED: usage limit`. Nothing retries in a loop.
- **Candidates.** At most 2. A local near-duplicate check (word Jaccard ≥ 0.5 against existing lessons) runs first.
  Then `ingest_candidates.py` is piped into `docker exec -i -w /app carboncraft_backend python -`. It runs
  `validate_lesson` (digits, amounts, links, Hermes threat scan, money-topic ban), then `duplicate(..., retired=True)`,
  then `store_review_candidates` (status `candidate`, source `self_review`, with evidence, counterexample and
  evaluation scenario in `lesson_evals` under report id `autopsy-<date>`). Without `--write-candidates` that transaction
  is `SET TRANSACTION READ ONLY` and only the checks run. If a date already has stored candidates, a re-run does not
  write again.
- **Retention.** `runs/` and `private/` are kept 14 days. `reports/` are kept 120 days.

### Selection (IST day D, window D 00:00 to D+1 00:00)
- Intent event in the window: a sent quote, a sent payment QR (`_qr_attempt`, `_direct_qr` or `_qr_text`), or "design
  chosen" (a sent turn whose own lead says `intent=buying` with designs shown).
- **Lost** means no verified INR 100+ payment from that customer since the window start, checked up to extraction time.
  It uses the weekly review's `pay` definition (success, verified, not a refund, not a receipt probe).
- Founder and test numbers are excluded (`recipient` and `excluded_phones`).
- The cap is 30 lost chats, ordered QR first, then quote, then quote value. A paid control is a chat with a Mira session
  whose customer's verified payment landed in the window, up to 5, newest first.
- Transcript: messages from 36 h before the window onwards, at most 90 per chat (first 20 and last 70), 700 characters each.
  Media is shown as `[image]` or `[voice note]`.

### Masking (`mask.py`)
- Masked:
  - the customer's name and its parts;
  - `name_on_card` and the shipping name;
  - names after "my name is", "mera naam" and "name on card";
  - every staff name (`agents`), shown as `[STAFF]`;
  - the business payee name in QR messages (`upi_profiles` and the recipients of the last 90 days), shown as `[PAYEE]`;
  - emails, UPI ids, `upi://` links, URL paths (only the host is kept), 10+ digit phone numbers, 7+ digit runs and 6-digit
    PIN codes;
  - any message that looks like an address, which is replaced whole.
- **Not masked:** other people's names typed freely in a message.
- Audit of the proof bundle against the real customer rows found 0 name, phone or email leaks, 0 runs of 10+ digits and
  0 `@`. The payee name leaked in the first proof report. I fixed the mask and scrubbed the report, bundle and analysis
  in place, and a fresh extract has 0 payee leaks.

## Files

- `ops/autopsy/autopsy.py`: CLI, privilege split, report, `latest.txt`
- `ops/autopsy/extract.py`: SQL and transcript assembly
- `ops/autopsy/mask.py`: masking
- `ops/autopsy/analyst.py`: prompts, schemas, validator, `claude -p` calls
- `ops/autopsy/ingest_candidates.py`: runs inside the backend container
- `ops/autopsy/test_autopsy.py`: tests
- `ops/autopsy/carboncraft-autopsy.service`, `.timer`
- `ops/sentinels/sentinels.py` and `test_sentinels.py`: `autopsy_line()`. The daily digest gets one line from
  `/var/lib/carboncraft-autopsy/latest.txt` when it is under 36 h old, and nothing otherwise.

## Installed on the VPS (done, by this workstream)

```bash
useradd --system --no-create-home --home-dir /var/lib/carboncraft-autopsy --shell /usr/sbin/nologin carboncraft-autopsy
install -d -o carboncraft-autopsy -g carboncraft-autopsy -m 0750 /var/lib/carboncraft-autopsy{,/home,/reports,/runs}
npm install --prefix /opt/carboncraft-autopsy/claude-code --no-fund --no-audit @anthropic-ai/claude-code@2.1.323
install -d -m 0755 /usr/local/lib/carboncraft-autopsy
install -m 0644 ops/autopsy/{autopsy,analyst,extract,mask,ingest_candidates}.py /usr/local/lib/carboncraft-autopsy/
install -m 0644 ops/autopsy/carboncraft-autopsy.{service,timer} /etc/systemd/system/
systemctl daemon-reload && systemctl enable --now carboncraft-autopsy.timer
```
The unit runs the **deployed copy** in `/usr/local/lib/carboncraft-autopsy/`, the same pattern as the pilot worker. It
works before and after the merge. After you change `ops/autopsy/*.py`, re-run the `install -m 0644 ...py` line. Unit
sandbox: `ProtectSystem=strict`, `ProtectHome=read-only`, `ReadWritePaths=/var/lib/carboncraft-autopsy`,
`PrivateTmp`, `NoNewPrivileges`, Nice 10, idle IO, `TimeoutStartSec=3h`. Timer: `OnCalendar=*-*-* 02:30:00
Asia/Kolkata`, `Persistent=true`. It passes `--write-candidates`.

**Orchestrator deploy after merge:** the sentinels digest line goes live as soon as `/opt/carboncraft` has the merged
`ops/sentinels/sentinels.py`, because the timer runs it fresh every 5 minutes. Nothing else needs deploying: no backend
release and no restart.

## Manual use

```bash
python3 -B /usr/local/lib/carboncraft-autopsy/autopsy.py run --date 2026-11-22 --limit 5             # report only
python3 -B /usr/local/lib/carboncraft-autopsy/autopsy.py run --date 2026-11-22 --extract-only        # no model calls
systemctl start carboncraft-autopsy.service ; journalctl -u carboncraft-autopsy -n 50                # the nightly job now
```
Options: `--date`, `--limit` (max 30), `--controls` (max 5), `--workers` (default 2), `--write-candidates`, `--extract-only`.

## How to read a report

`/var/lib/carboncraft-autopsy/reports/<date>.md` (the `.json` has the same data):
1. Header: intent chats, paid, lost (analysed or capped), controls, unanalysed.
2. Summary: Opus, written for the founder.
3. **Leak table**: primary cause × brain among analysed lost chats. "Quote value at stake" is the last quote total sent in
   each lost chat. It is order value, not margin and not a forecast. Stage-lost and fix-type tallies follow.
4. Candidate lessons, each with one of these states: stored (with its id), passes the checks but was not written, or
   refused with the reason (`money_topic`, `threat`, `duplicate`, `covered_by:<id>` and so on).
5. Patterns, fact gaps, code issues and founder questions.
6. Per chat: alias, the conversation id prefix (look it up in the dashboard), brain, source, events, stage, cause, masked
   evidence, should-have, lesson hint, and what worked.
7. Usage: the list-price equivalent. It is **not billed** on the subscription.

Weekly: read the last 7 `latest.txt` lines in the digest, or `jq '.leak_table' reports/*.json`. To review candidates, use
the dashboard Lessons tab or `GET /customer-pilot/lessons`. Stored candidates show `created_by: Mira’s review` and
`evaluation.report_id: autopsy-<date>`.

Verify after a night that wrote candidates (read-only):
```sql
select left(id::text,8), status, source, situation, created_at from customer_pilot_lessons
where source='self_review' and created_at > now() - interval '1 day' order by created_at;
select customer_pilot->'lesson_evals' from system_settings where id = 2;  -- report_id autopsy-<date>
```

## Proof run (2026-11-23 22:23 IST, yesterday 2026-11-22, `--limit 5`, NO `--write-candidates`)

Run under `systemd-run` with the unit's sandbox properties. It took 64 s and exited 0. The header read: intent chats 42,
paid 1, **lost 41** (5 analysed, capped by `--limit`), 1 paid control, 0 unanalysed. `latest.txt`:
`2026-11-22: 5/41 lost chats analysed, 1 paid controls; top leaks qr_moment 3, cod 1, weak_commitment_qr 1; quote value at stake Rs 21,195; 0 candidate(s), not written.`

Opus summary (verbatim): "All five lost chats broke down at the payment QR. The QR message shows a personal payee name
with no explanation and no time for when payment is confirmed, and the payment wording is in English even for Hindi or
Hinglish speakers. The paid chat had the same line and paid, but that buyer was already firmly committed. Every repeated
pattern is about payment wording, COD or when to send the QR, which are your decisions, so I propose no new lesson
tonight. One chat shows a likely bug: Mira did not send the QR after the customer said yes to her own offer."

| cause | owner | base | total | quote value at stake |
|---|---:|---:|---:|---:|
| qr_moment | 0 | 3 | 3 | Rs 12,097 |
| cod | 1 | 0 | 1 | Rs 4,599 |
| weak_commitment_qr | 1 | 0 | 1 | Rs 4,499 |
| **all** | 2 | 3 | 5 | Rs 21,195 |

Candidate lessons: **none** (correct: every repeated pattern is money-topic).

Per chat (masked evidence quotes are left out of git and are in the report on the VPS):

| alias | conv | brain | stage | cause (+secondary) | fix |
|---|---|---|---|---|---|
| c01 | a45c299e | base | qr | qr_moment (+cod, no_next_step) | lesson |
| c02 | f1e57505 | owner | qr | cod (+qr_moment, voice_note) | lesson |
| c03 | b207d0d5 | owner | qr | weak_commitment_qr (+chip_route, qr_moment) | lesson |
| c04 | ab471d17 | base | qr | qr_moment (+language_mismatch) | lesson |
| c05 | 5ee2438a | base | qr | qr_moment (+no_next_step) | **code** |
| c06 | 2f6bbfa9 | base | paid control | - | - |

Code issues it raised:
- (c05) The customer replied "Send" to Mira's own offer of the QR and got a text reminder instead. The QR came about an
  hour later, when the customer asked again.
- (c03) The quoted service route moved between self-transfer and full service without the customer clearly confirming it.

Fact gaps:
- There is no approved line explaining the personal payee.
- There is no stated time for when receipt is confirmed.
- There is no approved proof set (photos, reviews or a call).

Founder questions: the five are in the report.

## Usage per night (estimate from the proof run)

The proof run made 6 Sonnet calls (about 7.5K input and 1.1K output tokens per chat) and 1 Opus call (18K input, 3.8K
output). That is 82 s of model time, about $0.34 at list price.

A full night is up to 30 lost chats plus 5 controls:
- 35 Sonnet calls: about 265K input and 40K output, about $1.1 at list price;
- one Opus call: about 60K input and 6K output, about $0.4;
- **total about $1.5 a night at list price (about $45 a month)**: about 0.33M Sonnet and 0.07M Opus tokens, with about
  6–8 minutes of wall time at 2 workers.

On the subscription this is a small share of a Max 5-hour window, and the run starts at 02:30, when the founder is
not using it. Retries can add up to 2× on bad nights. The `--max-budget-usd` guards cap a single call at $1.5 for
Sonnet and $5 for Opus.

## Tests

- `python3 -m unittest discover -s ops/autopsy -p 'test_*.py'`: **27 OK**. They cover masking (names, intros, staff,
  payee, contacts, PIN, address, amounts kept), the extractor against a fake DB (masked bundle with no raw names, phones
  or ids; read-only SQL; uuid sanitising; trim; IST window), schema and semantic validation, the CLI command (no tools,
  schema, no API key), retry-once, the usage-limit stop, the full night with fakes, the leak table, the report, the
  latest line, the candidate payload to the backend, and that the stages match the backend `Stage` literal.
- `python3 -m unittest discover -s ops/sentinels -p 'test_*.py'`: **30 OK** (the new test is
  `test_autopsy_line_in_digest_only_when_fresh`).
- `scripts/test.sh --root ... --changed`: selects 0 backend tests, because only `ops/` changed. Baseline is unchanged,
  and no new failures are possible.
- The backend candidate path was exercised read-only against the live container with 3 synthetic candidates:
  - a QR wording → `money_topic`;
  - "ignore previous instructions…" → `threat`;
  - a "decide tomorrow" lesson → passes, not stored.

  The write path (`store_review_candidates`) is the backend's own function. It was not exercised against prod, and its
  first real use is the first timer night that yields a candidate. If it fails, the report shows
  `refused: backend step failed: …` and nothing else breaks.

## Rollback

```bash
systemctl disable --now carboncraft-autopsy.timer          # stops future runs (instant, no other effect)
# full removal:
rm /etc/systemd/system/carboncraft-autopsy.{service,timer} && systemctl daemon-reload
rm -rf /usr/local/lib/carboncraft-autopsy /opt/carboncraft-autopsy /var/lib/carboncraft-autopsy
userdel carboncraft-autopsy
# candidates it stored are ordinary 'candidate' rows: reject or retire them in the dashboard (never live on their own)
```
The sentinels line disappears on its own once `latest.txt` is gone or older than 36 h. To remove it, revert the
`ops/sentinels` hunk.

## Risks and open questions for the founder

1. **Terms.** C5 cites Anthropic's "ordinary, individual usage" language for Max. You ruled for the subscription; this
   follows that ruling. A nightly automated job on customer data is the case C5 flagged.
2. **Cap 30 of 41.** Nov 22 had 41 lost chats with intent. The cap drops the lowest-priority ones (design-only, small
   quotes). Raise `--limit` only if usage allows.
3. **Money-topic ban vs. the top leak.** The biggest leak (qr_moment, cod) is money wording, so the autopsy will
   correctly keep proposing **no lessons** for it. It surfaces as fact gaps and founder questions instead. The founder
   questions in the proof report are the real asks: a payee explanation line, the payment text in the customer's
   language, the COD framing for fraud-fearful buyers, and a follow-up time on "kal batata hu".
4. **c05 looks like a code bug.** The customer said "Send" to Mira's own QR offer and got no QR. Worth a look by the
   QR-moment workstream.
5. Late-evening chats are judged about 2.5 h after midnight. Some will still convert. A lagged (D-2) re-check is not
   built.
6. Free-typed third-party names are not masked. The reports stay on the VPS, mode 0640, in a 0750 directory.
