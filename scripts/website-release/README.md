# Production website release validation

The 7 October homepage build bypassed Dockerfile build arguments by compiling a
standalone Next.js tree on the host. The website was HTTP-healthy but its compiled
Meta Pixel was absent. Runtime environment settings cannot repair values frozen
by `next build`. These checks cover the build input **and the actual served image**.

## Install and run

```sh
npm ci --prefix scripts/website-release
scripts/website-release/node_modules/.bin/playwright install chromium
npm test --prefix scripts/website-release
python3 scripts/check-release-website.py IMMUTABLE_IMAGE
node scripts/website-release/check-tracking.cjs https://carboncraft.in
node scripts/check-website-funnel.cjs --url https://carboncraft.in
```

The tracking browser probe permits only same-origin document and Next asset GETs,
plus the exact Cloudflare Rocket Loader bootstrap path needed for live hydration,
blocking API calls, external/proxied analytics, service workers, WebSockets and all
mutations. It checks `/` and `/designs` for HTTP 200,
the exact compiled production Pixel, an executed `fbq` queue, one correct init,
one PageView, a dynamic SDK load attempt and no browser runtime errors. Preview
asset-prefix artifacts are rejected. The existing GA property is also verified
in the compiled page and executed browser initialization. The artifact gate and
release wrapper additionally run `scripts/check-website-funnel.cjs` with mocked
payments and blocked writes. None of these tests claims Meta received an event or
proves purchase attribution. Keep the separate privacy-route tests as well.

`npm run build` now invokes `new-website/scripts/check-production-build.cjs` through
`prebuild`. It uses Next's own environment loader and requires the exact production
Pixel and existing GA property. Local `next dev` is unaffected. Explicit isolated catalogue preview builds
may omit tracking, but cannot pass the production artifact probe. A direct
`npx next build` can bypass npm hooks; it cannot be considered release validation.

## Supported production cutover

```sh
bash scripts/deploy-website-next.sh
# Equivalent existing entrypoint:
bash scripts/redeploy.sh website-next
```

The off-hours entrypoint delegates to the same command; this installs no schedule.
It holds the shared release lock, freezes resolved build configuration, preserves
the observed website container's runtime environment, builds and resolves an
immutable image, then probes an isolated loopback candidate before cutover.
Recreation is website-only (`--no-deps --no-build`). Success requires the exact
expected running image, container health and a live browser tracking probe.
Failed candidate checks leave the live container untouched. Failed cutovers restore
the prior immutable image **and** mutable build tag, then verify restored image and
health. A failed rollback is reported as failure, never as successful deployment.
Sanitized receipts live in `output/website-releases/`; temporary secret-bearing
Compose/environment captures are mode 0600 and removed on exit.

All ad hoc/scoped standalone overlays must run `check-release-website.py` against
their immutable output before cutover, then both `check-tracking.cjs` and `check-website-funnel.cjs` against production
afterward. Preserve existing runtime settings and use the same shared lock. Do not
reuse old `output/*/prepare.py` scripts as release entrypoints. Historical
`scripts/deploy.sh` is a first-machine bootstrap for the retired `website` service,
not a website-next production release path; it must not be used for this application.

These checks prevent the reproduced missing-Pixel failure through supported
release paths. They do not make arbitrary root-level Docker commands impossible
or guarantee future business performance. They never pause or modify ads.
