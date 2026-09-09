# Website tutorial and Meta Pixel audit — 9 September 2026

Owner authorized auditing the live storefront, replacing the broken DIY tutorial,
choosing Drive or VPS hosting, and retaining or replacing the thumbnail on merit.
The owner then created a DNS-only `media.carboncraft.in` A record pointing to the
existing VPS. No ads, prices, payment terms or customer messages change here.

## Tutorial

- Source supplied by owner: https://drive.google.com/file/d/14HNEfLAgZu2K-xHaTpue_uG5suqdKLiN/view
- Original: 191,485,488 bytes, 95.381 seconds, portrait 1080×1920, H.264/AAC.
- Served copy: 15,444,437 bytes, 95.36 seconds, portrait 720×1280, H.264/AAC.
  About 92% smaller; 1.30 Mbps average total bitrate. This is not an India-wide
  network speed benchmark or adaptive bitrate streaming.
- URL: `https://media.carboncraft.in/videos/self-transfer-v1.mp4`.
- Existing `self-transfer-poster.webp` retained: clear tutorial description,
  readable headline, accurate chip-transfer subject and consistent site styling.
- Shared player updated on how-it-works and self-transfer order confirmation.
  Clicking opens an accessible native dialog, loads and starts the video;
  native controls support pause, seek and fullscreen. Closing removes the player,
  stops playback and restores focus. Nothing downloads before the click.
- Drive is retained as the public fallback and independent source backup.
- `video_open` means opening the player; `video_play` requires actual native
  playback, once per opening. An external embed cannot prove playback.

Google documents anonymous viewer playback limits for Drive. Its availability
check here returned a usable anonymous mobile player, but that does not guarantee
unlimited public delivery. Direct VPS hosting avoids the Drive viewer dependency.
Cloudflare's current video guidance recommends a DNS-only origin subdomain for
video outside its dedicated delivery services. The new hostname uses direct HTTPS,
without changing the existing storefront's proxied DNS record.

Sources checked 9 September 2026:
- https://support.google.com/drive/answer/2423694
- https://developers.cloudflare.com/fundamentals/reference/policies-compliances/delivering-videos-with-cloudflare/
- https://caddyserver.com/docs/caddyfile/options#auto-https
- Local Next 16.2.10 guide: `new-website/node_modules/next/dist/docs/01-app/02-guides/videos.md`.

### Media preservation and rebuild

MP4s are intentionally ignored by Git, retained on VPS disk and backed by the
owner's Drive original. Do not assume cloning the repository restores media.

| File relative to `/opt/carboncraft` | SHA-256 |
| --- | --- |
| `assets/website-sources/self-transfer-original.mp4` | `8dead2f65f6e5d8289fa477950dd7c2c7d591300e17f63cde8ebcf1dde117e98` |
| `assets/website-sources/self-transfer-web-v1.mp4` | `32d9e6c41b02c50cab20ae8d02fadc9550de4064f329b2d72de1023472157d66` |
| `new-website/public/videos/self-transfer-v1.mp4` | `32d9e6c41b02c50cab20ae8d02fadc9550de4064f329b2d72de1023472157d66` |

Encoding command, from the repository root (use a new versioned output filename
when changing the media; never overwrite an immutable URL with different bytes):

```sh
nice -n 19 ionice -c 3 ffmpeg -nostdin -v warning \
  -i assets/website-sources/self-transfer-original.mp4 \
  -map 0:v:0 -map 0:a:0 -vf scale=720:-2 \
  -c:v libx264 -preset slow -crf 24 -maxrate 1800k -bufsize 3600k \
  -pix_fmt yuv420p -profile:v high -level 3.1 -g 50 \
  -c:a aac -b:a 96k -ac 2 -movflags +faststart -map_metadata -1 -threads 2 \
  assets/website-sources/self-transfer-web-v1.mp4
cp assets/website-sources/self-transfer-web-v1.mp4 new-website/public/videos/self-transfer-v1.mp4
```

The media is copied into the website image during its standard Docker build.
The media Caddy host allows only the exact video path; other paths return 404.

## Pixel findings and fixes

Pixel **957103396186636** was installed, but the cold PDP lost ViewContent because
the immediate mount event preceded `lazyOnload` initialization. Client navigation
also omitted Meta PageViews. Reserve and Pay both mapped to InitiateCheckout, and
plain checkout WhatsApp links lacked Contact tracking.

