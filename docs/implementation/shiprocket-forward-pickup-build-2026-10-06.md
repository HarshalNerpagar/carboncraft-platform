# Automated forward pickup: gated implementation

Checkpoint: `946ad2d`; working branch `codex/shiprocket-forward-pickup`.
Founder authorized implementation and a single self-service trial before enabling
automatic pickup for live orders. The [research contract](shiprocket-forward-pickup-2026-10-06.md)
records tested account/session facts and the untested customer-OTP branch.

## Mechanism

One signed invitation identifies one inbound collection intent. A production
intent belongs uniquely to a paid eligible full-service order; a founder trial
has no fabricated commercial order or payment. The customer reviews the collection
address and confirms parcel readiness. Registration, courier-phone verification,
forward order, AWB, label and pickup request are separate durable steps. Carrier
tracking belongs to this inbound leg and never marks the finished-card order shipped.

Confirmation authorises one automatic courier-code request when the registered
phone is unverified. Explicit resends preserve the challenge, expiry and guess
budget. A genuine broker verification proof survives external-API read delays;
only readback is retried until the exact address reports verified. Uncertain sends
and confirmations never become a fresh challenge just because the local clock expired.

```mermaid
flowchart LR
    A[Paid pickup / invited trial] --> B[Saved collection address and readiness]
    B --> C[Register exact address version]
    C --> D[Account verification queue]
    D --> E[Customer enters genuine courier OTP]
    E --> F[Forward courier to workshop]
    F --> G[AWB and label]
    G --> H[Confirmed collection schedule]
    H --> I[Carrier tracking and workshop delivery]
```

## Ownership and identity

- Backend: Postgres intent, step ledger, address version and account OTP reservation.
- Host broker: root-only encrypted seller credentials/session/device state and
  allowed courier-verification operations. Backend receives no seller credentials.
- Customer: signed token, own address confirmation and real Shiprocket courier
  code. The code travels directly to the broker; it is never stored or ingested by Mira.
- CRM: trial invitation and separate inbound status/label. Existing manual tasks
  remain available where this new flow has not been selected.

The broker binds to the Docker gateway on port 8756, with no public Caddy route,
and requires a generated bearer secret. Its operations are fixed: session status,
OTP request, OTP confirmation/location readback and challenge release. It cannot
accept arbitrary provider paths or create shipments. Normal preserved-device
password login renews seller authentication; an actual owner/security challenge
pauses work rather than bypassing verification.

## Failure and concurrency contract

Registration and booking use the supported external API with one mutation attempt.
Every external side effect has an unknown state committed before sending. Lost
responses are reconciled by exact location/address, stable provider order reference,
shipment/AWB and pickup token; no blind new booking follows a timeout. HTTP 200
without a valid application result is not success.

All callers use consistent order → intent → account reservation locking. The
account OTP context is serialized across customers and protected again by the
broker's durable journal. A local ten-minute verification window, sixty-second
resend guard and five code attempts bound this system; they are application
controls, not claims about the provider's code lifetime. Address changes invalidate
the old challenge. Unknown verification effects require readback/review.

Selection prioritizes forward-courier estimated speed within the trial's maximum
rate, initially ₹400, and requires actual doorstep-pickup support. Parcel defaults
reproduce the existing inbound form (0.3kg, 15×10×5cm, declared ₹100, prepaid).
Administrators can review those values for the trial; this does not set a COD
amount or change the ₹400 commercial pickup fee.

## Gates and rollout

`SR_FORWARD_PICKUP_ENABLED=false` disables ordinary automatic fulfilment. A separate
trial flag permits one administrator-created invitation and the same real provider
workflow. GET never registers an address, sends an OTP or books. Future production
activation requires a start timestamp, so historical manual and unresolved DTDC
requests do not enter automatically. Payment/address hooks create eligible new
intents; the existing secure details form continues directly into courier confirmation.

Build and mocked checks precede one founder-filled real trial. Verify fresh phone
OTP, label, schedule, later collection and stress/failure recovery before broad
production activation. No research credential, customer evidence or actual signed
trial URL is committed.

Releases overlay the current immutable images, preserve Mira/checkout/journey,
run schema and checkout preflights, cut over under the shared release lock and
verify all intended hashes. Additive tables and provider references survive rollback.

## Validation before invited release

- 67 checks passed against the immutable backend candidate: pickup PostgreSQL/API,
  code privacy, ready-address automatic request, worker races, verification readback
  delays, document flow, original card-details notifications and UAE money truth.
- Existing paid-pickup/Mira regressions passed 26 checks; durable checkout/journey
  regressions passed 22 checks with fake gateways in separate disposable databases.
- 25 broker/renewal checks passed, including concurrent requests/resends, account
  identity, unknown effects, wrong-code limits and preserved-device authentication.
- Desktop/mobile customer and CRM browser scenarios passed against compiled
  candidates with all provider/customer effects intercepted.
- The website build preserves the existing GA/Meta identifiers on public pages;
  private pickup/card-details routes emit no analytics and expose no referrer.

These checks do not prove a fresh customer phone OTP or real collection. The
invited founder form is the next live checkpoint before stress and production rollout.
