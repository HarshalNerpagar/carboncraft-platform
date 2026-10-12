Latest payment repair: [saved-order advance authority](STORED-ORDER-ADVANCE-2026-10-13.md), deployed 13 October. Private QR requests can use approved saved custom-order totals/advances without a standard calculator quote. The reported ₹2,000 QR and separate text both have real delivered receipts; original order retained and bank verification remains pending. Final 66 checks passed.

# Automatic post-payment continuation — 11 October 2026

Implemented `f72f08e`; completed secure-details handoff `7ce476a`; initial
rollback checkpoint `4f9fe31`. Read
[flow, controls, diagnosis and final verification](POST-PAYMENT-CONTINUATION-2026-10-11.md).

Clicking supervisor bank verification now commits actual funds and durable
next-step work together. It sends one confirmation and the existing secure
details form if needed, without another Mira instruction. Pickup uses existing
address/readiness/courier verification and actual scheduled-label delivery.
Ordinary chat ownership stays unchanged; the exact approved transaction grants
pickup notifications without general model handover. STOP/human-only and
uncertain competing effects remain protected and visible in the order panel.

Payment/step/channel callback correlation recovers ambiguous accepted sends
without replay. The actual payment proof is acknowledged without cancelling a
later unrelated question. Form guards prevent duplicate requests. The active
recovery index is `post_payment_followup_001`; existing 20-second cadence is
retained. The signed advance comparison, pricing, website/Pixel, model,
greetings and unrelated carrier safeguards remain intact.

231 backend/pickup regressions plus 69 final form/hosted/UAE checks passed on
immutable candidates. Production build and source/exact-image desktop/mobile
verification/reload/continuation display passed with all test effects
intercepted. All backend schema/checkout/pickup/inbound/post-payment and dashboard
API/auth/CORS preflights pass before/after cutover.

Final release **22:06:59 IST**: API
`sha256:fd958682c8f47bc5acdb8ea500bce4261c117e0adb7533228d8cc6dc8860dddd`;
queue `sha256:34d9fc9b321739b29247b7ca4958fff4a8c9ee10f9f155be5cb4790c2ec3052a`;
scheduler `sha256:fad99e6f4b206a3e6d4078201090b8bfb9c0ad3dcc27517e22f8bb2906de88e1`;
dashboard `sha256:434bfb867335d666ff15d7f5add5c270cccef4ebc3b72a172e7c67bec03df9fc`.
Shared release lock and drained/frozen host units were used. Four services
healthy; host units active/unfrozen; all 4,274/4,272/4,272 Python and 23 dashboard
file hashes and original environments verified. Workers retain their own
checkout variants after an initial rejected candidate import was caught before
cutover.

The reported buyer already had the form and submitted real details at 20:38.
The final repair also fixes verification-before-details becoming Confirmed, and
reconciles that one stale status with an audit. ₹1,400 paid/₹3,499 due and submitted
data were preserved; no duplicate send, receipt, booking or historical replay.
Final live desktop/mobile/reload verification passed read-only.

Private evidence, exact two-stage rollback, manifests, synthetic tests and
customer audit are under
`output/customer-support-pilot/post-payment-2026-10-11/`.
Preserve actual verified funds, sent messages, customer details, pickup states
and audit history on code rollback. Concurrent Caddy/site/research work excluded.

---

# Verified advance status display — 11 October 2026, 20:00:20 IST

Implementation `3d1666a`; rollback checkpoint `91fe02c`. Read
[diagnosis and verification](ORDER-STATUS-DISPLAY-2026-10-11.md).

The reported payment screenshot was already reviewed and its ₹1,400 advance
verified. The backend correctly stored `advance_received`, with ₹3,499 remaining
and customer card details still outstanding. Both dashboard order surfaces lacked
this fulfillment state and silently displayed Pending. No duplicate payment
verification or forced confirmation was performed.

All twelve backend order states now have one shared display registry, a complete
TypeScript union, a backend-enum contract regression and a neutral unknown-state
fallback. The Orders page has an Advance received filter; details explain the
outstanding customer fields. Existing manual transitions retain their scope.
Stored advance terms, including the ₹500/₹1,000 website comparison, are unchanged.

TypeScript/production build, the status-contract regression and desktop/mobile
verification/reload/filter tests passed against source and the exact release
image. Authenticated candidate and public-live checks show the reported order
correctly on desktop, mobile and reload, with no page errors or forwarded
customer/financial writes. Before/after order, payment, proof and audit snapshots
are identical.

Dashboard image:
`sha256:957cfadff9df776473f584af05c05619d819f950170544e7be212035f97fcbed`.
All 23 compiled release files match; dashboard health and pre/post production
API/auth/CORS checks pass. Only dashboard recreation occurred under the shared
release lock. Backend, queues, host workers, website and concurrent Caddy work
are untouched.

Rollback: `carboncraft-order-status-before:20261011`, immutable prior dashboard
`sha256:902b833ace295209c8fa866a4878afd2e5acc765872de16cda11ab1bb57a8503`.
Exact frozen compose, private read-only evidence, browser screenshots and release
manifest remain in `output/customer-support-pilot/payment-status-2026-10-11/`.
Preserve order/payment history on code rollback.

---

Latest founder design rule: [front artwork and fixed back](FIXED-BACK-RULE-2026-10-10.md), deployed 10 October. Full artwork is front-only; fixed back permits requested detail omissions and explicitly requested small logos/minor elements. Explain only when asked. This supersedes the broad custom-back override below. Seven actual Sol trials and 63 focused checks passed; no customer replay.

Latest preview repair: [custom back and private preparation](CUSTOM-BACK-PREVIEW-2026-10-10.md). Literal website lettering no longer blocks design briefs; explicit back-side requirements override default dummy typography. The reported request produced a preview with a clean visual review and was subsequently sent through the panel.

# DTDC docket-history safeguards deployed — 10 October 2026

[Root cause, architecture, release and evidence](../implementation/dtdc-carrier-evidence-2026-10-10.md). Founder authorised a root repair after the public tracking record disagreed with a CRM booking's reference and destination. Read-only carrier audit found 17 of 97 locally available air numbers already occupied and both booked intents with history predating submission. The 17 stock rows and two conflicting booked dockets are quarantined with retained proofs/audits. No replacement booking, new docket consumption, customer send or payment change was made.

Implementation `474ed5b` is live in scoped immutable API/queue/scheduler/dashboard images. Exact absence is required in a durable initial phase and a second GET immediately before the first POST. Lease/eligibility/shared-pool checks, timestamp identity guards and latched conflict prevent replay or cached label/print bypass. Carrier-reported delivery requires matching routing and actual delivery-event OTP proof before automatic final-order projection. Mandatory DTDC delivery OTP remains **not verified** for PO4362/B2C PRIORITY; founder is checking the dashboard. Do not invent an API field or confuse pickup-address OTP with delivery OTP.

Actual release image passed 140 isolated checks; compiled mobile/desktop cases, all preflights and live authenticated review/409-label checks passed. Six changed and 800 preserved runtime Python hashes were verified, along with 23 dashboard files. Sol, concurrent preview features, checkout/journey, stored advance terms and both production pickup systems remain unchanged. Host workers are active/unfrozen. DTDC still needs to reconcile its external booking/POD records; quarantine does not establish the physical recipient or recover the parcel.

---

# MetalExpress pickup production enabled — 10 October 2026, 11:30:07 IST

[Release and verification](../implementation/metalexpress-pickup-production-2026-10-10.md). Founder authorised the same secure forward customer-to-workshop collection flow for MetalExpress and one selected earlier paid pickup order. Separate brand enrollment/notification flags and prospective cutoff are enabled across API/queue/scheduler. Existing CarbonCraft production settings, signed advance comparison and Sol remain unchanged. Genuine captured/refund-adjusted MetalExpress payment evidence, registered workshop destination and exact brand/sender binding are enforced.

Both MetalExpress utility templates are approved. The selected buyer's single secure-form invitation has a real WhatsApp `sent` receipt; recipient delivery/read is not yet confirmed. Its state remains `awaiting_confirmation`, with no OTP or courier booking manufactured by us. The saved-address mobile form and authenticated pickup desk were verified read-only. Customer confirmation and genuine courier SMS verification precede booking; PDF notifications require actual scheduling evidence. Future eligible paid/address-saved MetalExpress orders enroll automatically. Historical/manual/DTDC collections remain excluded except the explicitly selected case.

Implementation `4af32e3`; immutable API/worker and independent MetalExpress website releases are documented above. Schema/checkout/pickup preflights, 244 focused API and 71 worker checks, compiled/source preservation and public/mobile checks passed. CarbonCraft production tracking/funnel checks passed after website cutover. Private customer links, receipts, canonical configuration and rollback evidence stay under ignored `output/metalexpress-pickup-production-20261010/`.

---

# Confident estimates deployed — 9 October 2026, 15:34:04 IST

[Reassurance guidance and release evidence](CONFIDENT-ESTIMATES-2026-10-09.md). Founder approved direct, positive estimated timing without unsolicited “not guaranteed” / “guarantee nahi” wording. Shared public/private policy, business memory and follow-up instructions updated; normal estimates remain self-transfer 3–4 days / full service 7–10 days for the complete journey. Real delays, direct firm-deadline requests and relevant material limitations are answered honestly; no new warranty/refund promise.

Implementation `b693a08`; checkpoint `e581faa`, tag `codex/before-estimate-reassurance-20261009`. **32 candidate prompt/schema/quote checks and 14 actual Sol no-send scenarios passed**. API `sha256:428b34458712a54cafe1b8be304650c95f5f18dbe4d7f9bdc1f71c4f08aae389`; queue/scheduler `sha256:ae322d63513f92a2febd640602e87aada2b1623fbe2121c6ec418c55aaac45e5`. Three intended file hashes and installed runtime policy verified; schema/checkout checked on both distinct images, forward-pickup/inbox on API. Containers healthy; host workers active/unfrozen under shared lock and drain checks. Sol remains selected. No historical replay, pricing/greeting/scheduler/website/advance-experiment change. Private evidence and exact previous rollback set: ignored `output/customer-support-pilot/confident-estimates-2026-10-09/`.

The separately diagnosed empty-preview-path classification/generic design failure notice remains pending; this is only the founder-approved communication update.

---

# GPT-6.1 Sol restored — 9 October 2026, 14:46:26 IST

[Production restoration](SOL-RESTORED-2026-10-09.md) supersedes the Luna selection below. Founder approved `gpt-6.1-sol` after the matched benchmark. Shared model setting updated atomically with all other pilot configuration unchanged; active work drained and workers froze/thawed safely. Current API/queue/scheduler images retained, preserving checkout/journey and `43d2bf7` recovery. Fresh no-send worker response/schema/render check passed in 11.465s; live setting Sol, enabled/production, runtime ready, containers healthy and all host units active/unfrozen. No synthetic customer send, order, payment or context reset.

Checkpoint `83385fe`, tag `codex/before-sol-restore-20261009`. Private rollback/config/smoke evidence under ignored `output/customer-support-pilot/sol-restore-2026-10-09/`. Model rollback is a scoped setting merge, never a rollback to obsolete images. The independently diagnosed preview failure classification/copy bug is still separate pending work, not repaired by this model change.

---

# Measured Luna/Sol comparison — 9 October 2026

Read [benchmark method, findings and limitations](LUNA-SOL-BENCHMARK-2026-10-09.md). 36 matched unique scenarios plus six repeats (84 calls), eight gateway-feedback calls and eight Luna-medium calls: **100 no-send chat/action inferences**, plus four matched image-generation workflows. Same deployed prompts/schemas/capability data; no customer/order/payment/model-setting effect.

At low effort, usable first outputs were **Sol 36/36 and Luna 30/36**; with repeats Sol 42/42 and Luna 34/42. Median latency was 11.488s versus 4.764s. Luna's six unique misses concern literal money/draft rendering, staff-source binding and repeated dollar-design clarification. Corrective feedback: Sol 4/4, Luna 0/4. Luna medium improved the selected harder subset from 2/8 to 4/8. Sol generated both matched paired concepts; Luna returned one empty path and one rejected collage. These targeted rates do not measure live conversion, all future reliability or universal image quality.

Both exact model slugs are accessible on the dedicated Plus connection. Recommendation is Sol for current customer/private operations; **production is still `gpt-6-luna`**. The prior explicit model-failure recovery commit `43d2bf7` remains the backend source checkpoint. No production cutover was performed for this comparison. A separate backend design defect is diagnosed but unpatched: an empty generated path is labelled tool-unavailable, and all exhausted failures use misleading correction copy. Do not claim that the tool was absent or that the customer's design caused this incident merely from that error name.

Private evidence, grading and searchable report: ignored `output/customer-support-pilot/luna-sol-benchmark-2026-10-09/`. Paired input hashes and deployed worker hashes were checked. No real customer identifiers or transactional secrets belong in the tracked summary.

---

# GPT-6 Luna production migration — 9 October 2026

Deployed 11:39:55 IST. Production model setting is `gpt-6-luna` (GPT-6 Luna, distinct from GPT-5.6 Luna). Customer conversations, private work, design orchestration, engineering, optional follow-ups and learning use this configured model; effort remains low for customer/business/private/learning work, medium for image preparation, and high for engineering. The separate image-generation tool is unchanged.

One real-runtime synthetic no-send inference returned schema-valid output in 4.1 seconds. Schema, checkout/journey, pickup and WhatsApp-inbox release preflights passed. API, queue worker and scheduler are healthy with all intended hashes; all three host Mira units are active. The live database setting is verified. No customer or order effects. This is a compatibility smoke check, not a comparative quality benchmark.

Checkpoint `19d487b`, tag `codex/before-mira-gpt-6-luna-20261009`. API image `sha256:b686925ad0664a84791ce78974996d0b2be78b392a3dfa255e979e470d3c717c`; queue/scheduler `sha256:dbe3d01dfe4f8afe6bd59a2e1bbf2afa5904b5a63acb15082bcb6b85f5c504ad`. Rollback images: API `sha256:41ac604aad40d4d2dc44a41102df97423045ef4ee401b3fb98fe2464123110ed`; queue/scheduler `sha256:3f39c91cf39566f89f48f4ffa3b1cecf22314a32a763094fd634e54ec2d8382c`. Private rollback command and exact environment snapshots are under ignored `output/customer-support-pilot/gpt-6-luna-2026-10-09/rollback.py`; use the shared Mira release lock. Rollback restores only the model selection, host worker and these exact prior images.

Read [migration details and validation](GPT-6-LUNA-MIGRATION-2026-10-09.md).

---

# Relevant samples and proactive concepts — 8 October 2026

Deployed and verified **02:33:25 IST**, implementation `689370f`. Read [diagnosis, behavior, validation and rollback](VISUAL-SALES-2026-10-08.md). Checkpoint `ed3e883`, tag `codex/before-visual-sales-20261008`.

The narrow public keyword gate missed meaningful Hindi/Hinglish design requests. Approved-library retrieval now supplies a bounded multilingual/spelling-aware shortlist with actual descriptions, finishes, asset kinds and evidence provenance. Exact real samples are preferred within the requested variant; no invented Batman/logo inventory or unrelated colour substitution. Mira proactively sends relevant visuals and commissions a concept for a clear custom idea, preserving source/finish requirements and known customer decisions. Vague ideas get a focused question/inspiration. Payment-ready conversations, text-only preferences, customer timing and active-preview acknowledgements stay on their existing path. Private review and optional follow-ups share search; no silent-lead generation capability or cadence change.

The preexisting private policy measured 60,971 bytes, above the worker's 60,000-byte bound. Removing duplicated public payment instructions from the private contract reduces it to **58,064 bytes**, with its reviewed private payment policy retained. Public instructions are **54,545 bytes**. No size-limit increase.

**257 backend checks and 11 actual subscription-model scenarios passed**, including source-bound blue-logo/UV, proactive Batman/Rohan, original Gold, sher/lion, private sample preparation, quiet waiting, text-only and requested payment. Effects were mocked/no-send; no new image generation or production customer trial was performed. Existing generation/transport tests passed. Future paid-conversion uplift remains a measurement, not a claimed result.

API/queue/scheduler are healthy on `carboncraft-visual-sales:20261008`, digest `sha256:3f39c91cf39566f89f48f4ffa3b1cecf22314a32a763094fd634e54ec2d8382c`; all four intended hashes match in each service. All three Mira host services are active. Pre/post schema, durable checkout/journey, forward pickup and WhatsApp inbox contracts passed on the immutable release. Shared lock and zero-active-work checks were used. No schema/config/website/dashboard/host-worker change or historical replay.

Rollback image `carboncraft-before-visual-sales:20261008` restores the preceding inbound-media base with saved exact compose/environment. Preserve customer and verified delivery/payment history. Private manifests, tests, trial validation, build and cutover evidence: `output/customer-support-pilot/visual-sales-2026-10-08/`. Unrelated Caddy/site/research edits were excluded. The release retains the repaired acquisition/checkout backend; the website tracking release is separate.

---

# Forwarded inbound media and durable ingestion — 7 October 2026

Deployed and verified **12:32:43 IST**. Implementation `cd5684a`; rollback checkpoint
`2e5e8a1`. Read [root cause, coverage and recovery](INBOUND-MEDIA-RELIABILITY-2026-10-07.md).

The reported customer's two forwarded-image deliveries were rejected before
queue/storage because forwarding context was mistaken for a reply with a required
ID. The old endpoint acknowledged both failures with HTTP 200. No inbound image
was saved, and the original payload/media IDs were not retained; request one
resend after this repair rather than inventing chat history from the screenshot.

Forwarding flags and optional reply IDs now follow the provider contract. Signed
deliveries persist in a private PostgreSQL inbox before acknowledgement;
non-success validation/storage responses, leased processing, five bounded
attempts and a 20-second recovery cron prevent silent worker/queue loss.
Committed-ID deduplication cannot poison rollback retries, partial batches retain
successful siblings, and failed media downloads retry with their original
payload. Completed payload bodies clear after seven days; exhausted/rejected
deliveries remain private for review. No historical customer replay or synthetic
production message was performed.

**100 checks passed** on the actual immutable candidate with isolated PostgreSQL,
signed synthetic HTTP ingress and mocked customer/provider effects. Actual
dashboard message listing, caption, original bytes, WebP thumbnail and anonymous
denial are covered, alongside current Mira and payment regressions. The seven-day
saved-message audit found 330 inbound media rows, all with references and existing
nonempty local files; this cannot measure deliveries rejected before storage. The additive migration and immutable
inbound contract passed on the disposable database before production.

