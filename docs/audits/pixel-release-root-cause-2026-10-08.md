# Meta Pixel release regression — root-cause investigation

Observed 8 October 2026, Asia/Kolkata. Read-only investigation of the release path; restoration and preventive changes are owned by the coordinating agent and require their separate verification record. This report does not claim a completed repair.

## Finding

The missing browser Pixel was introduced by our Codex-operated website release process. A homepage/video release built Next.js outside the canonical Docker build, using an isolated source copy with a local environment file that omitted `NEXT_PUBLIC_META_PIXEL_ID`. It then copied the resulting precompiled application into an overlay image and deployed it. The prior image had the Pixel. The replacement artifact did not.

This was a build configuration and release acceptance failure, not evidence of a Meta outage, customer browser blocking, absent catalogue pages, or payment failure. The process successfully preserved selected concurrent pickup source changes and verified their hashes, but did not preserve the production tracking configuration.

## Evidence chain

1. `new-website/app/layout.tsx` reads `process.env.NEXT_PUBLIC_META_PIXEL_ID` and intentionally renders no Meta script when it is unset. Next.js compiles this public value into the application; setting a runtime variable after that build cannot repair the already compiled browser output.
2. Canonical `docker-compose.yml` supplies the Pixel as a website build argument. Canonical `new-website/Dockerfile` accepts that argument. These files were not the build route used for the failed artifact.
3. Both `new-website/.env.local` and `output/homepage-transfer-video-20261007/source/.env.local` contain GA and payment-related configuration but no `NEXT_PUBLIC_META_PIXEL_ID`. Values and credentials were not printed or copied into this report.
4. The Codex tool-call record at **6 October 20:28:07 UTC / 7 October 01:58:07 IST** explicitly creates an isolated source tree from `git archive`, copies `new-website/.env.local` into it, and runs `nice -n 15 npm run build` there. A later rebuild at **20:46:44 UTC / 02:16:44 IST** uses that same directory after preserving the newer pickup source changes.
5. `output/homepage-transfer-video-20261007/prepare.py` copies that host-generated `.next/standalone` and `.next/static` into an overlay Docker context. Its generated Dockerfile starts from the existing website image and replaces compiled files; it never runs the canonical website Dockerfile's build stages or their build arguments.
6. The retained artifact `output/homepage-transfer-video-20261007/source/.next/server/app/index.html` contains the configured GA identifier but **neither the production Pixel ID nor `fbevents.js`**. The immediately preceding pickup artifact contains both.
7. `output/homepage-transfer-video-20261007/deploy.py` checks the predecessor image, selected source hashes, the new image/build ID, generated asset hashes and the health endpoint. None of those checks asserts that Meta instrumentation still exists or operates. Matching hashes proves the intended artifact was deployed; it does not prove that artifact retained every required business feature.
8. Its `verify.cjs` exercises the India/UAE homepage, self-transfer playback, keyboard/focus handling, responsive layout and failure fallback. It has no Pixel/GA/checkout signal assertions. A healthy, visually correct release therefore passed while losing tracking.

The exact logged commands establish the environment/build/deployment chain. No inference about an individual person's intent is necessary or supported.

## Adjacent release sequence

Image creation times below are not a claim of exact public cutover times. Retained deployment receipts identify the image ancestry and successful health checks.

| Image / release | Created, 7 October IST | Retained compiled homepage Pixel |
|---|---|---|
| `7900c329…` / sovereign-homepage | 01:53:40 | Absent |
| `f1088802…` / pickup-tracking-ui | 02:03:46 | Present |
| `5c4cbc71…` / home-transfer-guide | 02:17:19 | Absent |

The current failed image's full immutable ID is `sha256:5c4cbc7107e490ac3fc05fb0a38dbfee5c6b7507f2e47773c4d227aea42dec2c`, with build ID `Sxb5N8P-_JbrnXx11c2PH`. Its immediate predecessor is `sha256:f1088802911bf54dbee20e356ee314e34cd41ba10237236e829b88fced4b2ce3`.

The earlier sovereign overlay also lacks the Pixel, demonstrating that this was a reproducible release-path weakness. The pickup build happened to restore the correct configuration before the final homepage release removed it again. It is not sufficient to add a check only to the canonical Dockerfile: the observed failing route bypasses it.

## Related configuration review

- Direct production source reads of `NEXT_PUBLIC_*` at investigation time are GA and Meta IDs. GA remained present in the failed artifact.
- `NEXT_PUBLIC_RAZORPAY_KEY_ID` exists in historical build plumbing and the local environment, but the current checkout obtains the actual Razorpay public key from the backend order-creation response in `app/api/razorpay/order/route.ts`. This investigation found no evidence that an omitted public Razorpay build value broke payments.
- The legacy `scripts/deploy-website-next-offhours.sh` is another website release entrypoint that checks basic HTTP health only. Any retained release entrypoint must use the shared artifact checks; this finding is not authorization to install or activate a scheduler.

## Root correction requirements

1. One explicit production build configuration contract, sourced from the resolved production configuration rather than silently relying on an incomplete local environment copy.
2. Fail a production build when required production instrumentation is missing or wrong. Cover direct host `npm run build` and Docker routes, with an explicitly isolated preview mode where tracking should be absent.
3. Inspect the **immutable artifact** before deploying, including overlay builds: expected production Pixel and GA, no preview flags, business routes and compiled critical features. Source/Dockerfile checks alone are insufficient.
4. Run browser smoke checks against that artifact with outgoing analytics and payment writes intercepted: initial PageView, client navigation PageView, product/checkout signals and verified-payment-only Purchase behavior. Do not emit fake live purchases to test instrumentation.
5. Preserve current source, runtime service configuration and unrelated features, then use the shared release lock for a website-only cutover. Verify the same immutable image and public browser behavior afterwards; retain a rollback artifact.
6. Make these checks the standard release commands and repository instructions. Future ad/reporting incidents must not silently pause advertising; build/release rejection is different from an advertising pause.

No engineering change can guarantee that all future regressions are impossible. The appropriate claim is that this particular missing-configuration failure becomes detectable before release, that the actual runtime is tested, and that bypasses are documented and minimized.

## Limits and business interpretation

Loss of browser instrumentation can explain underreported landing views and missing browser conversion signals from the affected release period. It does not establish how many sales were lost or prove that all poor acquisition results were caused by the bug. Earlier zero Meta counts predate this final release and cannot all be assigned to it. First-party journeys, CRM captures and provider receipts remain separate evidence. Do not backfill invented browser events or purchase attribution.

## Private evidence references

- `output/homepage-transfer-video-20261007/{prepare.py,deploy.py,verify.cjs,website-manifest.json,website-deployment.json}`
- `output/sovereign-homepage-20261007/{prepare.py,website-deployment.json}`
- `output/pickup-production-release-20261007/website-deployment.json`
- Retained generated homepage files in each release's private artifact directory.
- Codex session `rollout-2026-10-07T01-51-43-01a112e1-154d-76f2-be35-3abc6bd16663.jsonl`, relevant tool records 236 and 400. Session and frozen Compose files can contain secrets or unrelated customer material; do not publish their raw contents.
