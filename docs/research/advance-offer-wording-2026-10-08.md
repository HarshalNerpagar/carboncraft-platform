# Booking advance wording and visitor experiment

Founder authorised implementation on 8 October 2026 after the lower-advance research. Required website checkpoint completed before code edits: **bfeddd3946e3d888511d29e98f3e226014e7b8d7**. Checkpoint includes the then-current website catalogue; unrelated Caddy changes are preserved separately.

## Copy decision

Use **“Book this design with ₹500”** on the product page and **“Make it yours. Start with ₹500”** in the homepage offer panel. Control visitors receive identical phrasing with ₹1,000. The homepage still identifies the product and displays “Classic cards from ₹2,999 total. Balance before dispatch.” Product pages show the selected advance, exact remaining balance and full total together. Checkout names the amount being paid and the payment plan. Refund language is limited to **until engraving starts**, correcting the homepage's broader “if you change your mind” sentence.

“Confirm your card only” does not explain the payment or what is being confirmed. “Get your metal card for ₹500” incorrectly implies the full product price. “₹500 investment / high returns” could suggest financial returns; the product's value is its craft, design and physical finish. “Token” is familiar in some Indian buying contexts but is less explicit than booking amount. These are reasoned language choices, not claims that Indian customers have already preferred them in a measured study.

[NN/G's label research](https://www.nngroup.com/articles/better-link-labels/) supports specific, sincere, concise wording that describes the next destination/action. [Baymard's payment research](https://baymard.com/blog/payment-ux) supports visible total costs and accurate payment expectations near the action. [Razorpay's own advance-payment examples](https://razorpay.com/payments-links-onboard/) establish that advance/partial booking terminology is normal payment language, not evidence of conversion lift. The earlier [psychological and economic research](/opt/carboncraft-ads/docs/research/2026-10-08/ADVANCE_500_EXPERIMENT.md) remains the hypothesis rationale, with its limits.

## Experiment contract

- Same common copy/layout across both groups; only the advance amount differs for eligible Classic catalogue online-balance orders. Copy/layout versus the former website is a shared change, whose effect this test cannot independently identify.
- Random 50/50 allocation at the first document, kept in a signed browser quote/cookie for up to60days. UAE gets independent prices and never counts as domestic exposure. Measurement begins at an eligible home/catalogue/product/landing offer exposure, not merely cookie assignment. No customer fields added.
- Custom uploads, COD, TapNpay, existing order balances and existing paid carts preserve their original amounts. Optional full-service pickup remains₹400 paid upfront: a treatment Classic full-service booking with pickup charges₹900 now.
- Server signature, brand/market, service, full total and exact advance are checked before a₹500 gateway order can be minted. Unsigned₹500 requests remain invalid. Cart/quote stays in durable checkout intent so webhook and browser finalizers agree even if the cookie changes later. Captured amount must equal that order's agreed advance; balance never becomes a second acquired order.
- Quote labels on events are stamped by the website server. Random visitor identifiers and signed quote stay first-party; no token or experiment visitor identifier goes to Meta/GA. These observations cannot establish unseen ad exposures or a full cross-device identity.
- Ads remain the already-authorised P08₹3,000/day. No campaign rebuild, new budget, end date, cap, automatic stop or scheduler follows from this website experiment. A14-full-day review is manual and directional at low volume, with normal late-payment follow-up; no automatic winner.
- Primary early comparison: distinct exposed browsers with a verified qualifying first payment / distinct exposed browsers, same maturity. Aggregate read-only reporter uses canonical growth payment proof plus exact durable quote/provider links. Missing exposure is shown separately. Exact Meta cost per browser arm is unavailable and must not be invented.

## Release and validation

Live launch and founder-confirmed50/50 are recorded in [execution](../implementation/advance-offer-experiment-2026-10-08.md). After founder feedback, the white price panel was removed and the native open hero restored in both groups, without resetting assignment/history. Validate production configuration, actual immutable website image and live Pixel/checkout behaviour; isolated mocks never claim Meta ingestion or real payments. Backend candidate must preserve current Mira and journey/schema behaviour. Restore previous immutable website image if release verification fails; no ad pause is authorised by a release failure.
