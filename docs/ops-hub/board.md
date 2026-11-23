# Ops Hub, Stage 2 board: handoff (2026-11-24)

- **Branch:** `ops/board-20261123`, from `ops/core-20261123` (merged up to `d6f269b`).
- **Worktree:** `/opt/carboncraft-worktrees/ops-board`.
- **Contract:** ARCHITECTURE §6 and INTERFACES.md. No core file was changed.

## What was built
The Ops Board is a Telegram Mini App that also works as a plain web page. It lives at `https://dashboard.carboncraft.in/ops`.

| File | What |
|---|---|
| `backend/app/api/ops.py` | Router `/api/v1/ops/*`. Auth, reads, engine-only writes, photos, files, triage. Every error is `{code, message}` |
| `backend/app/api/__init__.py` | +3 lines (append-only): `include_router(ops_router)` |
| `backend/app/services/ops/board.py` | Plugin (`register()` adds `/board`). It holds the initData HMAC check, the ops JWT, the one-time login link, read models (list items, order detail, summary, triage, scan resolve), photo storage and signed file URLs |
| `dashboard/src/ops/**` | The board: its own shell, theme, API client and Telegram wrapper. Screens: Today, Board, Order sheet, Search, Scan, Capture photo, Triage, You |
| `dashboard/src/main.tsx` | +4 lines. A full page load of `/ops/*` goes straight to the lazy ops shell (like `/pay/`), so there are no admin providers, no WebSocket and no 1.1 MB admin chunk |
| `dashboard/src/App.tsx` | +6 lines. A lazy `/ops/*` route outside the admin guard, used for in-app navigation |
| `backend/tests/test_ops_board_pure.py`, `test_ops_board_api.py` | 44 tests |

### API (`/api/v1/ops`)
| Method and path | Notes |
|---|---|
| `POST /auth/telegram {init_data}` | HMAC-SHA256 with key `HMAC("WebAppData", TELEGRAM_OPS_BOT_TOKEN)`, constant-time compare, `auth_date` ≤ 24 h (and not > 5 min in the future), duplicate keys rejected. Maps `user.id` to active `ops_staff`. Returns `{token, expires_at, staff, start_param}`. The Ed25519 `signature` path is not implemented (we hold the token); `signature` is still part of the check string, as Telegram specifies |
| `POST /auth/link {token}` | One-time link: 10 minutes, single use. Stored as an `ops_actions` row with `kind='board_login'` and `status='confirmed'` → `'executed'` on use; only the SHA-256 of the secret is stored. It is never `pending`, so it never shows up as a proposal. No migration |
| Admin dashboard JWT | Cookie `carboncraft_token` or Bearer. Mapped with `staff.get_by_agent_id`. An admin without a mapping is a read-only **viewer** |
| `GET /me`, `/summary`, `/orders?stage=&q=&mine=`, `/orders/{n}`, `/resolve?text=` | Read models. `/orders/{n}` returns facts, state, the transitions this person may tap (labels, styles, `to_stage` preview, input `fields`), the timeline, files, the undo window and `can.*` |
| `GET /orders/{n}/card-details` | Needs permission `card_details`. Reuses `app.core.crypto.decrypt_field` with the same fields as the admin endpoint. Records an ops event `card_details_viewed` (no card data in the payload) and sends `Cache-Control: no-store` |
| `GET /files/{id}` | Streams `ops_files`. Auth is a Bearer/cookie, or the HMAC-signed `exp`/`sig` in the URLs the API hands out (valid 1–2 h, so `<img>` works). `?size=thumb` serves a 480 px JPEG |
| `POST /orders/{n}/transition {transition, params, expected_version, note}` | Calls `engine.apply(..., source="board", overrides=role_overrides)`. Params are whitelisted (reason, awb, courier, cod_amount, photo_file_id). Refusals map to HTTP status: stale/wrong_stage → 409 (with the fresh `order`), forbidden → 403, guard/missing_param → 422 |
| `POST /orders/{n}/undo {event_id}` | `engine.undo(source="board")`. The event must belong to that order |
| `POST /orders/{n}/note {text}` | Permission `note`, then `engine.record(kind="note")` |
| `POST /orders/{n}/photo` (multipart: file, kind, mark_made, expected_version) | Permission `photo`, ≤ 12 MB. The type is checked by magic bytes (JPEG, PNG, WebP or HEIC) and the client's claimed type is ignored. Storage uses the existing `FileService.upload_file`: `uploads/order_attachments/images/<uuid>`, plus an `order_attachments` row, so admins see the photo too. Then an `ops_files` row (dedupe on sha256 + order) and `engine.record(kind="photo")`. With `mark_made`, it then runs `engine.apply("made", params={"photo_file_id"})` |
| `GET /triage`, `POST /triage/adopt [{order_number, stage}]`, `POST /triage/dismiss {order_numbers}` | Permission `setup` (founder). A candidate is not hub-live, not closed or delivered, created within 60 days of the cutover date, and either paid or awaiting verification; shipped orders count only if shipped within 21 days. It comes with `stages.infer_stage` and a reason. Adopt calls `engine.adopt(source="board")` per order; one failure doesn't sink the batch. The dismiss list is kept in `ops_config['board'].triage_dismissed` |

