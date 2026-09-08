# MetalExpress — backup and standby restore

**Status: the site is NOT hosted on this VPS.** `metalexpress.in` is served by
its own VPS, `167.86.114.152`, whose subscription is current. Everything here is
a cold standby so the site can be brought up on the CarbonCraft VPS
(`207.180.211.24`) on short notice.

Captured 2026-09-08 from the live VPS while it was serving production.

## What is where

| Thing | Location |
|-------|----------|
| Website source, Dockerfile, configs | `metalexpress/website/` in this repo (also pushed to GitHub) |
| Compose file to run it here | `metalexpress/docker-compose.yml` (standby; nothing runs from it) |
| Caddy vhost, tested but not installed | `metalexpress/caddy-vhost.snippet` |
| The old VPS's own Caddyfile / compose | `metalexpress/*.old-vps.reference*` |
| Secrets (Razorpay, `WEBSITE_API_KEY`) | `metalexpress/.env` — gitignored, mode 600 |
| Raw `/opt/metalexpress` snapshot + built image | `/opt/metalexpress-backup/20260908/` (root-only, outside the repo) |

The built image is kept as a tarball rather than only as a Docker image, because
an unused image is exactly what `docker system prune -a` deletes.

## What was verified

- Image tarball restore-tested: the local image was deleted and reloaded from
  the tarball, returning the identical production image ID
  `sha256:e65a7f9fbd45…`.
- A container run from that image served a homepage whose SHA-256 matched the
  live site byte for byte; `/checkout` returned 200.
- The Caddy vhost in `caddy-vhost.snippet` was installed, reloaded and
  traffic-tested on this VPS, then reverted. During that test every CarbonCraft
  vhost stayed at 200 and both `metalexpress.in` and `www.` served 200.
- `metalexpress/.env` is byte-identical to the live VPS's `.env`.

## Bringing the site live here

Only if the old VPS is going away. Read the whole list before starting.

1. **Load the image** (no build needed — this is the exact production artifact):

   ```bash
   gunzip -c /opt/metalexpress-backup/20260908/metalexpress-website-image-20260908.tar.gz \
     | docker load
   ```

   If the image is unavailable, rebuild from source instead — but that is a
   build, so respect the 09:00–21:00 IST no-build window:
   `docker compose --env-file .env build`

2. **Point the app at the in-network backend.** The backed-up `.env` mirrors the
   old VPS, where the backend is reached over the WireGuard hop. On this VPS
   both containers share `carboncraft_network`, so edit
   `/opt/carboncraft/metalexpress/.env`:

   ```
   API_BASE_URL=http://carboncraft_backend:8000/api/v1
   ```

3. **Start it:**

   ```bash
   cd /opt/carboncraft/metalexpress
   docker compose --env-file .env up -d --no-build
   curl -sS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:3000/   # expect 200
   ```

4. **Add the Caddy vhost.** Paste the contents of `caddy-vhost.snippet` into the
   `:80` site block of `config/Caddyfile`, immediately above the
   `# Security headers (applied to all)` section — it must sit before the
   catch-all `handle { respond "Not Found" 404 }`.

   Validate before reloading, then reload gracefully (no restart, no dropped
   connections):

   ```bash
   docker cp config/Caddyfile carboncraft_caddy:/tmp/Caddyfile.candidate
   docker exec carboncraft_caddy caddy validate --adapter caddyfile --config /tmp/Caddyfile.candidate
   docker exec -w /etc/caddy carboncraft_caddy caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile
   ```

5. **Test before touching DNS**, using Host headers so real traffic is untouched:

   ```bash
   curl -sS -o /dev/null -w '%{http_code}\n' -H 'Host: metalexpress.in' http://127.0.0.1/
   curl -sS -o /dev/null -w '%{http_code}\n' -H 'Host: metalexpress.in' http://127.0.0.1/checkout
   # guards — both must be 403:
   curl -sS -o /dev/null -w '%{http_code}\n' -H 'Host: metalexpress.in' -H 'Next-Action: x' http://127.0.0.1/
   curl -sS -o /dev/null -w '%{http_code}\n' -H 'Host: metalexpress.in' -X POST http://127.0.0.1/
   # must NOT be 403, or checkout is broken:
   curl -sS -o /dev/null -w '%{http_code}\n' -H 'Host: metalexpress.in' -X POST -d '{}' \
     -H 'Content-Type: application/json' http://127.0.0.1/api/razorpay/order
   ```

   Also re-check the CarbonCraft vhosts (`carboncraft.in`,
   `dashboard.carboncraft.in`, `api-dashboard.carboncraft.in/health`) still
   return 200.

6. **Cut over DNS.** In Cloudflare, change the `metalexpress.in` (and `www`) A
   record from `167.86.114.152` to `207.180.211.24`. Cloudflare terminates TLS
   in Flexible mode and the origin is HTTP, matching both boxes. There are no
   Cloudflare credentials on this VPS, so this step is done in the dashboard.

7. Leave the old VPS running until propagation completes — it is the rollback.

## Gotchas

- **Named matchers are scoped to the whole Caddy site block, not to a handle.**
  That is why the snippet uses `@me_*` names; reusing `@nextjs_static` or
  `@images` would collide with the `carboncraft.in` block.
- **Do not reuse a generic container/network alias** such as `website` on
  `carboncraft_network` — it silently round-robins traffic between unrelated
  containers.
- **The WireGuard tunnel and `metalexpress_backend_bridge` are still live and
  still needed** by the old VPS to reach the shared backend. Do not remove them
  while that box serves the site. They only become redundant after step 6.
- The root `.gitignore` has a bare `lib/` rule (Python venv layouts) that
  silently swallows `website/src/lib/`. It is negated for this tree; keep the
  negation if paths move, or `api-config.ts` and `razorpay.ts` will vanish from
  git.
- `/opt/metalexpress.frontend-removed-20260623.tar.gz` on this VPS is a **stale**
  23 Jun snapshot, kept only as history. It predates the 26 Jun card-details and
  payment-screenshot routes, the 7 Jul homepage work and the 8 Jul Razorpay
  duplicate-order fix. Do not restore from it.

## Refreshing this backup

The snapshot is a point in time. If the site changes on its own VPS, retake it:

```bash
BK=/opt/metalexpress-backup/$(date +%Y%m%d); mkdir -p $BK
ssh root@167.86.114.152 'tar czf - -C /opt --exclude=node_modules --exclude=.next metalexpress' \
  > $BK/metalexpress-source-$(date +%Y%m%d).tar.gz
ssh root@167.86.114.152 'docker save metalexpress-website:latest | gzip -1' \
  > $BK/metalexpress-website-image-$(date +%Y%m%d).tar.gz
cd $BK && sha256sum *.tar.gz > SHA256SUMS && chmod 600 * && gzip -t *.tar.gz && echo OK
```

Then sync `metalexpress/website/` in this repo and commit, so the source stays
mirrored to GitHub.
