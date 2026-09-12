# Greeting catalogue click tracking

Both delayed CarbonCraft greeting cards now use first-party signed redirects:
`designs` opens https://carboncraft.in/designs and `amex` opens
https://metalexpress.in. The five-minute schedule, images, text, button labels,
single-attempt send claims and duplicate suppression remain in place.

A v2 token signs the destination kind along with the existing random sequence ID,
timestamp and preview flag. Only the two fixed catalogue destinations are allowed.
Existing v1 video tokens retain their destination, signatures and lifetime.
No customer identity or arbitrary redirect destination appears in the token.

Each kind has a separate analytics campaign, so clicks for a shared sequence ID
cannot light up the other cards. Both the batched message API and live websocket
updates use this separation. The existing CRM component displays No click recorded
or Link opened, including counts/timestamps. Legacy direct-link messages have no
indicator and cannot be retroactively instrumented on recipients' devices.

Admin reporting supports `/api/v1/greeting-links/report?kind=designs` and
`?kind=amex`; omitting kind retains the video report. Counts estimate link opens,
not unique people or completed views. Preview/prefetch/bot filtering and preview
report exclusion are unchanged. Analytics writes occur after the 302 response.

## Verification and release

- 32 isolated regression tests passed against the final backend image: signed
  destination tampering, backward compatibility, separate message/report counts,
  redirect before analytics (including database failure), delayed sends, matching
  send/log/event identities, duplicate suppression and single-attempt behavior.
- Live public preview URLs returned the correct three destinations. Clicking
  designs changed only its count; clicking AmEx then changed only that count.
  Preview events were confirmed excluded from normal customer reports. No customer
  messages or orders were created for this check.
- Backend deployed before queue worker so new catalogue URLs are supported before
  any sender uses them. Four feature modules were overlaid on prior running images;
  the inbox/order integration, enabled greeting sequence and live confirmation v1
  are preserved. No dashboard build or database migration was needed.
- Images: `carboncraft-backend:design-link-tracking-20260912` and
  `carboncraft-queue-worker:design-link-tracking-20260912`. Prior image tags use
  `before-design-link-tracking-20260912`. After v2 links are sent, retain v2 redirect
  support even if reverting the sender; reverting the public handler would break
  already-delivered catalogue links.