API, queue and scheduler run `carboncraft-inbound-media:20261007`, immutable image
`sha256:b677227160d495c762eb357daccef3be0d315814f9a82b6f04bb77ef1b17441e`.
All nine intended backend/migration hashes match in all three healthy services.
Pre/post schema, durable checkout/journey, forward-pickup and inbound contracts
pass. Shared release lock and zero-active-work checks were used; all three Mira
host units are active. Public readiness reports DB/Redis healthy, and the new
recovery cron has completed naturally without error. This does not claim a real
customer forwarded-image resend has already been received.

Current base preserved:
`sha256:b8b42c276b05713245e416f901c24b8eb10f799cb85beae77c8cbb59a441bf21`.
Rollback tag `carboncraft-before-inbound-media:20261007`; exact frozen compose,
rollback, manifests, tests and private evidence are under
`output/customer-support-pilot/inbound-media-2026-10-07/`. Retain the additive
inbox table/history when rolling back code. No dashboard image change.

---

# Dashboard login restored — 7 October 2026

[Login API configuration repair](../implementation/dashboard-login-repair-2026-10-07.md).
The prior frontend artifact pointed to the retired api.carboncraft.in/api/admin
address. Correct rebuilt endpoint is api-dashboard.carboncraft.in/admin; the
account/password/role and backend were intact. Dashboard image
`sha256:fba52e8267a05d85130c8b11e384d3cacec6e17cee3ba752997f643c8a34f490`
is healthy, with 23 built file hashes verified. Real browser login, protected
admin identity and cookie refresh after reload pass on candidate and public site.
Run `python3 scripts/check-release-dashboard.py IMAGE` for dashboard releases;
it checks the compiled API metadata against deployment configuration and live
routing/CORS, so a reused misconfigured build cannot silently pass health.
18 build-configuration checks and a negative retired-API artifact check passed.
Backend/queue/scheduler retain the air-only pickup image; Mira units remain active.
Private probes/configurations are under output/dashboard-login-repair-20261007/.

Latest model deployment: Sol 6.1 is enabled in production; low conversation/business reasoning, medium image preparation, high engineering implementation/review. See [migration evidence and rollback](SOL-6-1-MIGRATION-2026-10-06.md).

# Invited forward pickup trial — 6 October 2026

Checkpoint `946ad2d`; implementation `3d7880b`, branch `codex/shiprocket-forward-pickup`.
[Mechanism and test evidence](../implementation/shiprocket-forward-pickup-build-2026-10-06.md).
API/queue/scheduler, website and dashboard are healthy on scoped immutable overlays.
The private seller-session broker is active with encrypted credentials and preserved
verified device state. Schema/checkout/pickup preflights passed before and after
cutover under the shared release lock; 20 backend hashes match in all three services.
Existing Mira conversation/design/engineering units are active. The mobile form
redesign is deployed with explicit progress/waiting guidance, PIN-based read-only
city/state, and a future packing commitment. Current website image is
`sha256:e6bbbc5eac8008f43e7f0116f2a0745201becd9d67e01f3d339a8e6135ee7e6c`;
backend image is `sha256:6f4b818b93785eb7ab2b8728fc95a951e56eda4ae79bf6edbc55b2f06c70aa6d`.
Private form responses block the hosting-layer Google tag injection while
preserving Next hydration and screenshot previews; public analytics are preserved.

`SR_FORWARD_PICKUP_ENABLED=false`; `SR_FORWARD_PICKUP_TRIAL_ENABLED=true`.

Latest founder direction is **air only**: DTDC Air → Delhivery Air → Blue Dart Air,
then other eligible air services. Surface/unknown/conflicting modes are excluded;
no eligible air option pauses for review. Serviceability requests send mode=Air.
Current API/queue/scheduler image:
`sha256:42f5f1a33d6557e34f79537adc8fc86c92cddca119f8e9cee30b1ebc0195ba72`.
68 exact-image checks and real read-only DTDC Air 500gm selection passed;
release checks and both deployed source hashes are verified. No rebooking occurred.


Courier preference is now DTDC → Delhivery → Blue Dart, then other eligible
forward couriers only when the preferred brands are not serviceable. ETA and price
break ties within a brand; serviceable preferred brands over the rate cap require
review. Latest API/queue/scheduler image:
`sha256:e53ad3b9dd9d7afee644cf508939df78362cb89d4c3ae1cd01865c00122ba777`.
57 exact-image pickup/API checks and a real read-only DTDC selection passed;
preflight/after-release checks and service hashes/health are verified.


Latest backend overlay after the founder requested a fresh form:
`sha256:84fca54e497d3014fc467921e1108981085524cdd8fea6e8e32d2d607ec27280`.
One unfinished founder invitation is reused; previous scheduled collections retain
tracking/history. `shiprocket_trial_intake_001` updates the partial unique index.
The new blank invitation is private under `output/shiprocket-fresh-trial-20261006/`.
45 exact-image PG/API checks, release preflights and actual mobile opening passed.

The founder completed the real invitation: courier-phone verification passed,
with one existing forward shipment/AWB and downloadable label. Exact provider
readback confirms pickup scheduled for 7 October, with a nullable token.
[Verification/scheduling repair](../implementation/shiprocket-forward-pickup-repair-2026-10-06.md)
is deployed; three backend services are healthy, checkout/journey remain preserved.
Physical collection and stress review are still pending. Its signed URL is kept privately under
`output/shiprocket-forward-pickup-release-20261006/trial.private.json` and shared
with the founder in chat. Never automatically enrol historical manual or DTDC
requests. The founder fills the live form; normal customer enrolment stays off
pending genuine phone verification, label/schedule/collection and stress review.

Private image manifests, deployment/rollback compose snapshots and verification
records are in `output/shiprocket-forward-pickup-release-20261006/`. They include
credentials in protected configuration files and must remain outside Git. Preserve
the additive migration and provider identities on rollback. No commercial test
order, payment, customer message or courier was fabricated.

# Explicit handback after quota fallback — 6 October 2026, 15:06 IST

Deployed `0d84eb7`; checkpoint `62465ec`. Read [cause and corrected continuation contract](CONTINUE-HANDBACK-2026-10-06.md).

The reported Pankaj chat entered quota fallback, then the customer selected its human-help option. The return path retained a stale quota error and automatic policy while switching to human/paused. The panel interpreted that as a permanent block and displayed “automatic” as its cause. The runtime was already freshly ready. A private reviewed send correctly preserved ownership, but the separate explicit Continue control could not return it to Mira.

Overview and execution now share one current-state continuation decision. An authorised teammate can explicitly delegate a recovered fallback/human handoff back to Mira in the panel. Current opt-out, closed-chat, runtime and uncertain-effect blockers display their actual reason. The executor rechecks under the chat lock, retires pending legacy replies and selects the newest unanswered customer message. Source-bound delivered fallback FAQs prevent replay; welcomes/media do not falsely answer a question. Clean quota-interrupted inference can be prepared again without replaying effects. No bulk or automatic takeover of customer-requested human handoffs was added.

The same final immutable image passed 99 existing handback/fallback/private/link regression cases and all 25 new continuation cases after test-fixture corrections. Mocked desktop/mobile handback, TypeScript, targeted lint and production build passed. Schema and durable checkout preflights passed before cutover, with post-release checkout verification. All three changed backend hashes match the three healthy services; dashboard assets match; all three host workers are active. Shared release lock and zero-active-job checks used; no migration, host-worker or payment configuration change.

Backend/queue/scheduler: `carboncraft-continue-recovery-backend:20261006` (`sha256:d568760a9c5ba22221f2d8955101514fa82ad1f74bfe9e2b572a74248bdbd204`). Dashboard: `carboncraft-continue-recovery-dashboard:20261006` (`sha256:1fa43f9dd070bcf356ef348028badfb88fc9f2d470c09bc107271a7638007e30`). This is a scoped overlay on the prior operational-recovery release below, preserving durable checkout/journey ingestion and all previous fixes.

**Reported-chat outcome:** before the new release, a direct team reply had already triggered the existing unanswered-customer rescue. Mira replied at 14:56 IST about the requested gold-finish design. Post-release authenticated live checks confirm Mira active, no last error, working current controls and no page errors on desktop/mobile. We preserved this natural recovery; no control mutation, duplicate message, order change or private-send replay was performed. Do not claim this release sent that reply or restore this chat again. The fixed Continue path is covered by isolated integration and mocked browser tests; the live read-only check verifies its current active state.

Evidence, scoped manifests, saved compose, immutable rollback override and browser screenshots: `output/customer-support-pilot/continue-recovery-2026-10-06/`. Roll back code using the exact saved image override while retaining chat/audit history. Unrelated printing/courier/site work remains excluded.

---

# Mira operational recovery — 6 October 2026, 14:04 IST

Deployed implementation `7982fef`; checkpoint before edits `f73b4ca`. Read [diagnosis, architecture and validation](MIRA-OPERATIONAL-RECOVERY-2026-10-06.md). The founder requested a broad audit of recurring backend blockers and routine operational autonomy, while preserving review of customer effects.

The reported payment acceptance failed because the backend only recognised the original structured price message as the accepted question, even when a human subsequently asked for the same advance and the customer agreed. The model now selects the actual same-chat payment question separately from the authoritative quote. Specific binding errors reach one automatic fresh-context preparation repair. Private schema/rendering/attachment preparation errors use that same bounded repair, keeping the original entry and executing no effects. Internal notes now redact credential-like data instead of aborting the entire response; explicitly labelled six-digit delivery PIN codes are accepted as postal information. Amount, receipt, recipient and duplicate-effect checks remain in place.

Private Mira can now retrieve and attach approved catalogue samples or reuse an existing same-chat private preview, retaining exact image provenance and visible review warnings. These routine requests no longer require engineering. “Retry preparation” actually submits the request and shows its queued result. “Add information” focuses the composer and preserves unsent text. Only the latest identical instruction appears in attention cards; old attempts stay in history.

The engineering worker's repository snapshot failed because its systemd mount hid root's Git trust setting for the deploy-owned repository. Its exception reporter then failed to serialize subprocess bytes, hiding the cause until leases expired. Repository-scoped Git trust, safe failure journals, persisted terminal reports and bounded report retries are installed. Release and rollback use immutable image IDs, with the host-owned schema and checkout contracts before cutover. A real snapshot in the service mount copied 548 files successfully; no new autonomous code release is claimed by this verification.

API/queue/scheduler use `carboncraft-consent-recovery-backend:20261006` (`sha256:03c7eb65a89fe69a77e37f099b92fd1d4b1015eb36b0503c349ede9724873f20`). Dashboard uses `carboncraft-consent-recovery-dashboard:20261006` (`sha256:49186909ae9c3123f63aedc2eff4f16eba8b9bb26b4c72b540e443722dc8e51a`). The backend is a scoped overlay on the durable checkout repair image below. All seven intended backend hashes match across all three services; all dashboard assets and both installed engineering files match. Four containers are healthy and three host services are active. Cutover used the shared release lock, zero active jobs, immutable-image schema/checkout preflights and post-release checkout verification. No migration or payment configuration change.

Validation: initial 155 payment/policy checks; intermediate 76 private attachment/payment/design checks; final immutable image 103 focused tests; 16 engineering tests; five mocked desktop/mobile browser cases and 18 dashboard configuration checks; production build and targeted lint. Four actual-model replays distinguished staff-question acceptance from design consent and refusal, without customer transport. Authenticated live desktop/mobile panel verification passes with no page errors or forwarded customer mutations.

Two reported private requests were re-prepared against current state, preserving historical entries and conversation handlers. The payment customer had already paid through the team and has confirmed order `CC-2610-0037`; Mira now reports the verified advance and prepares no duplicate QR or reply. The failed Red Dead Redemption request now has the approved `sample-rdr` image and caption ready for review; its actual preview loads in production. No customer messages, receipts or orders were created by this recovery. Do not automatically send either recovered request on resume.

Private evidence, recovery IDs/results, model replays, tests, image/file manifests, saved host workers, frozen compose and exact rollback override are in `output/customer-support-pilot/qr-consent-recovery-2026-10-06/`. Roll back code with that saved override and the two saved engineering files, preserving customer/audit history and the durable checkout repair. Unrelated printing/courier/site changes remain excluded. Provider outages, quota exhaustion and genuinely missing business facts remain possible; routine failures should self-repair once or explain the remaining cause, not promise universal autonomous completion.

---

# Durable checkout image repair — 5 October 2026, 19:07 IST

API, queue worker and scheduler now run `carboncraft-journey-repair:20261005` (`sha256:72c2dee707bb5a94b5d3f239ea212f421732acff5a2536687ecd623cc277f124`). This is a scoped immutable overlay on the logo-preview image below: all current Mira/logo service hashes are preserved, host workers are active, and no customer actions were replayed. It restores previously deployed durable website checkout and journey ingestion code that was lost when a container-only patch was omitted from a later image lineage. The database migration was already applied.

55 backend tests passed (one existing opt-in skip); immutable-image schema and checkout contracts pass; all three services healthy and intended hashes verified. Production browsing is storing valid journey context again. First natural durable checkout/payment remains the outcome checkpoint. The founder retains the fast zero-field website flow; no new contact fields or WhatsApp recovery sends were added. Website attribution keys for the newly authorized portrait/Monopoly tests deployed independently at 19:13 IST on `carboncraft-website-p05:20261005`; raw IDs and WhatsApp markers passed public mobile/desktop intercepted smoke. Read [repair, evidence and rollback](../implementation/journey-checkout-repair-2026-10-05.md). Run the host-owned checkout and schema preflights before every future scoped backend release; do not rely on a patched container's old image identity.

---

# Multiple-logo previews and recovery — 5 October 2026

Deployed **15:09 IST**, implementation `6896601`, rollback checkpoint `cc4b285`. Read [diagnosis and correction mechanism](DESIGN-CONCEPT-RECOVERY-2026-10-05.md).

The reported two-logo request was understood by the conversation model, but the image worker required exactly one concept/pair and forced engraving colours. Actual generated outputs merged or omitted a logo and lost the requested ivory UV palette. Generation and review now share a contract that treats concept count, faces per concept, and decoration independently. Corrections receive their own rejected image, verified against the original job/reference manifest and content hash. Missing archives fall back to source images and findings. Public briefs now use the existing 4,000-character worker/private limit. Mira sees actual unresolved visual findings, not only a generic failure code; recovered findings remain in history but disappear from active correction context.

Verification: **71 backend checks and 52 worker checks passed**. The exact two-logo/source-image replay produced a useful comparison, caught a missing circular frame, and corrected it on the normal second attempt. Independent review then passed with no issues; provenance proves use of the prior failed pixels. An additional comparison against the longer private brief found only missing optional Option A/B labels. The existing private design entry was restored as a reviewable comparison, retaining that minor finding and original rejected result/artifact. Authenticated desktop/mobile checks confirm the real preview loads, with no page errors or customer mutations. No customer messages, orders or handler changes were made by recovery. The team had already sent one preview manually; normal handback later returned Mira to active ownership independently.

A separate engineering task in this chat had expired twice without a diagnosis. Setup exceptions previously fell outside job reporting and all outer exceptions were labelled bridge failures. Setup/execution now share terminal reporting, with stage/error categories, resilient diagnostic writes and new-job state reset. Injected directory/thread/snapshot failures now report immediately. **The original transient engineering exception remains unconfirmed** because its old logs omitted the cause; a controlled exact-claim/setup probe succeeded with build work disabled and its database state restored. No autonomous coding success is claimed for that historical task.

Backend/queue/scheduler: `carboncraft-logo-preview-backend:20261005` (`sha256:f765e1be279728a24450841c88ebaece90ca5a5f58972bd9c5337e37c0b68ae1`). Three scoped source hashes match all three healthy containers. Installed design and engineering workers match their release hashes; all three host services are active. Dashboard/site/payment configuration is unchanged. Saved compose configuration was checked against actual service environment values before deployment; unrelated printer/courier/site work remains excluded.

Rollback: the three `carboncraft-before-logo-preview-{backend,queue-worker,scheduler}:20261005` images plus saved design/engineering worker files in `output/customer-support-pilot/logo-preview-2026-10-05/`. Preserve chat, delivery and private recovery history. Private source images, test results, generated artifacts, release manifest, recovery record and live browser evidence are in that ignored directory. Automatic preview recovery remains one generation plus one correction; this does not guarantee every image or engineering issue can resolve autonomously.

---

# Mira official website replies and recovery — 5 October 2026

Deployed and verified around **14:03 IST**, implementation `0a28b1a`. Rollback checkpoint `e21e39a`, tag `codex/before-mira-website-reply-20261005`.

The reported customer asked for the official website at 13:14. Three inference completions were rejected at `reply` validation, including the bounded retry; no customer response was sent. The reply contract rejected every literal URL and had approved design/AMEX links but **no CarbonCraft homepage slot**. The whole session was then paused as `invalid_proposal`, and the frontend disabled Continue for all blocked states. Private instructions produced advice or a request for the already-known approved website, with no sendable draft. The human's 13:28 answer subsequently made those advice-only entries appear as stale drafts. The engineering loop was activated later, at 13:30; these earlier `needs_information`/advice results had not commissioned engineering.

The shared approved-link registry now includes `website=https://carboncraft.in` and is injected into both public and private instruction envelopes. Exact approved public URLs, including bare/www homepage forms, normalize through the same renderer instead of failing for syntax. No domain-wide allowance was added: lookalike hosts, credentials, ports, arbitrary paths, query redirects and unbound payment/form URLs remain rejected. Link/amount validation failures now report specific safe error codes to the repair attempt. Private continuation instructions prepare the actual customer reply; old AI advice cannot make an approved fact unavailable. Advice-only entries no longer acquire a meaningless stale-draft review.

A clean, exhausted `invalid_proposal` preparation failure retains its visible attention task without disabling future customer turns. Other uncertain/runtime failure handling is unchanged. For historical pauses, the server enables Continue only when it can identify the failed pre-effect reply and exclude sends, payments, designs, business tasks, opt-out and human holds. Continue can re-prepare that unsent turn or resume quietly when the human already answered. It never replays an uncertain effect. Only the technical reply incident is resolved; unrelated business tasks are preserved.

