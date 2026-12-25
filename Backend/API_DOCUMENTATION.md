# NIMBUS 3.0 Registration API

This document describes the Django API currently implemented by the backend.
Event presentation information is served by the frontend; API requests do not
use event IDs.

## Base URL and request format

When started locally from `Backend/` with `python manage.py runserver`, the
base URL is `http://127.0.0.1:8000`. All endpoints below use the `/api/` prefix,
require a trailing slash, and accept JSON with
`Content-Type: application/json`.

All four endpoints are public (`AllowAny`) and protected by DRF scoped
throttling. No API token is required.

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/email-verifications/` | Request an OTP |
| `POST` | `/api/email-verifications/resend/` | Resend an OTP for a session |
| `POST` | `/api/email-verifications/verify/` | Verify an OTP |
| `POST` | `/api/registrations/` | Create a registration using a verified session |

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
same normalized email is subject to the cooldown and invalidates prior
unverified, unconsumed challenges for that address.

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
extended. A resend is rejected if registration is unavailable, the session is
verified, consumed, expired, at the attempt limit, or still within the resend
cooldown. There is no separate per-session resend-count maximum.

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
  "confirmation_email_status": "pending"
}
```

## Errors

Serializer validation errors use HTTP `400` and a field-to-list JSON shape.
Service errors use `{"detail": "..."}`.

| Status | Meaning |
|---|---|
| `200` | OTP resend or verification succeeded |
| `202` | OTP request accepted and email sent |
| `201` | Registration created |
| `400` | Invalid or missing fields, invalid AKGEC email, or incorrect OTP below the attempt limit |
| `403` | Registration session is missing, unverified, or does not match the normalized email |
| `404` | Verification session does not exist for resend or verify |
| `409` | Registration unavailable, session already verified/consumed, or duplicate email/student number |
| `410` | OTP or verified session expired |
| `429` | Endpoint throttle, resend cooldown, or OTP attempt limit |
| `503` | The email provider rejected the send or the HTTPS request failed; the API returns a generic message without provider details |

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

## Data and payment safeguards

- `RegistrationAvailability` is a single Admin-managed row. Its database
  constraints enforce the singleton and valid configured windows.
- `Registration` stores participant fields, a UUID, status, timestamp, and
  confirmation-email tracking fields. Database constraints enforce global
  case-insensitive email uniqueness and exact student-number uniqueness.
- `EmailVerificationChallenge` stores normalized email, a hashed OTP, unique
  session UUID, expiry, attempt/resend counters, and verification/consumption
  state. Admin does not display the OTP hash.
- New registrations remain `awaiting_payment`. `confirmed` remains a legacy
  model choice; the API does not set it, and Admin status is read-only.
- Payment processing and verification are not implemented. Confirmation email
  delivery and the Admin retry action remain disabled until trusted payment
  verification exists.

## Browser integration notes

CORS is configured through the `CORS_ALLOWED_ORIGINS` environment variable.
Its default allowlist contains only `https://nimbus-30.vercel.app`; configure
additional exact origins only when needed, such as a local development
frontend. Origins include scheme and host, but no path. `DJANGO_ALLOWED_HOSTS`
is a separate host-header/security setting and is not a CORS allow-list.
