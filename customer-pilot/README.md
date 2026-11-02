# CarbonCraft Codex workers

Private design workflow (4 October 2026): deploy `design_worker.py` together with
`design-skill/SKILL.md` and `design-skill/references/{brand-memory,creative-direction,mockups,engraving}.md`
copied from `skills/carboncraft-laser-design/`. The production sandbox cannot read the repository.
Missing skill files fail explicitly. Jobs support actual scoped references, mockup/artwork modes,
medium generation reasoning and a separate bounded visual review. See
`docs/customer-support/DESIGN-WORKFLOW-2026-10-04.md` for protocol, scope and validation.

This directory contains isolated Python standard-library workers for WhatsApp conversations and concept previews. Two chat threads can infer independently, with a separate single-flight image worker. They do not receive WhatsApp webhooks, decide recipient eligibility, send messages, create orders, charge money, or book couriers. The backend owns those decisions and must validate every returned proposal, including current ownership, conversation version, lease and recipient/channel binding.

## Runtime contract

All calls use `Authorization: Bearer <private token>` and JSON. The base URL must be HTTP on host loopback; redirects and environment proxy settings are disabled.

1. `POST /internal/customer-pilot/claim` with `{}` returns `{"job": null}` or a job containing string `id`, string `lease_token`, string `prompt`, object `schema`, an optional `images` array (up to four labelled JPEGs, each at most 400 KB), and an approved model (`gpt-6-astra`, `gpt-6.1-sol`, `gpt-6-luna`, `gpt-5.6-terra` or `gpt-5.6-luna`).
2. The worker runs one ephemeral Codex invocation, with a 45-second timeout, in a private temporary workspace containing only that turn’s bounded image inputs. Parent backend lease duration is 150 seconds.
3. `POST /internal/customer-pilot/jobs/{id}/complete` receives `{lease_token, proposal, model, latency_ms, metrics?}`. `proposal` must be a JSON object; backend schema/business validation remains mandatory.
4. Model failure sends `POST /internal/customer-pilot/jobs/{id}/fail` with `{lease_token, error_code, metrics?}`. There is no automatic model retry or paid API fallback.

A failed/ambiguous completion HTTP response is **not** followed by a fail callback or second inference. Backend lease recovery and outbound-message reconciliation must handle this state without duplicate sending. Each of the two chat threads polls every three seconds and owns one job at a time. Claim responses must explicitly contain `job`; a malformed response is an error rather than silent idleness.

`runtime_health.py` reads the official App Server `account/rateLimits/read` endpoint at startup and every five minutes, without inference. Only plan category and usage-window percentages/durations/reset times are retained. A private mode-0600, file-locked `subscription-health.json` shares the circuit state across chat and image workers. An exhausted reported window pauses new claims until a fresh quota read confirms capacity; a usage/authentication error starts a five-minute cooldown, using a later known exhausted-window reset when available. Bridge errors pause claims for 30 seconds. Claimed work is never automatically replayed. The worker leaves remaining work queued for the backend to route. Production quota exhaustion can return eligible conversations to the existing WhatsApp flow; authentication failures require staff. There is no paid inference fallback. At most the already-running two chat jobs and one image job can finish after a circuit trip.

Every 30 seconds the chat monitor posts `/internal/customer-pilot/runtime-health` with `state` (`ready`, `usage_limit`, `authentication`, `bridge_unavailable`), nullable epoch `cooldown_until`, and optional `quota` containing `plan_type`, `primary` and `secondary`. Windows contain only `used_percent`, `window_minutes`, `resets_at`. The backend timestamps this heartbeat for staff visibility. Unavailable introspection does not fabricate a remaining-token allowance; previously known cooldowns still apply.

## Configuration

| Variable | Required/default |
| --- | --- |
| `HOME` | Dedicated service account home `/var/lib/carboncraft-pilot` |
| `CUSTOMER_PILOT_BASE_URL` | Deployed service: `http://127.0.0.1:8001` (standalone worker default: port 8000) |
| `CUSTOMER_PILOT_TOKEN_FILE` | Required; private bearer-token file |
| `CUSTOMER_PILOT_CODEX_HOME` | Required; dedicated Codex directory with subscription authentication |
| `CUSTOMER_PILOT_WORK_DIR` | `$HOME/work` |
| `CUSTOMER_PILOT_CODEX_BIN` | `/usr/local/bin/carboncraft-codex` |
| `CUSTOMER_PILOT_POLL_SECONDS` | `3`, allowed range 1–60 |

