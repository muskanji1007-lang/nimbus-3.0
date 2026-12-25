# NIMBUS Backend API Documentation

This document describes the API currently implemented in the Django backend.
It is based on the URL configuration, views, serializers, validators, models,
services, settings, and tests. It does not describe planned payment or email
features as if they were available.

> **Note:** The OTP section in the existing `README.md` is out of date: it says
> the AKGEC email domain is not configured and shows an `example.edu` address.
> The current backend validates the exact `akgec.ac.in` domain, as described
> here.

## Base URL and request format

When started locally from `Backend/` with `python manage.py runserver`, Django
uses:

```text
http://127.0.0.1:8000
```

All API paths begin with `/api/`. Send JSON with
`Content-Type: application/json`; successful API responses and API errors are
JSON. Paths shown below include the required trailing slash.

The four API endpoints are public (`AllowAny`) and do not require an API token.
They are still subject to Django REST Framework scoped throttling.

## Endpoints

| Method | Complete local URL pattern | Purpose |
|---|---|---|
| `POST` | `http://127.0.0.1:8000/api/events/{event_id}/email-verifications/` | Request an email OTP for an event |
| `POST` | `http://127.0.0.1:8000/api/email-verifications/resend/` | Resend an OTP for an existing verification session |
| `POST` | `http://127.0.0.1:8000/api/email-verifications/verify/` | Verify an OTP |
| `POST` | `http://127.0.0.1:8000/api/events/{event_id}/registrations/` | Create an individual registration using a verified session |

`event_id` is the integer primary key of an existing internal `Event` record.
There is no public event-list or event-detail API, and no API for serving event
presentation details. The frontend needs to obtain the correct event ID
separately; how that ID will be provided to the frontend is not defined by the
current API.

The Django Admin UI is available at `/admin/` for authorized administrators.
It is not a frontend JSON API.

## 1. Request an OTP

**Request**

```http
POST /api/events/{event_id}/email-verifications/
Content-Type: application/json
```

```json
{
  "email": "student@akgec.ac.in"
}
```

| Field | Type | Required | Validation |
|---|---|---:|---|
| `email` | string | Yes | Valid email address, at most 254 characters; normalized by trimming outer whitespace and lowercasing; domain must be exactly `akgec.ac.in` |

Only addresses at `@akgec.ac.in` are accepted. Addresses from Gmail, other
domains, or lookalike domains such as `akgec.ac.in.example.com` are rejected.
No additional email or student-number format is enforced here.

The event must exist and be open for registration. If configured, the current
time must be at or after `registration_start` and at or before
`registration_end`.

**Success — `202 Accepted`**

```json
{
  "detail": "If the address can receive email for this event, a verification code has been sent.",
  "verification_session_id": "<uuid>",
  "expires_at": "<ISO-8601 datetime>"
}
```

The OTP is sent by email and is not included in the API response. The session
ID is required for resend, verification, and registration.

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

| Field | Type | Required | Validation |
|---|---|---:|---|
| `verification_session_id` | UUID string | Yes | Must identify an existing verification session |

Resending replaces the previous OTP, retains the same session ID, and extends
the session expiry. A resend is rejected if the session is verified,
consumed, expired, has reached the OTP attempt limit, or has not passed the
resend cooldown. The associated event must still be open and within its
configured registration window.

**Success — `200 OK`**

```json
{
  "detail": "A new verification code has been sent.",
  "verification_session_id": "<same-session-uuid>",
  "expires_at": "<updated-ISO-8601-datetime>"
}
```

There is no separate configured per-session resend-count maximum. The resend
cooldown and API throttle still apply.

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

| Field | Type | Required | Validation |
|---|---|---:|---|
| `verification_session_id` | UUID string | Yes | Must identify an existing verification session |
| `otp` | string | Yes | Exactly six ASCII digits; whitespace is not trimmed |

**Success — `200 OK`**

