# Meta releases relevant to the CarbonCraft WhatsApp pilot

Research checked 29 September 2026. This is public-source research and proposed implementation guidance, not a live account capability test or an enabled feature. No messages, account settings, payments, or services were changed. Read [COMMERCIAL-RULES.md](COMMERCIAL-RULES.md) for founder-approved business policy.

## Outcome

WhatsApp can carry substantially more of the journey: conversation, visual selection, structured forms, payment requests, documents, status updates, and eligible voice calls. Features still require our order/payment/workshop systems behind them. Neither a new Meta feature nor an MCP server replaces reliable event processing, payment reconciliation, and human ownership controls.

The most immediate discoveries are the 1 October billing change, new account/identity semantics, and a useful but development-only Meta MCP. There is no reason to make advanced calling or account migration a dependency of the founder's first text/image pilot.

## Changes that affect launch readiness

### Service-message billing changes on 1 October

Meta's official upcoming-pricing page, updated 28 September, says service messages and utility messages within the 24-hour customer-service window become chargeable from 1 October 2026. Service messages include human replies and third-party AI replies. It explicitly tells directly integrated businesses and Solution Providers to have a Messaging-account payment method by 30 September to avoid service-message interruption. This is separate from our Codex model subscription. [Upcoming pricing updates](https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing/non-template-messages?locale=en_US).

The main pricing page additionally specifies a **monthly free tier of 1,000 service messages per business phone number**. Eligible Click-to-WhatsApp ad conversations can have a free-entry-point window lasting **up to seven days**, updated 28 September. Opening this requires an eligible mobile ad entry and a response inside the customer-service window. The 24-hour customer-service permission window itself remains unchanged. Do not assume every ad lead receives a guaranteed seven days, or that a pricing exemption permits unrestricted free-form follow-up. [Pricing, upcoming rates and free entry points](https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing?locale=en_US).

**Proposal:** record delivered-message category, free-tier/free-entry-point status, channel cost and billing failures alongside model usage. Confirm the actual account's billing readiness before the founder test crosses 1 October. Calculate an INR budget from the applicable published rate card and real delivered volume; this research does not establish CarbonCraft's current balance or exact monthly bill. Keep replies natural and concise, avoiding fragmented multi-message output that adds little customer value.

### Business-scoped identity is no longer optional engineering work

The official identity page, updated 15 September 2026, says BSUID support is required for directly integrated businesses, partners and Click-to-WhatsApp advertisers. BSUIDs began appearing in April; messaging to them is supported from July, while usernames roll out gradually during 2026. Phone-number fields can be absent. IDs are scoped to a business portfolio, and number changes can regenerate them. The request-contact-information button provides an explicit way to obtain a customer's phone number when needed. [Business-scoped user IDs](https://developers.facebook.com/documentation/business-messaging/whatsapp/business-scoped-user-ids?locale=en_US).

**Proposal:** webhook ingress and outbound addressing must support phone and BSUID identities, scoped to the correct business. Store historical mappings and apply verified identity-change events. Do not merge customers by display name or username. Ask for a contact phone only when fulfilment needs it. Test absent `from`/`wa_id`, status events without a phone, and changed-identity events before a broad cutover; otherwise customers could disappear from the inbox before Codex sees them.

### The account model and conversation routing are changing now

