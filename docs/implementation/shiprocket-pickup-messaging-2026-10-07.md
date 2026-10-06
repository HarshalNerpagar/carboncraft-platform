# Pickup document notifications prepared, 7 October 2026

The founder requested automatic pickup-label PDF delivery, inbound tracking in the
CRM, and current pickup facts for Mira. This document describes the messaging
implementation prepared during that work. Deployment and activation are separate.

## Actual account evidence

A read-only Graph v21 inventory returned 12 approved CarbonCraft templates. There
is no document-header pickup template. `order_confirm_details_v2` and
`card_details_request_v3` remain approved utility templates. `tracking` and
`order_shipped_tracking` have image headers and outbound-shipping wording; they
are not substituted for inbound pickup documents. Raw inventory and the synthetic
review sample stay under `output/pickup-production-messaging-20261007/`, outside Git.

Meta's [official document-template example](https://www.postman.com/meta/whatsapp-business-platform/request/ep5w4rc/create-template-w-document-header-text-body-a-phone-number-button-and-a-url-button)
supports a utility template with a document header and uploaded review sample.
Meta documentation pages returned HTTP 429 during this investigation; no claim of
approval is inferred from a public example. Sending checks the actual account's
approved exact name, language, category, document header and body schema.

## Exact trigger and delivery

`shiprocket_pickup_notifications.process_due()` is a separate scheduler callback.
It never books couriers or advances order production. Its switch is
`SR_FORWARD_PICKUP_NOTIFICATIONS_ENABLED`, initially false. Both the ordinary
order and intent must be created at or after `SR_FORWARD_PICKUP_PRODUCTION_SINCE`.
Founder trials and historical orders are excluded. The current order must still
be a paid eligible pickup order. A succeeded durable `pickup` step, actual
scheduled date, AWB, courier and label are required. Delayed messages are not sent
after a tracking event already confirms collection.

The recipient is the order's linked buyer, not the collection address's contact
phone. Sender and inbox are bound to that buyer's matching CarbonCraft WhatsApp
conversation and active channel. Explicit human control, STOP, closed chats and
in-flight private customer actions block automation. Rechecks happen after media
preparation and immediately before the single message call. A temporary assignment
does not override an active Mira-owned session after recorded handback.

Within the conservatively measured 23-hour inbound service window, the verified
PDF is uploaded privately to Meta and sent as a document with collection guidance.
The website form and seller OTP do not open that WhatsApp window. Outside it, only
the approved new document utility template is eligible. Until approval, the
notification remains visibly `blocked` with reason `template_required`.

The existing pickup form/order success confirmation is preserved. No second order
confirmation, outbound-shipped message or fake workshop receipt is generated.

## Proposed new template

Name `pickup_scheduled_v1`, language `en`, category `UTILITY`, document header,
footer `CarbonCraft card collection`. Exact body:

```text
Hi {{1}}, collection for your CarbonCraft order {{2}} is scheduled for {{3}}.

Courier: {{4}}
Tracking number: {{5}}

Your collection label is attached. Pack your card securely and attach this label before handing the parcel to the courier.

The parcel will be delivered to our Nashik workshop. The scheduled date is the courier’s current estimate.
```

Parameters are buyer name, real order number, provider date, courier and AWB.
`shiprocket_pickup_templates.registration_payload()` prepares registration after
a synthetic PDF review sample has a genuine Meta upload handle. After exact-copy
review and root authorization within the founder's requested notification task,
the normal resumable upload and template API created `pickup_scheduled_v1`, ID
`1781040603133762`, category `UTILITY`, language `en`, initially `PENDING`.
Only the synthetic PDF was uploaded. No real customer label or message was sent.
Read-only inspection at 20:34 UTC on 6 October (02:04 IST on 7 October) confirmed
`APPROVED`, still `UTILITY/en`, with the exact reviewed document header/body.
Approval is an external prerequisite for automatic document delivery outside the
service window; an existing image template cannot make that PDF permissible.

`scripts/prepare-pickup-whatsapp-template.py` is read-only by default and requires
a private persistent `--state-dir`. Only explicit `--submit` performs registration.
It generates its own synthetic PDF, checks the token's actual app/management
scope and existing exact template, then writes a locked fsynced journal before
creation. Unknown creation results prohibit blind resubmission. Seven fake-provider
checks passed before the authorized creation. Run it with `PYTHONPATH=/app` inside
the backend/candidate container, with its intended management credentials.

## Durable effects and receipt reconciliation

The existing uniquely constrained intent step `whatsapp:scheduled:v1` is the
outbox. States are pending, blocked, preparing, attempting, accepted, rejected and
unknown. Media preparation is not a message send. The message attempt is committed
before one bounded Graph messages POST, with no transport or scheduler retry on
uncertain outcomes. `biz_opaque_callback_data=cc-pickup-v1:<step UUID>` correlates
an authenticated provider callback even if the POST response is lost.

Receipt integration calls `record_receipt(db, wamid, status, opaque=..., channel_id=...)`.
The matched inbound channel identity is mandatory. A late genuine receipt can
restore accepted state and the inbox document without resending. Cross-channel
and conflicting message identities fail closed. Sent, failed, delivered and read
states are monotonic; provider acceptance is not proof of delivery.

The inbox stores an actual DOCUMENT message with the private reference
`pickup-label:<intent UUID>`. PDFs do not go in public uploads and no provider URL
or signed form token is copied to message history. The existing protected inbox
media endpoint resolves the exact Message → conversation → buyer/order → intent
brand binding and fetches verified label bytes. CRM notification summaries expose
kind, state, reason, receipt status and update time, not private payloads.

## Validation

Focused tests use fake Meta/media providers and an exact disposable PostgreSQL
database. They cover concurrent claims, one document send to the actual buyer,
the distinct collection contact, old/unpaid/trial exclusions, schedule proof,
human ownership and STOP, service-window/template boundaries, takeover and phone
changes during upload, unknown outcomes, correlated late receipts, wrong-channel
callbacks, private PDF isolation and single-call transport classification.
These tests do not verify real customer delivery or physical card collection.
