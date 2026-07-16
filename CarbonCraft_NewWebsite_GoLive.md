# CarbonCraft — New Website Go-Live Handoff

**To:** Claude Code on the production VPS (Contabo, `Contabo_Docker_Carboncraft` monorepo)
**From:** the local build session, 2026-07-17
**Payload:** `carboncraft-new-website-2026-07-17.zip` (placed next to this file, at the monorepo root)
**Zip contents:** the complete new `new-website/` Next.js app, source + full git history (HEAD `e5873ee`, branch `main`), no `node_modules`, no build artifacts, no secrets.

Your mission: **diagnose first, then wire this site to the shared backend and take carboncraft.in live on it** — safely, with a rollback path, without ever interrupting the currently-serving site until the final cutover step.

---

## 0. HARD RULES — read before doing anything

1. **Commit first.** Before you unzip, install, edit, or restart ANYTHING: checkpoint the current repo state. `git status` at the monorepo root; commit or stash-commit whatever is dirty with a clear message (`pre-newsite checkpoint YYYY-MM-DD`). If the repo is clean, note the current HEAD sha in your report. No work on a dirty tree, ever.
2. **The backend is SHARED.** The FastAPI backend serves BOTH MetalExpress (metalexpress.in — live, earning) and CarbonCraft. Backend changes must be additive and brand-scoped (X-API-Key). Anything that could break MetalExpress is out of bounds without explicit owner approval.
3. **No destructive operations.** Never `docker compose down -v`, never drop/alter DB tables without a verified backup taken first, never delete the old `website/` build until the owner closes the rollback window.
4. **Secrets stay out of git.** Real values live in VPS `.env` files only. Never print full secret values into logs/chat — reference them by name.
5. **Money path goes through Razorpay TEST mode first.** No live-key testing. The go-live gate is a complete test-mode purchase (section 6).
6. **This is Next.js 16.2.10 — it differs from your training data.** After `npm ci`, read `new-website/AGENTS.md` and consult `new-website/node_modules/next/dist/docs/01-app/**` before writing any framework-touching code.
7. **Diagnose → report → execute.** Complete section 2 and show the owner the gap report BEFORE making changes beyond the checkpoint commit.

---

## 1. What you are receiving (context)

A ground-up rebuild of carboncraft.in (the old site lives at `website/` in this monorepo):

- **Stack:** Next.js 16.2.10 (App Router) + React 19.2.4 + Tailwind v4 + TypeScript. Zero third-party runtime deps beyond next/react.
- **Pages:** home, `/designs` + 7 category pages, **216 statically-generated design PDPs** (`/design/[slug]`), `/custom` (upload + book flow), checkout (deposit ₹1,000/₹2,000 · balance-before-dispatch or COD), `/checkout/details/[order]`, `/track/[token]`, `/go/[campaign]` ad landers, `/contact`, FAQ, how-it-works, reviews, 4 policies.
- **Payments:** Razorpay, **webhooks as the source of truth** (in-app-browser orphan fix). Signature verification (HMAC-SHA256, timingSafeEqual) is implemented in `app/api/webhooks/razorpay/route.ts`.
- **Quality state (verified before shipping):** `tsc` clean · ESLint 0 errors (1 known benign warning in `app/checkout/page.tsx` — two lint rules disagree; leave it) · production build of all 216 pages green · full 101-finding site audit executed with two fix batches shipped (crawlable catalogue, clean sitemap, noindex hygiene, security headers, structured data, skeleton loading system, branded 404/error pages, icons/OG/manifest).
- **Legacy SEO continuity:** `next.config.ts` carries 216 `/product/<snake>` → `/design/<slug>` permanent redirects plus `/products`, `/security`, `/sample-catalog` folds. Do not lose these at the proxy layer.

**What is deliberately NOT done (your job + owner inputs):** backend wiring (section 4), env values (section 3), GA4/Search Console activation (section 7), and a short list of owner-gated content items (section 8).

---

## 2. PHASE 1 — Diagnosis (read-only; produce a gap report)

Do all of this WITHOUT changing anything, then present findings:

1. **Repo + services inventory:** current git HEAD, dirty files, `docker compose config --services`, which container serves carboncraft.in today, proxy layer (nginx/traefik/caddy?) and where its vhost config lives, current website service's build context + port.
2. **Backend endpoint availability.** The new site's API routes proxy to the shared backend at `API_BASE_URL` with `X-API-Key`. Grep the ACTUAL paths it calls: `grep -rn "API_BASE\|apiFetch\|/orders/\|/products/" new-website/app/api new-website/lib/api-config.ts new-website/lib/checkout/` after unzip (unzip to a temp dir if you want this pre-checkpoint — read-only). Then probe the LIVE backend (it already serves MetalExpress, so much of this likely exists) for each required endpoint:
   - `POST orders/create` — must return an `order_token` in the response.
   - `create-razorpay-order` — must stash the cart server-side (price validation happens here, never trust client amounts).
   - `POST orders/webhook-complete` — receives the site's verified Razorpay webhook forward; idempotent by payment id. **Known gap: the legacy backend snapshot did NOT have this.** The live backend may (MetalExpress's flow references it) — verify, don't assume.
   - `POST orders/complete-details` · `orders/balance` · `orders/refund-request`.
   - `POST orders/custom-upload` — **known gap**: the `/custom` flow runs in test mode until this exists (uploads are accepted client-side but not persisted server-side).
   - Shipping pincode lookup (used by `/api/shipping/pincode/[pincode]`).
