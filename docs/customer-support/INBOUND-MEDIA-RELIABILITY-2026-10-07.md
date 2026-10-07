# Forwarded inbound media: diagnosis and durable ingestion

7 October 2026. Founder-reported case: a customer forwarded an artwork image
with a caption twice, but neither delivery appeared in the CarbonCraft inbox.
Private identifiers, raw logs, database checks and release evidence remain under
`output/customer-support-pilot/inbound-media-2026-10-07/`, outside Git.

## Confirmed root cause

The API logs record two schema rejections at **12:07:49 and 12:09:13 IST**.
Both failed at `messages[0].context.id`, with input `{"forwarded": true}`.
The webhook schema wrongly treated every context as a reply and required a
replied-to message ID. Forwarded messages legitimately have forwarding metadata
without an ID. Meta's [context reference](https://www.postman.com/meta/whatsapp-business-platform/folder/hysdhqs/context-object)
documents forwarding fields separately and identifies the reply ID as optional.

Validation happened before queueing or database storage. The exception handler
returned a normal HTTP 200 error body, acknowledging the rejected delivery.
The media downloader, message database and dashboard renderer never received
either message. This was an ingestion failure; caption length and image
rendering were not the cause. The existing reply lookup also treated any context
as a reply and therefore needed a separate ID check.

The reported conversation contains no inbound image. Its one saved image is
the outbound order-guide image. Neither rejected delivery's original body,
media ID or image bytes was retained by the previous endpoint; logs kept only
a redacted prefix and validation failure. The phone screenshot is evidence,
not an original inbound message, and was not manufactured into chat history.
The customer needs to resend the original after the repair.

## Related loss risks found

The same schema rejected forwarding context on text, audio, video and documents.
The processor swallowed per-message errors, so the queue considered a failed
ingestion successful. Deduplication also wrote a Redis `pending` key before
message commit, suppressing retries following rollback. Media download failure
was swallowed and could save a caption without its attachment.

The read-only seven-day database audit found **163 inbound images, 133
documents, 33 audio messages and one video**, all with media references. All 330 referenced local files exist and are nonempty.
This measures saved messages only; it cannot count earlier messages rejected
before storage. The retained six-hour API log contained the two confirmed
forwarded-context rejections, and its queue log showed no other ingestion or
media-download errors. This is bounded evidence, not a claim that every
historical delivery is accounted for.

## Implemented mechanism

- Context keeps optional reply IDs and forwarding flags. Only an actual reply
  ID triggers same-conversation lookup; missing originals retain their provider
  ID for later resolution.
- Signed, parsed deliveries are committed to a private PostgreSQL webhook inbox
  before acknowledgement or schema validation. Invalid signatures store nothing.
  Invalid JSON, invalid schema and unavailable storage return non-success HTTP
  responses; invalid schema payloads are retained for diagnosis/recovery.
- Redis carries the receipt ID. The database receipt is authoritative.
  Existing queued jobs carrying raw bodies remain compatible. In-process
  fallback uses the same durable worker, and a recovery cron checks due work
  every 20 seconds.
- Processing uses a four-minute lease, a 170-second execution bound and five
  persisted attempts. Completion is fenced by attempt number. Exhausted
  deliveries retain the payload and create `WA_INBOUND_EXHAUSTED` operator
  evidence. Unknown/inactive brand channels remain unprocessed for review,
  never attributed to a different brand.
- Media failures propagate into retry rather than silently saving an attachmentless
  message. Successfully committed siblings deduplicate on replay before another
  media download. The final message-ID check runs under the conversation lock;
  only committed messages are registered in Redis. Legacy `pending` cache
  values cannot hide an unsaved message.
- Completed raw payloads are cleared after seven days in indexed batches of at
  most 1,000. Receipt IDs remain for delivery deduplication; incomplete/rejected
  payloads remain private for reviewed recovery. No public raw-payload route or
  public upload archive was introduced.

This preserves current Mira enrollment, transactional message/turn recording,
manual ownership, opt-outs, payment routing and business ledgers. It does not
replay old customer conversations. Persistent provider failures can exhaust
retries; retained evidence then requires review rather than disappearing.

## Verification and release

Deployed **12:32:43 IST** on immutable image
`sha256:b677227160d495c762eb357daccef3be0d315814f9a82b6f04bb77ef1b17441e`,
implementation `cd5684a`. All three services are healthy, nine intended file
hashes match in each, and pre/post schema, checkout/journey, forward-pickup and
inbound contracts pass. Shared-lock cutover found zero active Mira work; all
three host units resumed. Public readiness is healthy and the recovery cron has
completed naturally without error. A customer forwarded-image resend remains
the natural outcome check; no synthetic production customer message was created.

**100 checks passed** on the release image using an isolated PostgreSQL database,
synthetic signed requests and mocked provider/customer operations. Coverage
includes forwarding/frequent-forwarding across five message types, captions,
actual reply links, duplicate IDs, transactional rollback, partial batches,
media/queue/storage outages, lease recovery, concurrent claims, stale completion,
exhaustion, retention, payment sender binding and payment idempotency. The
dashboard API returns the saved caption, exact original bytes and WebP preview;
anonymous media access is denied. Existing Mira lifecycle, media-cache and
native-payment regressions are included.

A test-only loop cleanup harness disposes the global asyncpg pool after each
test, including older fixtureless payment checks. Initial cross-loop teardown
failures were test isolation faults, not production ingestion failures. Existing
payment-routing unit tests now exercise the unchanged inner routing routine;
new integration tests cover the durable wrapper.

The additive migration is `whatsapp_webhook_inbox_001`, after
`pickup_operations_001`. Release preparation overlays only the nine intended
backend/migration files on the actual current immutable image. Cutover must use
the shared `/run/carboncraft-mira-release.lock`, current runtime environments,
no active Mira work, and pre/post checks for schema, checkout/journey,
forward pickup and the durable inbound contract. The normal redeploy script now
runs `scripts/check-release-whatsapp-inbox.py IMAGE` as well. Verify all intended
hashes across API, queue and scheduler after recreation.

Rollback checkpoint: `2e5e8a1`. Previous immutable image is tagged
`carboncraft-before-inbound-media:20261007`; release is
`carboncraft-inbound-media:20261007`. Exact images, compose rollback, deployment
time and hash manifest are in the private evidence directory. Retain the additive
table and receipt/customer history on code rollback. No dashboard rebuild or
host-worker code change is part of this fix.
