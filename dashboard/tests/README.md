# Inbox scroll regression coverage

Production builds require an explicit, valid HTTPS `VITE_API_URL`, for example
`VITE_API_URL=https://api-dashboard.carboncraft.in/admin VITE_ENVIRONMENT=production npm run build`.
Run `npm run test:build-config` to check missing/invalid production configuration,
dotenv/process-env precedence and the localhost development fixture. This test
loads the real Vite config without replacing `dist` or contacting the API.

Run `npm ci`, `npx playwright install chromium`, and `npm run test:inbox-scroll`.
The test starts a local Vite server and drives Chromium against the real inbox.
All API calls and WebSockets are mocked. No customer data, credentials, or real
messages are used. A localhost-only `INBOX_TEST_URL` can target a built-image preview.

Coverage includes pending/cached chat selection, chat error/retry, WebSocket list
refresh/error/retry, pagination, search changes, and mobile back navigation both
before and after a chat-detail request finishes.

## 2026-09-17 diagnosis and fix

The context combined list loading with selected-chat loading. On a first-time
chat selection the list removed its virtual rows and showed a 192px spinner.
In the reproduction, content height changed from 7640px to the viewport height
of 937px; the browser clamped scrollTop from 2500px to zero. Reinstating rows did
not restore that offset. Cached chats hid the bug, making it seem intermittent.
A selected-chat error also replaced the entire inbox layout with an error page.

The list and chat now own independent loading/error states. Existing list content
stays mounted through chat requests and background list refreshes. Errors and
retries render inside their own panel. Virtualizer item keys use conversation IDs.

Mobile deliberately unmounts the list while showing a chat. The old passive effect
restored DOM scroll after the virtualizer initialized at zero, racing the
virtualizer's state. The saved mobile offset now initializes the virtualizer itself.

Rollback checkpoint: `8feacb8` (before all edits for this fix).
Previous dashboard image: `carboncraft-dashboard:before-inbox-scroll-20260917`.
This release changes only the dashboard; no database migration is needed.

Validation: all six browser scenarios passed against both the development app
and the built production Docker image. TypeScript and the Vite production build
also passed. The browser reproduction retained scrollTop=2500 and content height
7640 throughout chat selection, rather than collapsing to scrollTop=0.

## Quoted images

Run `node tests/quoted-images.mjs`. It serves synthetic API/media responses on
localhost:5197 and the dashboard on localhost:5196. Unlike request interception,
this exercises real browser HTTP caching. External DNS is blocked and WebSockets
are synthetic. Checks include desktop/mobile previews, one preview download for
repeated references, full images loaded on demand and reused, earlier-message
navigation with bounded context requests, unavailable media, live replies, and
cancellation when switching conversations. Backend coverage lives in
`test_message_media.py` and `test_quoted_images_postgres.py`; the latter runs only
against the explicitly named isolated qualification runtime test database.

## Clipboard screenshots

Run `node tests/clipboard-image.mjs`. A local Vite server and synthetic API exercise
native Chromium clipboard-image paste, local preview, cancellation, captions,
failed-send retry, duplicate-send protection, plain text paste, validation, and
object-URL cleanup. All customer-facing requests are intercepted; nothing is sent
to WhatsApp. The app uses the user's paste event, not background clipboard reads.

## Sales & Support agent desk

Run `node tests/agent-desk.mjs`. This serves the dashboard locally and supplies
synthetic authenticated API data; all external requests and WebSockets are
blocked. Checks cover desktop/mobile rendering, hosted-payment readiness,
attention filtering, order deep links, lead reviews, task resolution, follow-up
cancellation, ownership controls, audit details, search, and disabled controls
when refreshed data is unavailable. Screenshots stay in the private pilot output
directory. No actual messages, orders, payment requests, or customer data are used.

## Document attachments

Run `node tests/document-messages.mjs`. It exercises actual desktop/mobile inbox
rendering with synthetic messages: catalogue attachment and caption, incoming
filename, missing/captionless/malformed files, read/failed status, quoted-original
navigation and opening via the authenticated message endpoint. It verifies that
scrolling does not prefetch documents and no customer messages are sent. Set
`DOCUMENT_TEST_URL=http://127.0.0.1:<port>` to test the built dashboard image.
Backend catalogue media checks: `tests/test_catalogue_message_media.py` (no live
DB or provider calls).
