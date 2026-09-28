# Understanding 200 recent customer conversations

Snapshot: 28 September 2026, 22:12 UTC. Read customer text from the 200 most recently active real customer conversations on the pilot's CarbonCraft India WhatsApp channel. Excluded the founder pilot and configured test recipients. Latest inbound activity of selected conversations spans 26–28 September; older messages within those conversations were included. This is a recent-activity sample, not 200 new leads or a representative survey.

Coverage: **1,255 customer messages**, including **1,187 text messages**, 53 images, 11 audio notes, 3 documents and 1 video. All extracted text was read in two complete batches, R001–R100 and R101–R200. Media markers/captions were visible, but media contents and audio were not analysed. We did not open customer documents or links. Assistant/human replies were not part of this extraction; it establishes customer needs, not agent performance or conversion attribution.

Private evidence: `output/customer-questions-200-2026-09-29/`, including repeatable read-only SQL, redacted/pseudonymized conversations, coverage, theme searches and private identity map. Keep it out of Git and customer runtime context. Redaction is best effort; this remains private business/customer data.

## Recurring questions

Overlapping conversation counts from transparent text searches, reviewed against the full text. A conversation can appear in several rows; menu selections from the old flow count as customer text and may inflate a theme relative to spontaneous questions.

| Theme | Conversations |
|---|---:|
| Price or budget | 75 |
| Request for team/call/contact | 51 |
| Pickup, courier or order process | 35 |
| AmEx-style appearance | 26 |
| ATM, chip, tap or swipe | 22 |
| COD | 17 |
| Own design/photo/personalisation | 13 |
| Location/address | 13 |
| Safety/trust | 11 |
| After-order support | 11 |
| Advance/refund/payment | 11 |
| Explicit delivery-time question | 6 |

Many other threads contain only a greeting, ad prefill, language selection or media. Do not invent a substantive question for those customers. Fifty-one contact requests do not prove 51 customers rejected automation: some only selected an old menu button.

## What the conversation needs to understand

1. **Appearance versus banking product.** AmEx/black/gold requests are frequent. Some people want the design; a few expect a real Centurion membership or credit product. Respond to the actual intent. Physical customisation does not change the bank account, limit or benefits. Do not turn every aesthetic request into a lecture.
2. **Trust versus courier logistics.** “Do I send my card?” can mean worry about giving up control. Explain self-transfer when that addresses the concern. Customers who want all work handled for them may prefer full service and optional pickup.
3. **Function versus premium upsell.** ATM/chip payments are basic needs; tap and swipe are distinct. Explain the standard facts confidently and recommend based on the function the customer actually uses.
4. **Price discovery versus negotiation.** Asking the cost does not automatically call for a discount. When the customer objects, understand the constraint, explain the relevant value and use approved discretion. Do not fabricate employee discounts or assume wealth.
5. **Ready to buy versus browsing.** Several customers plainly ask for a payment link/QR or say they are ready. At that stage, preserve their choices and move forward. More discovery questions and repeated process explanations add friction.
6. **Personal design versus generic catalogue.** Customers bring their own photos, company logos, fonts, religious/trading motifs and exact finishes. Track those specifics. Suggested design images should link to their exact page, not force the customer to search again.
7. **New lead versus existing order.** Paid customers ask for previews, pickup updates, dispatch dates, tracking, service changes and DIY help. Their concern is completing an existing promise. Never start the sales funnel again or collect a duplicate advance.
8. **Uncertainty versus routine knowledge.** Standard prices, ATM use, tap differences and approximate timelines are business knowledge. Actual failed tap, missed pickup, damaged chip, overseas card, no-chip card or an exceptional deadline may need a specific check.
9. **Language and bursts.** Customers combine English, Roman Hinglish, Hindi and short fragments. The complete exchange matters more than the last isolated word. Match the language; use professional, simple phrasing.
10. **Other enquiries.** Supplier questions, job follow-ups, visiting cards, badges and unsolicited offers appear in the same inbox. Do not misclassify them as ordinary bank-card leads or open untrusted attachments.

## Memory, not canned replies

`customer_pilot_business.json` holds approved facts and distilled customer-understanding principles. The conversation model composes each answer using those facts, its current chat and customer-specific memory. It does not receive another customer's transcript. No model fine-tuning was performed.

Customer memory should retain the desired result, functional needs, known choices, main concern, budget objection, buying readiness and next step. Mark guesses as guesses and replace outdated choices when corrected. Payment status, tasks and staff outcomes remain separately verified records. Historical customer/agent statements never rewrite commercial policy automatically.

Keep exact prices and permissions deterministic; keep wording and recommendations adaptive. Removing unnecessary escalations does not mean inventing unknown operational facts. The target is a relevant recommendation and a useful next step, not maximising words, questions or upsells.

## Founder-confirmed additions

- ATM and chip insert-and-pay work after transfer. Classic does not retain tap/NFC; offer the more expensive TapNpay option when tap matters.
- Self-transfer estimate: around 3–4 days. Full service: around 7–10 days for the entire journey. These are approximate, not guaranteed arrival dates.
- All metal cards have a magnetic stripe. Full service can activate it when the team receives the original card. Self-transfer leaves the stripe inactive; chip insert-and-pay works. Recommend full service when swipe is a stated need.

## Specific gaps raised with the founder

Magnetic swipe, trust approach and replacement assistance were answered by the founder. The dedicated AmEx-style site is MetalExpress.in; reviewed samples can be suggested in CarbonCraft chats. Cross-brand order routing is not implemented. Founder reports about three years trading, 5,000+ cards, 100k+ YouTube subscribers and 100k+ followers on the older Instagram page, and government registration. Exact GST proof and old Instagram link remain unsupplied. Self-transfer keeps the original with the customer; dummy decorative details are allowed. For a damaged chip, the team assists the customer with getting a replacement from their bank and transferring that newly issued card. Bank-fee reimbursement, free rework, courier-loss compensation and warranty duration are not confirmed. The live refund page advertises several guarantees and still contains owner-verification placeholders; published copy alone does not prove automatic refunds are implemented. Do not promise a bank replacement fee, warranty duration or automated payout without a verified policy/action.

Other low-frequency gaps retained for later review: overseas/prepaid/existing-metal or chipless cards, bulk pricing, non-bank-card products, exact warranty period, and staff callback availability. These should not block routine Indian Classic sales.
