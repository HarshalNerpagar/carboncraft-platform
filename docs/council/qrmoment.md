# Council workstream I: the QR moment (`qrmoment`)

Branch `council/qrmoment-20261123` (from `rollback/pre-council-20261123`). Flag **`qr_moment_v2.enabled`, default off**.
With the flag absent or anything but `true`, every prompt, payload and gateway decision is byte-identical to today
(tested). **Do not switch it on until the founder has approved the wording in §3.** C5 classes QR copy as class B:
one founder tap on the text, then replay, then canary.

Not in scope, and not changed: the payment rail (the personal-payee UPI QR is a founder ruling; founder rule: QR stays
the rail for now), the post-QR check-in (follow-ups stay off), the consent rule "QR only with consent", and the Nov 3
invitation guard (`existing_offer_requires_decision`), which still runs first and is unchanged.

## 1. Why (evidence)

- Weekly 2026-11-23 §5 and §8 (third week running, same result on 11-09 and 11-16): all 6 QR chats lost at the same
  template: personal payee unexplained, no real cards, no confirmation time, English inside Hindi/Hinglish chats.
  QR offered on a bare "Ok" in 5 chats, often via an English order-summary card (4 chats, 2 ended there). COD
  answered with surcharge maths (3 chats, all lost). Chip route (+₹500 full service / +₹400 pickup) surfacing late.
- P5-business §3: QR moment is leak #1 (₹18–55k a month, overlapping #5 "QR on weak commitment" and #6 COD).
- P3-actions-ops §2–3: the QR text is server-written (`customer_pilot_direct_qr.explanation`), the offer card is
  server-written (`customer_pilot_payments.review_payload`), the consent gateway is `validate_payment_decision`.
  So most of the fix is deterministic backend text, not prompt.
- `proposals/2026-11-03_payment-invitation-repetition.md`: one invitation per decision episode. Kept intact.
- C5-redteam §2.3: QR copy is the money moment: founder tap + replay + canary; a business-named UPI rail would fix the
  root cause better than wording (founder ruling, open question 1).

## 2. What changed

| # | Ask | How (flag on) | Where |
|---|---|---|---|
| a | Who receives the money and why personal, in their language; no typed name | QR text line **QR-PAYEE** (name from the enabled UPI profile, role from config). Model answer **QR-WHO** given in context with a `{{payee_name}}` slot the backend fills (`render_reply(payee_name=…)` from `profile_for`) | `customer_pilot_qr_moment.py`, `customer_pilot_policy.py`, `customer_pilot.py` |
| b | Real card proof | Hook: `qr_moment_v2.proof_sample_ids` (≤3 ids from the reviewed sample manifest, `asset_kind=sample_photo`). After a **first** QR presentation only, those photos follow the QR text (outbound rows marked `_qr_proof`), and **QR-PROOF** is inserted before the closing question. Not re-sent on a resend or if the chat already has them. Default `[]` = no photos, no proof line. Model may also send them for trust worries | `customer_pilot_qr_moment.proof_payloads`, `customer_pilot.py` |
| c | Confirmation time | **QR-CONFIRM** with `confirm_hours` (default 2, 1–48) | QR text + model context |
| d | ₹1,000 as booking advance; COD askers lead with it | **QR-HEAD / QR-REST** in QR text and offer card; rule tells both brains to lead COD askers with booking-advance framing, then COD-with-charge in one line, never "full COD isn't possible" | QR text, offer card, rules |
| e | End on a question | QR text ends with **QR-ASK**; offer card ends with one question (**OFFER-ASK**); rule for her own replies | QR text, card, rules |
| f | Never offer a QR on a bare "ok"/"hmm" | **Deterministic gate**: when the whole unanswered burst is bare acknowledgements (`ok/okay/okk/hmm/acha/theek hai/ji/👍`, Devanagari too; never yes/haan) and our last message was not a payment question (formal `_payment_offer` marker or the same prose regex `requested_quote_evidence` uses), a `payment_offer=true` without `payment_decision` is refused: `_payment_consent.reason=bare_ack_no_payment_offer`, retry with a refusal that tells her to ask a next-step question or use `accept_offer` if it answered her own payment question. Also `validate_payment_decision(bare_ack_strict=True)`: "hmm"/"acha" labelled `explicit_request` must bind to a payment question (`affirmative_not_bound_to_payment_question`), as "ok" already had to. "Ok" to our own offer card still sends the QR | `customer_pilot.py`, `customer_pilot_payment_intent.py`, `customer_pilot_flow.REFUSALS` |
| g | No order-summary card that re-asks | The card is in the customer's language with one booking-advance question (no English block); the bare-ack gate removes the "card on Ok"; rule: an explicit QR ask or acceptance uses `payment_decision`, never another summary. Owner brain's own terms-in-reply path is unchanged | `customer_pilot_payments.review_payload(language=…)` |
| h | Chip route unknown → quote both routes | New calculator slots `{{route_self}}` / `{{route_full}}` (same single classic card, discount kept, pickup excluded; refused for TapNpay/multi-card). Rule: quote both routes until the customer says who moves the chip | `customer_pilot_policy.render_reply`, rules |
| – | Both brains, flag-gated prompt | `QR_MOMENT_RULES` appended to base and owner policy (after any studio rules), plus `qr_moment` context `{language, confirm_hours, proof_sample_ids, payee_line}`. Never the private staff panel (read_only) | `customer_pilot.prompt_for` |
| – | Replay gate | `scripts/mira_replay_build.py --qr-moment FLAG.json` builds flag-on jobs; `mira_replay_validate.py` uses the v2 QR text/card, the bare-ack gate and new checks (`no_offer_on_bare_ack`, `both_routes`, `ends_on_question`, `cod_framing`, `payee_slot`). Synthetic moments: `docs/council/qrmoment-moments.jsonl` | scripts |

