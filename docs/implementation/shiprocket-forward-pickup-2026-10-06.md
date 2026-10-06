# Forward customer-to-workshop pickup: research and implementation contract

6 October 2026. Research and account checks only; this is not a deployed customer
booking or OTP feature. No courier, IVR call, new pickup location or customer
message was generated. After the founder supplied the seller login number, one
normal account-login OTP was requested through Shiprocket's browser UI. A genuine
courier-verification request was then tested for the account owner; Shiprocket
returned `verified:true` for that already verified phone.

## Founder direction

Keep forward shipping: register the customer's real collection address/contact,
then deliver to the CarbonCraft workshop. The founder rejected switching to
reverse couriers because of their experienced service quality and delivery time.
The founder authorized using a CRM address for feasibility testing. Retain the
customer's actual phone; do not substitute a business number or assert verification
to bypass Shiprocket's proof-of-control step.

Desired behavior: the customer confirms the collection address and readiness in
the existing secure order form, completes any Shiprocket courier verification in
that same form, and a durable worker creates the forward order, AWB, label and
pickup. The CRM shows collection and inbound tracking separately from outbound
finished-card delivery. Routine staff address calls should become unnecessary for
customers completing this workflow.

## Verified current behavior

Source and live backend SHA256 match for `shipping_service.py`,
`shiprocket_client.py`, `order_pickup_workflow.py` and `api/website/shipping.py`.

- Public `/pickup` submits contact/address data with no CarbonCraft order binding.
- `ShippingService._create_pickup()` calls external `settings/company/addpickup`,
  then `orders/create/adhoc` with the workshop as delivery destination.
- It does not assign an AWB, generate a label, schedule pickup, persist an inbound
  shipment, or connect provider tracking to a CRM order.
- The CRM has a separate `verify_address` phone-call gate followed by manual
  `ready_for_booking` and booking-reference recording. Removing provider OTP
  overhead alone does not remove this local manual gate.
- Pickup location nicknames use name + phone. An address change can reuse an old
  location. Reconcile the exact normalized address/contact version instead.
- Generic provider transport retries include mutations. An uncertain create/AWB/
  pickup result must be reconciled before another request.

Relevant sources:

- `backend/app/services/shipping_service.py`
- `backend/app/integrations/shiprocket_client.py`
- `backend/app/services/order_pickup_workflow.py`
- `backend/app/api/admin/customer_pilot.py`
- `dashboard/src/components/PickupQueue.tsx`
- `new-website/components/shipping/ShipmentForm.tsx`
- `new-website/app/card-details/[token]/page.tsx`

## Live account evidence

External API authentication succeeded. There are **321** pickup locations:
**274** with `phone_verified=1`, **47** with `phone_verified=0`. The configured
workshop is PIN **422003**, provider location **7956702**, verified phone. Address
registration success is not proof that an unverified location can be fulfilled.

The bounded recent-orders response contained 46 orders. One had an unverified
pickup location, `NEW` status and no AWB. This establishes order creation, not an
OTP exemption for AWB assignment or collection. The referenced order is historical;
it was not reused for a new collection.

CRM inspection found nine paid pickup tasks at `verify_address` and one unresolved
DTDC trial. No task had a recorded `ready_for_booking` confirmation. The DTDC trial
is excluded from Shiprocket testing to avoid another collection for that order.
The test route **160036 → 422003** comes from an eligible paid CRM pickup request;
only its PIN was used for the serviceability check.

At 20:54 IST the forward check returned **seven** courier options. Examples:
Delhivery Air, ₹107.72 with a three-day estimate; DTDC Surface, ₹97.72 with a
four-day estimate; DTDC Air 500gm, ₹120.42 with a four-day estimate. These are
provider rate/ETA responses, not guaranteed dates or confirmed pickup availability.

The forward preflight script explicitly sends `is_return=0` and a positive
`declared_value`. On this account, supplying `is_return=0` without a declared value
returned an application-level `status=400`, “Order value needs to be greater than
zero”, inside an HTTP-success response. Omitting that flag returned forward
couriers. Do not interpret HTTP 200 alone as provider success.

Read-only preflight:

```sh
docker exec -i carboncraft_backend python - \
  --pickup-pincode 160036 --delivery-pincode 422003 \
  --declared-value 100 < backend/scripts/shiprocket_pickup_preflight.py
```

