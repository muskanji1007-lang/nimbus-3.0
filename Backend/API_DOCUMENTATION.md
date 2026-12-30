# NIMBUS 3.0 Registration API

This document describes the Django API currently implemented by the backend.
Event presentation information is served by the frontend; API requests do not
use event IDs.

## Base URL and request format

When started locally from `Backend/` with `python manage.py runserver`, the
base URL is `http://127.0.0.1:8000`. All endpoints below use the `/api/` prefix,
require a trailing slash, and accept JSON with
`Content-Type: application/json`.

OTP endpoints are public (`AllowAny`) and protected by DRF scoped throttling.
Registration creation and access-grant issuance are server-to-server routes:
the trusted Next.js server must send `X-Registration-Access-Token` using the
backend-only `REGISTRATION_ACCESS_SERVER_TOKEN`. Never send that secret or a
registration access token to browser JavaScript.

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/` | Root backend health check (no `/api/` prefix) |
| `POST` | `/api/email-verifications/` | Request an OTP |
| `POST` | `/api/email-verifications/resend/` | Resend an OTP for a session |
| `POST` | `/api/email-verifications/verify/` | Verify an OTP |
| `POST` | `/api/registrations/` | Create a registration using a verified session |
| `POST` | `/api/registration-access/otp/` | Request a recovery OTP |
| `POST` | `/api/registration-access/otp/resend/` | Resend a recovery OTP |
| `POST` | `/api/registration-access/otp/verify/` | Verify a recovery OTP |
| `POST` | `/api/registration-access/` | Issue a scoped registration access grant |
| `GET` | `/api/registration-access/status/` | Retrieve registration status for an authenticated recovery grant |
| `POST` | `/api/registrations/{registration_id}/payment-orders/` | Create or replay a Razorpay payment order |
| `POST` | `/api/payments/verify/` | Verify a Razorpay Checkout callback and settle captured payments |
| `POST` | `/api/payments/razorpay/webhook/` | Receive and process signed Razorpay webhooks |

## 0. Root health check

Returns a lightweight status payload confirming the Django backend process is
running. This route is mounted at the backend base URL `/` (without the `/api/`
prefix), requires no authentication, is not throttled, and performs no database
queries or external service calls.

**Request**

```http
GET /
```

**Success — `200 OK`**

```json
{
  "status": "ok",
  "service": "NIMBUS 3.0 Backend",
  "message": "Backend is running successfully."
}
```

## Registration availability

Registration is permitted only when the singleton **Registration availability**
record exists, its manual switch is enabled, both dates are configured and
valid, and the current time is inclusively between `opens_at` and `closes_at`.
The closing time must be later than the opening time. The Admin form uses
Django's configured timezone.

The setting is created disabled, with no dates. Missing or invalid settings
fail closed. OTP requests, resends, and registration submissions return
`409 Conflict` while registration is unavailable. Availability is enforced
server-side, not just by the frontend.

Authorized administrators manage the single record at
`/admin/registrations/registrationavailability/`. Set both dates, save, then
enable the manual switch to open registration. Disable the switch to close it.
The record cannot be deleted through Admin.

## 1. Request an OTP

**Request**

```http
POST /api/email-verifications/
Content-Type: application/json
```

```json
{
  "email": "student@akgec.ac.in"
}
```

`email` is required, must be a valid email address of at most 254 characters,
is trimmed and lowercased, and must have the exact domain `akgec.ac.in`.
Lookalike domains and other email domains are rejected.

**Success — `202 Accepted`**

```json
{
  "detail": "If the address can receive email, a verification message has been accepted for delivery.",
  "verification_session_id": "<uuid>",
  "expires_at": "<ISO-8601 datetime>"
}
```

The email provider must accept the message before this success response is
returned. This does not guarantee inbox delivery. Provider rejection or a
transport failure returns the generic `503` response described below. The OTP
is emailed and is never included in an API response. The session UUID is
required for resend, verification, and registration. A new request for the
same normalized email and purpose is rejected with `429 Too Many Requests`
during the resend cooldown (`OTP_RESEND_COOLDOWN_SECONDS`, default `60`
seconds). After the cooldown, a successful new OTP request invalidates prior
unverified, unconsumed challenges for that address and purpose.

## 2. Resend an OTP

**Request**

```http
POST /api/email-verifications/resend/
Content-Type: application/json
```

```json
{
  "verification_session_id": "<uuid>"
}
```

The previous OTP is replaced, the session ID is retained, and the expiry is
extended. A resend request made during the cooldown window
(`OTP_RESEND_COOLDOWN_SECONDS`, default `60` seconds since the previous send)
is rejected with `429 Too Many Requests` and does not replace the OTP or extend
expiry. A resend is also rejected if registration is unavailable, the session
is verified, consumed, expired, or at the attempt limit. There is no separate
per-session resend-count maximum.

**Success — `200 OK`**

```json
{
  "detail": "A new verification message has been accepted for delivery.",
  "verification_session_id": "<same-session-uuid>",
  "expires_at": "<updated-ISO-8601-datetime>"
}
```

## 3. Verify an OTP

**Request**

```http
POST /api/email-verifications/verify/
Content-Type: application/json
```

```json
{
  "verification_session_id": "<uuid>",
  "otp": "012345"
}
```

The session ID must be a UUID. `otp` must contain exactly six ASCII digits;
whitespace is not trimmed.

**Success — `200 OK`**

```json
{
  "detail": "Email verified successfully.",
  "verified": true,
  "verification_session_id": "<same-session-uuid>"
}
```

OTP hashes, not plaintext OTPs, are stored. Incorrect attempts increment a
server-side counter. A verified or consumed session cannot be verified again.

## 4. Submit a registration

**Request**

```http
POST /api/registrations/
Content-Type: application/json
X-Registration-Access-Token: <backend-only-shared-secret>
```

```json
{
  "full_name": "Student Name",
  "student_number": "STUDENT_NUMBER",
  "college_email": "student@akgec.ac.in",
  "phone_number": "PHONE_NUMBER",
  "branch": "Branch",
  "gender": "Gender",
  "residence": "hosteller",
  "verification_session_id": "<verified-session-uuid>"
}
```

All fields are required:

| Field | Validation |
|---|---|
| `full_name` | String, at most 150 characters |
| `student_number` | String, at most 50 characters; no additional format is imposed |
| `college_email` | Valid email, at most 254 characters; trimmed, lowercased, exact `akgec.ac.in` domain |
| `phone_number` | String, at most 20 characters; no additional format is imposed |
| `branch` | String, at most 100 characters |
| `gender` | String, at most 50 characters |
| `residence` | Exactly `hosteller` or `day_scholar` |
| `verification_session_id` | UUID for a verified, unexpired, unconsumed session whose normalized email matches `college_email` |

The backend rechecks registration availability and the email/session binding.
The registration is created as `awaiting_payment`, and the session is
consumed atomically with registration creation. Email (case-insensitive) and
student number (exact comparison) are each globally unique.

**Success — `201 Created`**

```json
{
  "detail": "Registration created successfully.",
  "registration_id": "<uuid>",
  "registered_at": "<ISO-8601 datetime>",
  "status": "awaiting_payment",
  "confirmation_email_status": "pending",
  "registration_access_token": "<opaque-high-entropy-token>",
  "expires_at": "<grant-expiry-ISO-8601 datetime>"
}
```

This is the authenticated Django-to-Next.js server response. The Next.js
proxy removes `registration_access_token` from its browser response and sets
it only as the `Secure`, `HttpOnly`, `SameSite=Lax` `nimbus_registration_access`
cookie, scoped to `/api`. Cookie expiry uses the backend `expires_at` value.
Browser JavaScript cannot read the raw token. Django stores only its SHA-256
hash. The fixed `registration_payment` scope grant expires after 900 seconds
by default; a new grant revokes earlier unexpired grants for that registration.

## Registration access recovery

Recovery is available while registration is closed. It uses an OTP purpose
separate from signup, so recovery sessions cannot create registrations and
signup sessions cannot issue recovery grants. Recovery OTPs are sent for both
existing and nonexistent registration addresses; possession of a valid OTP
for a nonexistent address still does not create a grant. Request and resend
responses are generic, and delivery errors return the same generic `503` for
both address classes.

Recovery request and resend use the same JSON payloads and response shapes as
signup OTP request and resend, at `/api/registration-access/otp/` and
`/api/registration-access/otp/resend/`. Recovery verification uses the same
payload and response shape as signup verification at
`/api/registration-access/otp/verify/`:

```json
{"verification_session_id": "<uuid>", "otp": "012345"}
```

Successful request, resend, and verification responses return `202`, `200`,
and `200`, respectively. Recovery remains available when registration is
closed.

Grant issuance requires a verified, unexpired, unconsumed recovery session
and the server-to-server header:

```http
POST /api/registration-access/
Content-Type: application/json
X-Registration-Access-Token: <backend-only-shared-secret>
```

```json
{"verification_session_id": "<verified-recovery-session-uuid>"}
```

```json
{
  "detail": "Registration access request processed.",
  "registration_access_token": "<opaque-high-entropy-token>",
  "expires_at": "<ISO-8601 datetime>",
  "scope": "registration_payment"
}
```

The raw token is never logged or stored. Its SHA-256 hash is stored. Payment
order creation and Checkout verification validate that the grant is active,
unrevoked, unexpired, owned by the registration, and scoped for
`registration_payment`. For a verified address without a registration, the
response uses the same status and shape but contains a random decoy token; no
grant is stored and the token cannot authorize an operation. Unauthenticated
callers receive the same `403` response before address/session processing.

## 4a. Retrieve recovery-grant-scoped registration status

Allows the trusted Next.js server to determine whether the student has an
existing registration and what its current status is, so it can continue the
correct workflow without creating a duplicate registration.

The endpoint derives the registration exclusively from the `REGISTRATION_PAYMENT`
grant that was issued by step 4 above.  It never accepts email, student number,
or any other PII as a lookup parameter.  The server-to-server header and the
Bearer grant token are both required.

**Request**

```http
GET /api/registration-access/status/
Authorization: Bearer <registration-access-token>
X-Registration-Access-Token: <backend-only-shared-secret>
```

No request body.

**Success — `200 OK` (registration awaiting payment)**

```json
{
  "registration_id": "<registration-uuid>",
  "status": "awaiting_payment"
}
```

**Success — `200 OK` (registration already confirmed)**

```json
{
  "registration_id": "<registration-uuid>",
  "status": "confirmed"
}
```

The response contains only `registration_id` and `status`.  No PII fields
(email, student number, name, phone, branch) are returned.  The
`registration_id` is the opaque UUID, not the integer database primary key.

**Authentication and authorization**

Both of the following must be satisfied or the request is rejected:

| Header | Requirement |
|---|---|
| `X-Registration-Access-Token` | Must equal `REGISTRATION_ACCESS_SERVER_TOKEN`. Missing or wrong values return `403 Forbidden` with `{"detail": "Registration service authentication required."}`. |
| `Authorization` | Must match `^Bearer ([A-Za-z0-9_-]{40,128})$` where the token is a valid, unexpired, unrevoked `registration_payment`-scoped grant token. Missing, malformed, or invalid tokens return `401 Unauthorized` with `WWW-Authenticate: Bearer` and `{"detail": "Valid registration access token is required."}`. |

**Difference from payment-access grants**

Both this endpoint and the payment-order endpoint use the same
`REGISTRATION_PAYMENT`-scoped grant token from `Bearer`.  This endpoint is
read-only and returns registration state; it does not create any payment
objects.  The Next.js server uses the registration ID and status it receives
here to decide whether to continue to the payment-order step.

A decoy token (returned when the OTP belonged to an email without a
registration) will not resolve to any grant and returns `401`.

**Error responses**

| Status | Condition |
|---|---|
| `403 Forbidden` | Missing or invalid `X-Registration-Access-Token`. |
| `401 Unauthorized` | Missing, malformed, or invalid Bearer token; expired or revoked grant; or decoy token. |
| `429 Too Many Requests` | Rate limit exceeded (`registration_recovery_status` scope; `REGISTRATION_RECOVERY_STATUS_RATE`, default `30/minute`). |

**Complete existing-registration recovery sequence**

```
1. POST /api/registration-access/otp/            -> request recovery OTP
2. POST /api/registration-access/otp/verify/     -> verify OTP
3. POST /api/registration-access/                -> (server-to-server) issue grant
                                                    returns registration_access_token