The ops JWT is HS256 with a key **derived** from `SECRET_KEY` (an HMAC with a fixed label), `aud="ops-board"` and `scope="ops"`, and lasts 12 h. Tests prove that admin `verify_token` rejects it and that admin tokens are rejected as ops tokens. The staff row is re-read on every request, so deactivating someone cuts their access at once.

### `/board` command and links (in `services/ops/board.py`)
- `registry.on_command("board", scopes=("private","group"), ephemeral=True)`:
  - in a DM: a `web_app` button to `board_url()`;
  - in the group (ephemeral): a `url` button with a fresh one-time browser link, `…/ops/login#t=<id>.<secret>`. The token sits in the fragment, so it never reaches logs. If `ops_config.board.app_short_name` is set, a direct Mini App link `t.me/<bot>/<app>?startapp=home` is added above it.
- For flows:
  - `board_url(order_number=None) -> str` is the web URL (`…/ops/o/CC-…`);
  - `await open_link(db, order_number=None) -> str` returns the `t.me` direct link when the app short name is configured (it works in groups), otherwise the web URL;
  - `start_param(order_number)` returns `o_CC-2611-0042`. The board opens that order on launch.

### Frontend
- **Telegram:**
  - `telegram-web-app.js` loads only when launch params are present;
  - on launch it calls `ready()`, `expand()` and `disableVerticalSwipes()`;
  - `themeParams` drive the neutral CSS variables (live on `themeChanged`), and the header, background and bottom-bar colours follow them;
  - viewport and safe-area insets are applied;
  - `BackButton` navigates back, and `MainButton` is the primary transition of the open order (with a progress state);
  - HapticFeedback fires on tap, select, success and error;
  - `showScanQrPopup` scans, and `showConfirm` confirms danger actions and the card reveal;
  - an expired token is renewed silently from `initData`.
- **Browser:**
  - the same UI, with its own light and dark themes (`prefers-color-scheme`);
  - Scan uses `BarcodeDetector` (live camera, or a photo of the code) and falls back to typing;
  - sign-in uses the login link or the admin cookie.