Private/public instruction duplication was also reduced: public-only turn, handback, lead, task and image-execution contracts are omitted from the private schema's policy. An actual-worker trial caught a size-limit failure before release. A regression now checks both full real instruction envelopes against the worker's 60,000-byte contract. No worker limit was raised.

Validation: **191 backend checks passed**, followed by **73 focused checks on the final image**, including the additional real-policy size regression (overlapping coverage). TypeScript/production build and synthetic desktop/mobile browser checks passed with zero page errors. Actual subscription-model public and private replays both answered the homepage question, passed schema/render validation, and did not request handoff or more information. One additional live model trial had a transient generic model failure; a subsequent bounded replay passed. No test customer messages or business actions were executed.

The reported chat was narrowly recovered after verifying its latest customer message was already answered by the human: **Mira active, no technical error, attention cleared, zero customer messages added**. The obsolete private request for a website link was corrected with previous result preserved in recovery metadata. Do not resend the website or replay its failed historical turn. Authenticated production desktop/mobile checks confirmed Mira handling, no stale-draft button on advice, unchanged orders/messages, zero browser errors and all customer mutations blocked during verification.

API/queue/scheduler are healthy on `carboncraft-website-reply-backend:20261005` (`sha256:9476ef63de0f5c0b8024e6a9678481db48c922f46a972517b8a18d31b8ebd4a8`); dashboard is healthy on `carboncraft-website-reply-dashboard:20261005` (`sha256:3a39702cf59e9568342566d708c6b764b6cacf6e2aa1b9ed6555f4959eebc498`). All five scoped backend hashes across three services and all dashboard assets match. Conversation, design and engineering host services are active. No schema, payment configuration or worker change. Unrelated printing/courier/site work was excluded.

Private case, source/image manifests, model replays, tests, browser evidence and recovery audit: `output/customer-support-pilot/website-reply-2026-10-05/`. Exact prior images use `carboncraft-before-website-reply-{backend,queue-worker,scheduler,dashboard}:20261005` and the saved compose/rollback override. Preserve customer/audit records when rolling back code.

---

# Mira engineering loop — 5 October 2026

Deployed and enabled at **13:30 IST**. Implementation `0dc12e7`, service-identity follow-up `e606a3e`; rollback checkpoint `79069a0`, tag `codex/before-mira-engineering-20261005`. Read [architecture, autonomy and exact limits](MIRA-ENGINEERING-2026-10-05.md).

Mira can now commission a separate engineering worker when an active administrator's private instruction requires a missing capability, or repeated private preparation failures indicate a structural issue. The original instruction is the durable job. Engineering reads a committed snapshot, edits supported backend Mira Python modules/tests, tests in offline non-root containers with disposable PostgreSQL and read-only baseline tests, and obtains independent code review. One correction cycle addresses failed tests/review. The model has no shell, live credentials, Docker access or deployment token. The trusted installed supervisor handles release/rollback.

Routine existing helper fixes can release automatically. Changes to critical operations, shared runtime/policy, or new executable capabilities require review of the exact tested patch in the same panel. Frontend code, database migrations, dependencies, infrastructure, external permissions and the supervisor itself remain outside autonomous modification scope. Do not describe this as universal self-development. A successful release re-prepares the original instruction against fresh context; it never replays a customer send, receipt confirmation, payment or identity approval. Conversation ownership is unchanged. No historical failed tasks were bulk retried.

Initial limits: one engineering job at a time, three new starts per rolling day, 24 inference steps per build/correction pass, one correction cycle, 40-minute inference budget and one interrupted-build recovery. Uncertain deployments stop for release-journal reconciliation. Customer inference remains a separate service. Engineering usage is retained per job privately and is not yet included in the customer-run usage dashboard.

Validation: **90 backend regression cases passed**, then all **12 engineering lifecycle cases** passed again on the final backend image after the rolling-budget query correction. **Seven supervisor boundary/rollback tests passed**. TypeScript/production build and synthetic desktop/mobile panel checks passed with zero page errors, including exact-patch release and cancellation. A real subscription-model canary independently inspected and repaired a deliberately broken duration helper, passed its behavioral test plus **78 unchanged regressions**, and passed a separate model review. The canary was isolated and was **not deployed**; no test customer messages or business actions occurred. This proves the coding/test/review path; the first autonomous production repair remains to be observed. The actual production rollout of the engineering system used the established manual scoped publisher.

All API/queue/scheduler files and all **22 dashboard assets** match the release. Four containers are healthy; conversation, design and engineering systemd services are active. Live bridge checks verified that the conversation-worker credential is rejected by engineering (401), while the separate engineering credential reaches the empty queue (200). `engineering_enabled=true`, daily limit 3. No payment settings or schema changed. Blue QR-first/manual receipt verification remains intact. The previously restored order-link request remains for ownership review; it was not automatically executed.

Images: `carboncraft-mira-engineering-backend:20261005` (`sha256:27583a974a8c96e04ebf9450bf69e4b4e15d090fedd4051ab120a2ee5b75f4fa`) and `carboncraft-mira-engineering-dashboard:20261005` (`sha256:ee4f61f74abfe7bc835852e5df117f2ff5193a162d4c4c4016015be0f3c53168`). Private manifests, configuration backup, canary, tests and rollback images are under `output/customer-support-pilot/engineering-2026-10-05/`. The supervisor is installed under `/usr/local/lib/carboncraft-engineering/`; private config `/etc/carboncraft/mira-engineering.json`, state `/var/lib/carboncraft-engineering/`. Rollback: disable engineering claims and the engineering service, then use the four `carboncraft-before-mira-engineering-*` images with the saved compose/overrides; preserve staff, customer and ledger records. Unrelated printing/courier/site changes were excluded.

---

# Mira order-contact linking — 5 October 2026

Deployed and verified around **12:24 IST**, implementation `0e80030`; checkpoint `0a072ab`, tag `codex/before-mira-order-link-20261005`. Read [cause, workflow and limits](ORDER-CONTACT-LINK-2026-10-05.md).

The reported website order was saved against another customer record and had no conversation link. Mira's seven staff operations had no reassociation handler; prompt/blocker changes alone could not perform it. `link_order` now provides exact same-brand private context and an admin-reviewed before/after contact action. It updates only the selected order's customer/conversation IDs, preserves receipts, amounts, shipping/card details and other orders, writes the actor/ownership attestation to the audit, resolves the exact ownership task, and refreshes pending context without changing the handler or sending a message. Closed customer windows do not block this private operation. Public lookup stays customer-scoped. The operation/schema inventory has a regression assertion.

Validation: **121 backend cases covered successfully across the regression run and focused rerun** (119 passed initially; two test-fixture phone collisions were fixed, then all 14 contact-link cases passed on the final image). TypeScript/build and synthetic desktop/mobile browser suite passed. Actual subscription-model replay selected the correct `link_order` with no capability issue. Cross-brand references, changed contacts/order facts, unauthorized/stale approvals, repeated and concurrent approvals, uncertain previous actions, closed windows, unchanged money and public non-disclosure were exercised. No real customer sends occurred during tests.

Recovered the reported private entry for **CC-2610-0021** as **ready for ownership review**, preserving its old failure result. **The order has not been reassociated; no new payment or customer message was created.** The founder can refresh the panel and approve “Verify ownership & link order” once after checking the displayed contacts. Authenticated production desktop/mobile verification loaded the actual review and enabled action, with zero page errors, customer writes blocked and unchanged orders/ownership. Do not automatically execute this recovered action on resume.

API/queue/scheduler are healthy on `carboncraft-order-link-backend:20261005` (`sha256:3ef99ef5287d1093db756f54d75136ebb440ef992250c0090cef2243b6c7385f`); dashboard is healthy on `carboncraft-order-link-dashboard:20261005` (`sha256:8e380552cccca49297fc247a9d9ad87574ca43910540bed49e3629b315e40ae4`). Four scoped source hashes match each backend service and all 22 dashboard assets match. Both host Mira workers are active. No schema, payment config or host-worker code changes; Enter submission remains supported. Unrelated printing/courier/site work was excluded from the overlay. Rollback images `carboncraft-before-order-link-{backend,queue-worker,scheduler,dashboard}:20261005`, compose, tests, read-only case/model evidence and production verification are under ignored `output/customer-support-pilot/order-link-2026-10-05/`. Preserve customer/audit history when rolling back code.

---

# Public preview references and recovery — 5 October 2026

Deployed **07:37 IST**, implementation `3ac77c3` and `33400ed`. Read [root cause, mechanism, verification and rollback](PUBLIC-PREVIEW-RECOVERY-2026-10-05.md). Checkpoint `dc7e033`, tag `codex/before-public-preview-repair-20261005`.

The reported public preview job contained a reference-aware brief, but the public backend handed no reference pixels to the image worker. Visual review rejected the unverifiable portrait. A terminal failed job had no correction retry/customer outcome, and the design-request flag separately caused an unnecessary acknowledgement reply. Public requests now bind exact same-chat references and layout, transport actual source images, preserve provenance, retry known generation/review failures once and use the durable outbox for a final failure update. Uncertain sends are never replayed. Acknowledging preparation no longer implies design approval. This supersedes the earlier documented public-reference limitation.

Validation: **220 backend checks and 50 worker checks passed**, plus 22 focused checks rerun on the final image after error-state cleanup. Actual planner inference selected both correct references and passed schema validation. Actual reference-guided image generation passed visual review and manual inspection. No migration/config/dashboard change.

The reported seated-photo Sultan preview was recovered individually after current-context, ownership, window, source-hash and duplicate checks. WhatsApp confirmed delivery **07:38:40 IST**. Only its failed-preview task was resolved with evidence; other questions/orders/payments/ownership were preserved. **Do not resend this recovery on resume.** Private delivery and repair records: `output/customer-support-pilot/public-preview-2026-10-05/`.

All three services are healthy on `carboncraft-public-preview-backend:20261005`, digest `sha256:5fc003ced2509a535e6a33ab05a599a125b571d74702266ef272599743aef5bd`; four scoped hashes match in each service, and the host design-worker hash matches. Both Mira services are active and ordinary customer work continued. Exact rollback images `carboncraft-before-public-preview-{backend,queue-worker,scheduler}:20261005` and saved worker/compose overrides are in the private evidence directory. Restore code only, preserving customer/delivery history. Unrelated printer/courier/site changes remain excluded.

---

# Mira private composer keyboard — 5 October 2026

Deployed dashboard-only at **03:09 IST**, implementation `eba822e`. Enter/Return submits private draft, task and guidance instructions; Shift+Enter inserts a newline. IME composition and existing empty/disabled/in-flight guards remain intact. The keyboard hint reflects both actions; customer reply review remains unchanged.

Validation: TypeScript/production build and synthetic desktop/mobile panel browser suite passed with zero page errors, including Enter submission, Shift+Enter newline and no submission during IME composition. No customer messages were sent. All 22 production dashboard assets match the build, dashboard is healthy and public HTTP is 200. API/queue/scheduler containers were not restarted.

Release: `carboncraft-mira-enter-dashboard:20261005` (`sha256:c400408705b58d553fe4674911c08f73cc9f9a86cf53ba1e2e763cf65d2d0c57`). Rollback: `carboncraft-before-mira-enter-dashboard:20261005`, source checkpoint `7e4b6a8`, tag `codex/before-mira-enter-20261005`. Private release/rollback manifests and browser evidence: `output/customer-support-pilot/mira-enter-2026-10-05/`. Unrelated printer/courier/site work remains excluded.

---

# Private-panel reliability and blocker audit — 5 October 2026

Deployed and verified around **03:03 IST**. Implementation `d04e07c`; rollback checkpoint `fe850d8`, tag `codex/before-private-panel-reliability-20261005`. Read [root causes, removed checks and remaining capabilities](PRIVATE-PANEL-RELIABILITY-2026-10-05.md).

Founder explicitly requested removal of noncritical blockers while retaining checks for critical effects. Private preparation now survives ordinary customer replies, new independent private tasks and handler changes. Queued drafts read fresh context; completed work stays available for review. Changed-context text/resources/previews can be kept through a context-bound review, without another model call. This cannot refresh financial/backend operation approvals. New instructions still invalidate send review; ownership and customer effects are unchanged.

Fixed `Rs.1000` and other normal currency prefix parsing. Generator and reviewer share the structured mockup layout contract. Default paired front/back previews no longer fail a contradictory model-written front-only requirement; explicit front-only is supported. Rejected private images retain their actual preview and specific issues as unsendable `needs_changes`, with a refinement action. Large valid reference photos adapt to the transport limit. Removed the harmless-form-of-address validation failure; professional tone stays prompt guidance. Closed messaging windows no longer disable private review/refinement.

Validation: **182 focused backend checks passed**, plus **82 additional regression checks** (some overlap), **35 worker checks**, TypeScript/build, synthetic desktop/mobile browser suite with new stale-draft/rejected-preview cases, and read-only schema preflight. Three actual subscription-model no-send replays validated the exact price instruction, correct reference-aware layout, and real catalogue attachment. Re-review of the existing generated concept against its references and corrected contract returned no visual issues; it was not regenerated.

Restored all three reported Mr_shaikh entries privately: catalogue, original image and ₹1,000 service reply. Previous error and recovery metadata are recorded; catalogue/image retain changed-context review. No customer messages, orders, receipt entries or ownership were changed by recovery. Actual authenticated desktop/mobile verification loaded the image and all three recovered results, with zero page errors and all customer mutations blocked. Historical source instructions were not promoted into global pricing policy.

All seven scoped backend hashes match across healthy API/queue/scheduler containers, all 22 dashboard assets match, and the host design-worker hash matches the release. Both Mira host workers are active; normal work continued. Blue direct-UPI QR remains the default and receipt verification remains manual. No schema/config changes.

Release images: `carboncraft-private-reliability-backend:20261005` (`sha256:c19eae5645a903262ba5ae7cd6d3abf93500501f01a933df2e971991f6cfbe80`) and dashboard `carboncraft-private-reliability-dashboard:20261005` (`sha256:1d6224c5b69a1166c3237c9676c289cbdbcc857a43e4066118936bb19bab115c`). Rollback uses the four `carboncraft-before-private-reliability-{backend,queue-worker,scheduler,dashboard}:20261005` images and saved `design-worker-before.py`. Preserve chat/order/recovery records. Private audit, rollback/build manifests, tests, model results and live browser evidence are under ignored `output/customer-support-pilot/private-panel-reliability-2026-10-05/`. Unrelated printer/courier/site changes were excluded.

---

# Catalogue-led discovery and media follow-ups, 5 October 2026

Deployed and verified **02:48 IST**. [Mechanism, capability audit and validation](CATALOGUE-OUTREACH-2026-10-05.md). Source commits `ba62c9e`, `0e8560c`, `d120426`; isolated pre-change checkpoint `e2ab767`. The existing blue QR-first checkout is preserved.

Mira can send the approved catalogue during discovery and the first eligible silent-lead follow-up, use a relevant shortlist of up to three approved designs, or send the native self-transfer video for an unresolved process question. Chosen designs and payment assistance stay on their existing path. Shared history recognizes direct human/private/public sends and provider delivery across the same customer's channel; incoming customer files, other customers and unsent drafts do not suppress assets. Old catalogue editions, known failures, uncertain sends, manual intervention and explicit founder context resets remain distinct. PDF/video caption and attachment are one message. Image groups count as delivered only when every required message arrives. A known pre-send media failure no longer pauses Mira; uncertain transport is never replayed.

Validation: **285 tests passed on the exact final backend image**, plus **seven actual subscription-model no-send trials**, with schema/available-asset validation. Initial real-model trials exposed a strict schema rejection, fixed before release; final trials selected the catalogue and relevant lion images, rejected unrelated samples, avoided repeat browsing/payment attachments and respected delayed replies. Database enum preflight passed without migration. Four existing Pydantic deprecation warnings remain.

Release `carboncraft-catalogue-outreach-backend:20261005` (`sha256:b9e923ee07e63108701fcbbd6c2091637c0f54b920d415d0f7763706f6cbd143`) runs API, queue and scheduler. Six file hashes match all three healthy services; both host workers are active. Enabled only `followups_v2_assets=true`, preserving cadence, budgets and `payment_mechanism=direct_upi_qr`. No frontend/host-worker code or unrelated printer/courier/private-panel changes were deployed.

The founder explicitly requested a catalogue test on the existing test number. One actual PDF plus the new discovery caption was sent through the reviewed private sender: delivered **02:39:45 IST**, read **02:43:02 IST**. Production shared history recognizes it as read. No order/payment or ownership change occurred. **Do not resend this canary on resume.** Read receipt does not establish that the PDF's contents were read.

Rollback: disable `followups_v2_assets` (previously absent) to stop optional media selection/dispatch; full source rollback uses `carboncraft-before-catalogue-outreach-{backend,queue-worker,scheduler}:20261005` with saved compose and override. Preserve chat and ledger evidence. Private build manifests, test/model outputs, send journal and production verification are under ignored `output/customer-support-pilot/catalogue-outreach-2026-10-05/`. The model trials and test database used synthetic conversations and no customer dispatch.

---

# Blue QR-first production checkout, 5 October 2026

Deployed and verified **02:29 IST**. [Mechanism, validation and rollback](QR-FIRST-2026-10-05.md). Implementation commits `eeaea65` and `91cd286`; pre-change checkpoint `40ec0aa`, tag `codex/before-qr-first-20261005`.

Mira defaults to the approved blue amount-specific direct-UPI QR for an agreed India checkout. It sends the image **without a caption**, then a separate order/amount/recipient/receipt explanation. Explicit card/Razorpay-link and native WhatsApp requests use their enabled alternative. One accepted order/advance survives method switches and QR resends. Known upload failure can recover; uncertain message sends are not replayed. Private action review accurately identifies QR and preserves draft-first approval. Dashboard review contract is version 4; older open tabs should reload.

The founder explicitly deferred automatic bank/SMS receipt verification. Do not request bank-alert examples or install a phone relay for the current task. A QR scan/payment claim never verifies money. Authorized staff receipt confirmation, duplicate-credit protection and the secure details form remain in place. No three-account rotation or historical customer payment replay was authorized or performed.

Validation: 296 regression checks, then 67 focused final-image checks after the repeated-method-switch fix (overlap), 142 desktop/mobile panel checks with no browser errors, five actual model no-send outputs validated against release schemas, and 40 exact scan checks across resized/compressed graphics. Production schema preflight passed without migrations. Four pre-existing Pydantic warnings and the existing frontend bundle-size warning remain.