4. GET  /api/registration-access/status/         -> (server-to-server) look up status
   |- status == awaiting_payment                 -> continue to step 5
   `- status == confirmed                        -> show already-complete page, stop here
5. POST /api/registrations/<id>/payment-orders/  -> create Razorpay order
6. POST /api/payments/verify/                    -> settle captured payment
```

The Next.js server must store the `registration_access_token` exclusively as
an `HttpOnly`, `Secure`, `SameSite=Lax` cookie scoped to `/api`.  It must
never be passed to browser JavaScript.

**What must never be exposed to browser JavaScript**

- The raw `registration_access_token`.
- The `X-Registration-Access-Token` server secret.
- Any email address, student number, OTP, or token hash.

## 5. Create a Razorpay payment order (Phase 3)

Creates a Razorpay order for an existing registration in `awaiting_payment`
status, or idempotently replays an existing `order_created` attempt for the
same `Idempotency-Key`.

The caller must authenticate using the scoped registration access grant token
in the `Authorization` header (`Bearer <token>`). The trusted Next.js server
should read the token from the `HttpOnly` `nimbus_registration_access` cookie
and forward it as a Bearer token; browser JavaScript must never see the raw
token or send `X-Registration-Access-Token`.

**Request**

```http
POST /api/registrations/<registration_id>/payment-orders/
Content-Type: application/json
Authorization: Bearer <registration-access-token>
Idempotency-Key: <16-64-char-unique-key>
```

