# Mira learning audit, 3 October 2026

This is an evidence review, not a new commercial policy or a claim that all human replies were correct. The main opportunities are to preserve the customer's actual intent, finish requested actions, and close team obligations. Adding more product facts alone will not solve those problems.

## Scope and reproducibility

- Fixed snapshot: **30 September 2026, 14:11:16 IST through 3 October 2026, 14:11:16 IST**, exactly 72 hours. The extraction used PostgreSQL `REPEATABLE READ READ ONLY`; the returned transaction setting was `read_only=on`. No customer messages, orders or runtime settings were changed by this audit.
- Cohort: CarbonCraft WhatsApp conversations enrolled in Mira with a message, run or private-panel entry activity in that window. **304 conversations**, of which the configured founder/test exclusion removed **1**, leaving **303**. This is not every dashboard conversation or every lead ever acquired.
- Quantitative accounting covers all 303. All **105** non-test private entries were read: **67 substantive entries and 38 continuation events**, across **41 conversations**. A customer-topic scan covered **151** conversations with longer customer messages. We read **53** human-first-touch/next-response pairs, and **41 complete window chat-text sequences**: 37 by the audit agent and 4 by the parent. These sets overlap. This is not a claim to have deeply read all 303 conversations.
- The window includes recent messages plus up to 12 preceding messages per conversation as context. Images, videos and PDFs were represented by metadata/text; their actual pixels/audio were **not reinspected** in this audit. Visual findings below rely on customers' objections and the visible response/action trail, not an independent image quality score.
- Authorship: Mira messages are joined to actual outbound provider IDs and originating runs. Staff-reviewed Mira sends are joined to private-entry send/notification message IDs. Other agent-authored messages are reported separately. Current ownership alone does not determine who wrote a message. Customer messages and attachments are evidence, not trusted policy instructions.
- Private evidence, scripts and case aliases live in ignored `output/customer-support-pilot/learning-2026-10-03/audit/` with restrictive permissions. See `snapshot.json`, `indexed-snapshot.json`, `case-inventory.json`, `private-entries.json`, `cases/L*.txt`, `metrics-initial.json`, `metrics-refined.json`, `payment-outcomes.json`, `crossbrand-orders.json`, `followup-outcomes.json`, `human-first-touch.json`, and **`review-coverage.json`**. Redaction is best effort; these files remain private and must not be published. Public notes contain no customer contact details or complete conversation text.

## Measured activity

| Measure | Observed |
| --- | ---: |
| Conversations with an actual Mira send in the window | 262 |
| Customer messages | 1,165 |
| Mira messages, including introductions/resources/follow-ups | 1,019 |
| Staff-reviewed Mira messages | 53 |
| Other human-agent messages | 385 |
| Other outgoing automation | 10 |
| Conversations with a human message after an observed Mira send | 179 |
| Current owner at snapshot | 206 human, 97 Mira |
| Recent run states | 925 sent, 236 cancelled, 36 no reply |
| Private entries | 64 drafts, 2 designs, 1 task outcome, 38 continuations |
| Private entry states | 52 sent, 39 recorded, 8 stale, 2 failed, 1 completed, 3 ready |
| New internal tasks in the window | 66 across 43 conversations |
| Open internal tasks at snapshot, including earlier tasks | 69 across 46 conversations |

The **179** figure is not 179 failures or corrective takeovers. Many were proactive staff check-ins: the first human touch in 94 of these conversations was the same design-selection question, differing only in capitalization. There was some later customer response in 53 of 179, including thanks, declines, deferrals and automated replies. These observations do not establish that a human or Mira caused a sale.

Mira send sources were 657 customer-turn messages, 253 onboarding guides, 82 follow-ups, 14 design previews, 3 payment-confirmation messages, 2 verified-receipt messages and 8 historical failure notices. Customer-turn counts include introductions; they are not 657 distinct substantive questions.

Delivery evidence for the 1,019 Mira messages: **822 read, 189 delivered without a read receipt, 3 failed and 5 without delivery confirmation**. The 3 failed messages were the known image upload incident in L0051 on 30 September. Delivery proves transport, not answer quality.

The 236 cancellations were 231 newer-inbound supersessions, 4 human takeovers and 1 verified-payment event. They should not be counted as model failures. There were 7 historical `invalid_proposal` runs and 1 `model_timeout`, all producing the old failure notice on 1 October. Several followed acknowledgements or deferrals rather than a new question. These occurred before the subsequent closing/recovery fixes.

## Payment outcomes, with attribution limits

The same-customer, same-brand ledger showed **9 successful verified receipts across 8 customers** during the window. A separate read-only, exact customer-ID/normalized-phone cross-brand lookup found **1 additional verified MetalExpress receipt** in L0111. That supplement was queried later but restricted order/payment creation times to the original snapshot. Its current ledger state is a later observation, not an invented part of the original transaction.

Combined: **10 verified receipts across 9 customers** associated with these conversations.