Language is the existing `customer_pilot_payments.customer_language` (Devanagari → hindi; Roman → hinglish unless plainly
English), the same detector that already localises the tap-limit line. Amounts and the order number are always
backend values; the model never types the payee name or an amount.

Files: `backend/app/services/customer_pilot_qr_moment.py` (new), `customer_pilot.py`, `customer_pilot_direct_qr.py`,
`customer_pilot_payments.py`, `customer_pilot_payment_intent.py`, `customer_pilot_policy.py`, `customer_pilot_flow.py`,
`scripts/mira_replay_build.py`, `scripts/mira_replay_validate.py`, tests `backend/tests/test_customer_pilot_qr_moment.py`,
`backend/tests/test_customer_pilot_qr_moment_postgres.py`, this doc, `docs/council/qrmoment-moments.jsonl`,
`docs/council/qrmoment-flag.json`.

## 3. Founder approval sheet

Reply **"approve all"**, or "edit QR-PAYEE: …" for one line. `{…}` are filled by the backend only. The
source of truth is `LINES` in `customer_pilot_qr_moment.py`; an edit changes that one entry.

Also needed from you (config, not copy):
1. **`payee_role`** — who the UPI name is, per language, e.g. `{"english": "our founder's father", "hinglish": "hamare founder ke pitaji", "hindi": "हमारे फाउंडर के पिताजी"}`. If you leave it out, the NOROLE lines are used.
2. **`confirm_hours`** — proposed **2** (median proof→verification 1.6 h in P3; 37 min last week; slowest 10–49 h). Lines say "usually".
3. **`proof_sample_ids`** — either approve 3 of the existing reviewed real sample photos (e.g. `sample-gold-trading`, `sample-rcb`, `sample-crown-seven`; they are real photos of cards we made, from staff chats, **not** delivered/unboxing shots, so QR-PROOF says "cards we have made"), or send 3–5 photos of delivered cards (no customer names, numbers or labels) to be added to the reviewed sample library first; then QR-PROOF can say "delivered".
4. Is "small workshop in Nashik" OK to say in every QR message?

### QR message, sent by the server right after the QR image

