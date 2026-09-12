# Larger order-guide invitation and click-aware suppression

Later copy revision, 12 September around 22:09 IST: owner requested fewer words. Feature `4a7c467` removes “Before you order”, the large “Your metal card, explained.” headline and the explanatory sentence. The popup now contains a small “How to order” heading, the thumbnail and “Watch the full order process” button. How It Works and all tracking/reappearance rules remain unchanged. Production build, lint and 390px/1440px browser layout checks passed before website-only deployment. Prior runtime image: `carboncraft-website-next:before-guide-copy-20260912`.

12 September 2026, owner-authorized revision. Supersedes the initial compact prompt and seven-day suppression rule. How It Works keeps its approved layout.

## What changed

The invitation is now a large rounded card with a full-width thumbnail, clear heading, close button and full-width Watch action. At 390×844 it measures approximately 366×398, sits above the mobile reservation bar and does not take focus or automatically open the player. Short screens cap its height with internal scrolling. The eligible 25-second foreground delay and checkout/order-route exclusions remain.

Three events are recorded independently:

| Event | Meaning |
| --- | --- |
| `order_guide_prompt_shown` | Timed invitation rendered on a qualifying browsing page. |
| `order_guide_prompt_dismissed` | User pressed the invitation's close button. |
| `video_open`, id `742ZIBOSYqs` | User selected Watch, either from the prompt or How It Works. Context identifies the source. Modified/middle clicks on the How It Works link are included. |

A click is not proof of playback, completion, resolved doubts or a purchase. No `video_play` is fabricated for this YouTube embed. Existing first-party beacons carry the browsing session and available UTMs to `website_events`; the API now accepts the two new prompt events. Analytics delivery remains best effort and independent of whether the player opens. No new CRM customer identity or WhatsApp link association is inferred.

## Return-visit behaviour

- Showing/dismissing the invitation marks only the current analytics visit as shown, using sessionStorage. It does not set the clicked flag. Navigation or refresh in that visit does not repeatedly show it.
- A new tab with fresh sessionStorage, or a subsequent page load/navigation after the analytics session's 30-minute inactivity gap, can receive another invitation if Watch was never clicked. Staying on the same page without navigating does not automatically restart a dismissed prompt after 30 minutes.
- A Watch click sets a video-specific localStorage flag, without the former seven-day expiry. It suppresses future invitations in that browser while storage remains available. A storage event hides an already-visible invitation in another tab.
- Browser storage clearing, private sessions and different devices cannot share this anonymous preference. If storage is blocked, in-memory state preserves suppression during the current app lifetime; reloads may show the invitation again.
- The old `cc:order-guide:shown:v1` value combined impressions, dismissals and clicks. It is deliberately not converted into a clicked flag because that would invent a user action. Such users may see the revised prompt again.

## WhatsApp reference

Inspected `greeting_click_tracking.py` and `message_link_tracking.py`. Their signed greeting token ties an estimated human redirect request to an actual sent greeting and its message badge; bot, HEAD and prefetch classifications are separate. A website visitor is not automatically that WhatsApp customer. Website tracking uses its own anonymous session instead of copying message IDs or creating misleading clicked badges. WhatsApp tracking and greeting sends remain unchanged.

## Verification and release

- Pre-edit checkpoint: `642b3de`; feature commit: `382d89b`.
- Production build, TypeScript, targeted ESLint, four new browser-preference tests and all 12 existing D01 payment/attribution tests passed.
- Staged backend ingestion tested with a fake database: shown/dismissed/open accepted as distinct rows with no money value; bot requests dropped. No customer rows or analytics test rows were inserted. Deployed module SHA-256 matched staged source.
- Candidate mobile/desktop browser checks passed: larger thumbnail decoded, no initial YouTube iframe, distinct event emission, dismissal not counted as click, same-visit suppression, return after inactivity, new-tab return, Watch suppression across tabs and later visits, and checkout exclusion. External player and analytics destinations were mocked to prevent test traffic becoming acquisition data. Full YouTube playback retains the VPS bot-check limitation from the original rollout.
- The same mobile/desktop checks passed after deployment against `https://carboncraft.in`, with no browser JavaScript errors. Live results are saved in `/tmp/cc-order-guide-v2/live-result.json`.
- Website and backend deployed around 22:00 IST. Backend image extends the exact prior running image and replaces only `/app/app/api/website/events.py`; queue worker was not restarted. Both services healthy. The first health request during restart timed out; the subsequent public health check succeeded.
- Backend image: `sha256:ec40e545d63d4de445cfd704b8916e70db8e94d90917cd0a4a48c92429bbf27d`. Website image: `sha256:e1bac097494f775d20c0d79b5c3ba8c80817cc72f177bdc980981ff16521eeab`.
- Temporary isolated browser tests, results and screenshots: `/tmp/cc-order-guide-v2/`. New event counts are queryable in `website_events`; this release does not add a dedicated cockpit chart or named-customer badge.

## Reporting

Report the three event counts and distinct session IDs separately, filtering `brands.slug='carboncraft'` and `meta->>'id'='742ZIBOSYqs'`, bounded by the requested time window. Group by `event` and `meta->>'context'`. For prompt click-through, match `browse_prompt` opens to sessions with a recorded shown event; do not divide all How It Works opens by prompt displays. Returning sessions are not unique people. Do not treat an absent click event as certain non-viewing when collection may have failed.

## Rollback

Previous images: `carboncraft-website-next:before-order-guide-v2-20260912` and `carboncraft-backend:before-order-guide-v2-20260912`. From `/opt/carboncraft`:

```sh
docker image tag carboncraft-website-next:before-order-guide-v2-20260912 carboncraft-website-next:latest
docker image tag carboncraft-backend:before-order-guide-v2-20260912 carboncraft-backend:latest
docker compose up -d --no-deps --no-build backend website-next
```

Verify service/public health after rollback; separately revert `382d89b` if reverting source. Do not reset earlier business or greeting changes. No rollback performed.