The small bootstrap now establishes Meta's queue before hydration while downloading
the SDK asynchronously. A bounded in-memory fallback covers unexpected bootstrap
races and retains verified Purchase events preferentially. Route transitions own
PageView; checkout entry owns InitiateCheckout, including direct checkout visits.
Reserve and Pay remain distinct custom diagnostics. Commerce views/checkout include
INR and product IDs. WhatsApp tracking is centralized without copying the customer's
message prefill into event parameters. A GA failure cannot suppress Meta dispatch.

Purchase still requires backend-verified first payment, uses the collected ₹1,000,
keeps the stable `cc-first-paid-<order UUID>` event ID and browser duplicate
suppression. Balance is separate, not a second acquired customer. Existing payment
verification and acquisition metadata are preserved. The backend event allowlist
adds `checkout_started`, `payment_started` and `video_open` only.

### Remaining measurement limits

This is not full browser-and-server measurement. CAPI remains disabled. The inactive
sender needs correction before activation: it can select full order value instead
of collected cash, uses an incompatible event ID and send-time defaults, does not
forward available fbc/fbp, and lacks a verified first-paid outbox/recovery path.
Do not activate it by flipping a flag.

Browser queues cannot recover a closed tab, blocked SDK or lost payment callback.
Handing an event to `fbq` is not proof of Meta receipt. Meta Events Manager receipt,
matching quality and campaign attribution were not verified by these intercepted
tests. Sanitized queued page parameters do not prove Meta's own automatic URL field
or URL-based audience rule retains a previous route.

## Verification and rollout

- 12 frontend isolated regression tests passed; TypeScript and targeted ESLint passed.
- 17 existing payment-truth backend tests passed in a network-disabled disposable
  container with synthetic settings and no production database.
- Candidate desktop/mobile: no video request before click, actual playback,
  720×1280 decoded frames, 95.36-second duration, successful seek to 60 seconds,
  closing stops playback/restores focus, one open/play event and no page errors.
- Delayed SDK mobile PDP → checkout → PDP: 3 PageViews, 2 ViewContent,
  1 InitiateCheckout, 2 Contact and 0 Purchase. Direct checkout also passed.
- Mocked payment journey: unverified response emits 0 Purchase; verified ₹1,000
  emits exactly 1 with acquisition preserved. All gateway requests and analytics
  beacons were intercepted; no real payments or synthetic Meta conversions.
- Browser evidence/scripts: `/opt/carboncraft-ads/data/exports/website_audit_20260909/`.

Rollback images were tagged before rollout:
`carboncraft-website-next:before-diy-pixel-20260909` and
`carboncraft-backend:before-diy-pixel-20260909`. Website uses the standard compose
build. The backend patch image derives from that exact running backend image and
copies only `app/api/website/events.py`, preserving installed dependencies. A cold
full backend dependency rebuild was cancelled before rollout. No migrations.

Live rollout completed at approximately **14:05 IST**. Website, backend, queue
worker, scheduler and Caddy are healthy. The D01 guard remained unlatched; no ad
settings or guard state were changed by this rollout.

Trusted HTTPS serves the exact 15,444,437-byte MP4, supports 206 byte ranges and
uses immutable caching only on successful responses. `moov` precedes `mdat`
(fast start). The Caddy change leaves global `auto_https off` and every existing
HTTP host unchanged; `tls force_automate` manages only the new media certificate
using TLS-ALPN on existing port 443. Renewal state stays in the existing Caddy data
volume. Only GET/HEAD on the tutorial path is served. Weak ETag is removed while
Last-Modified remains available for If-Range.

Current If-Range returns 206; stale If-Range returns the complete 200 response,
whose SHA-256 matches the served asset. POST and other paths return 404. The
installed Next static server returns 500 for an out-of-bounds Range while retaining
the unsatisfied Content-Range header; a narrowly matched media-only response rule
restores 416. Error responses are not given immutable caching.

The live storefront passed the delayed-SDK navigation/checkout regression. Live
desktop/mobile playback and seeking also passed. The VPS's upstream resolver still
cached the earlier NXDOMAIN: Google public DNS and HTTPS via Google DoH verified
the correct record independently (Cloudflare public DNS also resolves it); the live browser playback test used only a
media-host DNS override to that verified address. Its first run without the
override failed to resolve the new media host. This does not establish universal
DNS propagation or real-device Safari coverage. The Drive fallback remains visible.

Rollback the website/backend by tagging the retained prior images as the respective
compose image names and using `docker compose up -d --no-deps --no-build` for only
those services. Restore only the appended media Caddy block from the saved backup
and validate/reload if media rollback is necessary; do not replace unrelated routes.
The private saved Caddy configuration is at
`/opt/carboncraft/logs/website-video-pixel-20260909/Caddyfile.before`; it contains
existing authentication configuration and must not be printed or committed.
