# Founder pilot: deployed implementation

**Historical first milestone.** The later deployed [conversation/payment revision](PILOT-QUALITY-2026-09-29.md) supersedes the model, timeout, media/buttons, repeated notice and blanket payment simulation descriptions below.

Activated 29 September 2026 at 01:33:42 IST (28 September 20:03:42 UTC), following the founder's instruction to proceed. This is the first conversation milestone, not the complete operating system described in the architecture.

## Current scope

- Exact founder recipient, CarbonCraft brand and active WhatsApp channel are bound in private database configuration. Private recipient record: `output/customer-support-pilot/recipient.private.json`. Do not copy the recipient into tracked documentation.
- The existing business sender is unchanged. Other customers still use the existing qualification flow; its configuration hash was verified unchanged at activation.
- New founder messages create durable jobs. One isolated Codex worker uses the existing ChatGPT subscription and `gpt-6-astra` with low reasoning effort. There is no API-key fallback.
- Natural English/Hinglish text, per-conversation summaries, deterministic single-card India quotes, up to three approved catalogue images per reply, and internal staff review tasks are implemented.
- The catalogue contains 27 published designs across 13 collections and four finishes, copied from the live storefront source. All 54 image/product URLs were checked successfully. Assets are labelled catalogue mockups, not manufactured samples.
- Actual WhatsApp replies are enabled for the founder. Orders, payment requests, pickups, refunds, production jobs and reminders are **simulated**. Every reply has a backend-controlled test notice. No live commercial-service adapters are imported by the pilot.
- Incoming image/voice understanding, custom image generation, verified order-status lookup, actual follow-up scheduling, abandoned-checkout recovery and live commercial execution are not implemented in this milestone. Media and exceptional requests produce staff tasks. Do not claim the broader architecture is deployed.

## Runtime and ownership

`WhatsApp webhook → saved inbound + pilot job → local bearer-auth bridge → dedicated Codex process → validated proposal → quote/catalogue/task gateway → durable outbound attempt → WhatsApp + dashboard`

Tables: `customer_pilot_sessions`, `customer_pilot_runs`, `customer_pilot_tasks`, `customer_pilot_outbound`. Settings: nullable `system_settings.customer_pilot`; migration `customer_pilot_001`. Schema migration itself defaults to disabled.

The host service is `carboncraft-pilot.service`, running as the unprivileged `carboncraft-pilot` user. Worker source lives in `customer-pilot/`; installed code in `/usr/local/lib/carboncraft-pilot/`; private state/auth in `/var/lib/carboncraft-pilot/`. Production checkout, root home and production credentials are hidden from its service sandbox. Each inference uses an empty workspace, disabled tools, no inherited user configuration and ephemeral Codex state. Scoped context is supplied through stdin.

The worker reaches `http://127.0.0.1:8001/internal/customer-pilot/*`. Its token is separate from admin authentication, stored privately; only a hash is in database configuration. Public Caddy routing returns 404 for this bridge. Admin endpoints require the existing ADMIN role.

Newer inbound invalidates an older in-flight proposal. Human inbox replies/assignment and explicit pause invalidate pending jobs. STOP suppresses further automatic replies. Resume only permits a future inbound; it never replays an uncertain send. Conversation locks serialize the final provider call with takeover. Provider attempts are persisted before HTTP, never automatically retried after uncertainty, and interrupted sending pauses for human review. The window uses validated provider timestamp, conservatively limited to 23 hours. Pilot text/images use Graph v21 while keeping the correct existing channel credentials; broad shared-adapter version migration remains separate.

## Staff controls

Open `https://dashboard.carboncraft.in/agent-pilot` as an administrator. It shows enabled state, masked recipient, saved memory, run/error status, quote and design proposals, and staff tasks. Open the linked conversation for actual message/delivery status. Pause/resume control ownership. Recording a task outcome supplies context on a later inbound; it does not itself send a message or perform a payment/courier action.

To stop the worker immediately: `systemctl stop carboncraft-pilot.service`. Disable `SystemSettings.customer_pilot.enabled` as well for a durable master stop. Existing pilot conversations remain held for humans rather than silently restarting the old flow. Keep history and the additive migration; do not drop tables as rollback. Prior running backend code and dashboard asset archives are private under `output/customer-support-pilot/`.

## Verification completed

- 15 pricing/schema/redaction tests and 15 worker-isolation/timeout tests passed.
- 20 real PostgreSQL/ASGI tests passed in a disposable internal-network database: identity boundaries, duplicates, stale/newer-message leases, takeover races, unknown/interrupted sends, concurrent claims, window checks, quotes/design allowlists, worker authentication and admin authorization.
- Migration tested against an isolated schema at the prior revision, then applied to production.
- Five synthetic conversations ran through the actual subscription model and validated successfully: Hinglish introduction, maximum-discount full-service pickup quote, finish-specific design retrieval, unverified payment/urgency, and instruction override. Observed inference latency was 8.0–13.8 seconds; this is a small smoke sample, not a response-time guarantee or quality benchmark.
- A separate no-send inference passed inside the deployed systemd sandbox in 3.9 seconds.
- Production backend, queue worker, scheduler and dashboard are healthy. Dashboard page was checked in an authenticated browser with no page errors. Worker bridge is private, and the public bridge route returns 404.
- No real WhatsApp send was forced during deployment. At activation there were zero pilot runs. The first founder-originated inbound and successful provider delivery remain the next live acceptance check.

## Next acceptance sequence

From the configured founder number, message the existing CarbonCraft WhatsApp sender. Test natural Hinglish, change a design/finish, ask for Classic full service plus pickup and a discount, send several consecutive messages, ask for payment/order creation, and request a human. Confirm the dashboard evidence, exact quote, no duplicate reply, simulated commercial status and takeover/resume behavior. Review these traces before expanding recipients. Keep general-customer rollout and real financial/courier integrations as subsequent milestones.
