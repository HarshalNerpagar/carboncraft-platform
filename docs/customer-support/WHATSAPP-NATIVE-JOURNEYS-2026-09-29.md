# WhatsApp-native customer journeys: verified capabilities and integration decisions

Research date: 29 September 2026. This is a source-backed proposal, not a deployed feature or proof of CarbonCraft account eligibility. No customer messages, Meta account mutations, payment requests, or provider configuration changes were made.

Read alongside [COMMERCIAL-RULES.md](COMMERCIAL-RULES.md), [PAYMENT-FLOW-2026-09-29.md](PAYMENT-FLOW-2026-09-29.md), and [OPERATING-SYSTEM.md](OPERATING-SYSTEM.md). Founder direction: start with the founder's own WhatsApp as the customer, preserve the existing Codex subscription for the pilot, and eventually replace the current automated qualification flow after validation.

## Conclusion

Most of the ordinary journey can stay in WhatsApp: advice, visual shortlists, service selection, reference uploads, address collection, pickup readiness, design approval, payment requests, and order updates. The courier, payment gateway, workshop, and business database still perform the underlying work. A WhatsApp button does not by itself book a pickup, prove payment, or authorize engraving.

Use natural conversation as the default and short native forms only where they prevent mistakes. The aim is not to rebuild today's long menu inside a more attractive form.

## Capability map

“Feasible” means supported by the cited platform interface, with our integration still required. “Conditional” adds account, country, client-version, template, or provider prerequisites. Design choices below are CarbonCraft proposals.

| Customer task | Assessment | Proposed experience and boundary |
|---|---|---|
| Choose a premade design and finish | Feasible | Send a relevant shortlist using catalog products, images, or a Flow; preserve exact design/finish identifiers. Catalog messages require an attached, correct catalog. Do not substitute a rendered mockup for an actual manufactured sample. |
| Select self-transfer/full service and optional ₹400 pickup | Feasible | Small Flow with selections and quote summary. The backend enforces current prices and the separate pickup fee; the form does not calculate arbitrary discounts. |
| Supply name, postal address, delivery instructions | Feasible | Native text inputs and selection components in a Flow. Validate submitted data and serviceability in our endpoint. Saved pickup and return addresses must remain separate records. |
| Pick pickup date or callback time | Feasible interface; conditional commitment | Calendar/selection controls can display backend availability. Only offer actual courier-supported dates. Persist “requested” until a booking result confirms it. |
| Upload custom reference/design files | Feasible | PhotoPicker or DocumentPicker, or ordinary chat attachments. Validate and scope uploads before model use. The customer's bank card credentials are not artwork-reference data. |
| Review and approve exact artwork revision | Feasible as an application design | Show front/back previews, item and revision identifiers, and approve/request-change controls. Persist the customer's explicit approval against that exact revision. A generic “yes” to an older picture must not approve a newer revision. |
| Receive packing instructions and pickup label | Feasible | Send instructions and a document after the courier label exists. The customer must still put the original card in an envelope and attach the label. Printing is a physical step. |
| Pay an accepted India quote | Conditional, supported merchant API | Existing native `order_details` path is the first candidate. Verify the linked payment configuration, current payload, amount matching, and exactly-once reconciliation before testing money movement. |
| Native checkout with shipping/coupons/inventory updates | Conditional beta | Checkout-button templates support an advanced checkout endpoint, but its dynamic features require India eligibility and Meta enablement. Not a prerequisite for the first pilot. |
| Turn a normal payment link into a rich payment bubble | Conditional restricted feature | Enhanced Payment Links requires WABA allowlisting. Ordinary links remain a fallback; do not promise enhanced rendering. |
| Workshop and delivery updates | Feasible | Send facts derived from staff confirmations/courier events. Internal alert tasks remain in the existing dashboard; creating one need not stop safe customer conversation. |
| Sensitive card personalization information | External secure surface when needed | Keep existing appropriately secured collection separate from ordinary chats, Flows, model prompts, and media previews. Never request PIN, CVV, OTP, or UPI PIN in conversation. Minimize any engraving data and validate the secure workflow independently. |
| Freeform visual editing, manufacturing, exact material/compatibility guarantees | External work/tooling required | WhatsApp presents previews and approvals; it is not the artwork engine, compatibility test, engraving machine, or workshop evidence source. |

