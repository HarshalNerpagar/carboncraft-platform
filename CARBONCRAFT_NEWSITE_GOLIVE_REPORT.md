# CarbonCraft New Website — Go-Live Report (2026-07-17)

**Status: LIVE.** `carboncraft.in` (+ `www`) is served by the new Next.js 16 site
(`website-next` / container `carboncraft_website_next`) as of ~04:10 IST, 2026-07-17.
The old site container is **still running, traffic-less** — it is the rollback path.

---

## Rollback (until the owner closes the window)

```bash
# 1) Point the two vhosts back at the old container
sed -i 's/reverse_proxy website-next:3000/reverse_proxy website:3000/' /opt/carboncraft/config/Caddyfile
# 2) Zero-downtime reload
docker exec carboncraft_caddy caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile
```

Backend changes are additive (old site + MetalExpress verified unaffected), so they can
stay in place under a frontend rollback. Git anchors: pre-work checkpoint `c6c53f3`,
cutover commit `8dadea6` (branch `cleanup/remove-dead-code`, pushed).

---

## What was deployed

### Backend (shared FastAPI — additive, brand-scoped)
| Change | Why |
|---|---|
| Brand-aware advance deposits: CarbonCraft ₹1,000 (Classic) / ₹2,000 (TapNpay); pickup fee now ₹400 (legacy ₹350 still accepted for ≤48h stashed carts) | The old guard rejected every TapNpay deposit and the new ₹400 pickup add-on |
| New-site cart model in the shared order builder: tier deposit, COD +20% **on balance only**, `website_advance_amount` override (replaces hard-coded ₹1,000) | Order totals/balances in the dashboard now match exactly what the customer was shown |
| `POST /orders/custom-upload` — "Design Your Own" files (≤5 × ≤12MB, images incl. HEIC/PDF) stored as unlinked `OrderAttachment`s; `orders/create` + the Razorpay webhook link them to the order via `customImageRefs` | Custom uploads previously vanished (frontend test mode); now they persist and appear on the dashboard order |
| `POST /orders/balance` + balance-mint branch in `create-razorpay-order` (validated against the order's true balance due, tagged `kind=website_balance`) + webhook fallback that resolves the order from Razorpay order notes | /track "Pay balance" works end-to-end, including the UPI-app-never-returns case |
| `POST /orders/refund-request` — pre-crafting statuses only; flags the order (`REFUND REQUESTED…`) for the dashboard | Self-serve refund request from /track; money is only moved by an admin |

### New website (`new-website/`, upstream `e5873ee` + go-live wiring)
- **`/card-details/[token]` ported from the old site** (page + 3 API proxies). This was the critical leak: the WhatsApp `card_details_request_v2` template's URL button (registered with Meta) points at this path — DIY and QR-intake customers would have hit 404s after cutover.
- **Meta Pixel** (`957103396186636`) + **GA4** (`G-LLXMY0GFRC`) baked in; `lib/analytics.track()` now bridges funnel events to Meta standard events (`Purchase` on `payment_success`/`balance_paid` with INR value, `InitiateCheckout`, `ViewContent`, `Contact`, `CompleteRegistration`).
- `/track?order=…` shim — the backend's WhatsApp confirmations link in this query form.
- `/images/cc-catalogue/*` ported (the live IG/WhatsApp catalogue cards hot-link these).
- `/api/health`, `output: "standalone"`, Dockerfile, `.dockerignore`, compose service `website-next` (internal :3000, 1.5G cap, own image-cache volume).

### Infra
- Caddyfile: `carboncraft.in`/`www` + `shiprocket.carboncraft.in` → `website-next:3000` (zero-downtime `caddy reload`; Cloudflare TLS untouched).
- Watchdog now health-checks `website-next`.
- `NEXT_PUBLIC_GA_ID` / `NEXT_PUBLIC_META_PIXEL_ID` added to `/opt/carboncraft/.env` (public client IDs, used as build args).

**Deliberately NOT built:** `orders/webhook-complete`. Diagnosis showed Razorpay's dashboard webhook points **directly at the backend** (`api-dashboard.carboncraft.in/api/v1/webhooks/razorpay`), which already auto-captures website orders idempotently (the MetalExpress-proven path). The new site's own webhook route stays dormant; **no Razorpay dashboard change was needed or made.**

## Gates run (all passed)

1. **Payload validation**: `tsc` clean · ESLint 0 errors (1 known benign warning) · 216-page SSG build green (twice: host + Docker).
2. **Staged smoke battery** (handoff §6): all routes 200, sitemap 234 locs / 0 bad entries, 216 design links, noindex on checkout+track, 308 redirects, 5 security headers, branded 404, unsigned webhook → 400 (never 5xx), no fake-order confirmation leak, GA4+Pixel in served HTML.
3. **Price-guard matrix** (live backend): CC 1000/1400/2000/2400/1350 → 200; 1500/500 → 400. **MetalExpress regression: 1000→200, 2000→400, 3999→200 (unchanged).**
4. **Cart stash**: mint via site proxy → Redis stash present with `brand=carboncraft`, `tier=tapnpay`.
5. **Custom upload**: real PNG → `{success, files:[{ref,url,name}]}`, file persisted + public URL.
6. **Synthetic order E2E** (19/19, then fully cleaned up): TapNpay COD math (total ₹7,999 / advance ₹2,000), status endpoint, card-link bootstrap, card-details submit (fields Fernet-encrypted at rest, decrypt verified), refund flag, balance bad-signature → 400, balance mint exact/over/unknown → 200/400/404.
7. **Production battery via Cloudflare**: routes, redirects (incl. 5 legacy `/product/*` samples), www, unsigned webhook 400, analytics IDs in live HTML.

## Owner actions (in priority order)

1. **Final acceptance purchase**: one real ₹1,000 Classic reserve on carboncraft.in → confirm the WhatsApp order thread + dashboard order + `/checkout/details/` page → refund via the dashboard flow. (No Razorpay TEST keys exist on this VPS, so live-smallest-path is the money gate, per handoff §7.7.)
2. **Verify the Meta Pixel ID**: `957103396186636` came from the old site's config, but it is also the site's `fb:app_id` — confirm in **Meta Events Manager** it is the actual Pixel ID. If different: edit `NEXT_PUBLIC_META_PIXEL_ID` in `/opt/carboncraft/.env`, then `docker compose build website-next && docker compose up -d website-next`.
3. **GA4 Realtime**: open carboncraft.in in a browser, confirm `page_view` (+ `reserve_click` on a Reserve tap) in GA4 property `G-LLXMY0GFRC`. (Old site had analytics configured in code but **never actually live** — env IDs were never passed to builds — so there is no continuity to lose.)
4. **Google Search Console**: verify carboncraft.in (DNS TXT), submit `https://carboncraft.in/sitemap.xml`, watch Coverage over the coming days.
5. **Close the rollback window** (after a few clean days): stop `carboncraft_website`, remove it from compose + the watchdog container list, drop the legacy ₹350 pickup acceptance in `payment_service.py`, and decide the vestigial `shiprocket.carboncraft.in` vhost's fate (only bot scans in the logs).
6. **Content backlog** (handoff §8, unchanged): `/trust` page, YouTube/Instagram URLs in `Footer.tsx` `Organization.sameAs`, `/go/mahakaal` campaign content, two `[OWNER-…]` FAQ markers, `CLAIMS` constants (subscribers/views/customers) verification, per-design review tagging, React Compiler decision.

## Watch items (first 24h)

- `docker logs carboncraft_backend --since 24h | grep -iE "PRICE_MANIPULATION|VERIFICATION_FAILED|webhook"` — any unexpected 400s on real checkouts.
- Caddy access log (`carboncraft_caddy:/data/access.log`) — top 404s on the carboncraft.in vhost.
- The deferred card-details WhatsApp nudge (arq, ~10 min after a DIY order) — first real order proves the queue-worker path.