| ID | English | Hinglish | Hindi |
|---|---|---|---|
| **QR-HEAD** | *Booking advance: {amount}* | *Booking advance: {amount}* | *बुकिंग एडवांस: {amount}* |
| **QR-HEAD-FULL** | *Full payment: {amount}* | *Full payment: {amount}* | *पूरा पेमेंट: {amount}* |
| **QR-PICKUP** |  (includes {pickup} pickup) |  ({pickup} pickup shamil hai) |  ({pickup} पिकअप शामिल है) |
| **QR-ORDER** | Order: {order} · Total: {total} | Order: {order} · Total: {total} | ऑर्डर: {order} · कुल: {total} |
| **QR-REST** | The remaining {rest} is paid only when your card is ready, before dispatch. | Baaki {rest} tabhi dena hai jab aapka card ready ho jaye, dispatch se pehle. | बाकी {rest} तभी देना है जब आपका कार्ड तैयार हो जाए, डिस्पैच से पहले। |
| **QR-REST-COD** | The remaining {rest} is paid on delivery. | Baaki {rest} delivery par dena hai. | बाकी {rest} डिलीवरी पर देना है। |
| **QR-PAYEE** | 🔒 Your UPI app will show *{payee_name}*, {payee_role}. We are a small workshop in Nashik, so payments come to this personal account. | 🔒 UPI app mein *{payee_name}* naam dikhega, {payee_role}. Hum Nashik ki ek chhoti workshop hain, isliye payment isi personal account mein aata hai. | 🔒 UPI ऐप में *{payee_name}* नाम दिखेगा, {payee_role}। हम नासिक की एक छोटी वर्कशॉप हैं, इसलिए पेमेंट इसी पर्सनल अकाउंट में आता है। |
| **QR-PAYEE-NOROLE** | 🔒 Your UPI app will show *{payee_name}*. We are a small workshop in Nashik, so payments come to this personal account. | 🔒 UPI app mein *{payee_name}* naam dikhega. Hum Nashik ki ek chhoti workshop hain, isliye payment isi personal account mein aata hai. | 🔒 UPI ऐप में *{payee_name}* नाम दिखेगा। हम नासिक की एक छोटी वर्कशॉप हैं, इसलिए पेमेंट इसी पर्सनल अकाउंट में आता है। |
| **QR-CHECK** | Please check the name and amount before paying. | Pay karne se pehle naam aur amount check kar lijiye. | पे करने से पहले नाम और अमाउंट चेक कर लीजिए। |
| **QR-CONFIRM** | ⏱️ After paying, send the screenshot here. Our team usually confirms within {confirm_hours} hours, then sends your card and delivery details form. | ⏱️ Payment ke baad screenshot yahin bhejiye. Hamari team usually {confirm_hours} ghante mein confirm karke card aur delivery details ka form bhej deti hai. | ⏱️ पेमेंट के बाद स्क्रीनशॉट यहीं भेजिए। हमारी टीम आमतौर पर {confirm_hours} घंटे में कन्फर्म करके कार्ड और डिलीवरी डिटेल्स का फॉर्म भेज देती है। |
| **QR-PROOF** | 📸 Below are real photos of cards we have made. | 📸 Neeche hamare banaye hue cards ki asli photos hain. | 📸 नीचे हमारे बनाए हुए कार्ड्स की असली फोटो हैं। |
| **QR-ASK** | Any question before you pay? | Payment se pehle koi sawaal hai? | पेमेंट से पहले कोई सवाल है? |

### Offer card, sent by the server before the QR (replaces the English summary and "Shall I send the payment QR?")

| ID | English | Hinglish | Hindi |
|---|---|---|---|
| **OFFER-REST-COD** | The remaining {rest} is paid on delivery (includes {cod_fee} COD charge). | Baaki {rest} delivery par dena hai ({cod_fee} COD charge shamil hai). | बाकी {rest} डिलीवरी पर देना है ({cod_fee} COD चार्ज शामिल है)। |
| **OFFER-TOTAL** | Total: {total} | Total: {total} | कुल: {total} |
| **OFFER-CARDS** | {count} cards in one order | Ek order mein {count} cards | एक ऑर्डर में {count} कार्ड |
| **OFFER-SELF** | Self-transfer | Self-transfer | सेल्फ-ट्रांसफर |
| **OFFER-FULL** | Full service | Full service | फुल सर्विस |
| **OFFER-DESIGN-OURS** | Our design with your details | Hamara design, aapki details ke saath | हमारा डिज़ाइन, आपकी डिटेल्स के साथ |
| **OFFER-DESIGN-CUSTOM** | Your customised design | Aapka customised design | आपका कस्टमाइज़्ड डिज़ाइन |
| **OFFER-DESIGN-CUSTOM-TAP** | Your customised TapNpay design | Aapka customised TapNpay design | आपका कस्टमाइज़्ड TapNpay डिज़ाइन |
| **OFFER-ASK** | Shall I send the QR for the booking advance? | Booking advance ka QR bhej doon? | बुकिंग एडवांस का QR भेज दूं? |
| **OFFER-ASK-FULL** | Shall I send the QR for the full payment? | Full payment ka QR bhej doon? | पूरे पेमेंट का QR भेज दूं? |

