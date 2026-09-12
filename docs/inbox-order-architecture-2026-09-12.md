# Inbox and order relationship

## Checkpoint and problem

Pre-change codebase checkpoint: `ea296fa` (all current tracked/untracked source,
including the greeting work). This feature is committed separately on completion.

The inbox customer-order API was a placeholder returning an empty list. The chat
header/list did not expose order context; order detail navigation searched by phone.
The single-conversation endpoint also returned fewer brand/routing fields than the
list endpoint, which undermined reliable deep links to off-page conversations.

Read-only production audit: all existing orders have customer_id and brand_id;
536 had no explicit conversation_id. Screenshot example CC-2609-0013 has no
explicit conversation link but its customer has a CarbonCraft WhatsApp conversation.
No customer merging or relationship backfill is necessary for that example.

## Identity and source of truth

Use `(customer_id, brand_id)` as the relationship between order history and a chat.
An order's optional conversation_id is a preferred navigation hint only after
validating customer, brand and channel. Never match by display name or loosely
compare phone suffixes. Do not create/send a WhatsApp chat just to navigate.
Do not attach Instagram profiles to WhatsApp customers without a verified identity.

Order status, payment status and verified money remain authoritative in orders.
Buyer flags/counts are computed summaries, not independently stored customer tags
that can become stale. Pending payment/proof is distinct from a purchased order.
Cancelled/refunded orders remain available as history and do not create false
active orders or outstanding collection prompts.

## Read architecture

1. One shared service produces batch order context for the conversation page's
   customer/brand pairs: total/purchased/active/pending counts and compact latest
   and primary order summaries. No per-row order fetches on a large inbox list.
2. Both conversation list and detail use the same serializer, including brand,
   channel and order context.
3. Customer order history reads actual rows with an explicit brand filter in the
   inbox. Full order details continue through the existing order API and drawer.
4. An order-to-conversation resolver validates any explicit link, otherwise finds
   a same-customer/brand active channel. Multiple viable channels require a choice;
   no matching conversation is shown honestly instead of searching another brand.

## Agent experience

- Inbox row/header: compact buyer or pending-order identification.
- Chat: visible order strip showing primary order number, current state and money
  context, with direct order navigation; history remains accessible for repeat buyers.
- Customer panel: real same-brand order history, clickable order cards and accurate
  outstanding balances, with explicit loading/error/empty states.
- Orders: exact order drawer deep links and an Open chat action to the resolved
  conversation. Deep links work when the target is not on the current filtered page.
- Existing order changes and inbound messages refresh relevant cached context;
  active-query/focus refresh supplies a fallback without polling every inbox row.

## Validation and release

Validate buyer vs unverified/pending/refunded states, primary order choice, multiple
orders, same customer across brands, missing/invalid explicit chat links, ambiguous
channels, real order API serialization, and off-page deep links. Run frontend build
and real-component browser checks. Verify the screenshot customer's order/chat pair
read-only. Preserve unrelated live greeting/notification behavior during deployment.
Release completed on 12 September 2026. The feature commit contains this document;
use `git log -- docs/inbox-order-architecture-2026-09-12.md` to identify it.

- 31 isolated backend tests passed against both the staged source and the final
  release image: 16 order-context/routing/totals tests, two conversation serializer
  tests, and 13 existing click-tracking regression tests. No production test writes.
- Dashboard TypeScript and production builds passed. Eight browser scenarios using
  the real dashboard with synthetic API fixtures passed: buyer/pending/lead badges,
  off-page chat, exact order drawer, return navigation, scoped history, missing chat,
  ambiguous channels, and mobile layout/deep links. No browser JavaScript errors.
- Read-only deployed API check confirmed CC-2609-0013 resolves to the screenshot
  customer's CarbonCraft conversation and back, with one purchase and ₹2,999 due.
- Backend, queue worker and dashboard are healthy; public API health and deployed
  dashboard assets checked. Versioned images: `carboncraft-{backend,queue-worker,dashboard}:inbox-orders-20260912`.
  Rollback images use the corresponding `:before-inbox-orders-20260912` tags.
- Backend/worker release overlays only the four changed feature modules on the
  prior running images. Their pre-change files matched checkpoint ea296fa exactly.
  This deliberately preserves the live order_confirm_details_v1 notification;
  the separate v2 source draft is not enabled by this release. The five-minute
  greeting sequence remains enabled, and click tracking remains intact.

No schema migration or customer-data backfill was needed. Matching depends on the
existing customer identity: a different, unlinked customer profile is not silently
merged. An open chat/history refreshes on relevant events and every 60 seconds as
a fallback; order changes made elsewhere can therefore take up to that fallback
interval to appear if no relevant event arrives.
