# NIMBUS 3.0 Registration Backend

Django REST Framework backend for the single NIMBUS 3.0 registration flow.
Event presentation content is maintained by the frontend; the backend
validates AKGEC email addresses, verifies email OTPs, controls registration
availability, and records registrations.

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

Set `DJANGO_SECRET_KEY` and `DATABASE_URL` in `.env`. For PostgreSQL, use a
PostgreSQL URL and URL-encode special characters in the username or password.
Do not commit `.env` or production credentials.

Apply the migrations to the intended local PostgreSQL database, then run the
checks and tests:

```powershell
python manage.py migrate
python manage.py check
python manage.py test
python manage.py createsuperuser
python manage.py runserver
```

The database configuration has no SQLite fallback. Confirm
`DATABASE_URL` points to the local development database before running
migrations or tests. The migration creates the single registration
availability record disabled, with no opening or closing dates; registration
remains closed until configured by an administrator.

## Registration availability

In Django Admin, open **Registration availabilities** under the
registrations app. The one configuration record has:

- `is_registration_enabled`: manual on/off switch; default `False`.
- `opens_at` and `closes_at`: timezone-aware datetimes. Both are required to
  enable registration, and `closes_at` must be later than `opens_at`.

Registration is open only when the record exists, the switch is enabled, both
dates are valid, and the current time is between the dates inclusively.
Missing or invalid configuration fails closed. OTP requests, resends, and
registration submissions enforce this in the backend. The Admin record cannot
be added twice or deleted.

## API

All API paths begin with `/api/`, accept JSON, and are publicly accessible
without an API token. Scoped request throttles apply.

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/email-verifications/` | Request an OTP with `{"email": "student@akgec.ac.in"}` |
| `POST` | `/api/email-verifications/resend/` | Resend using `verification_session_id` |
| `POST` | `/api/email-verifications/verify/` | Verify using `verification_session_id` and six-digit `otp` |
| `POST` | `/api/registrations/` | Create a registration using a verified session |

The registration payload requires `full_name`, `student_number`,
`college_email`, `phone_number`, `branch`, `gender`, `residence`, and
`verification_session_id`. `residence` must be `hosteller` or `day_scholar`.
Email is trimmed and lowercased and must use the exact `akgec.ac.in` domain.
The email used at submission must match the verified session.

OTP codes are securely generated, stored as hashes, expire after five
minutes, and are limited to five incorrect attempts. The resend cooldown is
60 seconds; resending replaces the prior code. OTPs are never returned by the
API. Registration creation and session consumption happen atomically.

Successful registration returns `201 Created` with a UUID, timestamp,
`awaiting_payment` status, and pending confirmation-email status. The
database enforces globally unique email addresses (case-insensitive) and
student numbers (exact comparison).

See [API_DOCUMENTATION.md](./API_DOCUMENTATION.md) for complete request and
response examples, field validation, status codes, and rate-limit defaults.

## Email

Local development continues to use Django's console email backend. It prints
the email body, including the OTP, to the local terminal; it is rejected when
`DEBUG=False`.

For the Render production service, use Brevo's HTTPS transactional API through
Django Anymail, not SMTP. Configure these Render environment variables:

- `DEBUG=False`
- `EMAIL_BACKEND=anymail.backends.brevo.EmailBackend`
- `BREVO_API_KEY` with a Brevo v3 API key (not an SMTP key)
- `DEFAULT_FROM_EMAIL` with a sender address verified in Brevo

The API key is read from the environment and is not stored in source control.
`EMAIL_TIMEOUT` defaults to 10 seconds and bounds the Anymail HTTPS request.
Anymail API request debugging is explicitly disabled so OTP message bodies and
provider responses are not printed by the email backend. Provider rejections
and request failures are returned to the API as a generic `503` response.
Successful API submission means Brevo accepted the message for processing; it
does not guarantee inbox delivery. Brevo can report some delivery issues after
accepting a message, and this backend does not currently process delivery
webhooks.

Final registration confirmation emails are intentionally disabled. The
backend has no payment processor or trusted payment-verification mechanism;
registration stays `awaiting_payment`, and the Admin retry action does not
send confirmation email. Do not treat a registration or a `confirmed` model
choice as payment evidence.

## Database and migrations

- `RegistrationAvailability` is a singleton Admin-managed registration gate.
- `Registration` stores participant data and registration/payment-safe status,
  with global duplicate-prevention constraints.
- `EmailVerificationChallenge` stores a normalized email, hashed OTP,
  verification session, expiry, counters, and consumption state.
- The historical `events` app and migration files remain installed so earlier
  migration dependencies remain resolvable. The Event model and table are no
  longer part of the runtime schema after the forward migrations are applied.

Apply migrations only to the intended local database. Do not connect this
development setup to Neon production when running local migrations or tests.