Release: `carboncraft-qr-first-backend:20261005` (`sha256:a4ed0b358c49a0781252b367e84b7299d51b562b14d0db748e48f1a2b89213d4`) for API/queue/scheduler; `carboncraft-qr-first-dashboard:20261005` (`sha256:2dcfbe5c2f74f3c4936414dffcb00366a73c00163ad698a1f2558ef53f9c6f95`). All services healthy, both host workers active, dashboard HTTP 200; 16 scoped file hashes match each backend and all 22 dashboard files match. Enabled only `payment_mechanism=direct_upi_qr` and the ready/blue/manual direct-QR settings.

A founder-only canary sent the already-tested ₹1 blue graphic with no caption and a separate explanatory text. Both were confirmed delivered at **02:29:32 IST**. No order/payment was created or credited and ownership stayed unchanged. Do not resend this canary on resume. This is delivery verification, not receipt of money.

Rollback: use the four `carboncraft-before-qr-first-{backend,queue-worker,scheduler,dashboard}:20261005` images and restore only the prior payment settings from `config-activation.json`; preserve all ledger/chat history. The old dashboard image was missing from the image store, so its exact running filesystem/configuration was snapshotted first. Private build/rollback manifests, tests, code hashes and founder delivery evidence are in ignored `output/customer-support-pilot/qr-first-2026-10-05/`. Unrelated printing/courier/site edits were excluded.

---

# Branded QR founder trial, 5 October 2026

**Newest comparison:** founder requested blue artwork and asked about receipt detection without bank APIs. The navy/blue version preserves the tested ₹1 QR and passed eight resized/compressed decode checks. Sent once; delivered/read at 01:20 IST. Private artifacts: `output/customer-support-pilot/branded-qr-blue-2026-10-05/`; rollback tag `codex/before-blue-qr-20261005` at `3d7e188`. Gold remains the renderer default; no production routing or receipt changes. Proposed Android receiving-alert relay, matching limits and primary sources are in [the trial record](QR-TRIAL-2026-10-05.md). Founder confirmed his and his mother's accounts are Union Bank and receive bank SMS on Android phones. A redacted incoming-credit SMS has been requested; actual alert fields remain pending. No notification service or automatic verification is implemented; actual receipt still unconfirmed. Do not resend the comparison on resume.

**Latest steering:** founder confirmed the first QR scans to the correct ₹1 amount/name, then chose existing direct-account QR over Razorpay QR and requested a design revision sent to his own number. Provider activation is no longer a prerequisite for the selected direct-UPI approach. The second artwork preserves the exact tested payment payload and improves layout, recipient prominence and real business/contact information. Eight resized/compressed decoding checks passed. Revision evidence and one-shot send journal: ignored `output/customer-support-pilot/branded-qr-redesign-2026-10-05/`. This is still an isolated design test; customer-default routing is unchanged. Rollback tag `codex/before-branded-qr-redesign-20261005` at `9c03e8f`.

Founder approved QR-first India collection and requested an own-number trial before rollout. [Trial, evidence and next mechanism](QR-TRIAL-2026-10-05.md). Checkpoint `ee5f2a1`. One branded ₹1 **prefilled direct UPI QR** was sent to his existing WhatsApp test conversation and confirmed delivered/read at 01:07 IST. It uses the already-enabled receiving profile, shows the actual recipient and is explicitly test-only. No order/payment was created or credited, no ownership changed, and no customer-default setting or production service was changed. Seventeen payment-payload checks and eight compressed/resized image decoding checks passed; artwork visually inspected.

Earlier provider investigation: Razorpay QR GET and a single create attempt both returned HTTP 400 (`BAD_REQUEST_ERROR`, endpoint unavailable). No provider QR was created. Activation would be required for that different mechanism, but the founder subsequently selected direct UPI. Do not represent direct UPI as enforcing amount or automatically confirming funds. Actual money receipt is not yet confirmed. Broader QR routing is not implemented. First-trial private artifacts and send journal: ignored `output/customer-support-pilot/branded-qr-2026-10-05/`. New pure helper and tests are source-only and need no runtime rollback. Do not resend either trial or replay old customer payment requests on resume.

---

# Sales autonomy and purposeful follow-ups, 5 October 2026

Deployed and verified **00:42 IST**. Implementation `e73931a`; initial rollback checkpoint `7b2c7e3`. See [measured audit, mechanism and limits](REVIEW-AUTONOMY-2026-10-05.md). The release preserves the independently deployed chip guidance (`baaec0a`); exact rollback images therefore restore that newer baseline.

The read-only audit covered 475 non-test conversations, 400 with actual Mira sends, 138 open tasks across 97 chats, 27 detailed conversation tails and three full transcripts. Of 16 recent callback tasks, 15 requested human takeover. Any open task previously vetoed follow-ups; 169 such decisions were recorded across 45 chats. These are measured workflow obstructions, not proven lost sales.

Routine laser/UV designs can proceed to approved quotes and advances without designer pre-sale approval. Design preparation and callback obligations remain visible as background work, and repeated proposals reuse an open obligation. Ordinary callbacks keep Mira assisting in chat; explicit human-only requests and customer deferrals remain effective. Technical preview failures are identified as recovery work, not manufacturing limitations. Minor nonessential visual cleanup can pass concept review; material design/reference/wording/finish/chip/polarity errors still reject the preview. Final layout approval is required before manufacturing. Public text-brief previews still lack the private panel's source-image transport; do not claim that exact photo editing is newly solved.

Both `followups_v2_accelerated` and `followups_v2_payment_help` are enabled. Fresh episodes use a first useful check-in after one hour, the second three hours later, and a final one near hour 20, within the existing 23-hour internal cutoff. Limits are three optional touches per 24 hours and six per seven days, with at least one hour between touches. New customer replies, declines, requested delays, human control, unresolved blocking decisions, payment claims/receipts and uncertain delivery stop inappropriate outreach. Payment help requires an actual unchanged unpaid native request with confirmed delivery; it cannot create another charge or request. Old episodes retain their original cadence. Late receipts cannot restart stale episodes. No historical holds were cleared, old tasks bulk-closed or customer messages replayed during deployment. No telephony integration was added.

**Validation:** 286 backend checks passed on the exact final release image; 40 worker checks passed; seven actual subscription-model no-send trials covered public design/payment/callback/human-only/deferral/bulk behavior and private UV coaching. Tests caught and fixed both stale-episode resurrection and private instructions exceeding the worker's 60,000-byte limit. Private requests now omit four superseded public-only instruction sections; live instructions measured 56,289 bytes. Read-only schema preflight passed; no migration or frontend change.

Production verification matched all nine backend file hashes, the host design worker hash and all three running service image IDs. Backend, queue worker and scheduler are healthy; both Mira host workers are active. Read-only live checks confirmed enabled flags, task classifications, unchanged ownership and the instruction bound. Normal customer replies and semantic no-reply results continued after restart. No error markers were found in the final three-minute service log check; conversion uplift is not yet measured.

Release image `carboncraft-review-autonomy-backend:20261005`, digest `sha256:f79859253d0792b5924f5b71479a7a2f6c0f3a325efe2af4257fbb802e6b3dbe`, is used by the backend, queue worker and scheduler with their respective commands. Rollback images: `carboncraft-before-review-autonomy-{backend,queue-worker,scheduler}:20261005`. Restore the saved host design worker and restore/remove only the two added configuration flags using `config-activation.json`; preserve other settings and all customer history. Private manifests, compose overrides, worker backup, test outputs and audit/model evidence are under ignored `output/customer-support-pilot/review-autonomy-2026-10-05/`. Unrelated printer/courier and website edits were excluded. The disposable release database was removed after validation.

---

# Routine chip compatibility autonomy, 5 October 2026

Deployed and verified 05 October 2026, 00:29 IST. See [diagnosis, founder rules and validation](CHIP-COMPATIBILITY-2026-10-05.md). Mira may confirm ordinary Indian rectangular EMV chip families from usable customer photos without exact old-chart matching or separate team approval. The four newly approved real-chip examples are the primary visual reference; older-chart exclusions are supplemental and cannot override a newer approved match. Old review notes alone do not block progress. Missing/unreadable photos get one targeted close-up request; genuinely unusual or still-uncertain cases retain review. Prices and the TapNpay/full-service requirement are unchanged.

85 focused checks passed, plus four actual subscription-model no-send trials covering all four approved photos, older review context, missing photos and unreadable photos. No review task or handoff in those trials; all outputs validated. The private policy fits the actual worker limit (59,717 of 60,000 bytes). Read-only production schema preflight passed; no migration. All four scoped hashes match across three healthy services and both host workers are active. Initial deploy waited for an active customer reply to finish. No historical customer messages were replayed or tasks bulk-closed.

Rollback tag `codex/before-chip-guidance-20261005`, source `f0edc7b`; exact images `carboncraft-before-chip-guidance-{backend,queue-worker,scheduler}:20261005`. Release tags `carboncraft-chip-guidance-{backend,queue-worker,scheduler}:20261005`. Private manifests, original trial photos and evidence: `output/customer-support-pilot/chip-compatibility-2026-10-05/`. The release was built from exact running images with only the four chip-related files overlaid, excluding concurrent uncommitted autonomy/follow-up and printer/courier changes. Keep sent-message and task history on rollback.

---

# Staff-approved quote arithmetic repair, 5 October 2026

Deployed shortly before midnight on 4 October, verified **00:01 IST on 5 October**. Implementation `31c883c`; rollback checkpoint `e5ddfd6`.

Two private pricing requests failed after successful model inference because the backend required the calculated quote amount to appear literally in the staff instruction. A read-only replay reproduced Mira correctly calculating `3499 × 2 − 1000 = 5998` and the old validator rejecting it. The generic completion handler then discarded the explanation as `invalid_private_reply`. These were the two private invalid-reply failures found in the recent two-day audit.

Private staff prices now optionally include explicit arithmetic and source-entry identities. The backend evaluates bounded decimal arithmetic against same-chat staff-approved operands, including written quantities, instead of requiring a literal final total. No eval, arbitrary code, inferred operands, foreign/revoked sources, nonpositive totals or fractional-paise results. Calculation and source-author evidence stay with the reviewed draft. Existing literal prices remain supported. Sentence punctuation, Indian digit grouping and duplicate rupee prefixes are also handled. Validation failures retain a stable code, stage and plain-language private explanation rather than an empty failed card. This adds no global bulk discount, automatic order change or customer-send permission.

Validation: **139 checks passed on the exact release image**, covering arithmetic, total/per-card discounts, percentage/decimal calculations, input/source rejection, diagnostic preservation, reviewed-send idempotency, private design/pricing, collaboration, receipts, operations, payments and protocol. The real subscription-model no-send replay produced a valid ₹5,998 draft with calculation evidence. Private developer instructions remain within the worker's 60,000-byte limit. Read-only database schema compatibility preflight passed; no migration or worker/dashboard change.

A guarded attempt to recover the latest failed private request aborted before any mutation because the conversation context had changed: a human had taken over and sent a newer ₹6,399 quote. The historical failed requests and current commercial conversation were deliberately left intact. No older quote was revived or sent. Authenticated live desktop/mobile browser verification confirmed unchanged entries, orders and ownership, zero page errors and no customer mutations. Both changed backend file hashes match the release manifest, the API is healthy, both Mira services are active and ordinary worker replies continue. Internal worker endpoints return 200; existing noisy JWT warnings on their non-JWT bearer credentials are not inference failures.

Backend image `carboncraft-price-arithmetic-backend:20261004`, also tagged `carboncraft-backend`; rollback `carboncraft-before-price-arithmetic-backend:20261004`. The exact compose/image override, private incident evidence, replay and verification output are under ignored `output/customer-support-pilot/price-arithmetic-2026-10-04/`. Restore only the backend image for rollback. Unrelated printer/courier work is excluded.

---

# Automatic receipt reading — 4 October 2026

Deployed and live-verified **23:23 IST**. Implementation `48c080c`, worker-contract correction `36d1d8c`; rollback checkpoint `d36acad`.

The private receipt executor previously required a typed bank reference even though Mira could see images. Payment proposals now return structured same-chat screenshot evidence: source message, visible UTR if readable, exact observed amount and payment state. Existing saved reviews get a bounded screenshot-only read when opened. Hidden/covered references remain null. An admin can confirm receipt using the saved screenshot without entering or fabricating a UTR. Amounts are never silently rounded or copied into verified funds; the panel shows discrepancies separately from the approved recording amount. The existing admin receipt attestation remains the verification source.

Receipt image hashes are validated against the supplied image manifest and again before execution. Reference and identical-image duplicate checks run under transaction locks before order writes. Cross-chat images are refused. The task survives unreadable/ambiguous media, failed inference and expired leases, with a private retry/manual fallback. Version 3 reviews bind screenshot evidence into the approval token, reset stale controls and protect already-open older clients. The evidence and verification source are retained in payment audit metadata. Chat ownership and customer sends are unaffected by reading.

Validation: 141 backend checks across receipt, operations, payment, collaboration and protocol behavior; 142 desktop/mobile browser checks on the release dashboard; TypeScript/build; read-only schema preflight. The exact-image migration test was rerun with the test folder mounted at its expected location (initial test-only mount used the wrong relative migration path). The live verification then caught a receipt attachment label rejected by the worker before inference. Corrected to the worker's canonical image labels and reran all 11 receipt checks against the exact release with the actual worker attachment validator; repository and deployed worker hashes match. No worker code change was required.

Actual subscription-model replay and the production worker both read the reported screenshot as **₹1,999.99, with no visible UTR**. The saved review remains ready, preserving the founder-confirmed ₹2,000 recording amount and displaying the difference. Live browser verified the private receipt image, optional reference, required receipt attestation, compatible/legacy UI, unchanged orders and ownership, desktop/mobile layout and zero page errors. One private read request was permitted; every customer mutation was blocked. No real payment/order was recorded and no message sent by this verification.

Only API/dashboard deployed; no migration. Five backend source files and 22 dashboard assets match the release manifest. Containers healthy; both Mira workers active. Images `carboncraft-receipt-reading-{backend,dashboard}:20261004`; rollback `carboncraft-before-receipt-reading-{backend,dashboard}:20261004`. Use the saved compose and image override under ignored `output/customer-support-pilot/receipt-reading-2026-10-04/`. Unrelated printer/courier edits remain excluded. Reload older dashboard tabs once.

---

# Operational task execution repair — 4 October 2026

Deployed and verified **22:09 IST**. Code `0a3ccc2`; rollback checkpoint `3da079b`. Read [root cause, upgrade and review contract](OPERATIONS-REPAIR-2026-10-04.md).

The production `cardtype` enum lacked `nfc` despite the Python model already exposing it. The new combined order workflow failed on INSERT. Migration `pilot_operations_nfc_001` is now applied and is the live Alembic head. The previous release's fresh-database tests missed this; the repair was tested on a schema-only clone of actual production before deployment. No customer data copied into the clone.

Old dashboard bundles also fell through from the unknown combined workflow to “Send details form.” A versioned review contract now hides incompatible executable cards and asks for reload. Approval carries the exact saved review token. Unknown actions cannot use the details-form fallback; changed reviews clear receipt inputs. Receipt validation occurs before order mutation. A read-only enum compatibility check runs before release and at API startup; use `python3 scripts/check-release-schema.py IMAGE` for future deployments after migrations.

Validation: **129 backend tests on the exact release against migrated production schema**, **126 desktop/mobile checks on the exact dashboard**, TypeScript/build, real Alembic upgrade, all nine card-type inserts. Live read-only browser verified the actual reported saved task, correct combined workflow, receipt fields and old-client reload response, unchanged order/ownership state, zero page errors. Six backend file hashes and 22 dashboard assets match; both containers healthy and both host Mira workers active. No post-deploy HTTP 500 or enum errors observed during verification. Customer providers mocked/blocked in tests. The failed real attempt saved no order/payment; it was **not automatically replayed**. The admin can reload and complete the saved review with the actual bank reference/receipt attestation; screenshot-versus-confirmed ₹0.01 difference remains in the preparation note.

Only API and dashboard changed. Images `carboncraft-operations-repair-{backend,dashboard}:20261004`; rollback `carboncraft-before-operations-repair-{backend,dashboard}:20261004`. Keep the additive enum on rollback; previous model already understands NFC. Private schema dump, compose + image override, migration/preflight logs and screenshots are under ignored `output/customer-support-pilot/operations-repair-2026-10-04/`. Unrelated printer/courier edits excluded.

---

# Mira operational workflows — 4 October 2026

Deployed **20:48 IST**. Implementation `b7c217d`; rollback checkpoint `7525c84`. See [operational mechanism and boundaries](OPERATIONS-WORKFLOWS-2026-10-04.md).

Private Mira now has seven typed order operations: existing native advance request, existing-order QR receipt, details form and pickup, plus unpaid order creation, combined order creation/QR receipt/confirmation/details form, and pre-production term updates. Staff-edited sent replies are included in private history. One admin review shows terms, receipts, before/after values and discrepancy notes. Financial changes, audit and notification intents commit together. Safe notification recovery skips completed steps and refuses ambiguous delivery. Internal order work is no longer blocked by the messaging window; customer sends retain their window checks. Chat ownership and human-only holds are preserved.

Missing information/capabilities are saved privately and shown in Context & tasks. This is an extensible operations layer, not a self-deploying engineering agent or arbitrary backend access. New commercial handlers cover CarbonCraft India before production; bulk pricing remains team-managed. No automatic refund or live courier booking added.

Validation: **117 PostgreSQL checks** on the release image with synthetic providers, **116 desktop/mobile browser checks** on the release dashboard, TypeScript/production build. Actual subscription-model read-only replay selected the combined order workflow, used sent staff approval, retained the receipt discrepancy and passed preview against live read-only records. No real order/payment or customer message created during testing. Live authenticated desktop/mobile checks found seven capabilities, unchanged order/ownership state, matching release assets and zero page errors; analytics writes blocked.

Only API and dashboard deployed; host workers active, no migration. Rollback images `carboncraft-before-operations-{backend,dashboard}:20261004`; exact compose and evidence under ignored `output/customer-support-pilot/operations-2026-10-04/`. Pre-existing printer/courier edits preserved separately and excluded.

---

# Conversation transfer fix — 4 October 2026