- **Design:**
  - **Look:** brushed aluminium in light mode and anodised graphite in dark, with a brass accent. Chakra Petch (machined, card-number feel) is used for codes, counts and headings, and Geist for the UI, with tabular numerals for money. Each phase of the journey has a hue (money amber, prep violet, make blue, ship teal, done green, hold slate, issue rose). Tiles carry a phase-coloured "card edge".
  - **Today:** a stage rail.
  - **Board:** a swipeable stage pager on phones, with sticky tabs and counts; a kanban at ≥ 1024 px.
  - **Order sheet:** a bottom sheet you can drag down to close on phones, a side panel on desktop.
  - **Card details:** revealed as a rendered metal card that hides itself after 45 s.
  - **Behaviour:** optimistic moves roll back and show an error toast. The Undo snackbar has a countdown, and an Undo bar stays in the sheet for the rest of the window. Loading shows skeletons, empty screens say what to do next, tap targets are at least 44 px, focus states are visible, and reduced motion is respected.
  - **Uploads:** photos are shrunk to ≤ 2048 px JPEG before upload, with a progress bar.

## Flags and defaults
- **The board gate:** the founder role always gets in (that is what triage before cutover needs). Everyone else gets `403 board_off` until `ops_config.hub.flags.board = true`. The flag is new and defaults to off.
- `ops_config['board']` is a new key owned by the board: `{app_short_name: null, triage_dismissed: {}}`. A missing row means defaults.
- **Env:**
  - `TELEGRAM_OPS_BOT_TOKEN` is needed for Telegram sign-in (the gateway wires it). Without it, `/auth/telegram` returns 503 `not_configured`.
  - Optional `OPS_BOARD_URL` (default `https://dashboard.carboncraft.in/ops`).

## Tests and results
| Run | Result |
|---|---|
| `scripts/test.sh tests/test_ops_board_pure.py tests/test_ops_board_api.py` | **44 passed, 0 failed** |
| `scripts/test.sh --root … --changed` (base dfeb668, 140 files selected) | **3767 passed, 0 failed, 0 skipped**, "no new failures" |
| `npm run build` (tsc strict + vite, `VITE_ENVIRONMENT=production`) | passes; ops chunk 65 KB + 18 KB CSS; the admin chunk did not grow; `dist/` is not committed |
| `npx eslint src/ops` | clean |

What the API tests cover:
- initData: valid, expired, future-dated, tampered, wrong bot, malformed, duplicate keys, no user, not configured;
- the link token: single use, expiry, wrong secret;
- admin JWT mapping, and the unmapped-viewer case being read-only;
- the board gate, and a deactivated staff member being cut off;
- permissions on every write: transition, undo of someone else's tap, undo of another order's event, note, photo, card details, triage list, adopt and dismiss;
- `engine.apply` being called with `source="board"`, plus stale → 409 with the fresh order, then undo;
- card details: the permission and the `card_details_viewed` event, with no card data in the payload;
- photos: bad type (415), too large (413), bad kind, stored, thumbnail, dedupe, mark-made, and signed versus unsigned file access;
- triage: the filter, the count, dismiss, and adopt with results per order;
- `/board`: the DM `web_app` button, the group one-time link, the direct link once configured, and an unknown person.

**Visual check** (Playwright and Chromium against `vite preview`, with the API fully mocked and every non-local request aborted):
- covered: Today, Board, Order sheet (two scroll positions), card reveal, Search, Triage and Photo at 390 px, light and dark; the desktop kanban and side panel at 1440 px;
- results: no horizontal overflow at 360 px and no page errors.

## Deploy steps (orchestrator)
1. Merge. No migration (it reuses `ops_actions` and `ops_config`).
2. **Backend:** the normal release image. `check-release-schema.py` and `check-release-checkout.py` run against the image. Restart the API (the router and the plugin). No worker change.
3. **Dashboard:** `scripts/release-dashboard.sh ops-board`, run from `/opt/carboncraft` after the merge. It builds with the running API URL and does an overlay cutover with rollback.
4. **Telegram, for the founder:**
   1. In @BotFather, open `/mybots` → @mira_carboncraft_bot → **Bot Settings → Configure Mini App → Enable Mini App**, and set the URL to `https://dashboard.carboncraft.in/ops`. This makes it the bot's main Mini App and adds the "Open" button on its profile.
   2. In @BotFather, send `/newapp`, choose @mira_carboncraft_bot, and fill in a title ("Order board"), a description and a 640×360 photo. Set the Web App URL to `https://dashboard.carboncraft.in/ops` and the short name to **`board`**. Direct links `t.me/mira_carboncraft_bot/board?startapp=o_CC-…` then work, including inside the group.
   3. Optional: **Bot Settings → Menu Button**, URL `https://dashboard.carboncraft.in/ops`, text "Board".