```json
{}
```

| Header / Body | Validation |
|---|---|
| `Authorization` | Required. Exact format matching `^Bearer ([A-Za-z0-9_-]{40,128})$` (40–128 ASCII characters from `A-Z`, `a-z`, `0-9`, `_`, and `-`) for an active, unrevoked, unexpired `registration_payment` grant owned by `<registration_id>`. |
| `Idempotency-Key` | Required. 16–64 characters matching `^[A-Za-z0-9._:-]{16,64}$`. Uniqueness is enforced per registration. |
| Request body | Optional JSON object (typically `{}`). Browser-supplied values such as `amount`, `currency`, `mode`, `status`, or `registration_id` are ignored. |

The backend always derives `amount_paise` (`9900`), `currency` (`INR`), and
`mode` (`test` or `live`) from server configuration. The Razorpay receipt is
generated deterministically as `n3_<attempt_id.hex>` (35 characters, no PII).
No database transaction is held open during the external Razorpay API call.

**Success — `201 Created` (new order) or `200 OK` (idempotent replay)**

```json
{
  "attempt_id": "<uuid>",
  "razorpay_order_id": "order_XXXXXXXXXXXXXX",
  "razorpay_key_id": "rzp_test_XXXXXXXXXXXXXX",
  "amount_paise": 9900,
  "currency": "INR",
  "status": "order_created",
  "access_expires_at": "<grant-expiry-ISO-8601 datetime>"
}
```

`access_expires_at` is the expiry of the application's registration access
grant, not a Razorpay order expiry timestamp. Razorpay Key Secret, webhook
secret, server-only secret, token hashes, and participant fields are never
returned or logged.

Creating an order does **not** confirm a registration. The registration status
remains `awaiting_payment`. Order creation does not send confirmation emails.

**Payment-attempt lifecycle and ambiguous failures**

`PaymentAttempt.status` transitions are enforced in application logic and
backed by database constraints (migration `0006_paymentattempt_phase3_guards`):

- New attempts are reserved and committed with status `created` before the
  Razorpay API call.
- A validated Razorpay response (`id`, `amount`, `currency`, `receipt`,
  `entity`) transitions the attempt to `order_created` and stores the
  immutable `provider_order_id`.
- Local pre-flight validation errors or definitive Razorpay rejections
  (`BadRequestError`) transition the attempt to `failed` with a safe
  `last_error_code` (`invalid_order_request` or `provider_rejected`).
- Ambiguous outcomes (`ConnectTimeout`, `ReadTimeout`, `ConnectionError`,
  `GatewayError`, `ServerError`, non-JSON/malformed responses, or unexpected
  errors) do **not** trigger blind retries. The attempt is marked
  `reconciliation_required` with a safe `last_error_code`, and any further
  order creation for that registration is blocked with `409 Conflict` until
  reconciled.
- A partial unique constraint (`uniq_active_payment_attempt_per_reg`) permits
  at most one "unresolved" attempt (`created`, `order_created`, `pending`,
  `paid`) per registration at a time. Attempts in `reconciliation_required`
  are excluded from this constraint so that a displaced competing attempt can
  coexist with the winning `paid` attempt. The Python-layer `ACTIVE_STATUSES`
  set still includes `reconciliation_required`, so the orders service blocks
  new order creation while any such attempt remains outstanding.
