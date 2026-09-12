# Website order guide rollout — 12 September 2026

Later owner-requested revision: see [larger prompt and click-aware tracking](website-order-guide-v2-2026-09-12.md). It supersedes this release's compact invitation and seven-day suppression rule.

Owner requested the existing YouTube order guide on How It Works and a delayed website invitation, with a code checkpoint before editing and a live version to review.

## Release

- Core checkout was clean before work. Created branch `codex/order-guide-website-20260912` and explicit checkpoint commit `7345dcb` before editing; its parent `1c49363` contains the prior business changes.
- Feature commit: `10d9494`.
- Previous running website image preserved as `carboncraft-website-next:before-order-guide-20260912`, image ID `sha256:1d34d3b0a281f6544bdf5e55df4eab24e400734c91adf4c87f3d9b8642e2166e`.
- Built with the existing Compose build arguments; candidate tested on localhost:3017 before deployment. Deployed only `website-next` with `docker compose up -d --no-deps --no-build website-next` around 21:33 IST. New image `sha256:9520998af32e8930fa94879abdefaa4d64ae55cbedc0900854433a3c19ce5de5`; live health endpoint and container healthy. Temporary preview container removed.
- No Meta, CRM, WhatsApp, payment or CAPI settings changed.

## Visitor experience

How It Works now begins with the owner's thumbnail and a permanent “See the whole order process” section. The existing detailed self-transfer tutorial remains below, with native playback unchanged.

On home, catalogue, individual design, ad landing, custom and FAQ pages, a compact dismissible invitation appears after 25 eligible foreground seconds on that page. It pauses its count while the tab is hidden, another modal is open, or an input is focused. Navigation starts the eligible delay again. It never opens the video automatically or takes focus. The mobile invitation sits above the reservation bar.

Once the invitation is shown, dismissed, or the guide opened, browser localStorage suppresses further invitations for seven days. In-memory suppression covers the current app lifetime if storage is blocked; storage clearing or a different browser/device can show it again. Navigation clears a visible invitation. How It Works, checkout, card-detail collection, tracking and other non-browsing routes do not show the timed invitation.

Clicking the invitation or permanent poster opens a shared native modal with a landscape YouTube privacy-enhanced embed. Close/Escape removes the iframe and stops that player; navigation closes it. A direct YouTube fallback link remains visible. No YouTube iframe/request is added before a click. The local WebP thumbnail is 77,506 bytes and tracked in Git; it was downloaded from the owner's public YouTube thumbnail and visually matched to the supplied artwork.

Video ID: `742ZIBOSYqs`. YouTube oEmbed confirms title “Customized Metal card complete Order guide” and author CarbonCraft. The Remotion project screenshot points to a Mac directory unavailable on this VPS; no video source or spoken claims were edited or assumed audited.

## Validation and measurement limits

- Production build, TypeScript and targeted ESLint passed.
- All 12 existing isolated D01 payment/attribution tests passed.
- Desktop and mobile browser checks passed on both candidate and live public website: no initial YouTube request, poster opens correct embed URL, Escape/focus/body-scroll restoration, timed invitation, seven-day cooldown, expiry, dismissal persistence, no horizontal overflow and checkout exclusion. Analytics were intercepted and payment/Meta requests blocked to avoid polluting acquisition results.
- Those deterministic UI checks mock YouTube responses. A separate real public-site embed check loaded the correct video title and thumbnail. Direct YouTube watch-page retrieval from the VPS requested bot/sign-in verification; complete video content and sustained playback were not established by the initial checks.
- Final real-player click on the deployed page also returned YouTube's “Sign in to confirm you're not a bot” message from this VPS. The embed itself works; sustained streaming must be checked from the owner's normal device/network. Keep this limitation explicit instead of reporting a passed playback check. The direct YouTube fallback remains available.
- Existing self-transfer tutorial separately passed actual mobile/desktop playback, seeking and close/focus checks; duration 95.36 seconds, 720×1280.
- Existing `video_open` analytics distinguishes `browse_prompt` from `how_it_works_order_guide`. Opening a YouTube iframe is not a measured play/completion; no fake `video_play` is emitted. This rollout is not a randomized experiment and establishes no conversion uplift. Compare verified advance bookings and support questions with appropriately labelled observational evidence.
- Temporary scripts, screenshots and live smoke output: `/tmp/cc-order-guide/`. They contain no customer export and are not durable source artifacts.

## Review and rollback

Review `https://carboncraft.in/how-it-works#order-guide`. To see the invitation without an existing cooldown, use a fresh private window on a design page and browse for approximately 25 seconds. Keep the tab visible and input fields unfocused.

For a website-only runtime rollback from `/opt/carboncraft`:

```sh
docker image tag carboncraft-website-next:before-order-guide-20260912 carboncraft-website-next:latest
docker compose up -d --no-deps --no-build website-next
```

Then verify `/api/health` and the live page. Revert feature commit `10d9494` separately if rolling source back; do not reset away the pre-existing greeting/business changes. No live rollback was performed.