The value here reproduces the existing inbound service's ₹100 declaration for
feasibility checking. It is not a new approved valuation policy or a customer COD
amount. The tool never creates, verifies or books anything and prints no customer
contacts or credentials.

## OTP contract found in the actual dashboard

The official public collection has 93 requests and no documented seller pickup-
address OTP send/verify endpoint. Vendor/supplier address tagging is documented,
but no verification exemption is documented. A returned `phone_verified=0` proves
location creation only.

The current dashboard's publicly served code contains genuine OTP operations:

| Step | Authenticated dashboard route and body |
|---|---|
| Request courier code | `POST settings/update/shipping-phone` with `phone`, `module:"1"`, `is_web:1` |
| Verify code | `POST settings/confirm/otp` with `otp`, `address_id`, `module:"1"` |
| Resend | `GET settings/resend/otp`, with the dashboard's normal web parameters |
| Update verified location | Modern UI calls `PATCH settings/company/editpickupcode` after successful OTP, passing the exact location `id`, `phone`, `pickup_location_new` and `number_verified:true` |

Dashboard base: **`https://apiv2.shiprocket.co/v1/`**. This differs from the
supported external base `https://apiv2.shiprocket.in/v1/external`. These routes are
observed internal dashboard contracts, not a supported public integration promise.
Never set `number_verified:true` without the preceding genuine successful
verification. Confirm the exact location's verified state by reading it again.

The older controller binds `address_id` explicitly. The current modal submits an
empty `address_id`, then updates the selected location after verification. Send/
resend expose no clear per-customer challenge ID. Account/session-wide challenge
state is a serious possibility, not a verified fact. Concurrent verification must
remain disabled until two isolated challenge flows are tested. Initially reserve
one active verification per dashboard identity, release on completed/expired
challenge, and queue the others without duplicate sends.

IVR verification is also exposed in dashboard code, but still involves the
customer answering the call; it does not make phone ownership autonomous.

Observed source bundles:

- [Legacy dashboard application](https://app.shiprocket.in/app/js/app-2-2-30-103.js)
- Modern seller bundle chain: `main-P6XLO5P7.js` → `chunk-SZ4VEDWI.js` →
  `chunk-GG2KIX4F.js` → `chunk-HAR3Z4B7.js` → `chunk-SAZ3R2MA.js`.
- Environment/HTTP modules: `chunk-IHVQHN4I.js`, `chunk-6MZ6FFYH.js`.

Initial login test: configured VPS credentials were accepted by the external API
but rejected by the dashboard with **“Please use external API to login.”** The
configured identity is API-only. A genuine full dashboard account/session is
required to validate these operations. That initial API-user attempt triggered no
OTP and changed no verification flag. Its research browser was closed.

The founder subsequently clarified that the full seller dashboard is accessed
using mobile-number OTP login. Normal owner login can establish a reusable session;
its actual account number and login code are needed for the authenticated trial.
The seller-login challenge is distinct from each customer's courier-address code.
Reauthentication after expiry must remain visible in the CRM rather than silently
leaving customer verification jobs pending.

The subsequent normal `/newlogin` UI accepted the founder's supplied account
number and displayed the six-digit OTP step with a 30-second resend countdown.
The founder supplied the code and the normal browser submitted it. The login
validation returned HTTP 200, but dashboard bootstrap failed: an initial
`users/one_signal` request returned 401, and the preflight for
`auth/login/user?is_web=1` returned 403. The seller app cleared the session and
redirected to `/newlogin?routestate=seller%2Fhome`. These are observed HTTP results;
the reason for the rejected bootstrap is not yet established. No login retry or
second OTP was requested. The code itself is not part of documentation, evidence
files or customer context.

Subsequent authenticated server requests using the genuine owner login session
succeeded: `auth/login/user?is_web=1` returned HTTP 200 and the exact company ID
matched the existing external API account; `settings/company/pickup-address`
returned HTTP 200. The browser bootstrap failure therefore did not mean the
owner's login token was invalid. The observed browser failures include a rejected
CORS preflight; their provider-side cause remains unproved. No storage guard or
authorization check was disabled or overridden.

The genuine `settings/update/shipping-phone` operation was tested once for the
authenticated owner's own phone. It returned HTTP 200 with **`verified:true`**.
The trial stopped at `already_verified`; no code-confirmation call or verified-
location PATCH was performed. This proves authenticated access and the already-
verified branch on this account. It does not prove a new customer's OTP challenge,
challenge isolation, location activation, or physical collection.

Session headers are encrypted under a root-only private state directory; the
owner's login code is not stored. The operator probe validates account identity
before acting, sends only to that authenticated owner's number, writes uncertain
state before any mutation and refuses to repeat an existing request. It cannot
create shipments or edit locations. Raw provider bodies, codes and credentials
are excluded from its output and durable trial record.

```sh
python3 scripts/shiprocket_dashboard_probe.py status
python3 scripts/shiprocket_dashboard_probe.py request-courier-otp
```

These are research operations using an observed dashboard contract. They are not
exposed as a public API or enabled automatically for customers. Six offline
safety tests passed: identity mismatch, duplicate request, empty HTTP success,
server ambiguity, lost response, confirmation evidence and OTP-echo redaction.

## Seller email/password renewal research

The founder asked whether seller-session expiry can be recovered using email and
password. The live `/newlogin` page's Email option displays email/password fields
and a Forgot Password link. The authenticated owner's account has a confirmed
main email, different from the configured API-user email, and currently reports
`is_mfa_enabled=0`. These are account settings, not proof that a known password
exists or that every future login is free of extra security checks.

The current login component posts normal seller email/password login to
`https://apiv2.shiprocket.co/v1/auth/login`, with `email`, `password`,
`company_id`, `device_id`, `is_web:1` and a genuine browser-generated
`captcha_token`. It also handles MFA responses. This is a different flow from
the external API-user authentication, which cannot replace the owner session for
the observed OTP operations.

Use encrypted genuine seller credentials and the normal login flow for renewal,
with an account-identity check before accepting any token. The completed bounded
test below establishes preserved-device password renewal. Browser CAPTCHA,
account challenges or future MFA cannot be assumed skippable. No password reset
or account security change was made. A forgotten password can be set through
Shiprocket's normal recovery page by the owner.

The founder later supplied a different email/password with a screenshot reporting
“Please use external API to login.” Controlled authentication succeeded on the
external API. Its company identity and registered-location company scope differ
from the connected owner/CRM account; the response contained 28 pickup addresses
and did not contain the currently configured workshop location 7956702. This is
both an API-user versus seller-login distinction and an account-selection issue.
No existing integration credentials were replaced. The supplied password/token
and customer addresses are not stored in this document. The founder's subsequent
connected-main-account credentials resolve the login test in favor of the existing
CRM account; no account migration was performed.

The founder then supplied the connected main seller login. The genuine browser
email/password flow returned HTTP 200 and displayed a two-factor challenge. Its
normal login response, as read from the application's own pending user state,
reports `is_mfa_enabled:false`, **`forced_mfa:true`**,
**`mfa_reason:"device_change"`**, and no authenticated token yet. Thus the password
is accepted, but the fresh browser cannot obtain a seller session until the
provider's new-device verification completes. This overrides any inference that
the profile's disabled-MFA setting guarantees OTP-free password login.

Preserve the legitimately verified browser/device cookies and test subsequent
normal password login with that same state before claiming unattended renewal.
Do not disable MFA, fabricate a trusted-device cookie or use a pending challenge
as an authenticated session. The seller password and verification code are not
part of source, documentation or provider-request output.

### Completed password and preserved-device renewal test

The founder supplied the genuine new-device verification code. The browser
completed the password/2FA login; a normal authenticated server account read
returned HTTP 200 and matched the existing CRM company and main seller email.
The new session, genuine browser/device state and seller credentials are stored
encrypted in the root-only private state directory. No code is persisted.

A second controlled test simulated session expiry by removing only the saved
authentication cookies/storage entries (`satellizer_token`, `ngStorage-USER`,
`adkrityToken`) while preserving the real provider-issued device state. It called
the normal email/password UI again. The password request contained **no OTP**, its
device ID matched the legitimately verified initial device, and an authenticated
server read returned HTTP 200 for the same CRM company with a **fresh token**.
No second owner code, provider logout, address edit or courier booking was needed.

This proves password-based renewal works with the preserved verified device in
the tested conditions. It is not proof that future provider security challenges,
device changes or CAPTCHA will never require the owner. A new-device/security
challenge must pause renewal and preserve pending customer work. Browser dashboard
bootstrap still encounters the observed CORS failure; the genuine authenticated
server account read succeeds. The token is used only after that identity check.

Bounded, secret-free evidence is saved privately as
`/var/lib/carboncraft-shiprocket/password-renewal-result.json`. No scheduled renewal
service or customer-facing pickup release was enabled by this research test.

## Implement the full forward workflow

1. Reuse the brand-bound HMAC secure order link and the already saved address.
   Customer explicitly confirms the collection address and parcel readiness; an
   optional different pickup address must be stored separately from outbound
   delivery. Address edits invalidate prior confirmation and pending challenges.
2. Keep existing paid-pickup eligibility and unique `OrderPickupTask`. Add one
   durable forward pickup intent with immutable address/contact/parcel snapshots,
   address digest, provider location ID, stable provider order reference, provider
   order/shipment IDs, AWB, label, pickup token/date and step outcomes.
3. Reconcile an existing exact pickup location. Register a new location only when
   needed. Short location nickname comes from the address version, not just phone.
4. If already verified, continue. Otherwise request the genuine Shiprocket courier
   code and display its entry in the same customer form. The code travels directly
   to the verification adapter; never persist it, include it in chat/model context,
   or log a request/provider echo. Apply distributed resend/guess throttles.
5. Verify the exact provider location, then check forward courier availability
   with value/weight/dimensions. Apply an explicit speed/cost policy; cheapest alone
   does not meet the founder's service goal.
6. Create the forward order customer → workshop, assign AWB, generate label and
   schedule pickup. Persist the result after every stage. Mark scheduled only on
   provider confirmation, collected only on actual carrier evidence.
7. Display safe status and downloadable label in the customer form and CRM. Inbound
   transport must not mark the finished-card commercial order as `SHIPPED`.
8. Retry known harmless failures with bounds. Reconcile stable references after
   timeout before repeating any mutation; unresolved outcomes become an exception
   with the exact failed step. Preserve notification outbox/idempotency.

Possible application endpoints: token-authorized `pickup/status`,
`pickup/confirm`, `pickup/otp/request`, `pickup/otp/verify`. GET status is read-only.
The server selects the stored phone/location; callers cannot submit arbitrary
provider address IDs, credentials or a different customer's phone.

Customer copy must distinguish **Shiprocket courier address verification** from
bank/payment OTPs. The site's blanket OTP wording must be clarified only on this
dedicated courier step. Keep Mira's bank-OTP redaction and sensitive-data isolation.

## Browser automation role and rollout checks

Use supported external APIs for shipping. If Shiprocket cannot supply a supported
OTP integration, a narrowly scoped authenticated dashboard worker can request and
submit the customer's real code. It cannot obtain an SMS delivered only to the
customer, manufacture a valid code, or promise permanent freedom from breakage.

Validate a full dashboard login/session, request one real courier OTP, submit the
customer-entered code, confirm verification, then perform one forward booking for
a ready paid order with no prior collection. Verify AWB, label, schedule and later
physical collection separately. Test expired/wrong codes, address edits, concurrent
customers, login expiry, ambiguous results and double clicks before unattended use.

Use isolated encrypted session state, a verification reservation, fixed allowed
origins, bounded operations and explicit login-expiry recovery. A browser CAPTCHA
or account challenge becomes a visible credential/session issue. Provider UI/API
changes must stop the affected step rather than guess a button or bypass a check.

No reverse booking is part of this design. No production image was changed by
this research. Any later API/queue/scheduler release must preserve the current
runtime through a scoped overlay, run both immutable-image schema/checkout checks,
use `/run/carboncraft-mira-release.lock`, and verify file hashes after recreation.

## Primary references

- [Official add-pickup API](https://www.postman.com/shiprocketdev/shiprocket-dev-s-public-workspace/request/68lgh8z/add-a-new-pickup-location)
- [Official API collection](https://www.postman.com/shiprocketdev/shiprocket-dev-s-public-workspace/documentation/qu05zax/shiprocket-api)
- [Public official collection data](https://www.postman.com/_api/collection/8407119-f5af337c-69fc-49c7-8418-e2f6ee461674?populate=true)

Reverse API research was completed before the founder clarified the forward-only
direction. Geographic reverse serviceability is evidence only, not a chosen
workflow or proof of original-card collection suitability.