- Error responses use `{"detail": "..."}` and include safe `error_code` and
  `status` fields when applicable (never raw provider messages or secrets).

## 6. Verify a Razorpay Checkout payment (Phase 4)

Verifies the Checkout callback HMAC signature using the backend-only
`RAZORPAY_KEY_SECRET`, then fetches authoritative payment state from Razorpay
before settling the transaction.

Requires the scoped registration access grant in `Authorization: Bearer <token>`.
Registration ownership is derived from the authenticated grant and the stored
`PaymentAttempt` linked to `razorpay_order_id`.

**Request**

```http
POST /api/payments/verify/
Content-Type: application/json
Authorization: Bearer <registration-access-token>
```

```json
{
  "razorpay_order_id": "order_XXXXXXXXXXXXXX",
  "razorpay_payment_id": "pay_XXXXXXXXXXXXXX",
  "razorpay_signature": "<64-char-lowercase-hex-hmac-sha256>"
}
```

Any extra browser-supplied fields (`amount`, `currency`, `mode`, `status`,
`registration_id`) are ignored. Amount, currency, and mode are always checked
against the immutable `PaymentAttempt` snapshot (never hardcoded).

**Success — `200 OK` (first accepted capture or idempotent replay)**

```json
{
  "attempt_id": "<uuid>",
  "transaction_id": "<uuid>",
  "razorpay_order_id": "order_XXXXXXXXXXXXXX",
  "razorpay_payment_id": "pay_XXXXXXXXXXXXXX",
  "amount_paise": 9900,
  "currency": "INR",
  "payment_status": "captured",
  "accepted": true,
  "registration_status": "confirmed"
}
```

Only an authoritatively fetched payment with provider status `captured` is
accepted and transitions `registration.status` from `awaiting_payment` to
`confirmed`. `authorized` and `failed` payments never confirm a registration.
When a captured payment is accepted and confirms a registration, the backend
atomically creates one durable `PaymentConfirmationOutbox` record in the same
database transaction. Email delivery is **never** performed synchronously
during payment verification or webhook handling: payment confirmation and
confirmation-email delivery are decoupled. A failed email never reverses a
confirmed registration, and a `200 OK` payment response does **not** guarantee
that the confirmation email has already been delivered.

When the same `razorpay_payment_id` already belongs to the accepted
`PaymentTransaction` (`is_accepted=True`) and its `PaymentAttempt` is already
`paid`, settlement returns the `already_accepted` outcome as an idempotent
`200 OK` replay with the same 9-field payload above (`accepted: true`). It
does not modify payment or registration records, does not create another
outbox row, and does not send email.

**Other settlement outcomes — `409 Conflict`**

Every settlement outcome other than `captured_accepted` and `already_accepted`
returns HTTP `409 Conflict` with the 9-field base payment payload plus
`error_code` and `detail` (`duplicate_capture` also includes
`"duplicate_capture": true`). Note that `ignored_out_of_order` still falls
into this HTTP `409` path even when the existing transaction row has
`is_accepted=True` (see `payment_not_captured` below).

`duplicate_capture` — a second distinct captured payment for a registration
that already has an accepted payment (retained for manual review):

```json
{
  "attempt_id": "<uuid>",
  "transaction_id": "<uuid>",
  "razorpay_order_id": "order_XXXXXXXXXXXXXX",
  "razorpay_payment_id": "pay_XXXXXXXXXXXXXX",
  "amount_paise": 9900,
  "currency": "INR",
  "payment_status": "captured",
  "accepted": false,
  "registration_status": "<current-registration-status>",
  "duplicate_capture": true,
  "error_code": "duplicate_capture",
  "detail": "A payment has already been accepted for this registration. This additional capture has been recorded for review."
}
```

`registration_cancelled` — captured payment for a cancelled registration
(retained as unaccepted evidence for manual review):

```json
{
  "attempt_id": "<uuid>",
  "transaction_id": "<uuid>",
  "razorpay_order_id": "order_XXXXXXXXXXXXXX",
  "razorpay_payment_id": "pay_XXXXXXXXXXXXXX",
  "amount_paise": 9900,
  "currency": "INR",
  "payment_status": "captured",
  "accepted": false,
  "registration_status": "cancelled",
  "error_code": "registration_cancelled",
  "detail": "This registration is cancelled. The payment has been recorded for review."
}
```

`capture_requires_reconciliation` — captured payment on an attempt that cannot
transition to `paid` or is already marked `manual_reconciliation_required`:

```json
{
  "attempt_id": "<uuid>",
  "transaction_id": "<uuid>",
  "razorpay_order_id": "order_XXXXXXXXXXXXXX",
  "razorpay_payment_id": "pay_XXXXXXXXXXXXXX",
  "amount_paise": 9900,
  "currency": "INR",
  "payment_status": "captured",
  "accepted": false,
  "registration_status": "<current-registration-status>",
  "error_code": "capture_requires_reconciliation",
  "detail": "This captured payment requires manual reconciliation and has not been accepted."
}
```

`payment_failed` — authoritatively fetched payment with status `failed`:

```json
{
  "attempt_id": "<uuid>",
  "transaction_id": "<uuid>",
  "razorpay_order_id": "order_XXXXXXXXXXXXXX",
  "razorpay_payment_id": "pay_XXXXXXXXXXXXXX",
  "amount_paise": 9900,
  "currency": "INR",
  "payment_status": "failed",
  "accepted": false,
  "registration_status": "<current-registration-status>",
  "error_code": "payment_failed",
  "detail": "Payment failed and cannot confirm registration."
}
```