3. **Price catalog on the backend.** The backend validates order amounts against its `PRODUCT_PRICE_CATALOG`. It MUST contain CarbonCraft's prices: Classic self ₹2,999 / Classic full-service ₹3,499 / TapNpay ₹6,999 (full-service only) · deposits ₹1,000 (Classic) and ₹2,000 (TapNpay) · custom design +₹1,000 surcharge (Classic-only in V1, books at ₹1,000) · doorstep pickup +₹400 charged WITH the deposit (payNow = deposit + 400) · COD +20% surcharge on the balance. Verify these exist under the CarbonCraft brand key; list what's missing.
4. **Env inventory:** compare the VPS's available values against section 3's contract. The owner says GA ID and all important values already exist on the VPS — locate them, name where each will come from, flag anything genuinely missing.
5. **DNS/TLS:** confirm carboncraft.in cert renewal mechanism and that the proxy can host a second upstream for staged verification.
6. **Deliver the gap report** (endpoints missing, catalog entries missing, env missing, proxy plan, rollback plan) and get owner sign-off before Phase 2.

---

## 3. Environment contract (`new-website/.env.example` is the authority)

| Variable | Purpose |
|---|---|
| `API_BASE_URL` | Shared FastAPI backend base, e.g. `http://carboncraft_backend:8000/api/v1` (Docker service name) |
| `WEBSITE_API_KEY` | CarbonCraft brand key, sent as `X-API-Key` on every backend call |
| `RAZORPAY_KEY_ID` / `RAZORPAY_KEY_SECRET` | Server-side keypair (TEST keys first) |
| `NEXT_PUBLIC_RAZORPAY_KEY_ID` | Documented in the template; note: current code takes the key id from the server response — set it anyway for forward-compat |
| `RAZORPAY_WEBHOOK_SECRET` | Webhook signing secret — must match the Razorpay dashboard webhook config |
| `NEXT_PUBLIC_GA_ID` | GA4 measurement id (`G-…`). The layout loads gtag and the whole funnel-event system activates the moment this is set |

Copy to `new-website/.env.local` (or inject via compose `environment:`) — never commit.

---

## 4. PHASE 2 — Backend wiring (the actual gap)

For every endpoint/catalog entry missing from the Phase-1 report:

1. Implement additively in the shared backend, brand-scoped by `X-API-Key`. Mirror the MetalExpress implementations — the new site's checkout was ported from MetalExpress's, so the contracts are intentionally identical.
2. `orders/webhook-complete` is the one that MUST be correct before cutover: the website verifies the Razorpay signature and forwards; the backend must create/complete the order idempotently (key = payment id) and trigger the WhatsApp order thread. A captured payment with no order is the worst possible failure mode.
3. `orders/custom-upload`: accept up to 5 files (≤12MB each), persist, attach to the order/WhatsApp thread. Then flip the frontend out of test mode: grep `testMode` in `new-website/` (`lib/api-config.ts`, `components/custom/CustomStudio.tsx`, `app/api/custom/upload/route.ts`) and follow the comments.
4. Post-launch (not a cutover blocker): a `GET` token-verify endpoint so `/checkout/details/[order]?t=<token>` can work from the WhatsApp re-entry link on a different device. The frontend TODO comment in `app/checkout/details/[order]/page.tsx` describes the contract. Until then the page shows a safe "continue in your WhatsApp thread" state — that is intended behavior, not a bug.

---

## 5. PHASE 3 — Stage the new site (old site keeps serving)

1. Unzip at the monorepo root → `new-website/`. Do NOT delete or modify `website/` (the old site). Confirm `git -C new-website log -1` shows `e5873ee`.
2. `cd new-website && npm ci` (Node 20+; lockfile is authoritative), copy env per section 3, then `npm run build` — must complete green (216 SSG pages). Also `npm run lint` (expect 0 errors / 1 known warning) and `npm run typecheck`.
3. Add a NEW compose service (e.g. `carboncraft_web_next`) cloned from the old website service's shape — build context `./new-website`, `npm run start`, internal port only. Run it ALONGSIDE the old one.
4. Run the smoke battery (section 6) against the staged container's internal port. Nothing proceeds until it passes.

---

## 6. Verification gates (copy-paste battery)

With `B=http://<staged-host:port>`:

