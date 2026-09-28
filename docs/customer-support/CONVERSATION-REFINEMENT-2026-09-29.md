# Clearer WhatsApp sales conversations

Founder direction, 29 September 2026: use the order-guide thumbnail with its link; say “your customised design”; write simple English/Hinglish, short lines and useful spacing; use occasional relevant emojis; introduce a named assistant honestly; collect the advance before asking for delivery details. Conversational buttons remain disabled.

## Evidence and limits

Reviewed the latest founder pilot conversation and six additional paid customer journeys in the private audit dataset. The sample includes repeat customers and balance payments, so it is not six independently measured new-lead conversions. Useful patterns: answer the actual question, show the relevant design, state the advance clearly and make the next payment step easy. Some paid journeys also contain delayed design replies, promises not fulfilled and unofficial discount explanations. Those are negative examples, not approved sales practices.

The latest pilot repeatedly explained design categories after the customer selected self-transfer, called a discount a “Classic concession”, and called the customer's photo “bespoke artwork”. It also demanded address details before the advance. A failed turn took about 11 seconds and was classified `invalid_proposal`; it was not a timeout. The rejected content was not retained, so the precise invalid field in that historical reply cannot be reconstructed. Future failures retain only validation field/type metadata, never rejected content.

Research: [Nielsen Norman Group's concise/scannable/objective writing study](https://www.nngroup.com/articles/concise-scannable-and-objective-how-to-write-for-the-web/) supports reducing unnecessary text and making information easy to scan. This is general web-usability evidence, not a WhatsApp conversion experiment. We have no evidence that adding emojis alone improves conversion. Use them to mark useful information, not as decoration on every message.

## Runtime writing rules

- First introduction (founder correction): “Hi 👋 I'm Mira from CarbonCraft. How can I help you?” If the customer already asked a question, answer it instead of asking how to help. Use a short Namaste introduction in Hinglish. Introduce once; do not add “virtual assistant” to the greeting. Never pretend to be human; answer honestly that Mira is AI if asked.
- Professional, simple English or Roman-script Hinglish matching the customer. No bhai, bro or yaar; sir/ma'am when known or preferred, otherwise aap/you.
- Usually one to four short lines with blank lines between ideas. Most replies below 55 words; one-line answers remain one line.
- Single-star WhatsApp emphasis for a price or short label. Zero to two relevant emojis, placed where they help scanning.
- Use “your customised design”, “your photo”, “ready-made designs”, “discount” and “pay now”. Avoid bespoke, artwork, concession, feasibility and gateway in customer replies.
- Retain the customer's choices. Do not repeat self-transfer/full-service explanations, introduce TapNpay or list COD options when unrelated to the question.
- Answer first. At most one useful next step. Do not end every answer with a question or require a video before sharing prices.
- Mention designer review once for uploaded customer photos. Do not claim the assistant has inspected an image or that the design is approved.
- Founder-authorized senior escalation: when the answer requires unknown facts or staff authority, say “Let me get this checked by our senior team.” Record the unresolved question and needed decision as one review task and flag the chat for staff attention; do not guess, promise a deadline or imply a senior has joined. Continue answering known questions while review is pending. An explicit request to speak to a person, or an issue requiring human control, uses the existing handoff and pauses autonomous replies. Do not duplicate an existing open review.
- Use the real order-guide thumbnail with caption/link; the approved DIY video remains native WhatsApp video. Do not repeatedly resend resources unless requested.

Example after a known custom self-transfer choice and approved ₹500 discount:

> *Your customised design: ₹3,499*
>
> 💳 Pay ₹1,000 to start.
> Balance ₹2,499 when your card is ready, before shipping.

These numbers illustrate the calculator's current Classic custom self-transfer quote, not a new pricing rule. No proactive discount.

## Advance before address

The founder pilot's new orders use an official hosted Razorpay link delivered in WhatsApp. [Razorpay's standard-link API](https://razorpay.com/docs/api/payments/payment-links/create-standard/) permits creating that link without a postal address. The hosted checkout can open outside the chat; do not claim this is the native Meta payment card without address fields.

The gateway binds confirmation to the immediately preceding sent payment summary. “Yes”, “Confirm order” and “send link” can accept it; a free-standing yes cannot create a payment. A changed or stale quote requires a fresh summary. The provider link is created only after a durable attempt is recorded. No provider SMS/email/reminders, automatic retry after uncertainty, or second charge for an existing pilot request.

The signed receipt must match fetched provider payment/link identities, amount, currency, order reference and purpose. Credit the advance exactly once; preserve the staff fulfilment hold. A short verified-payment acknowledgement asks for delivery details through the scoped outbox, once; human ownership, STOP or a closed customer window suppress the send. Delivery details are saved against that verified order after payment. The existing native request is preserved and prevents a replacement charge; deploying this change does not cancel or duplicate it.

## Verification and deployment

Six no-send Luna cases covered introduction, own-photo design, final price, discount in Hinglish, payment before address, and a verified payment awaiting delivery details. All were revalidated and rendered through the real gateway policy; replies were 9–28 words with no prohibited sales jargon. Replays exposed redundant currency prefixes and double-star Markdown; the renderer now normalizes those around trusted calculated values. This small sample does not establish production conversion quality.

Automated checks, deployment status and remaining mobile acceptance are recorded in SESSION-STATE.md. The next founder conversation is the live visual/quality check; this change must not be described as tested with a newly collected real payment unless that actually happens.
