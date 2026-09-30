# Mira improvement programme

The founder approved starting improvements after the 67-conversation audit and added three priorities: stop unnecessary acknowledgement replies, make requested order changes with staff visibility, and distinguish MX Gold, Silver and Black Centurion samples. This authorization supersedes the earlier audit-only direction. Changes below are based on the audit and current founder instructions, not automatic learning from historical staff messages.

## First release

- **Turn completion:** the model can choose an empty reply for a closing acknowledgement. Backend checks the unanswered customer burst, previous question/payment offer, quoted replies and action fields. It records `no_reply` without sending a message or changing the previous send timestamp. An actionable yes, question or new request still needs attention. This still uses a model call to understand context; it is not a claim of zero-token acknowledgement filtering.
- **Payment acceptance:** natural English/Hinglish requests such as “Bhej dijiye main baad main karta huu” can accept the immediately preceding bound payment offer. Existing ownership, quote revision, quoted-message and duplicate-payment guards remain. “Pay later” does not mean paid. No new advance is created for an existing paid order.
- **Delivery awareness:** outgoing context includes accepted/unconfirmed, delivered, read or failed status. Failed media must not be treated as something the customer saw. Sales follow-ups are blocked while an internal task remains open or the last sent run contains an undelivered failure. No old failed image is automatically replayed.
- **Order changes:** a bounded full-service command handles an explicit current self-transfer change request for an owned CarbonCraft India order before production. It checks the price structure, currency, stage, payment ambiguity and line items; adds the known ₹500 service difference; preserves receipts and discounts; and updates the balance. COD, separate ranges, international/multiple/unclear orders, active payment requests and fulfilment already underway require review. No automatic pickup or payment collection is bundled into this change. Repeated requests cannot add the fee twice. Each success creates an immutable before/after order audit and an Agent Pilot staff notice headed “Mira updated [order]”. Other types of order edits remain future work.
- **MX retrieval:** reviewed website product previews for Gold, Platinum/Silver and Black Centurion are separately selectable and delivered through the existing native JPEG upload path. MX/AmEx queries rank that range first so generic gold/black designs do not crowd it out. These are design previews, not newly verified workshop photos. No website guarantees or pricing were imported. A printed NFC symbol does not establish contactless support.
- **Approved knowledge:** the founder-confirmed Nashik address is now in business memory; arrange visits with staff. No new warranty or workshop-availability claim is inferred.

## Next stages and acceptance gates

| Stage | Work | Evidence required before calling it complete |
|---|---|---|
| Staff follow-through | Stable task identity, update quantity/requirements when customer adds facts, staff responsibility and resolution outcomes; communicate verified outcomes through ownership/window-safe outbox | Bulk-quantity, resolved-design and paid-support replays; no duplicate task or sales nudge while staff owes an answer |
| Conversation continuity | Persist accepted design, service, price and unresolved question across staff takeover; record who paused/resumed and why | Human changes quote, Mira resumes without reverting it; no concurrent replies |
| Broader order actions | Additional explicit address/service/design changes with stage rules, customer consent to changed cost, before/after audit and fulfilment dependencies | Cross-customer isolation, stale-event/retry tests, workshop-lock checks and real dashboard visibility |
| Knowledge and recommendations | Founder-approved facts with source/date; exact variant and front/back photos; relevant one-option recommendations and lower-friction payment path | Replay actual objections and unknown questions; no invented promises or automatic discounting |
| Capability expansion | Voice transcription, reference-preserving design work and other missing media capabilities | Separate subscription-compatible implementation and quality evaluation; no paid API switch inferred |
| Continuing review | Review a bounded cohort of Mira-only and later-human chats, classify failures/outcomes, propose reviewed changes and maintain regression examples | Measure resolved requests, unnecessary handoffs, failed delivery, reply relevance and verified payments; no-human silence does not count as success |

The first release blocks inappropriate sales nudges; it does not implement automatic staff reminders or complete the task-resolution/customer-notification loop. The continuing review process is a proposed workflow, not a newly installed recurring automation. Model remains Astra with low reasoning; no model upgrade or paid API migration is part of this release.

## Knowledge still needed

Updated 1 October: founder confirmed daily-use durability/specifications, UV availability, visiting/membership cards, no licensing/official-ID work, customer-paid international shipping and a chip-photo check for TapNpay. See COMMERCIAL-RULES. The founder then supplied the chip chart, laser/UV wear guidance and call number. Still needed: warranty remedies/period, custom TapNpay eligibility/pricing, and case-specific non-bank-card/shipping quotes. Confirm only settled facts and mark unresolved ones unknown. Shipping guarantees, compensation and repair fees cannot be inferred from optimistic historical staff messages.

Existing website labels resolve the three MX preview names. Extra real front/back sample photos and other variants can be labelled later without blocking these previews. Founder business answers belong in COMMERCIAL-RULES and reviewed runtime memory, not an unreviewed transcript dump.

Validation and deployment outcomes are recorded below after checks complete. Private replay results, test logs and order evidence stay under the ignored pilot output folder.

## Validation and release outcome

Deployed 30 September 2026 around 20:32 IST. Backend, queue-worker and scheduler are healthy; both subscription workers remain active. All copied release files were hash-matched in each container. Deployment overlays only the support service files onto each previously deployed service image; unrelated Remora/DTDC/website work was preserved. No schema migration, model change or settings reset was required.

Validation: final release suite **148 tests passed**, covering the conversation, order, payment, context, media and follow-up paths. Five synthetic no-send Astra scenarios passed behaviour assertions and strict gateway validation: closing thanks, actionable yes, failed sample resend, all three MX variants and full-service change. The MX case initially failed because range images were crowded out of retrieval; the corrected replay selected all three. Live Meta uploads accepted the three new JPEG previews; no customer messages were sent by these checks. This proves upload acceptance, not recipient delivery or conversion improvement.

Founder-authorised remediation: The founder-identified service-switch order was still confirmed/self-transfer with ₹2,999 total and ₹1,000 received. The guarded command changed it to full service, ₹3,499 total and ₹2,499 remaining; no pickup was added and receipts were preserved. The old service-switch review task was resolved, a completed-change staff notice created, and the immutable before/after audit verified. This was an operator-applied correction to the existing request, not a new model/customer turn. Human ownership and paused state were preserved; no customer message or payment request was forced.

Rollback image tags: `carboncraft-mira-before-improvements-backend:20260930`, `carboncraft-mira-before-improvements-worker:20260930`, `carboncraft-mira-before-improvements-scheduler:20260930`. Rolling back code must not silently reverse the authorised order change. Its audit and staff notice remain valid business history.