The official changelog documents staged account-model rollout beginning 23 September and completing by mid-October; existing IDs, endpoints and tokens continue working. It adds Conversation Routing documentation on 23 September, including ownership, standby observation and transfers between partners sharing an account. A 25 September update adds request IDs to thread-control responses. [WhatsApp changelog](https://developers.facebook.com/documentation/business-messaging/whatsapp/changelog?locale=en_US).

**Proposal:** inspect our actual account state and ownership before introducing another provider or Meta agent. Keep the pilot's local single-writer lock regardless of Meta routing. Do not turn on a second conversational agent, replace tokens, migrate numbers or re-onboard the working business number merely because documentation now shows different account names. Provider ownership and our human/Codex ownership are separate controls.

### Graph API versions need a controlled update

Meta's official version table lists v26.0 released 29 July 2026, v21.0 expiring 21 January 2027, and v18.0 expired 26 January 2026. Graph and Marketing API expiration tables differ. [Graph API versions](https://developers.facebook.com/docs/graph-api/changelog/versions?locale=en_US).

The parent source audit found v18.0 hardcoded in `backend/app/integrations/whatsapp_client.py`, while payment/config paths use v21.0. This is a maintainability and compatibility concern; it is **not evidence that live sends currently fail**. Centralize the version setting and prove text, media, interactive, payment, webhook and error behavior on the selected supported version. Do not blindly replace all version strings in production.

## Useful customer capabilities and their limits

| Capability | Verified state | CarbonCraft opportunity and limitation |
|---|---|---|
| Structured in-chat interactions | Meta's official Flows API describes product browsing, bookings and feedback as supported use cases. | Service/design selection, address collection, pickup readiness and approval forms. Backend validation and completion events remain necessary. See the separate commerce/Flows research for detailed components and payment eligibility. |
| Native voice-note presentation | Current Audio Messages reference, updated 2 July 2026, supports `audio.voice=true` with Ogg/Opus. It documents a played receipt starting 17 March 2026. | Send approved spoken explanations when useful, and track whether a note was played. Customer-side transcript display depends on app settings; it does not prove we receive inbound voice-note transcripts. |
| Voice Calling API | Documented production feature with prerequisites and geographic rules. | Human callback escalation in the same WhatsApp thread; optional later AI voice integration. Separate call infrastructure is required. |
| Call transcription and recording | Guides added 30 June; both pages updated 31 August with a known truncation issue after customer network changes. | Recover human-call context into a reviewed customer summary. This covers Calling API calls, not arbitrary voice notes or historical phone calls. |
| API video calls and screen sharing | The current Calling overview still marks these as planned/in development. | Do not promise an API-powered live design video consultation yet. Consumer WhatsApp Web video-call announcements do not establish Cloud API availability. |

Sources: [Meta's official API collections](https://www.postman.com/meta/whatsapp-business-platform/overview), [Audio messages](https://developers.facebook.com/documentation/business-messaging/whatsapp/messages/audio-messages?locale=en_US), [Calling overview](https://developers.facebook.com/documentation/business-messaging/whatsapp/calling?locale=en_US), [Call transcription](https://developers.facebook.com/documentation/business-messaging/whatsapp/calling/call-transcription/?locale=en_US), [Call recording](https://developers.facebook.com/documentation/business-messaging/whatsapp/calling/call-recording/?locale=en_US).

The Calling overview currently requires Cloud API setup, permissions/subscriptions, enabled calling and a daily messaging tier of at least 2,000 unique recipients for production. India's country code is not in its business-initiated calling exclusion list. This is eligibility, not proof our number is enabled. Test numbers have relaxed limits; the separate sandbox-account option is restricted to Tech Partners. Production outbound calling must follow the dedicated permission rules. Do not confuse an eligibility tier of 2,000 with a requirement to actually message 2,000 customers daily. [Calling prerequisites and availability](https://developers.facebook.com/documentation/business-messaging/whatsapp/calling?locale=en_US).

Call transcription is opt-in per call, includes a spoken announcement, and produces a post-call JSON artifact. Hindi and English are among documented languages; mixed Hinglish quality needs evaluation. Recording and transcription are independently enabled. Media availability is time-limited, and the documented network-change issue means an incomplete artifact must not be treated as a complete conversation. This can improve the operations desk later, but it does not provide real-time conversational speech recognition for the Codex pilot by itself. [Transcription behavior](https://developers.facebook.com/documentation/business-messaging/whatsapp/calling/call-transcription/?locale=en_US).

## The September Meta MCP release

Meta announced **WhatsApp Business Tools MCP** on 15 September 2026. It helps an authenticated developer manage accounts, numbers, templates, webhook configuration, prerequisites and test messages from tools including Codex. Rollout is gradual. Meta explicitly limits this release to development and testing workflows; it is not intended for production sending at scale. [Official announcement](https://developers.facebook.com/blog/post/2026/09/15/whatsapp-business-messaging-mcp-ai-agent?locale=en_US).

**Proposal:** investigate its availability as a setup/debugging aid if our existing tools cannot perform a needed task. The customer agent should still use narrowly scoped CarbonCraft business tools and the existing Cloud API integration. Do not give a customer conversation an account-administration MCP session or the ability to create templates, change webhooks or register numbers.

## Founder-number pilot implications

1. Confirm account billing readiness, identity handling and a supported version strategy. Retain the current production webhook.
2. Route only the explicitly confirmed founder identity to the new agent. Suppress the old qualification flow for that identity, while preserving live customer behavior elsewhere.
3. Exercise text, photos, design shortlists, quote confirmation, payment states, address/pickup, staff tasks and human takeover. Use test records and simulated irreversible actions first; test payment/courier contracts deliberately.
4. Add in-chat forms and eligible native payment surfaces only after account/client testing. Maintain a helpful conversational or hosted fallback when an interface is unsupported.
5. Compare real founder-device behavior with intended outcomes before broader rollout. Calling, account migration and MCP installation are not prerequisites for a useful first pilot.

These steps are a proposal to the parent implementation plan, not actions taken by this research agent.

## Verification method and remaining uncertainty

All factual platform claims above rely on Meta/WhatsApp primary sources. Search results from vendors were used only to discover original source URLs, not as evidence of feature availability. Some developer pages failed in the web reader; their public English HTML was successfully retrieved directly using `?locale=en_US` and read as text. This mattered: unqualified URLs sometimes returned older localized revisions, while English pricing was updated 28 September. The dated claims here use the English revisions.

Unverified: our account's feature flags, available templates, current billing balance/payment method, permissions, negotiated rates, calling tier, device compatibility, migration state, and actual Graph response behavior. Documentation can change during this active rollout; recheck the linked pages before implementation or quoting operational guarantees. No current client should lose service merely to enable a newly documented feature.
