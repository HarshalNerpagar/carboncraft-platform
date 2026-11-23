# Private forward-pickup OTP bridge

This host-only service gives the trusted CarbonCraft backend four bounded OTP
operations. It cannot create a shipment, send a customer message, log in to an
arbitrary account, or accept a caller-selected provider URL. Root credentials and
browser device state stay encrypted under `/var/lib/carboncraft-shiprocket`.

`GET /status` checks the connected seller identity without sending an OTP.
`POST /otp/request` accepts the backend-created challenge UUID, exact provider
location ID/name/phone, immutable address digest and UTC expiry (at most 10 minutes).
`POST /otp/verify` accepts that UUID and the customer's genuine six-digit courier
code. `POST /otp/release` clears only completed or expired known challenges.
`POST /otp/resend` accepts the current challenge UUID plus a fresh durable
`resend_id` UUID. It rechecks the original stored phone/location and requests
another genuine code for that same phone. Duplicate resend IDs cannot send again;
there must be 60 seconds between sends and at most three total sends per challenge.
The original ten-minute expiry and five-code-attempt budget are preserved.

The broker independently checks location identity and its company scope. Only a
literal provider `verified:true` authorizes activation. For the code-confirmation
operation, the actual dashboard also explicitly uses literal `success:true` as
successful phone verification; that response is accepted if there is no false
verification flag or error. Activation is considered
complete only after an exact location read proves `phone_verified=1`. Empty HTTP
success is ambiguous. An ambiguous mutation blocks the account slot and cannot
be silently resent. Wrong-code attempts are limited to five per challenge.
There is one account-wide challenge and at least 60 seconds between sends.

Deployment creates a root-only virtual environment in the private state directory,
installs `requirements.txt`, and reuses the existing verified-device Chromium
153 executable under `/root/.cache/ms-playwright/chromium-1243`. A different
`SHIPROCKET_BROWSER_EXECUTABLE` can be set in the service environment deliberately;
changing browser major version may trigger normal provider MFA. Install the
provided systemd unit and create a random root-only
`broker-token` file; pass its value only to the backend's
`SR_PICKUP_BROKER_TOKEN` and `http://172.18.0.1:8756` as `SR_PICKUP_BROKER_URL`.
The Docker bridge gateway must still be 172.18.0.1. No Caddy/public route exists.
Block port 8756 from interfaces other than the CarbonCraft Docker bridge; bearer
authentication is additionally required on every operation, including health.

Before allowing a live trial, run
`python3 scripts/check-shiprocket-broker-network.py --configure-firewall` from
the repository root. This adds only a rule from the CarbonCraft Docker bridge
subnet/interface to its gateway on 8756 and verifies authenticated health from
API, queue and scheduler containers. It also verifies rejection of invalid bearer
tokens. Run the check without the flag after each recreation; a healthy host
service alone does not prove Docker-to-host reachability.

Shiprocket's dashboard opens code entry on a successful send HTTP response,
including when `verified` is omitted. That response means only that the customer
may enter a code; it never supplies phone-verification proof. Activation still
requires a genuine successful code confirmation and exact location readback.
Send contract diagnostics record only HTTP/application status and boolean flags,
never response bodies, echoed codes or contact data. Transport failures and server
errors retain the uncertain account slot and cannot silently send again.

Renewal uses the normal seller email/password browser UI and real CAPTCHA, with
legitimately verified device cookies. It runs only after authentication rejection
before a mutation, when there is no pending customer challenge, and at most once
per ten minutes. Renewal runs in a private background thread with a separate
cross-process authentication lock. The triggering request returns
`login_required` immediately without writing an OTP challenge or sending a late
OTP; health returns `renewing` while login runs. The backend can retry the known
no-effect request after health is connected. A new MFA/CAPTCHA challenge returns
`login_required`; it does not
bypass provider security or discard pending work. No OTP is ever written to the
journal. The current fresh-customer provider contract still needs the founder's
controlled live form test before automatic production enrollment.

Primary contract evidence: the actual
[legacy dashboard source](https://app.shiprocket.in/app/js/app-2-2-30-103.js)
contains `handleVerifyOtp`, posting `settings/confirm/otp` with `module:"1"` and
branching on `res.success` before acknowledging phone verification. Its
`verifyPhone` already-verified branch posts `number_verified:true` to
`settings/company/editpickupcode`; the broker always additionally requires an
independent matching location read. The send operation's `success:true` alone
does not count as completed phone verification.

A challenge whose outcome stays uncertain past its expiry holds the account slot until an operator reconciles
it. `POST /otp/request` then answers `reconcile_required` (not `busy`: waiting cannot free it) and `GET /status`
reports `reconcile_required: true`; the backend stops that intent, shows a clear paused state and raises an owed
item for the founder. Reconcile on the host (never sends a code, never activates a location):

    /var/lib/carboncraft-shiprocket/venv/bin/python /usr/local/lib/carboncraft-shiprocket-broker/broker.py --reconcile
    ... --reconcile --apply                    # reads the location with the seller session: verified or expired
    ... --reconcile --apply --without-lookup   # session needs a login: mark it expired (the old code is long dead)

The service writes one JSON event line per call to the journal (`journalctl -u carboncraft-shiprocket-broker`):
states, 8-character challenge prefixes, location ids and exception type names only, never phones, codes or bodies.

Offline checks: `python -m unittest discover -s shiprocket-broker -p 'test_*.py'`.