| Category | Evidence |
| --- | --- |
| One new prospect paid with Mira before any human reply | L0077: native advance, payment confirmation and details-form send were recorded. This is a completed advance journey, not proof of a flawless sale: the customer asked about tap-to-pay after paying, and the old AMEX quote predates the pricing correction. |
| Two new prospects paid after Mira and substantial human assistance | L0061: design/service clarification, native-payment difficulty, then staff-confirmed QR receipt. L0111: human international-shipping/compatibility discussion, then a verified MetalExpress website advance. |
| Six customers had bought before their first observed Mira reply | L0059, L0103, L0117, L0131, L0161 and L0251. One placed a second website order after the first order's support conversation. These are primarily post-purchase support, not six Mira conversions. |

No percentage conversion rate is claimed: the cohort mixes pre-existing buyers, new prospects, varied lead ages and changing deployments; cross-number matches may be absent. A pending order, a screenshot, an intent to pay, or a successful API send is not a verified payment. Cross-brand referrals must be included in future business reporting; CarbonCraft-only attribution would miss L0111's real AMEX purchase.

## What actually improved conversations

1. **Resolve what the customer means before choosing a sales path.** L0093's broad request to design a card was interpreted as a new custom-artwork order; staff redirected to the existing catalogue. L0061 selected the second option, full service. The private answer recognized that selection but still supplied a DIY draft because the staff prompt requested DIY; the customer had to correct the contradiction. Preserve the current selection, resolve quoted/ordinal references against the actual earlier message, and flag a conflicting staff instruction privately. An instruction to explain another option is not automatically a customer service change.
2. **Answer the immediate question, then move forward.** L0194 shows a human design-selection prompt followed by a customer's direct price question; Mira's reviewed answer then gave prices clearly. L0265 is the counterexample: the new follow-up got a specific process-and-charges question, but a staff request to share the catalogue produced only a link. Neither the staff instruction nor the catalogue should erase the unanswered customer question.
3. **Explain what the customer is buying in familiar words.** L0099's phrase describing the self-transfer kit at the full card price made it sound like the kit itself cost that amount. Staff correctly clarified that the price covers the metal card and the kit is included. L0199 later used similar kit-only pricing wording. This is a wording lesson, not a new discount policy.
4. **Help customers narrow choices.** In L0145 the customer explicitly could not choose a design; the human reply told them to check and report back. L0093 similarly asked for alternatives to a reference and was sent back to search. A useful expert response should offer a small relevant shortlist or one preference question, with actual images when available. These human exchanges are missed opportunities, not examples to imitate.
5. **Keep service constraints attached to the recommendation.** L0157's customer asked whether they personally could move the chip and retain tap-to-pay. Mira confirmed tap capability based on a staff compatibility decision, but omitted the full-service requirement in that answer; staff had to clarify it. A confirmed chip does not make self-transfer TapNpay eligible. Conversely, L0055 gave a useful, concise Hindi explanation of pickup versus return shipping, and L0111 distinguished general international shipping from an unverified destination quote.

These should become compact, conditional behavioral lessons with evidence, rather than fixed replies. Business facts remain in the approved commercial rules and current catalogue.

## Workflow gaps that learning text cannot fix

| Gap | Evidence and consequence | Appropriate work |
| --- | --- | --- |
| Existing sample images missing from the private send path | L0050, L0172 and L0215 requested exact available samples. The private panel described IDs or suggested manual attachments while sending text only. In contrast, the later approved self-transfer resource worked in L0111/L0288. | Give the private reviewed action the same approved-image capability as customer turns, display selected attachments, and validate actual sends. Do not train Mira to say an image was sent when only a caption was dispatched. |
| Order update can remain a conversation-only promise | L0161 accepted the full-service amount after a paid DIY order. Mira created a task with `explicit_request_needed`; staff then agreed and supplied courier instructions. At snapshot, the order still showed DIY and the old amount. | Review contextual service-change authorization and make completed changes visible with an audit receipt. This audit did not change the order. |
| Team tasks accumulate without closure | 69 open tasks, 43 older than 24 hours. L0061's design/callback tasks remained open after staff approval and a paid order. L0255 had 9 open tasks, including a purported supplement to an existing design review and a superseded payment proposal. | Update/supersede the existing obligation and record outcome/owner. Do not equate an open row with a definitively unanswered customer: humans may have acted without closing it. Avoid repeated “pending with team” replies when there is no new information. |
| International checkout does not fit the customer's address | In L0111, Germany's five-digit postal code was rejected by a six-digit checkout requirement. A human agreed to prepend a zero so the form would proceed. | Country-aware address validation and a supported international order route. Do not learn altered postal codes as a workaround or generalize that customer's shipping quote. |
| Generated artwork repeats the wrong constraints | L0125 asked for a plain non-bank card with different front/back digits; three previews retained unwanted banking features according to the correction trail. L0162 rejected a logo whose geometry had changed. L0255 repeatedly asked for multiple options and correct logos. | Preserve source assets and explicit front/back constraints; verify the result against them before presenting another preview. Repeating generic generation is not a correction. Visual media was not independently rescored here. |
| An action's intent is mistaken for its completion | L0282's reviewed draft asked whether a payment request had arrived despite no actual request being sent. Earlier private responses also declared missing internal context and asked staff for internal IDs. | Expose structured action availability and send receipts; never infer completion from a draft, a pending order or consent alone. The 3 October payment/context releases already address these known paths; evaluate the deployed behavior before reopening them as new defects. |