```json
{
  "detail": "Email verified successfully.",
  "verified": true,
  "verification_session_id": "<same-session-uuid>"
}
```

The OTP is checked against its stored hash and is not returned by the API.
Incorrect codes increment the attempt counter. A verification session cannot
be verified again after it has been verified or consumed.

## 4. Create a registration

**Request**

```http
POST /api/events/{event_id}/registrations/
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

All listed fields are required. The backend validates them as follows:

| Field | Type | Required | Validation |
|---|---|---:|---|
| `full_name` | string | Yes | At most 150 characters |
| `student_number` | string | Yes | At most 50 characters; no specific format or prefix is enforced |
| `college_email` | string | Yes | Valid email address, at most 254 characters; normalized by trimming outer whitespace and lowercasing; domain must be exactly `akgec.ac.in` |
| `phone_number` | string | Yes | At most 20 characters; no additional phone-number format is enforced |
| `branch` | string | Yes | At most 100 characters; no fixed list of branches is enforced |
| `gender` | string | Yes | At most 50 characters; no fixed list of values is enforced |
| `residence` | string | Yes | Must be exactly `hosteller` or `day_scholar` |
| `verification_session_id` | UUID string | Yes | Must identify a verified, unexpired session belonging to this event and the normalized `college_email`; cannot have been consumed |

The event must exist and be open for registration, including any configured
registration window. A successful request creates the registration with
`awaiting_payment` status and consumes the verification session atomically.
Duplicate email addresses (case-insensitive) and duplicate student numbers
are prevented per event.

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

This response does not include the participant's submitted details or event
presentation information. There is currently no endpoint to retrieve or
update a registration by its registration ID.

## Registration statuses

The registration model defines these status values:

| Value | Meaning in the current backend |
|---|---|
| `awaiting_payment` | The registration was created after successful OTP verification. This is the status assigned by the registration API. |
| `confirmed` | A model choice exists, but there is no payment verification mechanism. The registration API does not set this status, and the Admin status field is read-only. Do not treat this value alone as payment evidence. |
| `cancelled` | A model choice exists; there is no public API endpoint to set or change it. |
| `pending` | A legacy model choice retained for compatibility. New registrations are not created with this value. |

`confirmation_email_status` is a separate field. New registrations return
`pending`. Values in the model are `pending`, `sent`, and `failed`, but
confirmation email delivery and Admin retries are currently disabled until a
trusted payment-verification mechanism is implemented. No payment-processing
or payment-verification endpoint is available.

## Error responses

Serializer validation errors use HTTP `400 Bad Request` and a field-to-list
format. For example:

```json
{
  "college_email": [
    "Only @akgec.ac.in student email addresses are accepted."
  ]
}
```

Service errors use a `detail` string, for example:

```json
{
  "detail": "Event not found."
}
```

The following status codes are used by the current endpoints:

| HTTP status | When it occurs |
|---|---|
| `200 OK` | OTP resend or successful OTP verification |
| `202 Accepted` | OTP request accepted and email sent |
| `201 Created` | Registration created |
| `400 Bad Request` | Invalid/missing request fields, invalid email, or incorrect OTP before the attempt limit is reached |
| `403 Forbidden` | Registration session is missing, unverified, or does not match the event and normalized email |
| `404 Not Found` | Event does not exist, or a session does not exist for the resend/verify endpoints. For registration, a missing or mismatched session returns `403`. |
| `409 Conflict` | Registration/event is not open; session is already verified or consumed; or a duplicate registration exists |
| `410 Gone` | OTP or verified session has expired |
| `429 Too Many Requests` | Endpoint throttle, resend cooldown, or OTP attempt limit |
| `503 Service Unavailable` | Verification email could not be sent |

Some conditions share a status code. The response's `detail` message identifies
the specific service error. A malformed UUID or OTP also produces a `400`
field-validation response.

## OTP lifetime, attempts, and rate limits

Defaults from the current settings are:

| Setting | Default | Effect |
|---|---:|---|
| `OTP_EXPIRY_SECONDS` | `300` seconds | OTP/session lifetime |
| `OTP_RESEND_COOLDOWN_SECONDS` | `60` seconds | Minimum interval before another OTP request/resend for the same challenge |
| `OTP_MAX_ATTEMPTS` | `5` | Maximum incorrect verification attempts; reaching the limit blocks further verification and resend for that session |
| `OTP_REQUEST_RATE` | `5/hour` | Request-OTP endpoint throttle |
| `OTP_RESEND_RATE` | `5/hour` | Resend endpoint throttle |
| `OTP_VERIFY_RATE` | `10/hour` | Verify endpoint throttle |
| `REGISTRATION_CREATE_RATE` | `5/hour` | Registration endpoint throttle |

These values can be overridden through environment configuration. A new OTP
request for the same event and normalized email is subject to the cooldown and
expires previous unverified, unconsumed challenges for that event/email.

## Frontend integration workflow

1. Obtain the event's integer `event_id` from the team or deployment
   configuration; there is no event lookup endpoint.
2. Collect the registration details and the student's `@akgec.ac.in` email.
3. Request an OTP using `POST /api/events/{event_id}/email-verifications/`.
4. Store the returned `verification_session_id` for this flow and show the
   OTP input. Do not expect the OTP in the API response.
5. If needed, resend using `POST /api/email-verifications/resend/` and the
   same session ID.
6. Verify the code using `POST /api/email-verifications/verify/`.
7. After a successful response with `"verified": true`, submit the required
   registration fields plus that same `verification_session_id` to
   `POST /api/events/{event_id}/registrations/`. The `college_email` must
   normalize to the same email used for the OTP request.
8. On `201 Created`, display the returned registration ID and
   `awaiting_payment` status. Do not display the registration as confirmed.

Example browser calls:

```javascript
const API_BASE_URL = "http://127.0.0.1:8000/api";