Secret files must be regular files, owned by the service user, with no group/other permission bits. Symlinks are rejected. Authentication must contain ChatGPT access tokens, with `auth_mode` absent or `chatgpt`, and no nonempty `OPENAI_API_KEY`. Do not print credentials while provisioning. Authentication refresh stays within the dedicated Codex home; the backend bridge token must never be supplied in a prompt.

The child environment contains only `HOME`, `CODEX_HOME`, `PATH`, and `LANG`. Codex receives `--ignore-user-config`, `--ignore-rules`, `--ephemeral`, `--sandbox read-only`, and the explicit setting `forced_login_method="chatgpt"`. Shell, unified execution, apps, plugins, multi-agent, computer/browser use, image generation/viewing, hooks, skill search, goals and sleep tools are disabled; web search is disabled. The worker accepts up to four conversation-scoped JPEG images from the authenticated backend. The backend validates the original file, bounds dimensions/bytes, strips metadata, and labels images with their message IDs. The worker verifies digest/size, writes mode-0600 temporary files and attaches them through Codex `--image`. Those files are deleted after the turn. The `view_image` tool remains disabled; attached image input does not require it. Captions, timestamps and two levels of quoted-message context accompany the images. Customer URLs never become arbitrary fetch requests. Only exact reviewed outgoing asset URLs may be downloaded, with redirects disabled and bounded timeout/bytes. Voice/video transcription and exact photo-preserving editing remain separate capabilities.

Prompt input goes through stdin. Raw Codex stdout and stderr are captured in private temporary files only long enough to extract numeric usage/timing metrics and fixed error categories, then deleted. Routine logs contain no customer/model text. The worker reads at most 64 KB of final output and removes temporary schema/result files after each attempt. Do not enable debug output or install extra credentials, skills, MCP servers, instructions, or plugins into this runtime. `--ephemeral` avoids Codex session persistence; maintain the dedicated home as confidential because authentication and runtime diagnostic/state files may still exist there.

## Installation and service isolation

Deployment is a separate operation from adding these files. The included unit expects:

- A dedicated unprivileged `carboncraft-pilot` user/group and private `/var/lib/carboncraft-pilot` home.
- Root-owned `worker.py` and `runtime_health.py` installed at `/usr/local/lib/carboncraft-pilot/`, and a working executable at `/usr/local/bin/carboncraft-codex`. Do not point the executable into `/root`, which the service cannot access. If the CLI is a launcher, its dependencies must also be readable outside `/root`.
- User-owned mode-0600 `/var/lib/carboncraft-pilot/bridge-token` and `.codex/auth.json`, with `.codex` mode 0700.
- A reachable loopback backend implementing the contract. The bearer token must match the backend secret.

The systemd unit hides `/root` and other home directories, the entire production checkout, private audit output, and the ads checkout. Writes are confined to the private state directory plus the service's private temporary directory. It drops capabilities and prevents privilege elevation. The worker cannot edit its installed code. `KillMode=control-group` terminates an outstanding Codex process if the service is stopped.

`python3 worker.py --check` validates local configuration, credential shape/permissions, and binary availability without HTTP calls or inference. It does not prove token validity, model availability, provider eligibility, or runtime performance.

`python3 worker.py --once` claims at most one job and **can run a real subscription inference**. This is not a dry run and can result in a backend-approved message if the backend is in sending mode. Keep test recipients and simulated commercial actions enforced on the backend before using it. No test inference or deployment is performed by this repository's unit tests.

## Offline verification

From the repository root:

```sh
python3 -m unittest discover -s customer-pilot -p test_worker.py -v
```

Tests mock both inference and bridge calls. They cover environment/credential isolation, subscription-only authentication, disabled tools, model allowlisting, timeout process-group cleanup, invalid/oversized output, completion and failure contracts, no inference retry on ambiguous completion, and log redaction. They do not replace an end-to-end founder-message test, a real authentication check, or backend authorization tests.