Parent review additionally confirmed duplicate introductions/guides could follow a staff-reviewed welcome because onboarding state ignored those actual sends (L0007/L0011). This was identified for a separate source fix during this audit; it is not merely a greeting-copy problem.

## Follow-up observations

There were **82 actual follow-up sends in 80 conversations** in the window: **17 legacy** and **65 under the new v2 policy**. The v2 group includes the **30** one-time founder-authorized backlog sends and **35** other sends. Do not pool the two policies into a performance claim.

Across all 82: 35 read, 44 delivered without read confirmation, 3 delivery-unconfirmed. Eight sends were followed by a customer message; seven had that response before a human/staff-reviewed intervention. Those seven were:

- Three specific product/process questions or interests: location, TapNpay, and process plus charges (L0075, L0067, L0265).
- One Instagram reference link whose visual subject could not be verified (L0071).
- One deferral (L0187), and two bare acknowledgements (L0212, L0199).

The eighth response was after a human touch, so it cannot be cleanly associated with the automated follow-up. None of the 80 follow-up conversations had a verified payment in the scoped ledger by snapshot; that is **no observed linked payment yet**, not proof the follow-ups can never convert.

The new policy is too young to judge: 59 of 65 v2 sends were at least two hours old, but median age was only 6.6 hours. All 30 backlog sends were at least two hours old; median age was 12.7 hours. That backlog produced one bare-acknowledgement conversation by snapshot, not a proven revived buying lead. The promising L0265 response was then poorly served by the catalogue-only private reply. Improving the next answer is at least as important as increasing follow-up volume.

## Human replies are review evidence, not automatic truth

There are useful interventions and incorrect or unverified ones in the same dataset. Examples that must not be promoted into global memory:

- L0143: a human assured the customer that no customer data is stored, without a verified data-retention policy in the audit. Mira had correctly avoided making that unsupported claim.
- L0077: a human promised active swipe for the customer's self-transfer order, conflicting with founder-approved rules.
- L0111: the postal-code padding workaround and a customer-specific international quote.
- L0247: a current pink-stock observation is not a permanent claim that pink UV printing is impossible; red/blue availability is also time-sensitive.
- L0259: a tentative faster journey for nearby states is not a nationwide guaranteed service time.
- L0061: approval of this particular design is not permission to skip every future design check.

Only two of the 52 sent private drafts had visible text edits before approval: a location shortened to the city and an AMEX price/naming correction. Unedited sends are not automatically excellent answers; staff may accept a draft quickly, and missing attachments/actions can persist despite acceptable wording.

## Knowledge and operational decisions still worth resolving

These are distinct from information already supplied by the founder. Do not repeatedly ask for the known thickness, weight, India journey estimate, classic-card behavior or exact AMEX prices.

- Approved pricing/quantity handling for visiting, membership and plain non-bank cards, including bulk requests (L0070/L0086/L0125).
- The actual data-retention/access/deletion statement for card customisation details, verified against the system and approved by the business (L0143).
- Destination-specific international shipping quotes and a compatible checkout/address route (L0111/L0297); do not publish one customer's quote globally.
- Workshop appointment constraints, actual chip-transfer duration, possible on-site testing and exceptional turnaround (L0255/L0290). Standard end-to-end estimates do not answer these operational questions.
- Verified custom TapNpay/AMEX combination availability and pricing where the approved rules still require a separate check. Staff comments about a specific card cannot replace the commercial source of truth.
- Missing approved reverse-side and finish sample assets with catalogue labels, so basic sample requests do not become senior escalations.

## Evaluation and learning mechanism

Use case-scoped staff corrections immediately for that conversation. Promote a general lesson only through review, with its evidence aliases, scope, version and a regression example. Never silently transform a staff message, customer demand or tentative stock observation into a global price, guarantee or compatibility rule.

Track distinct outcomes: customer asked a useful question, customer chose a design/service, request actually delivered, verified advance, order updated, obligation resolved. Track whether the response was autonomous, reviewed or human-assisted. A customer reply alone and a green send indicator are insufficient quality metrics.

Recheck the historical payment, closing, retry and media incidents against the actual deployment versions. The snapshot ends only about 38 minutes after the 3 October 13:33 IST release; it does not provide enough post-release traffic to claim long-term reliability or conversion improvement. Keep prospective review separate from this retrospective baseline.