async function postJson(path, body) {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });

  const data = await response.json();
  if (!response.ok) {
    throw { status: response.status, data };
  }
  return data;
}

const otpRequest = await postJson(
  `/events/${eventId}/email-verifications/`,
  { email }
);
const sessionId = otpRequest.verification_session_id;

await postJson("/email-verifications/verify/", {
  verification_session_id: sessionId,
  otp: enteredOtp,
});

const registration = await postJson(
  `/events/${eventId}/registrations/`,
  {
    full_name: fullName,
    student_number: studentNumber,
    college_email: email,
    phone_number: phoneNumber,
    branch,
    gender,
    residence,
    verification_session_id: sessionId,
  }
);
```

Handle non-2xx responses using the returned status code and JSON body. For
validation errors, show the messages associated with each field. For
`429`, allow the user to wait before retrying; for `503`, explain that the
verification email could not be sent and allow a later retry.

## CORS and frontend origin

CORS is not currently configured in this backend: the installed apps and
middleware do not include CORS support, and there is no CORS-origin setting.
`DJANGO_ALLOWED_HOSTS` is a host-header/security setting, not a CORS
allow-list. A browser frontend served from a different origin may therefore
be blocked by the browser even when the API server is reachable.

The frontend's deployed origin has not been provided or verified. Before
cross-origin browser integration/deployment, CCC must provide the exact
frontend origin(s) and the backend must be configured to allow them. Do not
put the frontend origin in `DJANGO_ALLOWED_HOSTS` as a substitute for CORS.
For local development, use a same-origin setup or a frontend development
proxy if the frontend tooling supports one; no such proxy is configured by
this backend.

## Not implemented

- Payment creation, processing, payment status retrieval, and payment
  verification.
- Registration confirmation after payment.
- Final registration confirmation email delivery. Both direct delivery and
  the Admin retry action are intentionally blocked until trusted payment
  verification exists.
- Public event list/detail endpoints or endpoints for event presentation
  details.
- Registration read, update, or cancellation endpoints.
