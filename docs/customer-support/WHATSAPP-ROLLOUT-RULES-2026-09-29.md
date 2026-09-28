# WhatsApp rollout rules and founder testing

Researched 29 September 2026 against official Meta/WhatsApp sources. Planning evidence only: no Meta account settings, tokens, templates, webhooks, billing, customer messages or live routing were changed. No account-specific eligibility or billing configuration was inspected in this subtask.

## Practical conclusion

The founder can be the test recipient using their ordinary WhatsApp app while CarbonCraft's API number remains the business sender. This does not require moving the founder's personal number onto the Business Platform. The proposed first live test is an application-level allowlist for that recipient, with all other inbound traffic continuing through the current system until cutover. A separate Meta test business sender is another option, but it is a different environment.

There is an immediate cost/configuration finding independent of the Codex subscription: Meta's current English documentation announces **service-message charging from 1 October 2026**, including replies powered by people or third-party AI. See the dated pricing evidence below. Do not promise that the WhatsApp side of the pilot is free.

## Verified messaging rules

WhatsApp's [Business Messaging Policy](https://whatsappbusiness.com/policy/) is dated **23 September 2026**. A user message opens or resets the 24-hour service window; freeform replies are permitted within it. Initiation and messages outside that window require approved templates, used for their approved purpose. Automation must offer a prompt, clear escalation route; in-chat staff transfer, phone, email or web support are listed options. Businesses need recipient contact information and opt-in permission for subsequent communications, must honor opt-outs, and must not request full payment-card numbers or expose one customer's conversation to another.

Meta's [opt-in guide](https://developers.facebook.com/documentation/business-messaging/whatsapp/getting-opt-in/?locale=en_US), updated **16 June 2026**, says permission can be general rather than WhatsApp-specific where applicable law allows, but must clearly identify the business and the communication being accepted. Separate category permission is presented as good practice. Therefore a phone number typed during checkout is not, by itself, proof of consent to sales recovery. Preserve the actual wording/version, purpose, source and time; do not invent a universal checkbox rule that the source does not require.

