# Ads attribution and the "From ads" inbox filter

**Status:** plan, nothing built. Written 8 Sep 2026 after the read-only CRM discovery in `/opt/carboncraft-ads/docs/08_CRM_DISCOVERY.md`.
**Goal (founder, 8 Sep 2026):** every customer who arrives from a Meta ad is identifiable in the CRM through a proper filter, not by squinting at message text.
**Scope note (founder, same day):** CarbonCraft is the whole focus. MetalExpress keeps its old leads and changes in no way; it has no live Instagram account and gets no ad traffic, so nothing here is built for it. Everything is brand-scoped anyway, so the day ME runs ads it works with no new code.

---

## 1. Why this is urgent, in one number

Right now two different ad sets run the same creative:

| Ad set | Daily budget | Spend today | Conversations (Meta) | Cost per conversation |
|---|---|---|---|---|
| Warm · IG engagers 365d | ₹1,700 | ₹197 | 33 | ₹6 |
| Cold · broad test | ₹500 | ₹163 | 22 | ₹7 |

Both serve the **same Ace of Spades Reel**, so both prefill the **same** text: `… [ad:ace-of-spades]`. In the CRM the 57 conversations tagged `ace-of-spades` today are **one undifferentiated blob**. We cannot tell which of them cost ₹6 and which cost ₹7, which means we cannot say whether warm retargeting or cold broad is the better place for the next rupee — which is the single decision this whole system exists to make.

Meta already sends the answer on every message. The webhook payload carries a `referral` object with `source_id` — the exact ad ID, which resolves to ad set and campaign — plus `ctwa_clid`, the unique click ID. The CRM's Pydantic model has no `referral` field, so it is dropped at validation and never logged. **Every day we wait, that day's ad-level attribution is gone permanently.** No backfill can recover it, because the raw payload is not stored anywhere either.

That is the argument for shipping the capture layer first and the pretty filter second.

## 2. What we can and cannot see today

| Signal | Available? | Good for | Fails when |
|---|---|---|---|
| `[ad:slug]` prefill in `messages.content` | **Yes**, verbatim, since 8 Sep | Which creative | Customer edits the prefill before sending; second message days later; two ad sets sharing a creative |
| Meta `referral.source_id` (ad ID) | **Dropped** | Exact ad → ad set → campaign, spend maths | Not captured yet |
| `referral.ctwa_clid` (click ID) | **Dropped** | Conversions API for messaging, so Meta can optimise for real outcomes | Not captured yet |
| Website `waLink()` `[REF]` tag | Yes, same shape | Website → WhatsApp handoff | Phase 3 |

The prefill is customer-editable text. It is a decent signal and it is what we have historically, but it must never be the only one.

## 3. Data model

Three additive pieces. All columns nullable, so the migration is instant on PostgreSQL and needs no table rewrite.

### 3.1 `ad_referrals` — raw capture, append-only

One row per inbound message that carried a referral. This is the audit trail and the source for any later re-analysis.

| Column | Type | Note |
|---|---|---|
| `id` | uuid pk | |
| `conversation_id` | uuid fk → conversations, cascade | |
| `customer_id` | uuid fk → customers, cascade | denormalised for customer-level queries |
| `message_id` | uuid fk → messages, set null | the message that carried it |
| `brand_id` | uuid fk → brands | |
| `wamid` | varchar(100) **unique** | idempotency; a webhook retry must not double-insert |
| `source_type` | varchar(16) | `ad` or `post` |
| `source_id` | varchar(32) | **the Meta ad ID** |
| `ctwa_clid` | varchar(255) | click ID; absent on WhatsApp Status placements |
| `headline`, `body` | text | ad copy at click time — useful, ads get edited |
| `source_url`, `media_type` | text, varchar(16) | |
| `ad_slug` | varchar(64) | parsed from the prefill in the same message, if present |
| `raw` | jsonb | the whole referral object, so nothing is ever lost again |
| `received_at` | timestamptz | the message's `created_at` |

### 3.2 Denormalised columns for fast filtering

`conversations` — first touch only, because "where did this thread come from" is a first-touch question:
- `first_ad_slug` varchar(64), `first_ad_id` varchar(32), `first_ad_at` timestamptz, `first_ad_source` varchar(16) (`ctwa` | `prefill` | `website_ref`)
- `CREATE INDEX ix_conversations_ad ON conversations (brand_id, first_ad_at DESC) WHERE first_ad_at IS NOT NULL;`
- The filter predicate is exactly `first_ad_at IS NOT NULL`. Never overwritten once set.

`customers` — "this person was acquired through an ad, ever":
- `first_ad_slug`, `first_ad_id`, `first_ad_at`, same partial-index treatment.

Last-touch and multi-touch analysis come from `ad_referrals`, which keeps every click. That keeps the hot filter path to one indexed boolean while losing no fidelity.

**Two filters, not one — a deliberate distinction:**
- *Ad conversations* — this thread started from an ad (`conversations.first_ad_at IS NOT NULL`). This is what the inbox filters on, and it is the one that matches Meta's spend.
- *Ad customers* — this person first arrived through an ad, whatever they are messaging about now (`customers.first_ad_at IS NOT NULL`). This belongs on the Customers page. A paid customer's third organic conversation should not be counted against today's ad spend, but you still want to know they were bought.

### 3.3 `meta_ad_labels` — readable names without giving the CRM a Marketing API token

`ad_id` pk, `ad_name`, `adset_name`, `campaign_name`, `creative_slug`, `updated_at`.