`payment_not_captured` — fallback HTTP `409` response for `authorized`,
`not_captured`, and `ignored_out_of_order` outcomes:

- For `authorized`: `transaction_id` is the transaction UUID, `payment_status`
  is `"authorized"`, and `accepted` is `false`.
- For `not_captured` (any provider status other than `"captured"`,
  `"authorized"`, or `"failed"`): `transaction_id` is the existing transaction
  UUID or `null` if no `PaymentTransaction` record exists yet, `payment_status`
  is the provider status string, and `accepted` is
  `bool(existing_tx and existing_tx.is_accepted)`.
- For `ignored_out_of_order` (`"authorized"` lookup when `existing_tx` is
  `"captured"` or `"failed"`, or `"failed"` lookup when `existing_tx` is
  `"captured"`): `transaction_id`, `payment_status`, and `accepted` reflect the
  stored `existing_tx` row.

Example (`authorized`, `not_captured` with no accepted transaction, or
`ignored_out_of_order` on an unaccepted/failed transaction):

```json
{
  "attempt_id": "<uuid>",
  "transaction_id": "<uuid-or-null>",
  "razorpay_order_id": "order_XXXXXXXXXXXXXX",
  "razorpay_payment_id": "pay_XXXXXXXXXXXXXX",
  "amount_paise": 9900,
  "currency": "INR",
  "payment_status": "<authorized-or-provider-status-or-existing-status>",
  "accepted": false,
  "registration_status": "<current-registration-status>",
  "error_code": "payment_not_captured",
  "detail": "Payment is not captured yet and cannot confirm registration."
}
```

Example (`ignored_out_of_order` when `existing_tx` is already captured and
accepted; HTTP `409` is still returned by the fallback branch even though
`accepted` is `true`):

```json
{
  "attempt_id": "<uuid>",
  "transaction_id": "<uuid>",
  "razorpay_order_id": "order_XXXXXXXXXXXXXX",
  "razorpay_payment_id": "pay_XXXXXXXXXXXXXX",
  "amount_paise": 9900,
  "currency": "INR",
  "payment_status": "captured",
  "accepted": true,
  "registration_status": "<current-registration-status>",
  "error_code": "payment_not_captured",
  "detail": "Payment is not captured yet and cannot confirm registration."
}
```

**Late-capture settlement with competing attempts**

When a `payment.captured` or Checkout verify event arrives for an attempt
previously marked `failed`, while a newer active attempt (`order_created`,
`pending`, or `created`) also exists for the same registration, the settlement
path applies a consistent, atomic policy:

1. The competing active attempt is transitioned to `reconciliation_required`
   with `last_error_code = "competing_capture_accepted"`. Its `provider_order_id`
   is preserved so it can still be matched if Razorpay later captures its payment.
2. The genuine captured transaction is recorded as `is_accepted=True`.
3. The winning attempt is transitioned from `failed` to `paid`.
4. The registration is transitioned from `awaiting_payment` to `confirmed`.

For an accepted capture, all four state changes occur atomically in a single
database transaction. If any step fails, all are rolled back; the registration
is never left in a partially confirmed state.

Acceptance is conditional on the winning `PaymentAttempt` successfully saving
as `paid` first in that same transaction. Captures for `cancelled` or `expired`
attempts are retained as captured, unaccepted `PaymentTransaction` evidence;
the attempt moves to `reconciliation_required`, the registration remains
`awaiting_payment`, and no competing attempt is displaced. Migration `0010`
persists `manual_reconciliation_required=True` on that attempt. Repeated
Checkout verification and any later webhook event for the same captured
payment continue to preserve it as unaccepted evidence; they cannot clear the
marker or confirm the registration. Ordinary `reconciliation_required`
attempts without this marker remain eligible for acceptance after an
authoritatively verified late capture. Manual reconciliation is required for
the marked cases; no automatic refunds are issued.

If Razorpay subsequently captures the displaced competing attempt's payment, it
is preserved as `is_duplicate_capture=True`, `is_accepted=False` — the original
accepted payment is never overwritten and the registration remains confirmed.

No new payment orders can be created while any `reconciliation_required` attempt
remains outstanding for the same registration.

A second distinct captured payment for the same registration is **not**
accepted as a second valid payment: it returns `409 Conflict` with
`duplicate_capture: true`, `accepted: false`, and retains the
`PaymentTransaction` row flagged `is_duplicate_capture=True` for manual
reconciliation (no auto-refund, original accepted payment preserved).

Provider timeouts and ambiguous responses return `503 Service Unavailable`
without marking the payment failed or confirmed. Invalid signatures return
`400 Bad Request` (`error_code: "invalid_signature"`). Orders not owned by the
authenticated registration return `403 Forbidden`. Replaying a payment ID
against a different registration or order returns `409 Conflict`.

A definitive rejection while fetching the authoritative payment from Razorpay
returns `502 Bad Gateway` (`error_code: "provider_rejected"`). This does not
mark the payment failed or confirm the registration; retry after resolving the
provider-side issue.

## 7. Razorpay webhook endpoint (Phase 4)

Provider-to-backend endpoint. Authentication is strictly via webhook HMAC
signature verification using `RAZORPAY_WEBHOOK_SECRET` over the **exact raw
HTTP request body** before JSON parsing. Student access grants are not used.

**Request**

```http
POST /api/payments/razorpay/webhook/
Content-Type: application/json
X-Razorpay-Signature: <64-char-lowercase-hex-hmac-sha256>
X-Razorpay-Event-Id: <provider-event-id>
```

**Request errors**