5. Switch it on:
   - the founder can use it at once;
   - for the team, `config.patch(db, "hub", {"flags": {"board": True}})`;
   - after BotFather step 2, `config.patch(db, "board", {"app_short_name": "board"})`.

## Verification
- `curl -s https://api-dashboard.carboncraft.in/api/v1/ops/me` returns 401 `{"code":"signed_out",…}`.
- The founder opens the bot → Open, and sees Today with a greeting. Then:
  1. Triage lists candidates.
  2. Adopt one test order.
  3. Open it, tap the primary action (MainButton), then Undo.
  4. Add a photo with "mark made".
  5. Reveal card details on a test order; this writes a `card_details_viewed` event.
  ```sql
  SELECT source, kind, transition
  FROM ops_order_events
  WHERE source = 'board'
  ORDER BY id DESC
  LIMIT 10;
  ```
- In a plain browser, `/board` in the group gives a link. It opens the board once, and a second use says it has expired or was already used.

## Rollback
- **Dashboard:** `scripts/release-dashboard.sh --rollback <recorded compose file>`.
- **Backend:** revert the merge. The three-line router hunk and the plugin go with it, and no data needs cleaning. `board_login` rows in `ops_actions` and the `ops_config['board']` row are inert.
- **Switch off without a release:** set `hub.flags.board = false` (the founder keeps access).

## Requests and risks for others
1. **nginx (dashboard image):** the `location /` block sends `X-Frame-Options: SAMEORIGIN`. The mobile and desktop Telegram apps use a WebView and are fine, but **Telegram Web (web.telegram.org) loads Mini Apps in an iframe and will refuse the page.** If the team uses Telegram Web, add `location /ops { … add_header Content-Security-Policy "frame-ancestors https://web.telegram.org https://*.telegram.org" always; try_files $uri /index.html; }` without X-Frame-Options. This is not in my ownership.
2. **Pre-existing:** `index.css` `@import`s Google Fonts after other rules, so production builds drop it and Geist never loads on the admin dashboard. The board loads its fonts itself.
3. **Photos:** the attachment helper writes under `uploads/`, which `app.main` serves statically at `/uploads/...` with an unguessable UUID name, the same as every existing order attachment. The board itself only serves through `/api/v1/ops/files` (authenticated or signed). If card photos must never be reachable by URL, core should move attachments off the static mount. This is a pre-existing design choice.
4. **flows:** use `open_link(db, n)` for the "Open on board" URL button in the group (a `web_app` button doesn't work in groups). `adopt` effects from triage may enqueue cards; if they do, adopting many orders at once before the hub is enabled will send a burst when the outbox starts. Consider skipping card sends for `source="board"` adopts until `hub.enabled`.
5. **brain:** if it stores Telegram photos in `ops_files`, put `storage_path` under `uploads/` or the media cache root (the only roots `/files` will serve). Rows with only a `tg_file_id` show as a file icon.
6. `/board` relies on the gateway's `ctx.reply(..., buttons=…, ephemeral=True)`, using raw InlineKeyboardButton dicts per the registry contract.

## Open questions for the founder
1. Should Sales also see card details? Today the `card_details` permission is founder + production (core default); `ops_config.roles.permissions.card_details` can change it.
2. Will anyone use Telegram Web (web.telegram.org in a browser)? That decides nginx request 1.
3. Is a 60-day triage window before the cutover date right?