## Custom-preview worker (29 September update)

`design_worker.py` runs separately under `carboncraft-pilot-design.service`, using the same scoped loopback bridge and subscription authentication. Install the immutable approved blank PNGs and registry under `/usr/local/lib/carboncraft-pilot/design-assets/`, plus the official `codex-code-mode-host` companion next to the Codex binary. Only builtin image generation and its code-mode host are enabled in this worker; no paid API fallback. Its image subprocess timeout is 240 seconds with a 330-second backend lease. It receives a bounded brief/finish only, never the destination or full chat. `POST /designs/claim`, `/designs/{id}/complete` and `/designs/{id}/fail` use the existing private bearer credential. Exact generation provenance and selected images are archived under the private service home.

The chat worker remains tool-free. Schema `design_request` asks the backend to queue an asynchronous concept; it does not execute a tool itself. The backend owns scope, stale-job cancellation, image validation and durable send. See `docs/customer-support/UNDERSTANDING-AND-SAMPLES-2026-09-29.md` for measured capability and limitations.

## Usage optimisation and guide-first introduction

The gateway supplies reviewed `developer_instructions` separately from compact customer `prompt` data. Both count in recorded input bytes. Schema titles are removed without changing validation constraints. No customer context moves into developer instructions, and each inference still uses a private ephemeral workspace. Astra low and the subscription-only boundary remain unchanged; cache reuse is measured rather than assumed.

Claim can now perform one deterministic guide/payment send without inference; its HTTP timeout matches completion's 180-second transport tolerance. Confirmed payment actions retain the same quote, ownership, revision and outbox guards. `welcome_video=true` with `welcome_delay_seconds=180` sends the existing order-guide thumbnail/video link first and queues Mira's first response for three minutes after provider-accepted guide delivery. Waiting uses database scheduling, not a sleeping worker/model. New messages join the first response without restarting the timer; STOP/takeover cancel it. The guide never marks the customer's initial photo/question as answered.

Chat/design jobs include a server-issued accounting attempt ID and token. Report bounded numeric usage to `/attempts/{id}/usage` before completing or failing the business job. This endpoint never revives cancelled work. Chat workers check `/attempts/{id}/status` before inference and at three-second process wait intervals; a stale job is stopped and its available usage retained. Status outages do not bypass the final delivery guards or restart inference.

Receipts are atomically spooled under private `usage-receipts/` and retried by the monitor. Invalid receipts are quarantined with `.invalid`; logs contain fixed codes and numeric counters only. Successful design jobs report available text counters, but image-generation allowance weighting is not inferred from them. The dashboard's attempt breakdown overlaps the legacy totals and must never be added to them. Account allowance snapshots are retained separately, bounded to 4,096 points. Migration: `customer_pilot_usage_001`.

## Real-photo lane (preview studio)

A design job whose `render` is `real_photo_laser` or `real_photo_colour` never reaches Codex: `design_worker.py` runs
`python -m studio` (package in `studio/`, own venv, hash-verified models, 60 s limit, killed as a process group) on the
first reference and composites the customer's own pixels onto the approved blank. The back, chip and everything outside the
art area are asserted identical to the master on the saved PNG. Errors: `design_source_low_res`, `design_source_no_face`,
`design_studio_failed`. Deployment, memory sizing and rollback: `studio/DEPLOY.md`.

| Variable | Default |
| --- | --- |
| `STUDIO_PYTHON` | `/usr/local/lib/carboncraft-pilot/studio-venv/bin/python` |
| `STUDIO_MODELS` | `/usr/local/lib/carboncraft-pilot/studio-models` |
| `CUSTOMER_PILOT_DESIGN_SLOTS` | `1`, maximum `3` parallel claim loops |

A failed generated attempt writes `design-previews/<job>/attempt-N/failure.json` (mode 0600: error code, event types, redacted
stderr tail). When the model reports no usable image path the worker recovers the newest image of its own Codex thread under
`generated_images/<thread_id>/` and logs `design_output_recovered`.