- `400 Bad Request` (`error_code: "invalid_event_id"`) if the event ID header
  is missing or malformed. `400 Bad Request` (`error_code: "invalid_payload"`)
  is returned when a valid UTF-8 body contains invalid JSON or a JSON value
  that is not an object. `400 Bad Request`
  (`error_code: "invalid_event_type"`) is returned when the object's `event`
  field is missing, is not a string, is empty, or exceeds 100 characters.
- `403 Forbidden` (`error_code: "invalid_signature"`) if the webhook signature
  is missing, malformed, or does not verify against the exact raw request body.
  A body that is not valid UTF-8 is rejected during signature verification and
  also returns this response.

Representative responses:

```json
{
  "detail": "A valid X-Razorpay-Event-Id header is required.",
  "error_code": "invalid_event_id"
}
```

```json
{
  "detail": "Webhook signature verification failed.",
  "error_code": "invalid_signature"
}
```

```json
{
  "detail": "Webhook payload must be valid JSON.",
  "error_code": "invalid_payload"
}
```

```json
{
  "detail": "Webhook event type is missing or invalid.",
  "error_code": "invalid_event_type"
}
```

**Supported events**

- `payment.captured` — fetches the payment authoritatively from Razorpay,
  validates order/amount/currency/mode. If the winning attempt was previously
  `failed` and a newer active attempt exists, the competing attempt is
  displaced to `reconciliation_required` before settlement proceeds.  Accepts
  the first capture (confirming registration and transitioning the attempt to
  `paid` atomically), or flags additional captures as `is_duplicate_capture=True`.
- `payment.authorized` — records an `authorized` transaction without confirming
  registration; ignored out-of-order if already `captured` or `failed`.
- `payment.failed` — preserves each failed `provider_payment_id` as a `failed`
  transaction without overwriting earlier failed records, downgrading `paid`
  attempts/confirmed registrations, or closing open orders so retries remain
  verifiable.
- `order.paid` — never confirms registration on its own. If a payment entity is
  attached, it fetches that payment authoritatively and settles only if the
  provider reports `captured`.
- Unsupported event types are durably stored as `ignored` and acknowledged
  with `200 OK`.

**Deduplication, recovery, and out-of-order handling**

- `PaymentWebhookEvent.provider_event_id` is unique at the database level.
- Duplicate `processed`/`ignored` deliveries return `200 OK`
  (`{"status": "duplicate", ...}`) without reprocessing.
- Conflicting payload digests for an existing event ID return `409 Conflict`.
- A newly reserved event has a database-backed processing lease and claim token.
  The lease is at least 60 seconds and is extended to 30 seconds beyond the
  configured Razorpay connect plus read timeouts, whichever is longer. A
  duplicate delivery while that lease is active receives `409 Conflict`
  (`event_in_progress`). A `received` event whose lease has expired can be
  reclaimed atomically by a later delivery; a fresh claim token prevents the
  previous worker from settling or finalizing the event.
- Caught provider or database errors roll back settlement, mark the
  event `failed` when the current worker still owns its lease, and return
  `503 Service Unavailable`. A later delivery can reclaim a `failed` event
  immediately. Process termination, database unavailability, or any failure
  that prevents lease/state persistence may delay recovery until another
  delivery after lease expiry, and recovery still depends on the backend and
  database becoming available; this is not a guarantee against every
  infrastructure failure.
- Late captures arriving after the student's application access grant expires
  are still processed normally.
- No database transaction is held open across Razorpay API calls.

**Success — `200 OK` (processed)**

```json
{
  "status": "processed",
  "event_id": "<uuid>",
  "processing_status": "processed"
}
```

**Duplicate delivery — `200 OK`**

Returned without reprocessing when `provider_event_id` already exists with a
matching payload digest and `processing_status` is `processed` or `ignored`:

```json
{
  "status": "duplicate",
  "event_id": "<uuid>",
  "processing_status": "<processed-or-ignored>"
}
```

**Lost processing lease — `409 Conflict`**

Returned if a worker loses ownership of its lease before settling or finalizing
(status is no longer `received`, claim token no longer matches, or lease expiry
is missing or elapsed):

```json
{
  "detail": "Webhook processing lease was lost.",
  "error_code": "lease_lost"
}
```

When `lease_lost` occurs during settlement, the atomic settlement transaction
rolls back and the stale worker writes nothing; failure recording also checks
the claim token and lease expiry, logging `payment_webhook.stale_worker_fenced`
without overwriting the newer worker's event row. The newer worker holding the
active lease continues processing; if the event ends up `failed` or its lease
later expires, a subsequent delivery can reclaim it.

## Errors

Serializer validation errors use HTTP `400` and a field-to-list JSON shape.
Service errors use `{"detail": "..."}`.

| Status | Meaning |
|---|---|
| `200` | OTP resend/verification succeeded, or existing payment order replayed idempotently |
| `202` | OTP request accepted and email sent |
| `201` | Registration or payment order created |
| `400` | Invalid/missing fields, invalid AKGEC email, incorrect OTP below limit, missing/malformed `Idempotency-Key`, or invalid Razorpay webhook event ID/payload |
| `401` | Missing, malformed, invalid, expired, revoked, or wrongly scoped registration access Bearer token |
| `403` | Registration session is missing, unverified, or mismatched; valid grant belongs to a different registration; or Razorpay webhook signature is invalid |
| `404` | Verification session does not exist for resend or verify |
| `409` | Registration unavailable/ineligible, session already verified/consumed, duplicate email/student number, active/unresolved payment attempt, or conflicting idempotency key |
| `410` | OTP or verified session expired |
| `429` | Endpoint throttle, resend cooldown, or OTP attempt limit |
| `502` | Razorpay definitively rejected payment order creation or the Checkout authoritative payment lookup |
| `503` | Email delivery failure, payment configuration error, ambiguous Checkout provider outcome, payment persistence failure, or Razorpay webhook provider/database processing failure |