The CRM has no ads token and should not get one. The ads system at `/opt/carboncraft-ads` already holds it, so it pushes labels for any ad ID it sees, through one authenticated endpoint. The inbox then shows "Ace of Spades · Cold broad" instead of `120250522352940429`, and the Meta token stays in exactly one place.

## 4. Capture logic

In `backend/app/schemas/message.py`, add a `WhatsAppReferral` model and a `referral` field on `WhatsAppMessage`. In `process_incoming_messages`, after the message row is saved:

1. If `referral` is present → insert `ad_referrals` (upsert on `wamid`), set `first_ad_*` on the conversation if unset, set `first_ad_*` on the customer if unset, `first_ad_source='ctwa'`.
2. Else if the content matches `\[ad:([a-z0-9-]+)\]` → same, with `first_ad_source='prefill'` and no ad ID.
3. Precedence: a later `ctwa` touch may fill in the `first_ad_id` that a `prefill`-only attribution left empty, on the same conversation. Nothing else is overwritten.

**One deliberate exception to the no-silent-errors rule.** This block is wrapped so that an attribution failure logs an error and continues, instead of propagating. That is not an error being swallowed: message ingestion is the customer-facing path, and losing a customer's message because we could not parse a marketing field would be a far worse bug than losing one attribution row. The failure is logged with the wamid so it can be replayed from `ad_referrals`' raw column or from Meta.

**Backfill script** (`backend/scripts/backfill_ad_attribution.py`): scans `messages` for `%[ad:%`, fills `first_ad_slug` / `first_ad_at` / `first_ad_source='prefill'` on conversations and customers. Recovers everything from 8 Sep onward — 58 conversations as of today — and is idempotent, so it can be re-run.

## 5. API

**Filter.** `GET /admin/conversations` (the endpoint the inbox actually uses) gains:
- `source=ads|organic` — `first_ad_at IS NOT NULL` / `IS NULL`
- `ad_slug=<slug>` — narrow to one creative
- `ad_id=<id>` — narrow to one ad, which is how warm and cold get separated

These compose with the existing `status`, `assigned_to`, `brand_id`, `channel` — so "Unassigned + Ads" is a valid query, and that is the view that matters most: **paid leads nobody has picked up.**

This must be server-side. The current quick chips and tag filters narrow client-side on the fetched page only, which is fine for a chip but would silently lie on a paginated ads filter.

**Counts.** `GET /admin/conversations/counts` gains `ads` and `ads_unassigned`, plus a per-slug breakdown for the sidebar list, in the same single aggregate query.

**Label sync.** `POST /api/v1/ads/labels`, bearer `ADS_BRIDGE_TOKEN`, `hmac.compare_digest`, fail-closed when unset — the same shape as the existing print-bridge auth in `app/api/bridge.py`. Body is a list of `{ad_id, ad_name, adset_name, campaign_name, creative_slug}`. Called by the ads system when it sees an unknown ad ID.

## 6. Dashboard

**Filter sidebar** gets a new "Source" block under the channel selector, above the brand pills:

```
SOURCE
  ○ All sources
  ● From ads          [58]
  ○ Organic
     ├ ace-of-spades  [57]
     └ best-hand       [1]
```

Selecting *From ads* reveals the creative list with counts, in the same visual language as the existing Tags group. Slugs come from the counts endpoint, so the list is always live and needs no hardcoding.

**Conversation row** gets a small pill — `📣 Ace of Spades` — so a paid lead is obvious without opening it. Colour-coded by campaign type once labels are synced (warm vs cold).

**Customer panel** gets an Acquisition block: creative, campaign, ad set, click time, click ID present or not, and whether this was their first ever contact. This is what turns "we got 57 conversations" into "this creative brings people who ask about price on the first message".

**On MetalExpress:** the source filter is brand-scoped like everything else. On ME it will simply read zero, which is correct. No ME code, no ME migration, no change to any existing ME lead.

## 7. Phasing

| Night | Ships | Risk | Reversible by |
|---|---|---|---|
| **1** | Migration (new table + nullable columns + indexes), referral capture in the webhook, backfill script run once | Low — additive schema, one guarded block on the ingest path | `alembic downgrade`; capture block is a no-op if it throws |
| **2** | API filter + counts, sidebar Source block, row pill | Low — new query params, existing behaviour untouched when they are absent | Redeploy previous dashboard image |
| **3** | `meta_ad_labels` + push endpoint, ads-system label sync, Customer panel Acquisition block | Low | Labels are cosmetic; the filter works without them |

Roughly 3 to 3.5 days of work across the three nights. All deploys after 21:00 IST per the house rule, since a rebuild during business hours stalled the dashboard on 17 Jul 2026.

**Do night 1 first and soon.** Nights 2 and 3 can slip a week with no loss; night 1 slipping a week costs a week of ad-level attribution that cannot be recovered.

## 8. What this unlocks next

Once `ctwa_clid` is stored, the Conversions API for business messaging becomes possible: the CRM can tell Meta "this click became a ₹1,000 deposit", and the ad sets can be optimised for purchases instead of conversations. Meta needs ten purchase events before that optimisation goal appears. That is the difference between buying conversations and buying customers, and it is the highest-leverage thing on the roadmap after this plan.

## 9. Open questions for the founder

1. Should the inbox default to CarbonCraft rather than all brands, given ME is dormant? One line of code, and ME stays one click away.
2. Do agents need to see the ad *spend* context (this lead cost ₹7), or is the creative name enough? Showing money to agents changes behaviour, sometimes for the worse.
3. Should an unanswered ad lead raise an alert after N minutes? Today's median first reply is 5.6 minutes, which is good, so this may be solving a problem we do not have.