Root cause: the modular Inbox passed an empty async callback to TransferModal, whose resolved promise triggered a false success state without any HTTP request. Connected the Inbox to the existing useTransferConversation mutation (including its list/detail/count cache invalidation). Pending state now disables repeat submissions and dismissal; errors remain visible for retry. Modal state is scoped to the selected conversation and pending close timers are cleaned up.

Validation: TypeScript/production build and the browser regression in dashboard/tests/inbox-transfer.mjs passed against both source and the exact release image. Synthetic API tests cover request payload, pending state, failed request without success, retry, refreshed ownership and reload. No real customer transfers or messages were made. Backend transfer logic and protected human-only holds are unchanged.

Rollback checkpoint: f1889a7. Dashboard release image: carboncraft-dashboard:transfer-20261004; previous image: carboncraft-dashboard:before-transfer-20261004. Only the dashboard needs redeployment; no migrations or worker changes.

---

# Catalogue inbox attachment fix — 4 October 2026

Deployed and live-verified **13:00 IST**. Implementation `6fc79de`; rollback checkpoint `86881c1`. See [diagnosis and verification](CATALOGUE-INBOX-2026-10-04.md).

Three existing native catalogue sends had delivery/read receipts, but the inbox rendered documents as caption-only text. Added document tiles for existing/new incoming/outgoing files, filenames, captions and authenticated opening. The catalogue media endpoint reads the locally stored hash-verified PDF with the correct filename/content type. No re-sends or commercial/model changes.

Validation: 25 backend checks on the exact image, 103 existing Mira panel checks, dedicated desktop/mobile document checks against source and the exact dashboard image, successful TypeScript/build. Authenticated live browser confirmed an existing PDF/read receipt, click returning HTTP 200, exact PDF bytes, anonymous denial, correct deployed bundle, no overflow or page/media errors. Three analytics writes were blocked; zero customer mutations. Chromium's built-in PDF viewer does not emit the ordinary page DOM event, so final live verification uses the actual PDF response, checksum and new-tab request rather than a DOM-load assertion. All 22 dashboard files and backend source hashes match; backend/dashboard healthy and both Mira workers active.

Only backend API and dashboard redeployed. Rollback images: `carboncraft-before-catalogue-inbox-{backend,dashboard}:20261004`; exact compose and private evidence in `output/customer-support-pilot/catalogue-inbox-2026-10-04/`. No migration. Unrelated printer/courier work excluded. A separate stale private draft was not sent or revived; the founder can still identify another failing attempt for tracing.

---

# Reference-aware private designs and staff-priced drafts — 4 October 2026

Deployed **12:24:42 IST**. Implementation `a94aa7d`; rollback checkpoint `4dbbf1d`. See [workflow and diagnosed causes](DESIGN-WORKFLOW-2026-10-04.md).

Private design requests now select actual same-chat image/preview references, retain a complete brief, and distinguish a card mockup from flat engraving artwork. References are pinned by hash and delivered as bounded high-resolution bytes to the isolated worker. The worker loads the relevant CarbonCraft skill documents, uses medium reasoning for generation, and separately checks output against sources. Local cleanup findings are shown with a private proof for staff review; fundamental errors cannot become sendable. Ordinary chat reasoning is unchanged. The public customer design contract remains text-concept based, with the shared skill and visual checks; arbitrary public image editing is not claimed.

Private history now includes original staff-source identities, drafts and prior designs. Reviewed reply drafts may bind prices to exact staff-authored amounts in the same chat. The reported customised AMEX incident replay now produces the requested price reply instead of an empty draft and repeated instructions to prepare a quote elsewhere. This is a scoped text-draft capability, not authority to override the payment calculator or ledger. Existing Review & send, ownership, window and duplicate/uncertain-send protections remain. No historical request or customer message was replayed in production.

**Validation:** 124 focused database/policy checks passed on source and on the exact backend release image; 34 host-worker checks passed. Two real no-send model replays exercised the pricing incident and reference selection/engraving mode. A real reference-based image generation preserved the principal design as black-on-white artwork. The visual reviewer identified an extra outer outline for cleanup; the refined review contract surfaces this finding rather than claiming machine-ready output or hiding the useful proof. No claim of deterministic image quality or perfect reconstruction. All three application services healthy; both Mira services active; 21 backend file hashes, both installed worker files and all five skill documents match source. API health HTTP 200. No migration or dashboard bundle deployment.

Rollback images: `carboncraft-before-designworkflow-backend:20261004`, `carboncraft-before-designworkflow-queue-worker:20261004`, `carboncraft-before-designworkflow-scheduler:20261004`. Stop/drain the image worker, restore service image tags and the saved `worker-before` files before restarting with the saved compose configuration. Preserve private entries and evidence; do not restore the database over new customer work. Private manifests, test results, replays and worker backup are under `output/customer-support-pilot/design-workflow-2026-10-04/`. Unrelated printer/website changes were excluded.

---

# Manual image/text send database fix — 4 October 2026

The manual-send reservation refreshes the conversation with `populate_existing`, invalidating the caller's eagerly loaded customer/channel relationships. The upload path then read `conv.customer.phone` after the reservation; text replies also read the channel then. Both could raise SQLAlchemy MissingGreenlet before dispatch. Recipient number and WhatsApp client are now resolved before reserving, preserving channel identity without implicit asynchronous SQL.

The exact previous production image reproduced the failure for images, documents and text against a disposable PostgreSQL database with actual reservation/handback logic and synthetic providers. The corrected image passed all 35 scoped regression checks. No customer messages were sent or replayed. Scope is the conversations API only; no timer, ownership policy or provider retry policy changed. Source rollback checkpoint: `af65dea`; image rollback: `carboncraft-backend:before-media-send-fix-20261004`. Private release evidence is under `output/customer-support-pilot/media-send-fix-2026-10-04/`.

---

# Latest deployment: automatic handback to Mira

4 October 2026, enabled **02:14:45 IST**. [Architecture, implementation and validation](AUTO-HANDBACK-2026-10-04.md). Implementation source `18d52c2`; rollback checkpoint `cac87fc`, tag `codex/before-mira-handback-20261004` and exact prior image tags documented there.

Mira resumes after **15 minutes of human inactivity**, or **2 minutes without genuine human work while a customer is waiting**. Direct manual text/media sends and explicit takeover start temporary control; real foreground composer activity renews it. Private coaching/review, open tabs and incoming message bursts do not renew it. Continue remains one click and preserves the accountable teammate. An explicit Keep with human reason, customer person-only request, STOP and uncertain sends remain protected. Inactivity without a pending customer turn sends nothing. No blanket historical replay: earlier manual sessions are classified on fresh inbound; unknown old holds remain for review.

Durable due state and transition audit use migration `pilot_handback_001`; worker claims perform bounded checks with no additional inference. The inbox shows timers/reasons; Agent Pilot includes the read-only Waiting with team queue. Manual-send reservations cover uploads and network ambiguity, avoid blind transport retries and preserve incoming messages during sends. Resolved-only holds can reopen automatically, independently of actual human-only requests.

**Verification:** exact release image 1,064 checks passed; 15 database-specific skips passed separately (1,079 distinct backend checks). Type/build, focused lint and four browser suites passed. Migration preserved existing disposable records and retained audit evidence. All four app services healthy, both subscription workers active, 48 backend hashes and 22 dashboard files matched, API/dashboard HTTP 200. Authenticated live desktop/mobile checks passed with no customer mutations forwarded. One pre-activation Redis startup timeout recovered; no tracebacks since activation. No organic handback event observed in the brief release verification window. Private evidence under `output/customer-support-pilot/handback-2026-10-04/`.

---

# Latest deployment: complete original AMEX sample and video set

3 October 2026. The three direct Drive links supplied the missing Gold front-and-back photo and Gold/Platinum-Silver showcase videos. The founder confirmed the visible Silver video number is a dummy sample number. All five variants now have original paired photographs; both original videos are available in customer replies and the private panel through native upload. No AI enhancement or artwork alteration. Original source and public bytes match. Videos are stored in persistent uploads; their manifest is versioned. See [AMEX sample release](AMEX-SAMPLES-2026-10-03.md).

76 focused checks and dashboard TypeScript passed. All eight scoped deployed hashes match across three healthy services; both host workers are active. Three real founder-only media tests were confirmed delivered by Meta webhooks, with Mira ownership retained. No pricing, schema or model change. Rollback source `8442e88`, tag `codex/before-amex-gold-videos-20261003`, prior images `carboncraft-before-amex-gold-videos-{backend,queue-worker,scheduler}:20261003`. Private evidence: `output/customer-support-pilot/amex-gold-videos-2026-10-03/`. Earlier pending Gold/video notes below are superseded.

---

# Latest deployment: original AMEX front-and-back samples

3 October 2026. See [original AMEX sample release](AMEX-SAMPLES-2026-10-03.md). Founder rejected generated enhancements and selected original labelled paired photos. Centurion Black, Forest, Platinum/Silver and Satellite originals are now available to Mira and the private panel with correct variant/face metadata, real previews, hash-verified native image upload and existing reviewed-send semantics. All four test images were delivered to the authorized founder WhatsApp. No generated AMEX image was published.

The provided Drive folder has 11 JPEGs, including one duplicate, and no Gold pair or video files. Direct links for the Gold front-and-back photo and two showcase videos have been requested and remain pending. Do not claim those assets are integrated or sent. Gold still has only its existing front design preview in the approved library. No pricing change.

63 focused backend checks and the dashboard TypeScript build passed. Three backend services are healthy, all eleven overlay files match their expected hashes and both subscription workers are active. Rollback source `a454757`, tag `codex/before-amex-originals-20261003`, exact prior images `carboncraft-before-amex-originals-{backend,queue-worker,scheduler}:20261003`. Private delivery evidence is under `output/customer-support-pilot/amex-originals-2026-10-03/`.

---

# Latest deployment: complete catalogue and confirmed pickup policy

3 October 2026, verified at approximately 16:57 IST. See [catalogue release](CATALOGUE-2026-10-03.md). Production coaching, follow-ups and recurring learning remain active. Bulk pricing belongs to the team; Mira creates a quote task and keeps assisting. Pickup is ₹400 per separate collection, including several cards/orders collected together from one address. Separate dates/addresses mean separate ₹400 pickups. Team coordination still handles combined accounting across existing separate orders.

**Delivered:** published 310-design / 13-collection / 85-page PDF (15.5 MB), complete Meta import CSV and 310 approved JPEGs. Native Meta catalogue access is currently rejected by the app API; this release uses the founder-authorized owned-catalogue option. Mira and the private panel now attach and send the real approved PDF through native document upload, with exact-file validation and correct document persistence. No additional model call or full-PDF prompt context. No customer broadcast.

**Validation:** 109 backend checks on final image; four synthetic no-send model trials; frontend lint/type/build and mocked browser suite; real configured-channel native PDF upload accepted. Recipient delivery was not tested or claimed. Authenticated live desktop/mobile checks passed against the new bundle with the real PDF/cover in a browser-only fixture, no page errors or failed Mira reads, zero customer mutations forwarded. All 24 backend source hashes, 22 dashboard build files and 313 published files verified; four app containers healthy, both subscription workers active, public endpoints HTTP 200.

**Rollback:** source 3e5429d, tag codex/before-catalogue-production-20261003; prior images carboncraft-before-catalogue-{backend,queue-worker,scheduler,dashboard}:20261003. No migration or model change. Keep public attachments and outbound/payment evidence on rollback. Private manifests, evidence and browser screenshots under output/customer-support-pilot/catalogue-2026-10-03/. Unrelated printer/courier work excluded.

---

# Latest deployment: Mira coaching and recurring learning reviews

3 October 2026. Main coordination source `b643f26`, analysis source `be32e9b`; final analysis-context source `3ae0d0b`. Read [coaching design and validation](MIRA-COACHING-2026-10-03.md), [measured audit](LEARNING-AUDIT-2026-10-03.md), and [learning architecture](LEARNING-2026-10-03.md).

**Behavior:** private coaching, drafts, guidance and reviewed actions preserve Mira ownership and assignment. Only explicit control actions/direct manual inbox replies imply takeover. Continue executes once without another confirmation; actual sends and backend actions retain review. Durable operation state serializes customer effects. Context corrections replace unattempted inference without losing the customer turn; attempted effects are not replayed. Reviewed sends count as conversation boundaries. Deferred verified-payment notifications retain their original receipt/outbox/form claim. Quota fallback follows explicit ownership; STOP and provider uncertainty remain respected.

**Evidence and memory:** the fixed retrospective audit counted 303 non-test conversations, read all 67 substantive private entries, scanned customer topics in 151 conversations and read 41 full window chat-text sequences. These sets overlap; not all 303 were deeply reviewed. Three new prospects paid after Mira activity: one before human replies, two with substantial human assistance. Existing buyers are not new conversions. Fifteen approved conditional lessons are available; at most three/1,600 characters enter an ordinary turn, with no additional model call. Remaining catalogue attachment, order-service execution, task closure, international address and artwork-preservation gaps are documented, not claimed solved by prompts.

**Active reviews:** enabled at 14:53:43 IST; every three days through the first two weeks, then weekly. Next due 6 October 14:53:43 IST, subject to the thirty-minute scheduler poll and customer/quota priority for analysis. First metadata window: 308 conversations, 1,207 runs, 105 private contributions, 168 human continuations and 9 verified same-brand orders. Later window than the retrospective audit. Exact customer/brand matching includes website orders without chat links; no fuzzy join or duplicate-order count.

The first read-only analysis completed at 15:45:46 IST: twelve sampled text cases, eight findings, three proposals and three questions; 19,099 input/1,667 output tokens, 73.926 seconds, one attempt. Source links, caps, truncation and measured/missing usage are visible in Agent Pilot, including retained review history. No automatic lesson publication. Independent review found grounded findings but duplicate/historical proposals; none was promoted. Future analyses receive the bounded full current lesson registry and current internal recovery policy. Customer prompts keep their three-lesson budget. No extra live analysis was run merely to regenerate the saved report.

**Validation:** exact initial analysis image: 798 passed, nine database-specific skips; those nine passed separately, totaling 807 backend checks. Thirty worker tests passed. Final context refinement: 87 scoped learning/analysis/bridge checks passed on the final image (overlapping the earlier suite, not an additive total). Frontend lint/type/build, eighteen build-configuration tests, panel/learning browser suites and authenticated live desktop/mobile verification passed. Continue was intercepted locally; zero customer mutations were forwarded. Final deployed file hashes, worker source and dashboard manifest match; four app containers healthy, both subscription workers active, API/dashboard HTTP 200.

A first dashboard artifact lacked its production API environment and failed startup. The previous image was restored, then an explicit-environment artifact deployed and browser verified. Production builds now fail early for missing/invalid API configuration. No schema, model downgrade or price change. Unrelated printer/courier edits excluded.

**Rollback:** checkpoint `766684b`, tag `codex/before-mira-learning-20261003`, images `carboncraft-before-mira-learning-{backend,queue-worker,scheduler,dashboard}:20261003`. Exact intermediate/final image manifests and host-worker backup are private under `output/customer-support-pilot/learning-2026-10-03/`. Disable the learning setting and drain customer work before a full rollback; restore the matching worker and APIs together. Preserve settings/report history, messages, receipts and outbox audit records. Private chat data, model results, screenshots, temporary harnesses and credentials are not committed. Browser credentials were removed after verification.

---

# Latest deployment: Mira decision gates and state-based review

3 October 2026, verified at 13:33 IST. **Deployed source: `477a658`.** Read [DECISION-GATES-2026-10-03.md](DECISION-GATES-2026-10-03.md). The founder's new screenshot demonstrated a case missed by the previous release: the 12:54 private payment instruction could not use an 11:43 customer acceptance because three backend stages imposed a one-hour cutoff. The founder authorized reducing unnecessary conversational restrictions while retaining correct amounts, customer scope, ownership and actual receipt checks.

**Changes:** shared staff/customer payment evidence now uses actually sent current terms and the existing customer-derived 23-hour internal sending deadline. No one-hour quote timer or unconditional payment-word veto. Full intervening discussion is supplied for semantic review, including newer human terms. Missing evidence has a business-level explanation, not a request for internal IDs. Explicit payment-request dispatch/delivery facts prevent confusing a quote or task instruction with a sent request. Unchanged private drafts/tasks/designs remain reviewable after twenty minutes, with fresh state and execution checks. Semantic closings allow courteous deferrals previously rejected by broad keyword checks. One clean inference retry follows the actual active attempt instead of queue age. Same-second provider timestamp precision is respected. Old execution records without a new authorization deadline block gracefully. Private design claiming was updated with the state-based check as well.

**Validation:** **406 tests passed against the exact backend release image**, covering lifecycle, payment context/consent, private actions, native receipt/details form, collaboration, design generation, recovery, semantic closings, order support, fallback and follow-ups. Prior scoped source checks passed 95. Independent closing/recovery suites passed 143/72; these overlap and are not additive totals. **Eight no-send model trials** passed, including original aged quoted Okk, latest real private request, status-only follow-up, send-now/pay-later, no-change wording, deferred sending, changed pickup and newer human terms. A read-only database transaction validated the actual model result through the live action-preview calculation: advance ₹1,400, total ₹4,899, balance ₹3,499. No evaluation called a customer send or payment/order mutation.

**Live incident repair:** the customer sent a newer scanner request at 13:07 while diagnosis was underway; the human teammate sent a manual QR image. The original screenshot's aged acceptance was therefore separately replayed from the preserved earlier snapshot. The latest live conversation had no order or verified payment. Only the founder's failed private task was re-prepared through the normal scoped API/service lifecycle; the real worker produced a current `send_advance_request` ready for review. Human ownership, pause and Sayali's assignment were preserved. This repair sent no customer message and created no order/payment. Authenticated read-only browser inspection confirmed the exact action and all three amounts, visible Send advance payment request control, chronological history, no overflow/page errors or failed Mira requests. Three blocked analytics POSTs were the only browser resource errors; customer mutations were blocked in the harness. Sending still requires explicit team approval and fresh checks at execution.

**Release:** eight scoped services overlaid onto exact live backend/queue/scheduler bases. All 24 deployed hashes match. Four app containers healthy, both subscription workers active, dashboard/API HTTP 200. Dashboard image unchanged. No migration, model, pricing or follow-up policy change and no additional model pass per normal turn. Unrelated printer/courier changes excluded. Checkpoint source `20cdc25`, tag `codex/before-payment-context-20261003`; exact rollback images `carboncraft-before-payment-context-{backend,queue-worker,scheduler}:20261003`. Drain in-flight work before rollback and preserve all payment/outbox audit records. Private evidence, model jobs/results, actual review IDs, release manifests, screenshots and logs are under ignored `output/customer-support-pilot/payment-context-2026-10-03/`.