Malformed UUIDs and OTPs return serializer validation errors (`400`). Expired
and consumed sessions are not reusable.

## Expiry, attempts, and throttling

| Setting | Default |
|---|---:|
| `OTP_EXPIRY_SECONDS` | `300` seconds |
| `OTP_RESEND_COOLDOWN_SECONDS` | `60` seconds |
| `OTP_MAX_ATTEMPTS` | `5` incorrect attempts |
| `OTP_REQUEST_RATE` | `5/hour` |
| `OTP_RESEND_RATE` | `5/hour` |
| `OTP_VERIFY_RATE` | `10/hour` |
| `REGISTRATION_CREATE_RATE` | `5/hour` |
| `REGISTRATION_ACCESS_OTP_REQUEST_RATE` | `5/hour` |
| `REGISTRATION_ACCESS_OTP_RESEND_RATE` | `5/hour` |
| `REGISTRATION_ACCESS_OTP_VERIFY_RATE` | `10/hour` |
| `REGISTRATION_ACCESS_GRANT_RATE` | `5/hour` |
| `REGISTRATION_RECOVERY_STATUS_RATE` | `30/minute` |
| `REGISTRATION_ACCESS_GRANT_EXPIRY_SECONDS` | `900` seconds |
| `CONFIRMATION_EMAIL_LEASE_SECONDS` | `120` seconds |
| `PAYMENT_ORDER_CREATE_RATE` | `10/hour` |
| `PAYMENT_VERIFY_RATE` | `20/hour` |
| `PAYMENT_WEBHOOK_RATE` | `120/minute` |
| `RAZORPAY_CONNECT_TIMEOUT_SECONDS` | `5` seconds |
| `RAZORPAY_READ_TIMEOUT_SECONDS` | `15` seconds |

The singleton availability row is transaction-locked while OTP requests,
resends, and registrations check the gate. This also serializes OTP requests
so simultaneous requests for the same email cannot bypass the cooldown.
DRF throttling uses Django's configured cache; deployments with multiple
workers should use a shared cache for consistent rate limits.

## Email delivery configuration

Local development uses Django's console email backend. It prints the email,
including the OTP, to the local terminal and must not be used in production.
Production must keep `DEBUG=False` and configure Brevo's HTTPS transactional
API through Django Anymail:

- `EMAIL_BACKEND=anymail.backends.brevo.EmailBackend`
- `BREVO_API_KEY` set to a Brevo v3 API key (not an SMTP key)
- `DEFAULT_FROM_EMAIL` set to a sender address verified in Brevo
- `EMAIL_TIMEOUT` optionally sets the HTTPS request timeout; the default is
  10 seconds

The backend disables Anymail API request debugging. API keys, OTPs, provider
response bodies, and message contents are not returned in API errors or
written to application logs. A successful response indicates provider
acceptance for processing, not confirmed inbox delivery. Brevo may report some
delivery issues after API acceptance; delivery webhooks are not implemented.
Provider rejection and transport errors return a generic `503`.

## Payment configuration (Phases 1–5)

Razorpay is the payment provider. Phase 1 adds backend configuration and a
fail-closed provider boundary. Phase 2 adds persistence models and scoped
registration access grants. Phase 3 adds idempotent Razorpay order creation
at `POST /api/registrations/{registration_id}/payment-orders/`. Phase 4 adds
Checkout signature verification and authoritative payment settlement at
`POST /api/payments/verify/`, and signed webhook ingestion at
`POST /api/payments/razorpay/webhook/`. Phase 5 adds the durable
`PaymentConfirmationOutbox` transactional outbox, the
`process_confirmation_emails` management command worker, and Django Admin
safeguards including a permission-gated retry action. Frontend Razorpay
Checkout UI and the Next.js payment proxy (Phase 6) remain unimplemented.

| Setting | Default | Notes |
|---|---|---|
| `NIMBUS_REGISTRATION_FEE_PAISE` | `9900` | INR 99 stored as integer paise. Any other value fails closed at startup. |
| `NIMBUS_PAYMENT_CURRENCY` | `INR` | Any other currency fails closed at startup. |
| `RAZORPAY_MODE` | `test` | Must be `test` or `live`. `live` is rejected when `DEBUG=True`. |
| `RAZORPAY_KEY_ID` | empty | Required in production. Must start with `rzp_test_` or `rzp_live_` to match mode. |
| `RAZORPAY_KEY_SECRET` | empty | Backend-only. Never returned by the API or written to logs. |
| `RAZORPAY_WEBHOOK_SECRET` | empty | Backend-only. Never returned by the API or written to logs. |
| `RAZORPAY_CONNECT_TIMEOUT_SECONDS` | `5` | Positive integer connect timeout for Razorpay SDK calls. |
| `RAZORPAY_READ_TIMEOUT_SECONDS` | `15` | Positive integer read timeout for Razorpay SDK calls. |
| `REGISTRATION_ACCESS_SERVER_TOKEN` | empty in local DEBUG | Required by both Django and Next.js in production; server-only and shared only between those services. Never prefix it with `NEXT_PUBLIC_`. |

When `DEBUG=False`, all three Razorpay credentials and
`REGISTRATION_ACCESS_SERVER_TOKEN` are required. When
`DEBUG=True`, all three may be absent for local development; providing any
credential without the rest fails closed. Key ID prefix must match
`RAZORPAY_MODE`. The official `razorpay==2.0.2` Python SDK is used with
retries explicitly disabled (`client.enable_retry(False)`); the SDK does not
send an `Idempotency-Key` header for `order.create()`, so idempotency is
enforced locally via database reservation, row locking, and a partial unique
constraint.