Native form controls are documented in Meta's [Flow components reference](https://developers.facebook.com/documentation/business-messaging/whatsapp/flows/guides/components/). Catalog product sharing is separately documented in [Share products](https://developers.facebook.com/documentation/business-messaging/whatsapp/catalogs/share-products). Payment distinctions are detailed below.

## Flow building blocks that were verified

The current component reference includes text entry, dropdowns, radio/checkbox groups, opt-in controls, images, conditional display and navigation. CalendarPicker is documented from Flow JSON 6.1, ChipsSelector from 6.3, and ImageCarousel from 7.1. A carousel has one to three images; the reference limits it to two carousels per screen and three per Flow. Images use base64 data. There is a 50-component screen ceiling, far above the size we should design for customers. Dynamic actions can query the business endpoint and update choices. These are component-version capabilities, not evidence of a September 2026 release. [Meta component reference](https://developers.facebook.com/documentation/business-messaging/whatsapp/flows/guides/components/).

PhotoPicker and DocumentPicker are documented from version 4.0. Only one picker is allowed per screen, and the two cannot share a screen. Per-file maximum is 25 MiB. Endpoint exchange can accept up to 30 files; completion-message attachments are limited to ten files and 100 MiB combined. Picker values cannot be carried in a navigate payload and must be top-level values in data_exchange/complete payloads. Endpoint uploads require download, decryption and integrity verification; completion webhooks can return media IDs for the regular media path. These are different ingestion contracts. WhatsApp's temporary media storage is not our durable approved-artwork archive. [Meta media upload reference](https://developers.facebook.com/documentation/business-messaging/whatsapp/flows/guides/media_upload/).

For CarbonCraft, impose smaller application limits and accept only useful formats. Use separate screens for reference photographs and artwork documents. Capture the latest customer requirement in durable state; revalidate it if a price, design, or address changed while a form was open.

Meta's official example implements endpoint-driven appointment choices and final completion, and explicitly labels the sample as a prototype. Its webhook example handles `nfm_reply`. The official Flows collection supports draft sending, published sending, validation errors, health/status checks and Flow templates. Published assets become immutable; change them through a new version rather than modifying a live contract. Unsupported WhatsApp versions may not receive Flow messages, so retain a conversational fallback. [Official booking example](https://github.com/WhatsApp/WhatsApp-Flows-Tools/tree/main/examples/endpoint/nodejs/book-appointment), [official Flow webhook example](https://github.com/WhatsApp/WhatsApp-Flows-Tools/blob/main/examples/webhook/nodejs/flows-webhook/server.js), [official Flows API collection](https://github.com/WhatsApp/WhatsApp-Flows-Tools/blob/main/postman/v1/whatsapp-flows-api.postman_collection.json).

## Payments: three separate mechanisms

### 1. Native order-details/payment-gateway integration

Meta currently lists BillDesk, Razorpay, PayU and Zaakpay for the deep payment-gateway integration. A linked WABA payment configuration is required. The India API is INR-only. Every order-details message needs a unique reference, including subsequent requests for the same business order. For shipped physical goods, the documented payload requires a beneficiary shipping address in India. Catalog linkage is optional, with additional product/importer fields required when absent. A native payment request can follow ordinary chat; catalog browsing is not mandatory. The customer can use WhatsApp payment or another UPI app. Verify the provider-confirmed result, with payment lookup rather than trusting notifications alone. [Meta native gateway integration](https://developers.facebook.com/documentation/business-messaging/whatsapp/payments/payments-in/pg).

**Architecture correction to investigate before implementation:** the earlier proposed sequence “payment → address” cannot automatically be reused for a shipped-physical-goods native request. Collect/confirm the necessary shipping data before the native bill, or use a separately validated supported collection method. Do not label CarbonCraft's shipped product as digital goods to avoid fields. Audit existing deposit/balance payloads against this current contract.

Read-only account checks can list configurations and their status (`Active`, `Needs_Connecting`, `Needs_Testing`). Confirm the correct WABA, merchant account, configuration and accepted payment terms. Source code containing a configuration name is not evidence that it is active. [Meta onboarding APIs](https://developers.facebook.com/documentation/business-messaging/whatsapp/payments/payments-in/onboarding-apis).

### 2. Checkout-button templates and richer native checkout

Checkout-button templates are marketing templates. They can show a product with a checkout button; carousel templates can show up to ten products. The customer can select/add shipping information. Dynamic coupons, pricing, inventory and serviceability use an encrypted checkout endpoint, currently documented as beta for India businesses and India-country-code customers. Enabling that endpoint requires Meta support and an associated payment-gateway configuration; it must be linked to the checkout-template integration as directed. [Meta checkout-button templates](https://developers.facebook.com/documentation/business-messaging/whatsapp/payments/payments-in/checkout-button-templates).

Treat this as a later improvement if the account is eligible. A normal address Flow plus quote-bound native payment is a simpler initial path. Do not call a checkout promotion a utility message simply because a customer once showed interest.

### 3. Enhanced Payment Links

This feature is explicitly not publicly available in the current documentation. It needs WABA allowlisting and supports Razorpay, PayU and Cashfree. A compliant template has no header and exactly one dynamic URL button. Direct active production payment links are required; sandbox links and merchant-wrapped redirect URLs will not render the enhanced experience. UPI can switch to another app; other methods can use an in-app browser. Payment-gateway callbacks/reconciliation remain the source of payment truth. Every Pay Now tap can create an intent, so expired intents can inflate failure metrics. [Meta Enhanced Payment Links](https://developers.facebook.com/documentation/business-messaging/whatsapp/payments/payments-in/enhanced-payment-links).

This is useful to evaluate but cannot be assumed for our founder test. Begin with simulated payment events and existing integration correctness; a later real transaction test must be deliberately identified as real, not silently substituted for a sandbox render test.

## Recent announcements: useful context, different products

- **18 September 2025:** Meta announced easier QR sharing/payments in the WhatsApp Business app. That app feature is different from our Cloud API order integration. [Announcement](https://about.fb.com/news/2025/09/bringing-new-tools-to-help-businesses-boost-engagement-customer-support-and-discoverability/).
- **29 April 2026:** prepaid mobile recharges and a ₹ entry point expanded consumer payment discovery. This does not create a general CarbonCraft checkout endpoint. [Announcement](https://about.fb.com/news/2026/04/bringing-prepaid-mobile-recharges-to-whatsapp-users-in-india/).
- **September 2026:** Meta announced consumer bill payments through Bharat Connect. This is not evidence that a bespoke card-engraving merchant can join that biller experience or that its native merchant APIs are universally enabled. [Announcement](https://about.fb.com/news/2026/09/launching-bill-payments-in-india-helping-people-to-pay-everyday-household-bills-directly-on-whatsapp/).

No exact release date is asserted here for Enhanced Payment Links or the latest component set: the current documentation confirms capability/restrictions, not a dated rollout to CarbonCraft.

## Founder-only test and account checks

1. Create an explicit recipient allowlist for the founder test. Keep all other customers on their existing owner/flow during the pilot. Draft Flow messages support testing before publishing.
2. Verify WABA/number and Flow permissions, endpoint encryption keys, validation and health, supported phone clients, catalog ownership and template eligibility. Do not reconfigure a working production WABA as an exploratory step.
3. Verify the active payment configuration and current supported payload using read-only inspection first. Keep a capability matrix for native order details, checkout-endpoint beta and Enhanced Payment Links: unknown is not enabled.
4. Build the short journey: relevant design shortlist → service/quote → address where required → payment simulation → pickup readiness → exact design approval → workshop updates. Keep brand, customer, order/item and revision binding throughout.
5. Test typing instead of buttons, Hinglish, back navigation, expired forms, changed quote/address, repeated submissions, stale approvals, duplicate/out-of-order receipts, network interruptions and human takeover. Form completion is never enough to mark payment or physical work complete.
6. After the controlled test passes, roll out by an explicit conversation-owner flag. Cancel obsolete legacy automated outbox work for conversations assigned to the new agent; never allow both flows to answer the same incoming message. Global retirement follows successful cutover and rollback validation, not the first working demo.

## Source verification method and remaining limits

Meta developer pages initially returned errors in the web reader. Their current content was retrieved directly over HTTPS using Python: documented `.md` endpoints exposed English content for payment pages, and embedded JSON article content exposed Flow references. The component response used Meta's French localization; the technical fields/version limits above were read from that primary response. Official Meta newsroom pages and the official WhatsApp GitHub/Postman assets supplied independent context. Third-party articles were discovery leads only and are not evidence for the claims above.

Account eligibility, actual client rendering, courier serviceability, current merchant configuration and end-to-end payment behavior have not been checked in this research task. These are pilot acceptance checks, not reasons to replace the WhatsApp-first design with an assumed universal web checkout.