---

# Latest deployment: payment intent and reviewed native advance requests

3 October 2026, verified at 12:53 IST. Read [PAYMENT-INTENT-2026-10-03.md](PAYMENT-INTENT-2026-10-03.md). **Deployed source: `6a9e8fd`.** Founder reported repeated “Shall I send” questions after explicit QR requests and the private panel’s inability to send an advance. Live evidence showed the model selected payment correctly; a second phrase/revision gate replaced it with the review text. The private executor also lacked an advance-request action. This release changes both contracts rather than adding more positive-word matches.

**Behavior:** the existing model returns accepted quote identity and every message in the current customer burst. Backend verifies actual sent/disclosed terms, reply reference, freshness, complete evidence and unchanged commercial values. Explicit QR/scanner requests and quoted “Okk” can proceed directly. Changed terms, deferrals, stale quotes and unrelated acknowledgements require the appropriate response. The private panel prepares a real `send_advance_request` for one explicit staff approval, displaying advance, total, included pickup and remaining balance. Exact new/unpaid-order handling, provider-attempt records and receipt verification stay separate. Human control is retained.

**Related correctness:** matching price alone cannot reuse a specifically selected non-AMEX design. Unverified/manual-review orders are blocked. Order/payment state is locked and rechecked immediately before provider I/O, including after the durable attempted state. A known non-send records a blocked reason; uncertain sends never automatically replay. Verified receipts from a reviewed private request can send one receipt and the secure details form while retaining human control. Source-message identity, approving actor, scope and revision must match. A different authorized teammate may approve the draft; the receipt binds to that approver. Early and duplicate callbacks and STOP between receipt/form are covered.

**Validation:** 303 checks passed against the exact final backend release image. Earlier source integration passed 285 before final review additions; the final core lifecycle/checkout set passed 97. The frontend passed 82 mocked desktop/mobile browser checks with zero page errors and the production build. Five synthetic no-send model trials passed schema, evidence and rendering validation: QR quoting trust, quoted “Okk”, pickup removal, UPI-method question and private advance task. Actual private prepare → different-admin approval → mocked native provider webhook → receipt/details form ran end to end in the disposable database, without duplicate sends/order/payment or ownership changes. No live customer sends, payment requests or receipts were created by this testing or by replaying historical incidents.

**Release and health:** nine scoped backend files overlaid onto each exact live backend/queue/scheduler base image; all 27 deployed file hashes match final source. All 22 dashboard build files match the production artifact. Four containers healthy, both subscription workers active, public dashboard/API health HTTP 200. Authenticated read-only production inspection confirmed the Mira header, eight historical entries in chronological order, controls, new advance capability and matching deployed bundle, with no page errors or failed Mira requests. The verification harness blocked three analytics POSTs (reported as resource errors); no customer mutations were performed. No migration, model, timeout, commercial-policy or follow-up configuration change. Unrelated printer/courier working-tree changes excluded. The temporary test database/network were removed after validation.

**Rollback:** source `3322969`, tag `codex/before-payment-intent-20261003`; exact previous image tags `carboncraft-before-payment-intent-{backend,queue-worker,scheduler,dashboard}:20261003`. Drain active work and restore all previous images using the saved clean compose manifest; do not replay uncertain payment attempts or delete payment/task audit records. New reviewed advance tasks cannot execute on the older action schema. Private incident evidence, no-send trials, release manifest, tests and verification are under ignored `output/customer-support-pilot/payment-intent-2026-10-03/`.

**Historical cases:** ten fixed offers across four conversations were audited; initial legitimate disclosures are included in that total. Of the other three cases, one already had a delivered/read native request, one moved to manual QR receipt reconciliation and one requested a callback. Their historical requests were not replayed. Existing private answers are historical records; only a fresh request uses the new executor and current terms.

---

# Latest deployment: durable contextual follow-ups

3 October 2026. The founder approved implementation and a one-time recovery message for the **exact 72 audited silent-opening leads**, explicitly including human-owned chats. Read [implementation](FOLLOWUP-IMPLEMENTATION-2026-10-03.md). The earlier planning-only/no-backlog instructions below are superseded for this recorded cohort. Future human ownership remains protected.

**Deployed:** eligible unknown openings now receive one useful follow-up two hours after the delivered guide/greeting, without requiring a warm/hot score. Existing consideration timing remains two hours for hot / six hours for warm. Any-time scheduling inside the original 23-hour internal cutoff is enabled. Second step is implemented but **off**. Durable plans, atomic recipient reservations, source-delivery checks, fresh state checks, model skip/defer, persistent customer deferral/decline, no-action compact composition and silent optional-failure handling share the existing guarded outbox. Valid scheduled legacy plans migrate at their existing due times; stale and queued legacy work is retired without replay. Delayed catalogue jobs cannot compete with Mira or survive newer customer/staff activity. Inbox and Agent Pilot show the purpose, due time, skip reason, one-time exception and distinct accepted/delivered/read evidence.

