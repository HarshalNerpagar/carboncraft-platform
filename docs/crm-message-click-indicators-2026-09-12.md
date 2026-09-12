# CRM message link indicators

Deployed to backend, queue worker and dashboard after the owner requested a visual
per-message button-open indicator. The existing five-minute tracked greeting flow
remains enabled. Order confirmation remains live v1.

Tracked greeting bubbles show a grey link icon and **No click recorded**, or a
green icon and **Link opened**. Hover exposes count and first/latest open times,
with a reminder that link opens are estimated and do not confirm video viewing.
Delivery/read ticks retain their separate meaning. Untracked legacy direct links,
catalogue cards without tracking, inbound links and unverified/quoted URLs show
no click badge. Historical direct-link clicks cannot be reconstructed.

The message-list API adds nullable `link_tracking` metadata using a single indexed
batch aggregate query over existing analytics events. Only signed greeting links
matching their generated run marker are associated. Known bots/prefetches do not
set the opened state. Preview messages can show their real preview clicks in the
conversation while aggregate customer reports still exclude them by default.

After accepted-send association or a recorded human-like click, a bounded
best-effort background broadcast emits `message_link_click` to that conversation's
subscribers. This is after the redirect response; no analytics/websocket write
blocks redirect headers. Fetching the conversation restores persisted state if a
websocket was missed. Frontend updates preserve max count and earliest/latest
timestamps under out-of-order events.

Validation: 13 backend tracking/indicator tests passed against the release image;
dashboard TypeScript/Vite production build passed. Playwright rendered the actual
MessageList component with synthetic records at desktop/mobile widths without
browser errors. Screenshots: `/tmp/cc-link-status-preview/desktop.png` and
`/tmp/cc-link-status-preview/mobile.png`. The live owner's earlier message
`f6b9e627-de86-47b2-90f1-7cd048fc987d` returned clicked/count 2, and live backend
event mapping was verified to that exact CRM message without creating a new
click or sending a new WhatsApp message. All three containers and API healthy.

Backend/worker images extend the previous live images with four changed modules:
message_link_tracking, greeting_click_tracking, admin conversations and websocket
events. Build context: `/tmp/carboncraft-message-click-indicators-20260912`.
Dashboard built from dashboard source. Release tags for all three services use
`:message-click-indicators-20260912`; prior tags use
`:before-message-click-indicators-20260912`.