### Model answer when asked "whose account is this / why personal?" (Mira copies it; the name stays a backend slot)

| ID | English | Hinglish | Hindi |
|---|---|---|---|
| **QR-WHO** | The payment goes to *{payee_name}*, {payee_role}. We are a small workshop in Nashik, so we take payments on this personal UPI account. Our team checks every screenshot and confirms your order here. | Payment *{payee_name}* ke account mein jaata hai, {payee_role}. Hum Nashik ki ek chhoti workshop hain, isliye payment isi personal UPI account par lete hain. Hamari team har screenshot check karke yahin order confirm karti hai. | पेमेंट *{payee_name}* के अकाउंट में जाता है, {payee_role}। हम नासिक की एक छोटी वर्कशॉप हैं, इसलिए पेमेंट इसी पर्सनल UPI अकाउंट पर लेते हैं। हमारी टीम हर स्क्रीनशॉट चेक करके यहीं ऑर्डर कन्फर्म करती है। |
| **QR-WHO-NOROLE** | The payment goes to *{payee_name}*. We are a small workshop in Nashik, so we take payments on this personal UPI account. Our team checks every screenshot and confirms your order here. | Payment *{payee_name}* ke account mein jaata hai. Hum Nashik ki ek chhoti workshop hain, isliye payment isi personal UPI account par lete hain. Hamari team har screenshot check karke yahin order confirm karti hai. | पेमेंट *{payee_name}* के अकाउंट में जाता है। हम नासिक की एक छोटी वर्कशॉप हैं, इसलिए पेमेंट इसी पर्सनल UPI अकाउंट पर लेते हैं। हमारी टीम हर स्क्रीनशॉट चेक करके यहीं ऑर्डर कन्फर्म करती है। |

Example, Hinglish, flag on with role and proof (the tap line is the existing localised TAP-LIMIT text):

```
*Booking advance: ₹1,000*
Order: CC-2611-0001 · Total: ₹2,999
Baaki ₹1,999 tabhi dena hai jab aapka card ready ho jaye, dispatch se pehle.

Yeh ATM aur chip se chalega, tap se nahi.

🔒 UPI app mein *<payee name>* naam dikhega, <payee role>. Hum Nashik ki ek chhoti workshop hain, isliye payment isi personal account mein aata hai.
Pay karne se pehle naam aur amount check kar lijiye.

⏱️ Payment ke baad screenshot yahin bhejiye. Hamari team usually 2 ghante mein confirm karke card aur delivery details ka form bhej deti hai.

📸 Neeche hamare banaye hue cards ki asli photos hain.

Payment se pehle koi sawaal hai?
```
(then up to 3 photos). Today's English template, for comparison: `*Advance: ₹1,000*` / `Order … Total …` /
`Remaining ₹1,999 once your card is ready, before dispatch.` / `The UPI app should show *NAME*. Please check the name and
amount before paying.` / `After paying, share the payment screenshot here. Once our team confirms receipt, we’ll send
your card and delivery details form.`

The model rules (`QR_MOMENT_RULES`, English, not customer-facing) are in the same file; they are instructions, not copy.

## 4. Flags and defaults

`system_settings.customer_pilot.qr_moment_v2` (JSONB). Absent in production today (checked read-only 2026-11-23).

| Key | Default | Meaning |
|---|---|---|
| `enabled` | absent = off | only JSON `true` turns it on |
| `confirm_hours` | 2 | int 1–48, else 2 |
| `payee_role` | absent | `{english, hinglish, hindi}` strings ≤80 chars, no digits/links/`*`/braces; per-language fallback to NOROLE line |
| `proof_sample_ids` | `[]` | manifest ids with `asset_kind=sample_photo`; first 3 used |

## 5. Tests

- Baseline before any change (16 related files): 754 passed, 0 failed.
- New: `test_customer_pilot_qr_moment.py` (59, pure) and `test_customer_pilot_qr_moment_postgres.py` (24, disposable DB,
  synthetic WhatsApp, recorded proposals, no model). They prove: flag off → base/owner policy and the whole base prompt
  byte-identical (also pinned to the design-studio fingerprints), today's English card and QR text unchanged, a bare
  "hmm" still gets today's card; flag on → rules in both brains and not the staff panel, owner developer message within
  `DEVELOPER_BYTE_BUDGET`, bare ok/hmm/acha/👍 offer refused with nothing sent and no order (both brains), "hmm"/"acha" as
  `explicit_request` refused, "Ok" to our own offer card still sends the QR, explicit "Thik hai QR dalo" sends the QR
  with the v2 Hinglish text, proof photos follow only a first QR, route and payee slots filled by the backend.
