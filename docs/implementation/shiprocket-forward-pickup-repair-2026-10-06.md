# Forward pickup trial: verification and scheduling repair

6 October 2026. Continue the [invited implementation](shiprocket-forward-pickup-build-2026-10-06.md).
The founder filled the real form, received a courier SMS and entered its genuine
code. The existing address is now verified, with one forward shipment, an AWB,
a PDF label and an affirmative provider pickup date of 7 October. Scheduled is
not proof of physical collection. Normal production enrolment remains disabled.

## Broken boundaries and corrections

The host seller-session broker was healthy, but the backend's Docker-to-host TCP
connection timed out. UFW allowed no traffic to its private gateway port. The
broker had no challenge journal: the original OTP POST never reached it. Access
now allows only the CarbonCraft Docker bridge interface and subnet to its gateway
on TCP 8756. The broker binds only that gateway and still requires a bearer token.

Run `python3 scripts/check-shiprocket-broker-network.py --configure-firewall`
after broker installation, before allowing a trial. It checks the real API,
queue and scheduler network path plus rejection of invalid bearer tokens without
sending a code or creating a courier request. Run without the flag after every
recreation. Host systemd health alone is insufficient.

The initial blocked challenge was resumed against the same location/phone after
proving there had been no broker/provider send. Once the SMS arrived, the overly
strict send-response classifier still prevented code entry: it required literal
`verified:false`. The [actual dashboard source](https://app.shiprocket.in/app/js/app-2-2-30-103.js)
opens OTP entry on successful send HTTP responses even when this flag is missing.
The broker now distinguishes code entry from ownership proof. Send success never
activates a location. A genuine successful code confirmation, exact location
activation and independently verified readback remain mandatory. Contradictory
verification flags and HTTP/application errors cannot establish phone ownership.
Only bounded status/boolean diagnostics are retained, never provider bodies or codes.
The founder's acknowledged SMS receipt reconciled this single existing send
challenge without another SMS. The actual code then verified the exact location.

The provider had already scheduled collection before our scheduling POST, which
returned an error; a documented retry on the same shipment reported a duplicate
request. Readback showed explicit `PICKUP SCHEDULED`, the exact booking reference,
shipment/AWB/courier and actual scheduled date, despite a null pickup-token field.
The previous implementation incorrectly treated a non-null token as mandatory.

Scheduling now reads the exact shipment and order before attempting a POST.
Affirmative matching status and a valid scheduled date establish an existing
schedule, with the token left null when absent. Generated-at is never substituted
for the scheduled date. Queued or incomplete provider data remains uncertain and
cannot cause another scheduling POST. A previously rejected pickup step may
recover through those reads; other rejected mutations retain their existing rule.
The original trial was reconciled with provider GETs only. No new AWB or fabricated
token was introduced.

The [official shipment status map](https://www.postman.com/shiprocketdev/appstore/folder/d7yo3ci/shipments)
labels shipment status 3 as Pickup Scheduled/Generated. Order status codes use a
different namespace; the repair validates explicit order/nested shipment labels.
[Shiprocket's auto-pickup update](https://www.shiprocket.in/blog/product-updates-may-2025/)
describes an Auto Pickup Scheduled label. Automatic scheduling at AWB assignment
in this trial is inferred from the provider generation timestamp preceding our
first scheduling POST; nullable tokens are an observed account response, not a
universal documented promise.

## Verified release

API, queue and scheduler use the scoped immutable overlay
`sha256:6f4b818b93785eb7ab2b8728fc95a951e56eda4ae79bf6edbc55b2f06c70aa6d`
on the previous invited release. All three are healthy and the changed service
hash matches. Schema, durable checkout and pickup preflights passed before and
after recreation under the shared release lock; Mira workers resumed. No migration
or payment configuration change was required. The broker's installed source hash
matches its reviewed source and encrypted seller/device/challenge state was retained.

44 pickup PostgreSQL/API tests passed against the final immutable candidate,
including nullable-token scheduling, read-only rejected-step recovery, queued data,
reference/AWB mismatches and lagging provider reads. 28 broker/renewal tests passed,
including send responses without a verification flag, genuine-code gating,
contradictory confirmation, unknown transport effects and diagnostic redaction.
Real authenticated health passed from all three containers with unauthorized
requests rejected. Private mobile opening showed genuine OTP entry without
horizontal overflow or browser errors before the founder completed verification.

`SR_FORWARD_PICKUP_ENABLED=false`, `SR_FORWARD_PICKUP_TRIAL_ENABLED=true`.
Private recovery/evidence/configuration files are under
`output/shiprocket-forward-pickup-repair-20261006/`; they must remain outside Git.
Never replay this trial's provider mutations. Physical collection, broader stress
review and later CRM WhatsApp label delivery are separate follow-ups.

## Customer form redesign and PIN lookup

The founder's mobile trial exposed unclear waiting states and an inappropriate
claim that a newly ordering customer had already packed their card. The form now
uses compact CarbonCraft styling, an Address → Verify mobile → Pickup booked
tracker, actual waiting indicators, clear next actions, delayed-response guidance,
and a dedicated OTP step. Success shows the actual courier date, AWB, label
and packing instructions. There are no invented percentages or claims that
scheduled means collected. Motion reduction is respected.

The checkbox now confirms the collection address and a future preparation
commitment: “This is the correct collection address. I’ll pack my card before
the courier arrives.” The existing `ready` request field is retained for API
compatibility; it records that consent, not evidence of an already packed card.

PIN lookup uses the existing server API. City/state are read-only, populated
only by a successful lookup for the current PIN. Changing PIN immediately clears
old values; aborts and request generations prevent stale responses from replacing
the new location. Failed/expired lookup offers an explicit retry and blocks
review/confirmation. Seeded unconfirmed addresses also require the lookup.

Status/PIN reads have 15-second browser deadlines; mutations have 30-second
deadlines. Polls are serialized so a slow response can still be adopted. A lost
submission response causes a fresh status GET before mutations are unlocked;
there is no automatic POST replay. Codes clear after every submission and are
not retained on unmount.

Website release:
`sha256:e6bbbc5eac8008f43e7f0116f2a0745201becd9d67e01f3d339a8e6135ee7e6c`.
It overlays the previous immutable website, preserving public analytics IDs and
public assets. The service is healthy and all 51 built asset hashes match.
Production build, TypeScript, targeted lint and mobile/desktop browser checks
passed against that exact candidate. Checks include PIN failure/retry, stale
lookups, 10.5-second status responses, long-wait guidance, reduced motion, bounded
PIN timeout, interrupted-submission recovery, duplicate clicks and OTP clearing.
Every test mutation is intercepted; no additional courier/OTP was generated.

The real public mobile page confirmed its scheduled date, downloaded the actual
PDF and successfully read the PIN API without overflow or browser errors.

## Hosting-layer private-form protection

The actual public browser additionally exposed a zone-wide Cloudflare Google Tag
Gateway injection at `/0i9f/`, which loaded Google despite the valid application
private-route guard. Origin-only tests did not reproduce this hosting injection.
[Cloudflare documents](https://developers.cloudflare.com/google-tag-gateway/)
that this feature is zone-wide and cannot be controlled per hostname with
Configuration Rules.

The Caddy policy for fresh private pickup, card-details and delivery-address
documents permits Next chunks and Cloudflare's script loader, while excluding
injected measurement SDKs. Connections are restricted to the application's API
and Next paths, with no-referrer and private/no-store/no-transform headers.
Local/data/blob images preserve payment-screenshot previews. Public-page
analytics retain their previous policy and identifiers. The policy preserves
Rocket Loader: the edge can rewrite Next scripts into inert types that require
that loader to hydrate. Caddy configuration was validated/reloaded under the
shared release lock and the mounted source hash checked.

After the policy, the real mobile pickup page made zero analytics requests and
zero API mutations, while hydration, status, PIN lookup and PDF download passed.
Standalone and embedded flows were also exercised through the actual public host
with intercepted API mutations. This evidence covers fresh private documents;
existing public-document SPA transitions require their own rollout review rather
than assuming a new response policy applies to the old document.

## Fresh invitation after a booked trial

The founder requested a new blank link because the earlier invitation correctly
resumed its scheduled pickup. Trial creation now reuses only an unfinished form;
a scheduled/collected/in-transit trial retains its provider identity, status and
tracking while permitting a new invitation. The partial unique index still allows
only one unfinished founder form. Account-wide OTP serialization is unchanged.

Revision `shiprocket_trial_intake_001` changes that index without deleting any
history. Its downgrade refuses to discard conflicting active trial records.
The immutable backend overlay is
`sha256:84fca54e497d3014fc467921e1108981085524cdd8fea6e8e32d2d607ec27280`.
45 PostgreSQL/API checks passed, including ten concurrent fresh-form requests
returning one new draft while preserving the original schedule and provider calls.
Schema/checkout/pickup checks passed before/after locked recreation; the release
checker verifies the candidate's trial-index predicate and all three changed
hashes match API/queue/scheduler. Production enrolment is still disabled.

A new invitation was created with no address, provider order/AWB, step or scheduled
worker action. Its actual mobile page was verified at address entry with empty
fields and read-only city/state. The original pickup remains scheduled. Opening
the new link is read-only; confirmation starts a separate collection request.
The signed URL is private in `output/shiprocket-fresh-trial-20261006/trial.private.json`.

## Founder courier preference

The founder requested DTDC first, Delhivery second (typed “Delivery”), Blue Dart
third, then other eligible forward couriers only when the preferred brands are
not serviceable. The former selection used ETA followed by price without ratings.
Selection now sorts eligible Shiprocket route options by courier family, ETA,
rate and stable ID. Name normalization covers spaces/hyphens/case and service
variants. Within the first eligible family, the shortest ETA wins; equal ETAs
choose the lower rate. Ratings are not used.

The configured rate cap remains ₹400 or the trial's lower cap. If preferred
brands are serviceable but all exceed that cap, the request pauses for review
rather than automatically using another brand. A within-cap preferred brand can
still be selected when a higher-priority brand exceeds the cap. Existing forward,
blocked-carrier, valid-rate/ETA and India Post eligibility checks remain in force.
This applies at new courier selection; assigned/ booked courier identities are
preserved. It is Shiprocket's customer-to-workshop flow, not a switch to native
DTDC reverse pickup or a change to outbound finished-card shipments.

Immutable backend overlay:
`sha256:e53ad3b9dd9d7afee644cf508939df78362cb89d4c3ae1cd01865c00122ba777`.
57 exact-image pickup PostgreSQL/API checks passed, covering ordered family
fallback, faster competing brands, rating/price precedence, within-family ETA/
rate ties, blocked/reverse choices, Blue Dart spelling and over-cap review.
A read-only real 422003 → 422003 serviceability request selected DTDC Surface
without creating a shipment. Schema/checkout/pickup preflights passed before and
after the shared-lock cutover; the changed file hash matches API/queue/scheduler,
all are healthy and Mira's host workers resumed. No migration or provider mutation
was needed. Production enrolment remains disabled pending the broader pilot review.
Private deployment/rollback evidence is under
`output/shiprocket-courier-priority-20261007/` and stays outside Git.

## Air-only selection

Founder follow-up: select air, never surface, for new forward pickup courier
selection. The existing DTDC → Delhivery → Blue Dart preference now applies only
to eligible air services; fallback couriers must also be air. When no eligible
air service remains, the request pauses for review instead of using surface.
The current rate cap and preference-over-budget review are preserved.

The external serviceability GET now sends `mode=Air`, documented in
[Shiprocket's official serviceability request](https://www.postman.com/shiprocketdev/shiprocket-dev-s-public-workspace/request/430dqxn/check-courier-serviceability).
The selector independently requires returned mode `1` or `Air`, rejects any
surface declaration/name and rejects unknown or conflicting transport metadata.
A fast ETA, low price or brand name alone cannot establish air service. Actual
account responses confirm air rows have mode 1 and is_surface=false, while
surface rows have mode 0 and is_surface=true. No existing courier is cancelled
or reassigned by this selection change.

Immutable overlay:
`sha256:42f5f1a33d6557e34f79537adc8fc86c92cddca119f8e9cee30b1ebc0195ba72`.
68 exact-image pickup PostgreSQL/API checks passed, including air-query forwarding,
surface/unknown/conflicting metadata, surface-only review and another-air fallback.
A real read-only 422003 → 422003 check selected DTDC Air 500gm, mode 1,
is_surface=false, without creating a shipment. Schema/checkout/pickup checks
passed before/after the shared-lock release; both changed source hashes match
API/queue/scheduler, all three are healthy and Mira workers resumed. No migration
or fulfilment mutation was required. Private release evidence is under
`output/shiprocket-air-only-20261007/` and remains outside Git.