```bash
# Routes alive
for p in / /designs /designs/pop-culture /design/taurus-zodiac /custom /checkout /track /contact /faq /how-it-works /reviews /go/onyx; do
  printf "%s %s\n" $(curl -s -o /dev/null -w "%{http_code}" "$B$p") "$p"; done   # all 200

# SEO plumbing
curl -s "$B/sitemap.xml" | grep -c "<loc>"                      # ~234, and ZERO /trust, /business, /designs/signature, /go/
curl -s "$B/designs" | grep -o 'href="/design/[a-z0-9-]*"' | sort -u | wc -l    # 216
curl -s "$B/checkout" | grep -o 'content="noindex, nofollow"'   # present (same for /track)
curl -s -o /dev/null -w "%{http_code} %{redirect_url}\n" "$B/security"          # 308 -> /faq
curl -s -o /dev/null -w "%{http_code} %{redirect_url}\n" "$B/product/taurus_zodiac_collection"  # 308 -> /design/taurus-zodiac
curl -sI "$B/" | grep -iE "x-content-type|referrer-policy|x-frame|strict-transport|permissions"  # 5 headers
for r in /icon /apple-icon /opengraph-image /manifest.webmanifest /robots.txt; do
  printf "%s %s\n" $(curl -s -o /dev/null -w "%{http_code}" "$B$r") "$r"; done  # all 200
curl -s "$B/definitely-missing" | grep -o "This page does not exist"           # branded 404
curl -s "$B/design/taurus-zodiac" | grep -c aggregateRating                    # 0 (deliberate)

# Money path safety
curl -s -o /dev/null -w "%{http_code}\n" -X POST "$B/api/webhooks/razorpay" -d '{}'  # 4xx (unsigned rejected), NEVER 5xx
curl -s "$B/checkout/details/FAKE-ORDER-123" | grep -c "Payment received"      # 0
```

**GATE 2 — test-mode purchase (mandatory before cutover):** with TEST Razorpay keys + dashboard webhook pointed at the staged URL: reserve a design → pay with a Razorpay test card → webhook arrives (check container logs) → backend order exists → WhatsApp order thread fires → `/checkout/details/[order]` works on the paying device → `/track/[token]` shows the order. Also run one COD-plan and one pickup-add-on order (verify payNow = deposit + 400 and COD balance math server-side).

---

## 7. PHASE 4 — Cutover + post-cutover

1. Swap env to LIVE Razorpay keys; update the Razorpay dashboard webhook to `https://carboncraft.in/api/webhooks/razorpay` (live mode).
2. Repoint the proxy vhost for carboncraft.in to the new service. Keep the old container **stopped but intact** — rollback = repoint the proxy back (document the exact two commands in your report).
3. Immediately verify in production: the smoke battery against `https://carboncraft.in`, plus 5 sampled legacy `/product/*` redirects (link equity), and TLS validity.
4. Set `NEXT_PUBLIC_GA_ID` (value exists on the VPS) → rebuild → confirm events in GA4 Realtime (`page_view`, then click a Reserve button for `reserve_click`).
5. **Google Search Console:** verify carboncraft.in (DNS TXT preferred), submit `https://carboncraft.in/sitemap.xml`, and over the following days watch Coverage — expect the ~90 previously-orphaned design pages to move from "Discovered" to indexed now that they're internally linked.
6. Watch logs for 24h: webhook deliveries, 404s (report the top offenders), 5xx.
7. One real ₹-live smallest-path purchase by the owner as final acceptance, refunded via the normal flow.

---

## 8. Owner-gated backlog (do NOT invent these — ask the owner)

| Item | Where it lands |
|---|---|
| Real `/trust` page (ledger `#ledger`, guarantees `#guarantee`, legality) | Then: restore its sitemap entry, retarget the stopgap links (`grep -rn "stopgap" new-website/app new-website/components`), point `/security` redirect back to `/trust` |
| YouTube channel + Instagram URLs | `Organization.sameAs` in `components/layout/Footer.tsx` |
| `/go/mahakaal` campaign content | `lib/data/campaigns.json` (launch sequence depends on it; currently 404) |
| Two visible FAQ markers: `[OWNER-MEASURED: mm on calipers]`, `[OWNER-VERIFY: formal legal review pending.]` | `app/faq/page.tsx` — replace with owner-verified facts |
| `design_slug` tagging on reviews | `lib/data/reviews.json` — then re-enable per-design `aggregateRating` per the comment in `app/design/[slug]/page.tsx` |
| React Compiler enablement decision | `next.config.ts` (`reactCompiler`) — lint rules are already compiler-clean |

---

## 9. Report format

After Phase 1 and after each gate, report: what was checked, what passed/failed (with the actual command output), what you changed (files + one-line why), what's blocked on the owner. Keep the old site's rollback path stated in every report until the owner closes the rollback window.

Good luck — the frontend is solid and fully audited; your job is wiring, gates, and a careful cutover.