[Template categorization](https://developers.facebook.com/documentation/business-messaging/whatsapp/templates/template-categorization/?locale=en_US), updated **15 September 2026**, treats promotional or mixed promotional/utility content as marketing. Utility content must be non-promotional and specific to/requested by the user, or essential under the documented criteria. For this project, classify discount/recovery proposals as marketing candidates; keep paid-order logistics/status messages separate. Final category and usability depend on the actual approved template, not our internal label.

## Current AI-policy distinction

Meta's [AI-provider pricing page](https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing/ai-providers/?locale=en_US), updated **1 September 2026**, describes the January change restricting the distribution of **general-purpose AI assistants** to markets where Meta is legally required to permit it. It distinguishes that category from ordinary business traffic. Its older sentence about free service replies should not override the explicit October notice on the same page or the newer pricing page below.

The current pricing page explicitly describes service messages as messages powered by a person **or a third-party AI solution**. **Our inference:** a CarbonCraft assistant limited to CarbonCraft product selection, quotes, orders, support and fulfilment fits the business-service use case described there; giving WhatsApp users a general-purpose Codex interface would be a materially different product. This is not account approval or a guarantee of Meta's classification. The public customer runtime should remain business-scoped, with no general shell, coding service or unrelated assistant offering.

[WhatsApp Platform Terms](https://www.whatsapp.com/legal/WhatsApp-Terms-for-WhatsApp-Business-Platform), effective **23 September 2026**, incorporate the separate Meta Platform terms. The old Business Solution Terms URL now redirects to [Meta Terms for WhatsApp Business Platform](https://www.facebook.com/legal/Meta-Terms-for-WhatsApp-Business-Platform). This research could not retrieve that current contract's body: browser retrieval hit login/temporary-block pages; direct public HTTP returned a Facebook shell. Consequently the exact current AI-provider contract, provider/data-training clauses and any account-specific eligibility remain **not fully verified** here. Older translated/archived terms and press summaries were not substituted for the current contract. Check the current terms visible to the account before customer-data processing is enabled.

Meta's separate [Third Party Agent Terms](https://www.whatsapp.com/legal/third-party-agents-terms), updated **25 August 2026**, explicitly apply only to agents connected through its specified third-party platform. They are not blanket authorization for this Cloud API architecture.

## Pricing change that affects this pilot

The English [upcoming pricing page](https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing/non-template-messages/?locale=en_US), updated **28 September 2026**, says:

- From **1 October**, service replies and utility messages inside the service window become chargeable per delivered message.
- Businesses without a payment method by **30 September** risk service-message delivery stopping when those messages become chargeable.
- Service pricing varies by recipient market; eligible free-entry-point delivery remains an exception.
- The [main pricing page](https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing?locale=en_US) additionally announces a free monthly tier of **1,000 service messages per business phone number**. This was independently checked by the parent audit. Charging therefore does not mean every service reply incurs a fee.
- Third-party AI usage and WhatsApp delivery are separate cost components. Meta's own Business Agent token pricing is a different product.

Project implication: retain the subscription-only **model** budget constraint, but verify the existing WhatsApp billing method and applicable rate card before rollout. Count delivered outbound messages, category and market, not just 50–100 new conversations. Do not assume an active WhatsApp service window means zero cost after October begins. Exact account rates/taxes/provider fees were not verified, so no rupee forecast is asserted.

## Three meanings of “test on my WhatsApp”

| Setup | Meaning for CarbonCraft | Boundary |
|---|---|---|
| Founder as recipient; current business API sender | Founder chats with the existing business number from their normal WhatsApp account. Route only that exact recipient to the new agent. | Real sender/infrastructure: other recipients must remain excluded from the pilot route. Test orders/courier/payment actions need explicit simulated/test adapters. |
| Meta test business sender; founder as recipient | Use Meta's generated test number and its messaging account, then add founder as test recipient. | Separate sender/account IDs, credentials and webhook routing; cannot assume it has production templates, payment configuration or equivalent limits. |
| Founder personal number becomes API sender | Register/migrate that number as a business asset, or use a supported Business-app coexistence path if eligible. | Unnecessary for recipient testing. Do not deregister/migrate the personal number or promise unchanged app behavior. |

Official [Get Started](https://developers.facebook.com/documentation/business-messaging/whatsapp/get-started?locale=en_US), updated **16 June 2026**, instructs developers to choose the sender, add a recipient, receive the sample message and reply; that reply enables a freeform test within the service window. It distinguishes the temporary setup token from a durable system-user setup and includes webhook receipt/status testing. The [phone-number guide](https://developers.facebook.com/documentation/business-messaging/whatsapp/business-phone-numbers/phone-numbers/?locale=en_US), updated **21 May 2026**, confirms automatic test-number generation and owned-number registration requirements. The [platform overview](https://developers.facebook.com/documentation/business-messaging/whatsapp/overview/?locale=en_US) describes Business-app/API coexistence; that is not a universal consumer-app migration guarantee.

**Test-limit verification:** no numeric five-recipient cap appeared in the current official get-started or phone-number pages retrieved. Many unofficial tutorials state five, but this document does not certify that as the current limit. Check the actual app's allowed recipients, token expiry, message/template capabilities and test-resource billing before using it. Test-resource behavior is not evidence that production has identical limits or zero delivery cost.

## Proposed rollout controls

These are engineering proposals for this project, not extra Meta requirements:

1. Preserve webhook ingestion and delivery-status processing. Add a routing decision keyed by business sender, recipient and explicit pilot mode; do not point the whole business account at an untested separate bot.
2. For founder tests, use a recipient allowlist and identifiable test cases. Exercise Hinglish, image/voice handling, repeated messages, corrections, order lookup, official payment-link proposals, pickup questions, human requests and recovery after restart. Use fake/test commercial actions unless deliberately testing a real transaction under separate concrete authorization.
3. Enforce one conversation owner. The old qualification flow and the new agent must never both reply; cancel old queued work when a conversation transfers. Human takeover overrides pending agent output, and resumption must be explicit.
4. Before expanding to all incoming chats, validate latest sender/account status, token/scopes, webhook signature handling, template inventory, billing, provider limits and alert delivery. Fresh incoming queries, existing active chats and proactive follow-ups need separate routing/state decisions.
5. Keep immediate rollback per sender/conversation: stop new agent sends while preserving inbound messages, payment callbacks and human support. Retain accepted/delivered/failed/unknown distinctions and never blindly retry ambiguous sends.
6. A request for a human creates an assigned dashboard task with case summary, reason, deadline and next action. Lost/damaged cards, unusual production decisions and urgent promises need a real owner; an alert panel alone is not completed escalation.
7. Stale sales tasks must lose eligibility when a payment arrives, a customer opts out, a human takes over or the customer progresses. Do not reopen the old menu merely because a new deployment starts.

The founder's all-incoming target is compatible with this routing design; passing a personal-recipient test does not itself establish production readiness or change every existing customer's ownership.

## Retrieval record and remaining checks

The web research tool retrieved WhatsApp's current policy and Platform Terms directly. Several Meta developer pages returned HTTP 429/login through that tool. A normal unauthenticated public HTML request with an English locale subsequently retrieved the official developer pages cited above; their visible update dates are recorded. An initial French pricing response showed 25 August, while the English response showed the newer 28 September revision, so this document uses the English text.

Still account-dependent: current accepted Meta contract body; business sender/account eligibility; billing method and rates; approved template/category/status; test-recipient list and resource limits; applicable token access and webhook subscription; account quality/restrictions; and any coexistence eligibility if a sender change is ever requested. These checks do not require new customer messaging and should be completed with read-only account inspection during implementation preparation.