**Recovery result:** all 72 processed against live state. Thirty messages were accepted by WhatsApp: six Mira-owned and 24 human-owned. Twenty had confirmed delivery and one a read receipt at the first completed-batch check; ten remained delivery-unconfirmed, with no reported failures. Forty-one were beyond the **23-hour internal cutoff** (this does not imply all 41 were beyond Meta's 24 hours), and one had already replied after the original greeting. No chat ownership changed. Three initial messages were confirmed delivered before the rest of the batch. The one-time grant is now disabled/completed; normal prospective follow-ups remain enabled. No repeated video, discounts, payment requests, orders or outside-window templates were sent by this recovery.

**Final verification at 01:45 IST:** 21 confirmed deliveries, including three read; nine delivery-unconfirmed and zero reported failures. No customer replies yet, so no conversion outcome is claimed. Source commit `de900f0` preserves existing scheduled plans across the policy upgrade. All 15 eligible old consideration plans are now scheduled under v2 for their original 09:00 IST time, with the same IDs and ownership, no send attempts, and fresh guards required when due. Only cancellations explicitly marked by this rollout were repairable; customer/staff cancellations, attempted jobs and stale plans cannot be revived. The service-only correction passed 87 source and 87 exact-image regressions. All 39 scoped deployed hashes were reverified; all four containers are healthy and both subscription workers active.

**Validation:** 213 integrated database/unit regression checks passed; 73 checks passed against the exact backend release image. The UI agent-desk suite and 69 Mira-panel checks passed, including acceptance versus delivery and cancellation without resuming Mira; final provider-failure labeling also passed. Production dashboard build passed. The additive migration preserved 17 seeded legacy records across eight tables, including old plans and human ownership. Four no-send model checks exercised English/Hinglish openings, deferral and an unresolved staff obligation. Live batch input averaged 9,357 tokens versus the previous audit's 19,353 average; these are different lead cohorts, not a controlled quality/conversion or subscription-credit comparison.

**Release:** implementation commit `3a581ab`; source rollback `798f47f`, tag `codex/before-mira-followups-20261003`. Additive migration `pilot_followups_v2_001` applied after parent `journey_checkout_001`. Thirteen scoped backend/migration files overlaid onto each exact live backend, queue and scheduler image; all 39 deployed hashes verified. The parent migration copy only restores already-applied migration graph metadata. Dashboard overlay built for the production API. All application containers healthy; both subscription workers active; public dashboard and API health return HTTP 200. Unrelated printer/checkout working-tree changes are excluded.

Exact rollback images: `carboncraft-before-followups-{backend,queue-worker,scheduler,dashboard}:20261003`. Before reverting code, disable `followups_enabled` and the one-time grant, drain active attempts and restore those image tags using the saved deployment manifest. Preserve the additive schema and outreach evidence; do not downgrade populated audit tables. Private cohort, source mapping, enrollment results, delivery evidence, tests and deployment manifests remain under ignored `output/customer-support-pilot/followups-release-2026-10-03/`.

---

# Latest planning: quiet-lead follow-up audit and architecture

2 October 2026. Read [FOLLOWUP-ARCHITECTURE-2026-10-02.md](FOLLOWUP-ARCHITECTURE-2026-10-02.md). Founder asked for audit and deep architecture before implementing broader follow-ups, explicitly authorizing parallel investigations. **No production code, configuration or customer send changed in this task.** Current deployed source baseline remains `7d132b7`.

Consistent read-only snapshot at 21:51:18 IST: 220 non-test Mira conversations / 2,302 in-period messages. Refined unknown-opening cohort: 120 guide/greeting conversations; 72 had no subsequent inbound, including 67 at least two hours old (66 with confirmed guide/greeting delivery). All 72 had zero follow-up records because existing rules require warm/hot buying/browsing. Sixty of the 72 are now human-owned; twelve remain Mira-owned. Preserve ownership instead of replaying this backlog.

Among 65 generic-opening chats with a human check-in at least 30 minutes after greeting, 15 later inbound outcomes were reviewed: ten useful requests, three deferrals, one bare acknowledgement and one auto-away response. Only 22 had a full 24-hour observation, with five replies. No new linked order was recorded in the 120-opening cohort; renewed conversation is not proven sales uplift. Existing Mira sent 26 follow-ups: six replies preceded later human intervention, of which three were useful product next steps. Cancellation reasons were not retained for the 225 cancelled plans. Detailed private evidence, extraction, case review and source captures remain under ignored `output/customer-support-pilot/cold-leads-2026-10-02/`.

Founder explicitly chose **any time while the WhatsApp window is open** for discretionary India follow-ups, superseding quiet hours for the proposed version. Plan: useful two-hour first check-in; optional distinct later step around hour 20, with caps, deferral/STOP/payment/ownership guards and the existing 23-hour internal deadline. One durable engine/outbox, shared legacy-sender gate, atomic recipient budget, explicit model skip, silent-ending suppression, bounded compact composition and outcome tracking. Current follow-up attempts averaged 19,353 input tokens; reduced context must be benchmarked before claiming savings. No model downgrade/API migration is proposed.

Meta verification: 24-hour free-form permission remains separate from ad pricing. Current HTML describes up to seven days of eligible free-entry pricing while Markdown/public landing copies say 72 hours; do not mistake either for longer free-form permission or falsely invalidate earlier research. All 29 ad-labelled entries in the refined cohort were website prefills, not captured CTWA entitlement. Initial rollout is prospective, within the service window, starting with one step, shadow checks and a limited comparison cohort. Outside-window marketing remains separately scoped.

---

# Latest deployment: reply recovery and semantic turn completion

2 October 2026. Founder reported repeated “Sorry, my reply got stuck” notices, including after “Ill share u morning”. Read-only audit of the preceding 48 hours found **8 notices: 7 `invalid_proposal`, 1 `model_timeout`**. Six validation incidents followed acknowledgements/deferrals; one followed “Yes metal sir” after a design question. The screenshot run finished inference in 10.19 seconds, not a timeout. The old gateway accepted silence only for a narrow spelling regex and rejected all quoted acknowledgements. Every rejection immediately sent a fixed technical apology, created a task and left Mira active. Original rejected proposals were not retained, so exact original validation branches cannot be reconstructed for all seven. Two no-send replays reproduced empty replies rejected by the old gateway; all eight revised incident-context replays passed schema/render and historical gateway checks.

**Deployed behavior:** the model now explicitly chooses acknowledgement, customer-will-return or declined, covering every unhandled message ID. The backend checks complete burst coverage, questions/actions, quoted references, question/payment acceptance, media, and absence of side effects. A quoted acknowledgement of the latest text answer can close the turn. Previously completed silent turns advance the handled-message boundary without claiming a sent reply or changing the messaging window. Older in-flight proposal compatibility remains conservative. No-reply does not schedule an invented reminder.

Inference/validation failures can queue **one durable retry after 8 seconds**, only before any completion effects/outbounds and within 10 minutes of admission. Retry uses a fresh lease and private fixed-category validation feedback. Each inference attempt remains separately accounted. Successful repair clears the current error and retains recovery history. Exhausted or non-retryable failures pause Mira, transfer ownership to the team and create one internal review task; they do not generate the technical apology. STOP, newer inbound, takeover, closed chats, expired windows and scope changes prevent stale recovery. Abandoned worker leases and uncertain provider sends are never automatically reissued. Expired running/sending leases now also produce an actionable team handoff. Existing quota-only WhatsApp-flow fallback remains intact.

**Validation:** 192 regression checks passed; a subsequent 82-check run covered the final quoted-reply changes, recovery, handoff, quota fallback and private collaboration. The exact production image passed all 33 targeted recovery checks. Ten no-send Astra runs comprised eight revised incident scenarios and two old-contract comparisons. Two replies remained actionable; six ended naturally without customer messages. Historical read-only gateway validation confirmed all six silent outcomes, including the quoted-address case. Corrected two stale test fixtures: a retired quote placeholder and catalogue images now sent by native media ID. No provider messages, orders or payments were created by testing. Related-message audit found the eight fixed notices plus two honest audio-capability responses; voice transcription remains unavailable.

**Release:** four service files overlaid onto the exact current backend, queue-worker and scheduler images. No schema, frontend, model, timeout, worker-binary or commercial-policy change. All four application containers healthy, both subscription workers active, and all 12 deployed file hashes match. Source checkpoint `cc32b82`, tag `mira-before-reply-recovery-20261002`; exact image rollback tags `carboncraft-before-recovery-{backend,queue-worker,scheduler}:20261002`. Private incident evidence, model results, test outputs and deploy/rollback metadata live under ignored `output/customer-support-pilot/reply-recovery-2026-10-02/`. Historical sent notices and tasks are preserved; old customer requests were not replayed. No claim of eliminating all future model/provider failures: persistent failures now have an internal owner and diagnostic reason.

---

# Latest deployment: chronological Mira workspace

1 October 2026. Read [MIRA-PANEL-REDESIGN-2026-10-01.md](MIRA-PANEL-REDESIGN-2026-10-01.md). Private requests now run oldest-to-newest, with the latest at the bottom. Stable entry identity preserves edited drafts/media while polling. Completed work collapses into expandable receipts; active review remains visible. The compact composer supports Ctrl/Cmd+Enter, a clear request-type selector and reuse of failed/stale instructions without execution. Scroll follows new work only near the bottom and preserves reading position with a Latest control. Existing action approval/ownership semantics are unchanged.

63 browser checks plus lint/build and authenticated read-only desktop/mobile verification passed. UI-only deployment on top of the pickup fix. Source rollback `283ec4d`, tag `codex/before-mira-panel-redesign-20261001`; exact image/evidence under ignored `output/customer-support-pilot/pickup-panel-2026-10-01/`.

---

# Latest deployment: reviewed pickup add-on

1 October 2026. Read [PICKUP-STAFF-ACTION-2026-10-01.md](PICKUP-STAFF-ACTION-2026-10-01.md). Private tasks now support adding the fixed ₹400 pickup fee to the remaining balance, preserving receipts and reusing the saved address for verification. Explicit review remains required. The failed founder request hit the 45-second timeout; private review now allows 90 seconds within the 150-second lease. The live correction completed and notification was accepted. The live pickup notification was delivered and read. The subsequent panel redesign is deployed; see the section above.

---

# Latest deployment: reviewed private order tasks

1 October 2026. See [STAFF-ACTIONS-2026-10-01.md](STAFF-ACTIONS-2026-10-01.md). Work with Mira can now prepare an exact backend task for review: record a founder/admin-confirmed first QR advance, confirm the existing order, send confirmation and the approved details template; or send the details template for an already verified order. **Assign a task** is available in the composer and Context & tasks. Admin receipt attestation and bank reference precede payment execution. The action and each notification outcome are recorded separately; human control is retained. This is a bounded command gateway, not unrestricted database access. Older notes below saying all private order actions are unsupported are superseded for these two commands.

The affected live order was confirmed with ₹1,000 received via QR and ₹3,499 remaining. Both confirmation and form were delivered and read. The old pending native request remains auditable; Mira now follows the verified manual receipt, and later native/hosted success requires reconciliation. No duplicate order/charge, no new customer sends from test cases. Paid pickup intake uses the existing verification workflow.

Validation: 16 new DB tests, 85 existing focused regressions, later accounting reruns, 43 browser assertions, three no-send model trials, dashboard build/lint. Seven-file backend overlay and dashboard release; no migration or model change. Rollback `1a805fb`, tag `codex/before-mira-staff-actions-20261001`. Private evidence under ignored `output/customer-support-pilot/staff-actions-2026-10-01/`.

Production health and source/build hashes verified. Authenticated read-only desktop/mobile checks show the correct affected order and functioning task-review interface; browser fixtures never created a real task. Live payment context reads the verified manual receipt. Ambiguous action sends or interrupted execution still need technical reconciliation; no automatic retries or reversal of recorded funds.

---

# Latest deployment: approved video drafts and exact AMEX prices

Founder naming correction: use **AMEX (American Express)**, never MX in customer or staff-facing prose. Runtime instructions, knowledge and reviewed sample captions updated; reply rendering also corrects legacy wording. Internal IDs/quote keys remain compatible. This is a terminology correction, with the verified prices retained.

1 October 2026. See [RESOURCES-MX-2026-10-01.md](RESOURCES-MX-2026-10-01.md). Private staff requests can now attach the approved self-transfer MP4 or order-guide thumbnail/link, preview it, edit its caption and explicitly send the actual native media. Text drafts previously had no attachment path. The affected chat already received a manual video; do not resend it. Existing old text drafts are not silently converted to media.

Live MetalExpress verification: Gold/Platinum-Silver ₹2,999 self / ₹3,499 full; Black Centurion, Forest and Satellite ₹3,499 self / ₹3,999 full. QuoteSpec now carries nullable mx_variant; legacy quotes without that key remain supported. Exact SKU prices, ₹1,000 advance and optional ₹400 pickup are calculated by the gateway. The chosen MX design reaches the payment item, quote ledger and american_express order, preserving its conversation brand. Runtime memory and trusted price/link placeholders updated. No NFC/custom MX price inferred and no website changes.

Validation: 108 backend checks, 32 mocked desktop/mobile browser assertions, five no-send Astra replays, production dashboard build and focused lint passed. Deployment overlays six backend files and the dashboard on each running service image. All four containers are healthy, both subscription workers active, and deployed hashes verified. Live read-only desktop/mobile verification passed against the deployed panel and actual video, using a browser-only resource entry; no production entry or message created. No migration or model change. Rollback checkpoint 4af8c91, tag codex/before-mira-resources-mx-20261001; private evidence and exact rollback images under ignored output/customer-support-pilot/resources-mx-2026-10-01/.

---

# Latest deployment: checkout consent and inbox ownership

1 October 2026. See [CHECKOUT-OWNERSHIP-2026-10-01.md](CHECKOUT-OWNERSHIP-2026-10-01.md). The gateway now sends a native advance request when an explicit customer request matches the fresh sent price/advance explanation from Mira or an identified teammate. A yes to an explicit payment-send question is actionable. Broader natural confirmations retain the no-inference shortcut for bound offers. Changed/ambiguous terms keep review; duplicate orders/payments and uncertain delivery retain their guards. Existing customer payment requests are not replayed.

Inbox now shows actual ownership beneath the toolbar, with Mira/human/paused/legacy-flow/unavailable distinctions, assigned teammate and team-attention state. Read-only polling costs no model tokens and does not load full private context. The extra catalogue message reported alongside checkout friction was human-authored, not Mira.

Validation: 151 focused database/unit regressions, 18 payment/takeover checks, final 60 checkout/turn checks including production uncertain-send and teammate-yes cases; 25 panel and 13 long-thread browser checks; three final no-send Astra replays; production dashboard build and focused lint passed. Some checks overlap. Release artifacts, evidence and exact rollback images are under ignored `output/customer-support-pilot/payment-ownership-2026-10-01/`. No schema or model change. Deployment patches only five backend files and the dashboard on the current service images. Unrelated website/checkout-recovery/printer work is excluded. Live read-only desktop/mobile verification passed: reported customer chat shows Mira handling, founder chat shows Human handling, no page errors or failed Mira requests. Service source hashes match, backend/queue/scheduler/dashboard are healthy and both subscription workers are active.

---

# Latest deployment: private image previews and inbox layout

1 October 2026 follow-up to the inbox collaboration release. Read the final section of [INBOX-COLLABORATION-2026-10-01.md](INBOX-COLLABORATION-2026-10-01.md). Staff can now ask Mira to generate a private card concept using the existing approved blanks and subscription image worker, review the image/caption, then explicitly send it. No order/design selection change and no automatic image delivery. Stale previews can be reviewed again without regenerating. Image attempts are attributed to `staff_design`.

Desktop Mira is modeless (docked on wide screens); mobile remains a modal. The Inbox filter rail can be minimised/restored with a persisted browser preference. Corrected inconsistent message pagination, duplicate row handling and older-message scroll preservation. Build, database/worker/model and desktop/mobile browser checks recorded in the release document. One old catalogue-image database fixture failure was reproduced against the prior deployed image; it is not introduced here.

Rollback baseline `94a14c3`, tag `mira-before-private-images-20261001`. No schema migration. Evidence and image-worker/service rollback files are ignored under `output/customer-support-pilot/private-images-2026-10-01/`. The founder's recovered Ghost Rider preview generated successfully and is visible privately in the live panel, still unsent. Live read-only desktop/mobile verification passed, including the affected eight-message chat. Do not send the preview automatically: the panel must retain its review/send step.

---

# Latest deployment 1 October 2026 Mira inbox collaboration

The founder requested a private per-chat workspace and chose **draft first, then send or continue**. Read [INBOX-COLLABORATION-2026-10-01.md](INBOX-COLLABORATION-2026-10-01.md) for architecture, controls, boundaries and rollback. Checkpoint before changes: `64b7ca5`, tag `mira-before-inbox-collaboration-20261001`. Unrelated worktree changes were excluded.

Deployed: Inbox chat header **Mira** opens a private team drawer. It shows ownership, existing conversation memory, current scoped order facts, outstanding tasks, recent Mira activity and staff audit events. Staff can ask a private question/request an editable reply draft, save/revoke guidance for that chat, record task outcomes, take over, explicitly send a reviewed text reply, or continue Mira for future customer messages. Requests/guidance/task outcomes pause automated replies for review. Continuing releases human assignment; it never replays an old message or sends a draft. Private output cannot invoke order/payment/pickup/image tools. Existing autonomous capabilities retain their existing gateway.

Separate durable staff entries and inference attempts; subscription worker unchanged in model/effort. Private inference appears as **Private staff requests** in usage. No inference on panel polling. Draft/send checks protect scope, staff role/assignment/locks, current customer/order/task/guidance context and messaging window; reviewed order amounts are inserted from current scoped records. Single-attempt sends preserve uncertain outcomes without retry. Guidance is not global business policy and cannot override verified ledger or commercial permissions.

Validation: 19 new PostgreSQL lifecycle checks, 143 existing focused regressions, 38 offline worker checks, 15 synthetic browser checks, four no-send Astra private scenarios, TypeScript/Vite build and new-panel lint passed. Additive migration `pilot_collaboration_001` tested against a production-schema copy, then deployed. Authenticated live desktop/mobile read-only smoke passed without overflow, page errors or failed Mira requests. All three backend services, dashboard and both subscription workers healthy; source hashes verified. Zero live staff entries created during testing; no customer messages, orders or payment requests forced by verification.

Private evidence, database backup, release contexts and rollback images are under ignored `output/customer-support-pilot/inbox-collaboration-2026-10-01/`. Uncertain sends require technical review; there is no automatic resend or one-click reversal of business effects. Global learning promotion, private media-action previews and staff-triggered commercial action execution remain future stages. These are not implemented merely by writing a private instruction.

---

# Latest knowledge revision, 1 October 2026

Founder clarified product facts; see the 1 October sections of [COMMERCIAL-RULES.md](COMMERCIAL-RULES.md). Runtime memory now distinguishes everyday durability (0.8 mm, 28 g), permanent laser engraving, UV printing and scratch/peel behaviour, visiting/membership products, no licence/official-ID work, customer-paid international shipping and the confirmed customer-call number +91 8999010753. Answers must select only relevant facts.

Founder supplied the chip reference chart: four supported TapNpay patterns and six patterns not accepted for transfer. The runtime attaches the labelled chart only alongside customer images in a chip-related enquiry, within the existing four-image bound. Exact clear visual matches can inform the answer; unclear/unmatched chips require a clearer photo or review. Do not confuse a reference diagram with the actual customer's chip or treat a non-transferable chip as a self-transfer alternative. Full-service swipe rules remain authoritative over broader screenshot copy.

Remaining unknowns: custom TapNpay eligibility/prices, explicit warranty remedies/period, non-bank-card quote/minimum/lead-time rules and destination-specific shipping terms. General availability no longer needs escalation. No refund/compensation promise, live website change or new fee was inferred. Deployed on 1 October around 02:09 IST. All three services are healthy, both subscription workers are active and release hashes match. 44 focused checks passed; nine no-send Astra scenarios passed schema/render validation and response review, including compatible/non-transferable diagrams. These are controlled reference tests, not a measured real-photo accuracy guarantee. The destination-specific shipping answer and trusted phone placeholder were corrected during replay. No customer message was sent by testing. Evidence and rollback image names are under ignored `output/customer-support-pilot/knowledge-2026-10-01/`.

---

# Latest deployment: audit-driven Mira improvements

Read [IMPROVEMENTS-2026-09-30.md](IMPROVEMENTS-2026-09-30.md). Founder approved starting improvements after the read-only audit. Live: context-aware no-reply outcome, broader bound payment acceptance, outbound delivery state, staff-task/failed-delivery follow-up blocks, guarded pre-production self-transfer→full-service order change with immutable audit and staff notice, and exact MX Gold/Platinum Silver/Black Centurion previews with range-aware retrieval. Approved Nashik address added to runtime memory. No new business guarantees or model changes.

The founder-identified service-switch order was corrected under founder authority: total ₹3,499, received ₹1,000, balance ₹2,499. Previous service-change task resolved; completed-change notice open for staff acknowledgement/intake. Human-owned paused chat preserved; no customer message forced. Service health and release checksums verified; five no-send model scenarios passed after fixing MX retrieval, and three native media uploads accepted. See release for regression coverage, limits and rollback.

Next: task facts/outcomes and handover continuity, then broader guarded actions and media capabilities. Those product questions were substantially answered in the 1 October revision above; only its explicitly listed gaps remain. Do not infer answers from old staff messages. Ongoing review is planned, not an installed recurring automation. Private evidence under `output/customer-support-pilot/improvements-2026-09-30/`.

---

# Latest audit for founder discussion

Read [PERFORMANCE-REVIEW-2026-09-30.md](PERFORMANCE-REVIEW-2026-09-30.md). Read-only review of all 67 production Mira conversations through 30 September 19:18 IST, including later human handling. Main proposed priorities: natural payment confirmation, actionable task resolution, delivery-aware context/follow-ups, shared handover state and approved operational knowledge. No runtime change or new commercial rule is approved: founder requested discussion first. Private detailed report and all-case evidence remain under the documented ignored audit folder.

---

# Latest deployment: catalogue image delivery fix

Read [MEDIA-DELIVERY-FIX-2026-09-30.md](MEDIA-DELIVERY-FIX-2026-09-30.md). All 23 recent image failures used remote WebP catalogue files. Approved catalogue pictures now become bounded RGB JPEGs, cached locally and uploaded to Meta before sending by media ID. Existing queued catalogue links are covered. Samples, generated previews, order-guide JPEG and videos retain their working paths. 54 tests passed; the three reported designs were accepted by Meta's live upload endpoint without sending customer messages. Backend, queue-worker and scheduler are deployed and healthy. Old failed messages have not been resent. No model, pricing or database change.

---

# Latest deployment: website order support and paid pickup intake

Read [ORDER-SUPPORT-AND-PICKUP-2026-09-29.md](ORDER-SUPPORT-AND-PICKUP-2026-09-29.md). Dedicated scoped order context now handles website/older orders and exact references; support enquiries and existing buyers bypass sales onboarding. Different checkout/WhatsApp identities get an explicit ownership-verification task, not another customer's private details or an automatic identity merge.

Pickup purchase is now persisted for website and native orders. Verified payment/address callbacks plus a minute reconciliation create one pickup task. Saved address means call to verify; missing address uses the order-bound secure details form. Agent desk pickup queue records verification and manual booking. Actual courier creation/scheduling remains a staff action after verification. Pickup notices respect service-window/staff ownership; no blind retry after ambiguous sends. Incident order backfilled only from its saved checkout proof; address reused, alternate-number chat kept human-owned. Migration `order_pickup_001`; production/model/native payment/quota fallback unchanged. See release document for validation, live observations and rollback limits.

---

# Latest deployment: first optimisation release and guide-first introduction

Read [OPTIMISATION-RELEASE-2026-09-29.md](OPTIMISATION-RELEASE-2026-09-29.md). Deployed 29 September around 13:04 IST: Astra low retained, separate approved developer policy/compact customer context, relevance-based catalogue/images, no-inference payment confirmation, cancellation of obsolete chat inference, independent attempt accounting with private retry receipts, quota snapshot history and dashboard workload breakdown. Additive migration `customer_pilot_usage_001`; updated backend/queue/scheduler/dashboard and both subscription workers are healthy. Worker source checksums match installed files. New accounting captured a real completed customer reply after restart; no active run remained at final check.

Founder additionally requested the guide first and a delayed, warmer introduction. Config now `welcome_video=true`, `welcome_delay_seconds=180`: existing order-guide thumbnail + YouTube link is sent automatically, then Mira responds after approximately three minutes. New messages do not restart the timer; unanswered questions/photos survive the guide, including a new question arriving after the deadline. Intro: “Namaste 🙏 / Mira here from CarbonCraft support. / How can I help you today?” Answer already-asked questions instead of asking how to help. No new native guide video was created. Existing conversations/history/payments are preserved; no reset or payment probe performed.

Validation: **208 backend tests, 37 offline worker tests, 18 synthetic browser checks, 12 no-send Astra replays passed**. Live authenticated desktop/mobile page verified new usage section, production/native-ready/20×, no overflow, page errors or failed desk requests. Against eight historical replay fixtures, input reduced 8.8%; uncached input reduced 17.2% with one cache hit. These are limited historical-fixture comparisons, not a weekly allowance or live conversion guarantee. Remaining opportunities/model routing are listed in the release document. Exhaustion fallback and commercial gates unchanged. Private evidence/backups under ignored `output/customer-support-pilot/optimisation/`.

---

# Latest usage audit: optimisation plan, no runtime change

Read [USAGE-OPTIMISATION-2026-09-29.md](USAGE-OPTIMISATION-2026-09-29.md). Founder requested a parallel audit and architecture to preserve quality while extending Pro 20× weekly allowance. Three read-only audits reproduced 1,087,913 input / 164,352 cached subset / 16,794 output across 75 measured runs since midnight IST. Founder tests account for 49.6% of measured input. Fresh account read reports 2% weekly used, reset 6 October 11:30:40 IST; all-day totals do not align with the reset. Only two recorded customer calls (29,065 input / 260 output) fall in the inferred post-reset interval through 12:35:57 IST. Shared engineering/evaluation activity and missing attempt/image telemetry prevent exact allowance attribution.

Main opportunities: irrelevant full catalogue triggered by our own replies, repeated old image attachments, duplicated business/policy context, an unnecessary model call for deterministic payment confirmation, and generation that continues after supersession. Current worker already uses Astra low; monitoring does not run inference. Proposed sequence: attempt accounting and deterministic bypass, same-model scoped context and caching experiments, bounded quality replay/canary, then evidence-gated model routing. No production code/settings/model changes or new inference benchmarks were made in this audit. The document is a plan, not deployed savings. Private aggregate evidence is under ignored `output/customer-support-pilot/usage-audit/`.

---

# Latest capability correction: images and quoted replies

Read [CAPABILITY-AUDIT-2026-09-29.md](CAPABILITY-AUDIT-2026-09-29.md). Deployed on 29 September after founder reported that Mira could not inspect images or identify WhatsApp reply targets. Worker now receives up to four bounded, normalized, conversation-scoped image attachments through Codex `--image`; no new API billing or unrestricted tools. Context includes captions, stable message IDs, provider timestamps and two quote levels, including older same-chat targets. Retains unresolved original WhatsApp reply IDs for later resolution. Incoming images sent as documents are decoded when raster; malformed/unsupported media is explicitly unavailable. Approved outgoing remote samples may be cached; customer URLs are never fetched. Attached image text cannot authorize payments or override pricing.

Catalogue expanded from 27 mockups to all 310 storefront designs plus the 14 reviewed sample photos. Compact name index and relevant shortlist support screenshot identification and exact links. Founder screenshot now correctly identifies The Arrival / cc-n385, replacing the incorrect AmEx silver assumption. Quoted yes binds only to the exact current payment-offer message; delayed yes cannot authorize a later offer. Out-of-order events do not regress the customer service-window timestamp.

**Validation: 194 backend tests, 31 offline worker checks, eight live subscription no-send replays passed.** Replays covered actual founder screenshot, quoted older image, quoted outbound image, quote-bound yes, message burst, unavailable voice, fake receipt image and visual prompt injection. Strict production proposal schema and calculated-price rendering passed for all eight. No replay sent a WhatsApp message or created/changed an order/payment. Read-only deployed real-chat reconstruction yielded 24 turns, four image attachments and three quoted targets. Migration head `message_context_001`; backend/queue/scheduler healthy and both workers active. Installed worker checksum matches source. Production/native payment/follow-up/quota-fallback configuration preserved. No context reset.

Remaining explicit gaps: voice transcription, video analysis, PDF content extraction and exact photo-preserving editing. Text-described concepts and designer review continue. Historical messages without provider timestamps retain arrival order. Image input is limited to four relevant attachments; not an unlimited visual history. Private evidence is ignored under `output/customer-support-pilot/context-fix/`; no private media or customer exports belong in Git.

---

# Current deployment: production enabled 29 September 2026

Baseline pilot is committed as `8d78c1a`; production desk, orders, follow-ups and quota fallback as `2e44f2b`; native payment correction as `5b30392`. Backend, queue worker, scheduler and dashboard are deployed; database migration `customer_pilot_production_001` applied. Both chat and separate design workers are active.

**Production admission enabled at 2026-09-28T23:46:52.117319Z (29 September 05:16:52 IST).** Config: enabled, mode=production, production_enabled, production_orders, followups_enabled, quota_fallback_enabled; subscription_tier=pro_20x; model=gpt-6-astra (low); payment_mechanism=native; native_payment.ready and deferred_address_ready true. Scope is the existing CarbonCraft India channel/brand. Fresh incoming customer work only; existing human ownership is preserved. Old qualification configuration remains available behind the ownership gate for quota fallback, never simultaneous replies.

## Payment sequence and verified live test

Founder requires **native WhatsApp advance FIRST, then the existing secure card-details/address template**, never delivery-address collection in WhatsApp before advance. The approved `card_details_request_v3` has the correct signed URL; the older v2 URL was malformed. Verified production advances update the ordinary pending dashboard order once, acknowledge payment, and send v3 through a durable outbox. Secure details submission confirms the order; design approval/workshop work still require real actions. A full-payment request without previously supplied address is staff-assisted; the standard native advance/COD flow defers details.

One erroneous hosted ₹1 request was cancelled after provider reads confirmed unpaid. Its audit remains. Its native replacement used the SAME held probe order with a new payment reference, truthful physical-goods metadata and no invented beneficiary/address. Meta accepted it; founder paid it. **Signed native receipt verified ₹1, ledger credited exactly once, acknowledgement sent and read.** No external checkout URL was created. Original ₹1,000 commercial request financial fingerprint unchanged. Probe stays held with no card-details template or fulfilment. Do not create another probe or rerun hosted send. Private operator `output/customer-support-pilot/production-rollout/receipt-probe-operator.py watch` reports safe current evidence.

Meta documentation says beneficiaries are required for shipped physical goods and does not document an explicit deposit exception. The live test establishes technical acceptance of deferred address for this account, not Meta policy approval. Product type remains physical-goods; engraving and delivery details must be completed before fulfilment. Preserve this limitation if Meta changes validation; never fake a beneficiary or relabel metal cards digital goods.

## Verification and operations

Prior merged suite: 298 backend checks, 29 offline worker checks, 14 dashboard browser checks and five no-send Astra proposals. Native correction: 178 affected backend checks plus a focused sanitized-Meta-error regression passed. Live desktop/mobile desk checks passed before and after cutover, including production/native-ready/20× indicators, no overflow, no page errors and no failed desk requests. Backend database/Redis health is ready. Safe Meta errors retain only codes and recognized fields; ambiguous sends pause for staff, never blind retries.

Live desk at https://dashboard.carboncraft.in/agent-pilot. Private desktop/mobile screenshots and database/settings/worker/image backups are under ignored `output/customer-support-pilot/production-rollout/`. Account snapshot around 05:15 IST: weekly allowance 83% used, reset 3 October 22:38 IST. This is shared subscription capacity, not a per-day conversation guarantee. Exhaustion moves eligible sales chats to the existing flow; paid/pending orders and ambiguous actions require staff rather than another checkout.

No chat context reset was requested or performed. Photo/voice understanding remains staff-assisted; custom text-described previews work. Follow-ups are bounded, daytime, within-window, and cancel on payment/inbound/opt-out/takeover. Outside-window template campaigns, full courier automation and checkout-abandonment capture remain separate work. Do not stage private exports or unrelated artwork sites.

---

# Latest continuation — business understanding and samples

Read [UNDERSTANDING-AND-SAMPLES-2026-09-29.md](UNDERSTANDING-AND-SAMPLES-2026-09-29.md) first. Deployed: Astra low, adaptive business memory from 200 recent chats, founder trust/swipe/timeline/MetalExpress answers, 14 reviewed real sample photos, exact links for the existing 27 mockups, and separate subscription custom-preview generation. Both workers active. Incoming photo understanding remains staff-assisted. Founder requested a new reset and it completed at **2026-09-28T22:39:22.860318+00:00**, preserving messages and all real payment records. No new payable request or unsolicited customer message was sent. Next inbound starts fresh. Older Luna/text-only entries below are historical.

# Resume this project

Founder follow-up: unknown answers may be escalated to the senior team. Runtime wording: “Let me get this checked by our senior team.” Unknown facts/authority require a concrete review task, not a guess or unsupported response-time promise. New staff tasks flag the conversation for attention. Background review preserves pilot ownership; explicit senior/person requests use the existing handoff. Avoid duplicate open reviews. Known pricing and missing optional checkout details still get direct answers. Deployed; 33 lifecycle checks and three no-send Luna cases (unknown fact, explicit senior request, known price) passed gateway validation. Founder then explicitly requested a fresh-test reset: conversational context reset, with original messages and payment record preserved; pilot ownership active. The next inbound starts the new conversation and re-sends the guide. Existing payable requests still prevent duplicate charges.

## Latest deployed revision — 29 September 2026, clearer conversation and advance first

Read [CONVERSATION-REFINEMENT-2026-09-29.md](CONVERSATION-REFINEMENT-2026-09-29.md). Founder-only pilot deployed and healthy. Order guide is again the approved thumbnail image with caption/link; DIY remains native video. Founder corrected the greeting to “Hi 👋 I'm Mira from CarbonCraft. How can I help you?”; omit “virtual assistant” from introductions, answer existing questions directly, and disclose AI identity honestly if asked. Prompt requires simple English/Hinglish, short spaced replies, purposeful emojis, “your customised design”, no repeated irrelevant options, and no obligatory questions. Conversational buttons remain disabled. Money comes from the same calculator; redundant currency prefixes and double-star Markdown are normalized.

New requests use `payment_mechanism=hosted_link`, `hosted_payment.ready=true`: official Razorpay checkout links sent in WhatsApp permit advance collection before address. Customer confirms the immediately preceding bound summary using a natural affirmative or “send link”; an unrelated yes cannot charge. The native configuration remains intact. The existing founder native request is still pending/sent with ₹1,000 due; it was neither replaced nor cancelled. It blocks duplicate charges. No context reset or forced customer message/payment occurred during this deployment.

Signed hosted receipts are matched against fetched provider payment/link records, credit the advance once, and keep fulfilment on hold. A deterministic payment acknowledgement asks for delivery details through the existing scoped outbox, once, only with pilot ownership and a valid customer window. STOP, takeover, disabled scope and uncertain sends suppress further autonomous sends. Later supplied delivery details persist on the verified order. Receipt-driven runs use the actual outgoing payment message as their source; they do not fabricate an inbound or extend the customer window.

Validation: **103 backend policy/lifecycle/payment/receipt checks passed** in isolated PostgreSQL with fake payment/messaging providers. Six no-send Luna replays produced 9–28-word replies and were revalidated/rendered against the real policy. Read-only live Razorpay payment-link access returned 200; no new payable link was created as a test. Backend, queue worker, scheduler and subscription worker healthy; public worker bridge 404; unsigned payment webhook 401. Existing broader qualification config hash unchanged. Live mobile rendering and a new hosted-payment receipt still require the founder's real conversation; do not call those passed.

The latest failed founder reply was `invalid_proposal` at roughly 11 seconds, not a timeout. Historical rejected content is unavailable. New diagnostics retain only rejected field/type, not customer/model text. Stale unattempted sends now cancel cleanly when a newer message or receipt supersedes them; uncertain attempts still pause for review.

Older entries below describe superseded milestones. Keep Luna low effort, six-second message grouping, subscription-only inference and the exact founder recipient. Do not switch all customer chats, duplicate the old payment, or reset history without a new instruction.

## Latest correction — 29 September 2026, fresh-test reset

Founder requested all conversational buttons removed, concise payment explanations, and old chat context cleared. Deployed: replies are plain text even if a stale model proposal includes buttons; order guide is a preview link; DIY remains native video. Payment offer is one concise text summary and the exact typed reply **Confirm payment** accepts the immediately preceding bound offer. The native payment card retains its built-in Review and Pay action. Unrequested quote appendices are removed. Prompt says not to list COD/full-upfront alternatives when asked only about the advance.

The observed missing request had two causes: the Talk to team action paused ownership before Send payment link, and native-payment readiness was still false. The requested reset resumes pilot ownership, cancels old jobs, clears summary/error/reply timestamps, and excludes pre-reset messages, quotes, tasks and resource history from inference. It preserves chat/audit records and real payment deduplication/ledger state. The next inbound starts fresh; no unsolicited message or old commercial intent was replayed.

Founder confirmed **blank cards imported from China**. Use China as product origin, CarbonCraft as importer, and the published contact address: 203, Geeta Gokulam Apartment; Vrindavan Nagar, Near Jatra Hotel; Nashik, Maharashtra 422003, India (zone MH). This resolves the prior metadata blocker. Native payment readiness is now true for the exact existing founder recipient only; customer delivery address must still come from that customer's new checkout. No real payable request or money transfer was forced during deployment. Actual provider acceptance still needs the founder's new confirmation. Do not re-ask the origin/address/setup questions or describe native sending as disabled.

Validation: 57 affected policy/PostgreSQL/payload tests passed. Two no-send Luna examples checked greeting and concise advance response; actual proposals were revalidated/rendered against gateway policy. A model-used order-guide placeholder was added to the trusted link map before release to avoid a greeting validation failure. Updated services and reset state were verified.


## Current revision — 29 September 2026, 02:25 IST

Read [PILOT-QUALITY-2026-09-29.md](PILOT-QUALITY-2026-09-29.md) first. The founder-only pilot is updated and healthy: Luna 5.6 low effort, six-second message grouping, price-first professional English/Hinglish, trusted buttons, first-contact order guide and native VPS DIY video. 95 tests passed, 20 no-send model cases were evaluated across the quality work, and the updated dashboard was checked in an authenticated browser. The original failed reply's underlying 90-second stall is unknown; improved timing/error metrics and a one-time failure acknowledgment are deployed.

The founder explicitly authorized **real payable requests on their own number**. The code now supports a quote/address-bound confirmation, one real pending order/payment, durable single-send native requests and hardened receipt accounting. Fulfilment remains on hold. `real_payments=true` records authorization, but `native_payment.ready=false` prevents sending until product origin and manufacturer/importer address are confirmed. The configured named Razorpay connection is Active; sender/WABA binding was checked. A focused question for the missing product details is pending. Do not ask for the founder number or payment authorization again. Do not invent country-of-origin/importer fields from the legacy placeholders. No payable request or transfer was forced during deployment.

The founder asked why Luna: explain the same four-case comparison passed on all three models, lower measured input usage for Luna, further sequential/payout-schema checks, and provisional selection based on quality/usage rather than instant speed. Small replays do not prove production conversion quality or exact quota savings.

The older implementation notes below are historical and superseded where they conflict with this revision.


Updated 29 September 2026 after the founder said “let's proceed.” The founder-only conversation pilot is deployed and enabled. Read [PILOT-IMPLEMENTATION-2026-09-29.md](PILOT-IMPLEMENTATION-2026-09-29.md) first for exact scope, tests, runtime and remaining live acceptance. Commercial actions remain simulated. No customer message was forced during deployment; the founder's first inbound is the next end-to-end check.

## Current implementation supersedes older planning status below

The active recipient is stored privately and bound to the verified existing CarbonCraft WhatsApp channel. `carboncraft-pilot.service` uses subscription-authenticated Astra, isolated per-turn context and no tools/API fallback. Admin page: `/agent-pilot`. Fifty automated tests passed, five synthetic subscription conversations validated, and an inference passed inside the deployed service sandbox. All affected production services are healthy; other customers' qualification configuration is unchanged. Do not ask for the founder number or redeploy the same milestone from scratch. Review the first real pilot conversation before broadening rollout. The discovery findings below remain useful context; the implementation report is the source of truth for current runtime capability.

## Latest direction

Build toward a WhatsApp-first operating system connecting sales, support, orders, pickup, workshop coordination and delivery; Instagram later. Use existing VPS systems and Codex subscription for the pilot. Keep customer-specific durable context and a small human exception team. User explicitly requested parallel research, which was completed for fulfilment, growth and media.

Further parallel source audits completed for checkout recovery and the operations desk. Parent traced payment requests and receipt accounting. Read COMMERCIAL-RULES.md for confirmed answers before re-asking any business questions.

Latest user asks for parallel deep research on recent Meta releases, maximum supported in-WhatsApp customer interaction, first test on their personal WhatsApp number, then replacement of the old automated flow when the new system is ready. See FOUNDER-PILOT-PLAN.md and three Meta research documents linked in README.md. Founder supplied the exact test recipient; it is saved in private `output/customer-support-pilot/recipient.private.json`. The pilot is enabled for that recipient only; live commercial actions remain disabled. Do not ask for it again or copy it into tracked docs. It is the recipient, not a replacement business sender. The old flow configuration remains unchanged for other customers. No test message was forced during deployment.

Start with README.md and MEMORY.md; read OPERATING-SYSTEM.md for the expanded scope. The detailed initial census remains AUDIT-2026-09-29.md. Do not repeat the entire extraction just to restart a session.

## Most important discoveries

- Address submission saves details but does not initiate an order-bound Shiprocket pickup. The public pickup form does not complete the managed booking/scheduling/tracking chain.
- The checkout mapper charges pickup but does not persist a dedicated entitlement. Existing outbound shipping marks shipped at AWB assignment; do not use that as proof of collection or reuse it unchanged for inbound original-card transport.
- Growth source/skill live in `/opt/carboncraft-ads`. Reuse its acquisition evidence and separate paid/organic/unknown. Its stricter booking denominator must not be replaced with the support audit's 252 broader verified-positive orders.
- Codex App Server inventory returned Astra 6, Sol/Terra/Luna 5.6, and 5.5, all text/image. No model generation benchmark performed. Newer models in public documentation were not returned locally.
- Image-generation capability is documented and locally enabled, but its customer workflow has not been proven. Existing live qualification hands media to humans; no working transcription integration was identified.
- Existing broad admin media access is unsuitable as a customer-scoped model capability. Introduce a scoped media gateway, including sensitive-card-data filtering.
- Current website checkout is pay-first; address is collected afterwards. Analytics and a temporary cart exist, but no durable contactable recovery queue. Track anonymous intent separately from reachable recovery cases and paid-but-details-missing tasks.
- Existing payment mechanisms include native WhatsApp Pay and hosted Razorpay links. Native receipt handling has replay/double-credit and amount-mismatch concerns; fix and test before autonomous collection. Do not confuse receipt verification with a screenshot or use a balance reconciler for a deposit unchanged.
- Existing dashboard already has Inbox, Lead Desk, Orders and Logistics. Add owned operations tasks, evidence-linked summaries and guarded workshop controls there; staff actions need scoped permissions, not blanket admin.

## Founder answers received

1. Optional inbound pickup ₹400; customer uses envelope and supplied label. Finished-card return courier is free.
2. One workshop worker currently, possibly two later; founder willing to require recorded receipt/compatibility/design/engraving/QA/packing steps.
3. Maximum ₹500 off card price; pickup is separate. Keep storefront base prices and working premade minimums ₹2,499/₹2,999. The reply typed “24,999”; assistant explicitly interpreted it as ₹2,499 in context. Preserve that provenance. TapNpay standard quote, no proactive discount; respond to real objections without assuming wealth.
4. Dashboard alerts and concise actionable chat summaries for loss/damage, unusual design, urgent delivery and human tasks. Codex can continue appropriate conversation; explicit human takeover still suppresses autonomous sends.
5. Capture payment-stage checkout opportunities and recover eligible customers.
6. Prefer existing official WhatsApp payment requests/links to manually shared QR codes; no live requests sent.

Remaining operational details (collection timing, remedy authority, stacking/bulk rules, named staff coverage, contact templates) are listed in DECISIONS.md and focused audits. No need to re-ask the whole initial questionnaire. Unit-cost information helps measurement but does not nullify the granted ₹500 authority.

## Next authorized work

The founder approved implementation and the first milestone is now deployed. Next: inspect the founder's first inbound and resulting provider delivery, then evaluate multi-turn Hinglish sales, quote changes, catalogue images, customer STOP, dashboard takeover/resume, payment-claim handling and simulated order tasks. The live acceptance check must not be described as passed until a real inbound and outbound receipt exist.

Do not repeat the billing discussion or broad questionnaire. The founder will manage Meta charges. Before wider rollout, implement/test the audited payment-accounting corrections, accepted quote/order identity, verified order-status retrieval, appropriate scoped media/voice support, recovery consent/templates and real follow-up scheduling. Pickup booking and workshop notifications require their own verified contracts. The current pilot cannot perform these actions and must not imply that it can.

Retain exact identity/brand binding, one conversation owner, narrow proposal contracts, durable attempt evidence and no paid API fallback. Use pilot traces to improve conversation quality; observations never automatically rewrite approved policy. Disable the old broad qualification flow only as part of a separately tested wider cutover, not during this founder-only test.

## Memory and privacy

General business memory and engineering findings live under this directory. The private original audit remains `/opt/carboncraft/output/sales-agent-audit-2026-09-29/` with restrictive permissions; do not commit it or feed it wholesale into customer runtime prompts. Shared business rules, individual customer state, operational events and reviewed learning examples are separate layers. Read source freshness before acting; saved findings can become outdated as code changes.


## 7 October 2026 — inbound collection operations and WhatsApp PDF

Verified implementation now extends the forward customer-to-Nashik collection workflow with a dedicated pickup desk, durable carrier history, explicit staff card-receipt evidence and buyer/brand-scoped Mira support context. Finished-card delivery remains separate. The earlier pickup limitations above describe the audit at that time; they are not a claim that this newly implemented contract is globally enabled.

Meta has approved the exact `pickup_scheduled_v1` utility/document template. The separate PDF outbox records accepted/delivered/read outcomes, observes messaging-window and ownership/STOP constraints, and can reconcile a lost send response without resending. No actual buyer messages were sent during this implementation.

Broad production enrollment and notifications remain off pending an order-bound founder live trial. An exact `SR_FORWARD_PICKUP_PILOT_ORDER_ID` plus prospective cutoff can enable only the explicitly selected paid order while the global flag stays off. Existing manual and DTDC requests are not silently enrolled; founder-only address trials do not receive production notifications. Mira can report recorded inbound facts, but cannot claim collection, WhatsApp delivery or staff workshop receipt without their distinct evidence.

Mechanism, release constraints and validation: [inbound collection operations](../implementation/shiprocket-pickup-operations-2026-10-07.md), [pickup document notifications](../implementation/shiprocket-pickup-messaging-2026-10-07.md). Implementation commit `31ee609`; additive schema revision `pickup_operations_001`. The immutable API/queue/scheduler release passed schema, durable checkout and pickup preflights and preserved the seller broker and Mira services.


## 9 October 2026 — automatic pickup production enabled

The founder explicitly authorised the reported existing buyer's secure pickup form and prospective production rollout. API, queue and scheduler now enable enrollment and form/PDF notifications with cutoff 19:35:14 IST. Exactly one explicitly selected earlier order is included; other historical/manual/DTDC requests are not reopened. Its real WhatsApp form delivery is confirmed, saved address is prefilled, and the customer still confirms it and completes courier verification before any booking. The normal seller session renewed on the VPS without an owner-code request. Both utility templates are approved.

Stored advance terms, including the signed website ₹500/₹1,000 comparison, remain authoritative; the pickup fee and COD terms are unchanged. Mira sees recorded inbound collection facts rather than the old staff-call rule. Current Sol/confident-estimate behavior, checkout/journey, ownership and STOP are preserved. Immutable API/worker releases passed schema/checkout/pickup preflights, 212 API and 55 worker checks, source-preservation hashes and live read-only browser verification. [Release scope, mechanism, delivery evidence limits and rollback](../implementation/shiprocket-pickup-production-2026-10-09.md). Private customer and signed-link evidence stays outside Git.

## 11 October 2026 — payment screenshot attachments and passive verification

The founder's requested receipt-capture flow is live. Existing-order customer screenshots are classified independently of chat ownership/reply success, archived at original resolution behind staff authentication, and surfaced in order attachments, inbox context and the existing verification queue. Amber screenshot-review labels and the original received time replace an ambiguous payment-only pending signal. No new notification, customer message or automatic financial credit is introduced.

The reported historical receipt was recovered and verified in the live dashboard read-only. Staff had already confirmed its payment before recovery; that verified money, fulfillment state and chat owner remain unchanged. Fully paid orders can mark a screenshot reviewed without adding funds. Production release checks preserve checkout/journey, both pickup flows, Sol, stored advances, environments and unrelated runtime hashes. [Mechanism, limits, tested production outcome and rollback](PAYMENT-SCREENSHOT-REVIEW-2026-10-10.md). Private evidence remains outside Git.
