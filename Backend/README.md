# CCC Event Registration Backend

Django REST Framework backend for configurable CCC events and individual
registrations, including email verification and individual registration APIs.

## Requirements and local setup

- Python 3.10 or newer
- PostgreSQL

From the repository root in Windows PowerShell:

```powershell
Set-Location .\Backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Set `DJANGO_SECRET_KEY` and `DATABASE_URL` in `.env`. Generate a local secret:

```powershell
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

Create the PostgreSQL database before running migrations. URL-encode special
characters in the database username or password. Check database connectivity
before applying migrations:

```powershell
python manage.py check --database default
python manage.py migrate
python manage.py test
python manage.py createsuperuser
python manage.py runserver
```

SQLite is not configured as a fallback. Do not migrate or run database tests
until `DATABASE_URL` points to a reachable PostgreSQL database.

## Email configuration

The default email backend is Django's console backend. OTP emails, including
their codes, are printed to the development console; API responses and
application logs do not include OTP values. Tests use Django's in-memory email
backend and its test outbox.

The console backend is allowed only when `DEBUG=True`. Production startup
(`DEBUG=False`) rejects the console backend. To use SMTP in production, set
`EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend` and configure
`EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`,
`EMAIL_USE_TLS=True` or `EMAIL_USE_SSL=True`, and `DEFAULT_FROM_EMAIL` through
environment variables. Production startup checks the SMTP host, credentials,
and transport encryption. SMTP is not required for local development, and no
sender account or credentials are included here.

## OTP API

All endpoints accept and return JSON. Email is normalized to lowercase. The
exact AKGEC email domain has not been configured; add that validation only
after confirming the official domain.

### Request a code

`POST /api/events/{event_id}/email-verifications/`

```json
{ "email": "student@example.edu" }
```

Returns `202 Accepted` with a verification session ID and expiry. It never
returns the OTP. Requests are accepted only while the event status and any
configured registration window are open.

### Resend a code

`POST /api/email-verifications/resend/`

```json
{ "verification_session_id": "<uuid>" }
```

Returns `200 OK` with the same session ID and updated expiry. The previous OTP
is replaced. The session must be active, unexpired, below its attempt limit,
and past the resend cooldown.

### Verify a code

`POST /api/email-verifications/verify/`

```json
{
  "verification_session_id": "<uuid>",
  "otp": "<six-digit-code>"
}
```

Returns `200 OK` and `verified: true` on success. Incorrect codes increment
the server-side attempt counter. Expired, verified, consumed, and locked
sessions cannot be reused. The registration API validates the event,
normalized email, and verification session server-side; no client-supplied
verification flag is trusted.

OTP lifetime, resend cooldown, attempt maximum, and API throttle rates are
configurable through `OTP_EXPIRY_SECONDS`, `OTP_RESEND_COOLDOWN_SECONDS`,
`OTP_MAX_ATTEMPTS`, `OTP_REQUEST_RATE`, `OTP_RESEND_RATE`, and
`OTP_VERIFY_RATE`. Defaults are five minutes, 60 seconds, five attempts, and
5/hour, 5/hour, and 10/hour respectively.

DRF's scoped throttling uses Django's configured cache. For deployments with
multiple application workers, configure a shared cache backend so throttles
are consistent across workers.

### Create a registration

`POST /api/events/{event_id}/registrations/`

```json
{
  "full_name": "Student Name",
  "student_number": "STUDENT_NUMBER",
  "college_email": "student@example.edu",
  "phone_number": "PHONE_NUMBER",
  "branch": "BRANCH",
  "gender": "GENDER",
  "residence": "hosteller",
  "verification_session_id": "<verified-session-uuid>"
}
```

`residence` must be `hosteller` or `day_scholar`. A `201 Created` response
includes the unique registration ID, registration status, timestamp, and
confirmation email delivery status. The backend validates that the verified
session belongs to the same event and normalized email and has not expired or
been consumed. Registration creation and session consumption happen in one
database transaction.

Example success response:

```json
{
  "detail": "Registration created successfully.",
  "registration_id": "<registration-uuid>",
  "registered_at": "<timestamp>",
  "status": "awaiting_payment",
  "confirmation_email_status": "pending"
}
```

Invalid request fields return `400`, a missing event returns `404`, closed
registration or a duplicate participant returns `409`, and invalid or
unverified sessions return `403` (expired sessions return `410`).

After that transaction commits, the registration remains
`awaiting_payment`. Confirmation email delivery is disabled until a trusted
payment-verification mechanism is implemented; a `confirmed` status alone is
not proof of payment. Django Admin exposes delivery tracking, but its retry
action currently reports that delivery is disabled and does not attempt to
send or alter tracking data.

## Database models

- `Event` stores configurable event information, registration dates, and
  status. New events default to draft and have no invented event details.
- `Registration` stores a participant's details and unique registration UUID.
  Duplicate email (case-insensitive) and student number are prevented per
  event. Confirmation email status, attempt count, last-attempt time, and
  sent time are stored with the registration.
- `EmailVerificationChallenge` stores an event/email pair, a hashed OTP,
  unique session UUID, expiry, attempt/resend counters, and verification and
  consumption state. OTP hashes are not shown in Django Admin.

The challenge uses the existing Phase 2 schema. Registration confirmation
delivery tracking adds fields to the registration model in migration
`0002_registration_confirmation_email_attempts_and_more`.

## Project layout

- `config/` contains Django settings and project entry points.
- `apps/events/` contains configurable event data.
- `apps/registrations/` contains registrations, OTP APIs, and email services.