The backend persists `PaymentAttempt`, `PaymentTransaction`, and
`PaymentWebhookEvent` records with Django ORM uniqueness, status, amount,
currency, mode, `order_created` provider-ID, and single-accepted-payment check
constraints (migrations `0005`–`0009`); migration `0010` adds the durable
manual-reconciliation marker for captures from cancelled/expired attempts,
migration `0011` adds webhook processing leases, and migration `0012` adds
`PaymentConfirmationOutbox` (one delivery per confirmed registration and
accepted captured transaction, with no historical backfill).
Application-layer `save()` and queryset
guards enforce snapshot immutability, `provider_order_id` and
`provider_payment_id` immutability, valid lifecycle transitions, accepted
capture invariants, and cross-model snapshot agreement. The manual-reconciliation
marker is only set as a cancelled/expired attempt enters reconciliation and
cannot be cleared by model saves, queryset updates, or Django Admin. Note that
migrations `0005`–`0012` contain portable Django constraints only; no custom PostgreSQL
triggers are currently checked in. Refunds and frontend checkout (Phase 6) are
not implemented.

## Confirmation email delivery (Phase 5)

Payment confirmation emails are decoupled from payment settlement via the
`PaymentConfirmationOutbox` transactional outbox (migration `0012`). No new
public HTTP endpoint is exposed for triggering or retrying confirmation emails.

- **Atomic enqueueing:** Only the `captured_accepted` branch of payment
  settlement creates an outbox row atomically with accepting the captured
  `PaymentTransaction` and confirming `Registration.status`. Pending,
  authorized, failed, duplicate-capture, cancelled-registration, and
  manual-reconciliation-only captures never enqueue an email.
- **No historical backfill:** Registrations confirmed before Phase 5 are not
  automatically populated into the outbox, including on idempotent
  `already_accepted` replays. Outbox rows are created only in the accepted
  captured-payment settlement transaction. Admin retry never creates a missing
  row; registrations without an outbox remain untouched.
- **Asynchronous worker:** Delivery runs via
  `python manage.py process_confirmation_emails` (outside payment settlement
  and with no database locks held during provider calls).
- **Status tracking:** `Registration.confirmation_email_status` (returned on
  `POST /api/registrations/` as `"pending"` at registration time),
  `confirmation_email_attempts`, `confirmation_email_last_attempt_at`, and
  `confirmation_email_sent_at` are kept synchronized with the authoritative
  outbox record. Status stays `pending` while queued or retrying, becomes
  `sent` when accepted by the configured email backend, and becomes `failed`
  when retries are exhausted or a delivery is permanently ineligible.
- **Delivery semantics:** Delivery is **at-least-once**. The outbox UUID is an
  internal delivery identifier; the worker does not rely on provider-level
  idempotency. A provider timeout or other ambiguous outcome can occur after
  the provider accepted a message but before the worker records success. The
  retry may then send a duplicate email, including with Brevo.
- **Controlled Admin retry:** Staff with the explicit
  `registrations.retry_confirmation_email` permission can queue eligible
  confirmed registrations (those with an accepted, non-duplicate, captured
  `PaymentTransaction` linked to a `paid`, non-manual-reconciliation
  `PaymentAttempt`) through Django Admin, but only when an existing outbox row
  is `failed`. If no outbox row exists, the action reports that and creates
  nothing. Pending, processing, and sent rows are left alone. Retrying never
  sends email directly during the HTTP request, never changes payment or
  registration status, and grants one additional attempt per explicit retry of
  a failed delivery.
- **No production-readiness guarantee:** Configuration validation confirms
  required settings are present; it does not verify live Brevo delivery or
  inbox placement.

## Data and payment safeguards

- `RegistrationAvailability` is a single Admin-managed row. Its database
  constraints enforce the singleton and valid configured windows.
- `Registration` stores participant fields, a UUID, status, timestamp, and
  confirmation-email summary fields. Database constraints enforce global
  case-insensitive email uniqueness and exact student-number uniqueness.
  All fields are read-only in Django Admin, and adding, changing, or deleting
  registrations via Admin is disabled.
- `EmailVerificationChallenge` stores normalized email, a hashed OTP, unique
  session UUID, expiry, attempt/resend counters, and verification/consumption
  state. Admin hides `otp_hash` and disables add, change, and delete.
- `RegistrationAccessGrant` stores only SHA-256 token hashes. Admin hides
  `token_hash` and disables add, change, and delete.
- `PaymentWebhookEvent` hides `processing_claim_token` in Admin and disables
  add, change, and delete.
- `PaymentConfirmationOutbox` hides `claim_token` in Admin and disables add,
  change, and delete.
- New registrations remain `awaiting_payment`. Only backend authoritative
  Razorpay capture verification (`POST /api/payments/verify/` or
  `POST /api/payments/razorpay/webhook/`) transitions a registration to
  `confirmed`. Admin status remains read-only.
- Direct confirmation email sending is disabled; retries go only through the
  outbox and require the `registrations.retry_confirmation_email` permission.
- Registration creation and grant issuance require the backend-only
  `REGISTRATION_ACCESS_SERVER_TOKEN` and are intended for the trusted Next.js
  server-to-server integration. The Next.js proxy reads the same server-only
  variable, injects the backend header, and keeps the raw grant token in an
  HttpOnly cookie rather than returning it to browser JavaScript.
- Razorpay Key Secret and webhook secret are process environment values. They
  are not exposed through API responses or logs.

## Browser integration notes

CORS is configured through the `CORS_ALLOWED_ORIGINS` environment variable.
Its default allowlist contains only `https://nimbus-30.vercel.app`; configure
additional exact origins only when needed, such as a local development
frontend. Origins include scheme and host, but no path. `DJANGO_ALLOWED_HOSTS`
is a separate host-header/security setting and is not a CORS allow-list.