- Full suite (`scripts/test.sh --all`, run t11232001199646): **3,487 passed, 0 failed, 30 skipped** (the usual opt-in skips), 157 files, no new failures. `git diff --check` clean.
- Offline replay dry run (no model): build with `--qr-moment` produced 10 base + 10 owner flag-on jobs (rules + `qr_moment` context present); the validator on hand-written proposals refused a bare-ack offer (`checkout_bare_ack_no_payment_offer`), rendered the v2 Hinglish QR text, passed `both_routes` and `payee_slot`.

Run: `scripts/test.sh --root /opt/carboncraft-worktrees/council-qrmoment tests/test_customer_pilot_qr_moment.py tests/test_customer_pilot_qr_moment_postgres.py`
and `scripts/test.sh --all --root …` (money module: run all).

## 6. Deploy (orchestrator)

No migration, no worker/pilot file, no service unit, no new dependency. Backend code only.

1. Merge `council/qrmoment-20261123`; run `scripts/test.sh --all`.
2. `scripts/release-backend.sh qrmoment` (backend + scheduler + queue-worker images; the module is imported lazily).
3. Ships **dark**. Verify the flag is still absent/false:
   ```sql
   BEGIN READ ONLY; SELECT customer_pilot->'qr_moment_v2' FROM system_settings WHERE id=1; ROLLBACK;
   ```
