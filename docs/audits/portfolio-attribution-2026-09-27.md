# Portfolio entrant attribution — 27 September 2026

Scope: necessary website attribution support for the founder-authorized India portfolio continuation. Added the two bounded D02 creative keys `name-crown-p27` and `scrooge-p27` to the existing WhatsApp assistance decorator and its old-marker replacement expression. Original first-touch capture, payment handling, prices and CAPI are unchanged. This is not implementation of the deferred customer journey architecture.

Verification: 29 isolated acquisition/payment tests passed, TypeScript passed, production Docker build passed. Website-only deployment used `docker compose up -d --no-deps website-next`. Running image `sha256:abe4c4d9942812088411d2eaecad174d543c5e6f7608bbb74ea074bd9d01328d` read back healthy. Rollback image retained as `carboncraft-website-next:before-portfolio-20260927` (prior running image `sha256:5605c69a79b7a6d54ede0f8aca1fda2720aeff4ccfe71e1249c20d0cadbfffd3`).

Live 390px browser verification passed both creative keys through catalogue → a different product → checkout. The original raw IDs and creative label persisted, pointer interaction decorated WhatsApp help correctly, no Purchase emitted before payment, and no runtime errors occurred. Tests used synthetic ad IDs, intercepted first-party tracking and all non-GET/external tracking calls, and made no gateway transaction or WhatsApp navigation. Actual prepared ad-ID verification remains part of the parent launch readback. Result file: `/tmp/cc-portfolio-live-browser-result.json`.

No backend, CRM, database, ad setting, scheduler or customer-message changes were made by this website deployment. Unrelated untracked core work was preserved.
