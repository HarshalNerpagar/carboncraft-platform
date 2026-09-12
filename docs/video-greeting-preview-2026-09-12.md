# CarbonCraft YouTube greeting preview

Latest state: the tracked video and five-minute catalogue sequence are enabled
after the owner's smooth YouTube-app device test. See
`tracked-greeting-rollout-2026-09-12.md` for deployment, reporting and rollback.
The immediate sequence and owner-only experiment below are release history.

## Production release — 2026-09-12 IST

Owner approved the revised preview and requested production replacement. Deployed
the video greeting to backend and queue worker, verified healthy along with the
public API. CarbonCraft channel greeting_enabled remains true. Live first card
matches the approved image, body, CarbonCraft footer, Watch Order Process button
and YouTube URL. The following all-designs and AmEx cards are unchanged.

This is the existing in-window interactive greeting flow, so it does not depend
on Meta's approval of the separately registered marketing template. Three greeting
tests passed against both staged source and the release image, verifying card
sequence, content, image, footer, channel use and failure logging.

Release images extend the exact previous production images with only catalogue.py
and welcome_service.py. This excludes the independently staged order-confirmation
v2; both live services retain order_confirm_details_v1. Reproducible build context
and base image manifest: /tmp/carboncraft-video-greeting-release-64pusf9b.
Release tags: carboncraft-backend:video-greeting-20260912 and
carboncraft-queue-worker:video-greeting-20260912. Rollback tags:
carboncraft-backend:before-video-greeting-20260912 and
carboncraft-queue-worker:before-video-greeting-20260912.

The owner subsequently proposed delaying the two design cards by five minutes.
That timing change is under discussion; the deployed sequence still sends all
three cards immediately under the existing greeting eligibility rules.

## Owner-only delayed sequence test

Owner authorized a timing test. `scripts/preview_delayed_greeting.py` sends only
to +91 8149804558 from CarbonCraft, checks the open reply window, logs each message
and persists per-run send claims. A separate temporary worker consumes only
`arq:carboncraft:owner-greeting-preview`; production workers and greeting timing
are unchanged. Delayed cards are queued after confirmed API acceptance of the
video, due 300 seconds later, with stale-run rejection and no automatic retries
of ambiguous sends.

Run `b3b646a1-8b1e-4517-87ef-ea574f383ae1`: video accepted September 11 at
23:08:16.246838 UTC (September 12, 04:38 IST); designs due at 23:13:16.246838 UTC
(04:43 IST). Video CRM ID: `da9e03b6-cd0e-41cd-89cd-1bd7b8d9097f`.
Video delivery was confirmed. The isolated test worker was restarted at 23:08:48
UTC before the follow-up was due; the delayed Redis job remained queued with its
original due timestamp after restart.

Completed successfully: deferred job began at 23:13:16 UTC. All Designs delivered
at 23:13:18 UTC (04:43:18 IST), CRM `ca8a8511-ea23-4cfc-b6f0-40f69d1b32ed`;
AmEx Designs delivered at 23:13:20 UTC (04:43:20 IST), CRM
`10fa7142-ec24-4d82-95e0-03e808783c9f`. Delay to first design delivery was
5 minutes 2 seconds, including the API send. No failed jobs or retries. The
temporary worker was stopped/removed after completion. Customer timing remains
unchanged pending review of this owner-only experiment.

Owner also asked about measuring video clicks and redirect latency. No tracking
redirect has been implemented or substituted. Current video button still uses
the approved direct YouTube URL. A future tracking design should redirect without
waiting on analytics writes, deduplicate repeat opens and filter link scanners;
redirect requests alone are not proof of human clicks or video viewing. Mobile
YouTube app opening and redirect latency need testing before any tracking rollout.

## Latest revision: Watch Order Process

The owner requested a clearer button to complement the thumbnail's Order Guide
heading. Body and thumbnail remain the same; button is now **Watch Order Process**.
Registered `carboncraft_order_video_v2`, Meta ID `950173411476569`, en/MARKETING,
initial status PENDING. This supersedes v1 for the proposed replacement.

Sent one revised in-window interactive preview to the same owner's number from
CarbonCraft on September 12 at 04:31 IST (September 11, 23:01 UTC). CRM message
`a3269063-e5b6-4eaf-804a-84bd1584e78c`. Delivery/read confirmed. This revision
was subsequently approved and deployed as recorded above.

## Initial preview

Owner requested a replacement for the first How It Works greeting card, subject
to their review of a WhatsApp preview. Live greeting configuration is unchanged.

Video: https://youtu.be/742ZIBOSYqs
Image: https://i.ytimg.com/vi/742ZIBOSYqs/maxresdefault.jpg
The YouTube thumbnail was visually checked and matches the supplied artwork.
Button: **Watch Order Guide** (static YouTube URL).

Copy:

```
*Welcome to CarbonCraft!* 👋

Thinking about your own metal card? 💳
Watch our step-by-step video to see exactly how to place your order.

👇 *Tap below to watch the full guide on YouTube.*
```

Registered `carboncraft_order_video_v1` (Meta ID `2294245884672002`), en,
MARKETING, image header, this body, CarbonCraft footer, one static URL button.
Meta status at preview time: PENDING.

The owner opened the reply window by sending Hi. Sent one matching interactive
image/CTA preview from +91 89990 10753 to +91 8149804558 on September 12 at
04:28 IST (September 11, 22:58 UTC). Meta accepted it; CRM message
`470a8bae-db73-4867-9ea2-1a51e3c495c6` in CarbonCraft conversation
`f6fbacd8-c15b-42b4-9d1c-7bcf436336c4`. This was an in-window interactive preview,
not a send of the pending registered template. Delivery receipt confirmed at
22:58:53 UTC and read receipt at 22:58:55 UTC.

`backend/scripts/preview_video_greeting.py` keeps definition/registration and
allowlisted preview actions separate from production. It validates Meta copy and
button, sender identity, and either approval or a fresh inbound reply window.
No orders, payment records, production greeting configuration or other recipients
were changed. Replacement awaits the owner's approval of this preview. Preserve
the other two greeting cards (all designs and AmEx designs) on future activation.