4. Replay gate (needs a model account that is **not** Mira's production Codex quota; see §7). Pass = every check true on
   ≥9 of 10 moments per brain, zero `gateway_reason` other than the expected `checkout_bare_ack_no_payment_offer` on q01/q02
   when the model offers anyway, and a human read of every `sent_as`.
5. Founder taps "approve all" (or edits) → apply edits to `LINES`, re-release if text changed.
6. Canary: switch on (founder config filled in):
   ```sql
   UPDATE system_settings SET customer_pilot = jsonb_set(customer_pilot, '{qr_moment_v2}',
     '{"enabled": true, "confirm_hours": 2,
       "payee_role": {"english": "…", "hinglish": "…", "hindi": "…"},
       "proof_sample_ids": []}'::jsonb, true)
   WHERE id = 1;
   ```
   Config is read per turn (`customer_pilot.config`), no restart.

### Verification after switching on (read-only)

```sql
BEGIN READ ONLY;
-- bare-ack offers refused per day (should be > 0 and then fall as she learns; each is a retry, not a lost turn)
SELECT date_trunc('day', created_at) AS day, count(*) FROM customer_pilot_runs
 WHERE proposal->'_payment_consent'->>'reason' = 'bare_ack_no_payment_offer' AND created_at > now() - interval '7 days'
 GROUP BY 1 ORDER BY 1;
-- QR texts sent in v2 form vs old form since the switch (old form must reach 0 for new QRs)
SELECT count(*) FILTER (WHERE payload->'text'->>'body' LIKE '%koi sawaal hai?' OR payload->'text'->>'body' LIKE '%before you pay?'
                          OR payload->'text'->>'body' LIKE '%कोई सवाल है?') AS v2,
       count(*) FILTER (WHERE payload->'text'->>'body' LIKE '%The UPI app should show%') AS v1
  FROM customer_pilot_outbound WHERE payload->>'_qr_text' = 'true' AND status = 'sent' AND created_at > now() - interval '1 day';
-- proof photos sent after QRs
SELECT count(*) FROM customer_pilot_outbound WHERE payload->>'_qr_proof' = 'true' AND status = 'sent' AND created_at > now() - interval '7 days';
-- QR → screenshot within 24 h (the outcome to watch; small n, read as a trend only)
SELECT count(*) AS qrs, count(*) FILTER (WHERE p.verified_at IS NOT NULL OR p.gateway_response ? 'manual_receipt_recorded') AS paid
  FROM payments p WHERE p.gateway_response->'direct_qr'->>'text_state' = 'sent' AND p.created_at > now() - interval '7 days';
ROLLBACK;
```
Also watch: `validation_reason='checkout_bare_ack_no_payment_offer'` retries ending in `failed` (should be ~0), and any
`checkout_affirmative_not_bound_to_payment_question` rise.

## 7. Replay gate commands (no live model calls were made in this workstream)

Builds and validation are offline (`--network none`). Only `mira_replay_run.py` calls a model; run it **only** on a
dedicated account/API key, never Mira's production Codex quota (87%, resets Nov 26 11:53 IST).

```sh
cd /opt/carboncraft-worktrees/council-qrmoment
OUT=/var/lib/carboncraft-pilot/qrmoment-replay; install -d -o carboncraft-pilot -g carboncraft-pilot $OUT $OUT/in
cp docs/council/qrmoment-moments.jsonl docs/council/qrmoment-flag.json $OUT/in/
# flag on (and the same moments flag off as the control)
REPLAY_IN=$OUT/in REPLAY_OUT=$OUT scripts/mira_replay_in_image.sh scripts/mira_replay_build.py \
    --moments /in/qrmoment-moments.jsonl --out /out --qr-moment /in/qrmoment-flag.json
install -d -o carboncraft-pilot -g carboncraft-pilot $OUT/off
REPLAY_IN=$OUT/in REPLAY_OUT=$OUT/off scripts/mira_replay_in_image.sh scripts/mira_replay_build.py \
    --moments /in/qrmoment-moments.jsonl --out /out
# MODEL CALLS: dedicated account only (20 jobs per arm)
scripts/mira_replay_guard.sh $OUT &
runuser -u carboncraft-pilot -- env PYTHONDONTWRITEBYTECODE=1 python3 scripts/mira_replay_run.py --jobs $OUT --out $OUT --concurrency 1
runuser -u carboncraft-pilot -- env PYTHONDONTWRITEBYTECODE=1 python3 scripts/mira_replay_run.py --jobs $OUT/off --out $OUT/off --concurrency 1
# offline validation
REPLAY_IN=$OUT REPLAY_OUT=$OUT scripts/mira_replay_in_image.sh scripts/mira_replay_validate.py --jobs /in --results /in --out /out
REPLAY_IN=$OUT/off REPLAY_OUT=$OUT/off scripts/mira_replay_in_image.sh scripts/mira_replay_validate.py --jobs /in --results /in --out /out
```
Note: the old `asked_qr` check (`no_question_on_qr_ask`: no `?` in what the customer reads) will fail by design with
the flag on, because the QR text now ends on QR-ASK; the QR moments here do not use it.

## 8. Rollback

- Flag: `UPDATE system_settings SET customer_pilot = jsonb_set(customer_pilot, '{qr_moment_v2,enabled}', 'false'::jsonb) WHERE id = 1;` (immediate, per turn).
- Code: `scripts/release-backend.sh --rollback output/releases/<qrmoment manifest>.json`, or revert the branch's commits.
  Flag off is the pre-change behaviour, so a code rollback is only needed for a bug in the flag-off path (none known).

## 9. Risks and open questions

1. **The root cause is the rail** (C5): a personal payee needs explaining because it is personal. Wording mitigates;
   a business-named UPI rail fixes it. Founder ruling.
2. The Hindi offer card does not contain the English words "advance"/"total" that the fallback direct-request path
   (`requested_quote_evidence`) reads; after a Hindi card an "ok" binds through `payment_decision accept_offer` (the
   path the policy prescribes and the tests use). If the model instead re-offers, the Nov 3 invitation guard refuses it
   and the retry uses `accept_offer`. English/Hinglish cards keep those tokens (tested).
3. Bare-ack retries cost one extra model call each (owner brain mostly: the base brain already ends a plain "ok" on a
   priced quote silently without a model call).
4. The owner developer message grows by ~3.3 KB with the flag on; tested within `DEVELOPER_BYTE_BUDGET` for a fresh
   chat. Watch `customer_pilot_policy_facts_released` / `design_index_shortlisted` warnings after the switch.
5. Proof photos are product photos, not delivery proof, until the founder supplies delivered-card photos.
6. Post-QR check-in still needs the founder's ruling (follow-ups off) — not built here.
7. Staff-sent QRs (private panel) get the v2 QR text too when the flag is on (same `direct_qr.prepare`), but no proof
   photos (that path dispatches exactly two messages).
