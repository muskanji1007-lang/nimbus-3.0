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

Payment configuration uses integer paise and Razorpay Test Mode by default:

- `NIMBUS_REGISTRATION_FEE_PAISE=9900` (INR 99)
- `NIMBUS_PAYMENT_CURRENCY=INR`
- `RAZORPAY_MODE=test`
- `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, and `RAZORPAY_WEBHOOK_SECRET`
- `REGISTRATION_ACCESS_OTP_REQUEST_RATE=5/hour`
- `REGISTRATION_ACCESS_OTP_RESEND_RATE=5/hour`
- `REGISTRATION_ACCESS_OTP_VERIFY_RATE=10/hour`
- `REGISTRATION_ACCESS_GRANT_RATE=5/hour`
- `REGISTRATION_RECOVERY_STATUS_RATE=30/minute` (env var mapped to DRF `DEFAULT_THROTTLE_RATES["registration_recovery_status"]`)
- `REGISTRATION_ACCESS_GRANT_EXPIRY_SECONDS=900`
- `PAYMENT_ORDER_CREATE_RATE=10/hour`
- `PAYMENT_VERIFY_RATE=20/hour`
- `PAYMENT_WEBHOOK_RATE=120/minute`
- `RAZORPAY_CONNECT_TIMEOUT_SECONDS=5`
- `RAZORPAY_READ_TIMEOUT_SECONDS=15`
- `REGISTRATION_ACCESS_SERVER_TOKEN` (empty in local DEBUG; required in production)

Local `DEBUG=True` may leave Razorpay credentials empty. Production
(`DEBUG=False`) requires all three Razorpay values, and `RAZORPAY_KEY_ID`
must match the mode prefix (`rzp_test_` or `rzp_live_`). Live mode is
rejected while `DEBUG` is True. The Key Secret and webhook secret are
backend-only; do not put them in frontend environment variables, API
responses, or logs. The backend rejects a fee or currency other than 9900
paise / INR at startup. Set a long random `REGISTRATION_ACCESS_SERVER_TOKEN`
in production and share it only between Django and the trusted Next.js server.
Registration creation and access-grant issuance return a raw grant token only
to callers authenticated with this server-to-server secret. Phase 3 adds
idempotent Razorpay order creation at
`POST /api/registrations/{registration_id}/payment-orders/` using the scoped
registration access grant as a Bearer token and a required `Idempotency-Key`
header. Phase 4 adds Checkout signature verification and authoritative payment
settlement at `POST /api/payments/verify/` and signed webhook ingestion at
`POST /api/payments/razorpay/webhook/`. Phase 5 adds the transactional
confirmation-email outbox (`PaymentConfirmationOutbox`), the
`process_confirmation_emails` worker command, and hardened Django Admin
safeguards with a permission-gated retry action. Refunds and frontend payment
UI/proxy integration (Phase 6) remain unimplemented.

The Next.js proxy uses the same `REGISTRATION_ACCESS_SERVER_TOKEN` variable
from its server environment. Set it to the same nonempty value in both
services when using registration locally or in production; never configure it
as `NEXT_PUBLIC_*`. The proxy removes the raw token from its JSON response and
stores it in a `Secure`, `HttpOnly`, `SameSite=Lax` cookie at `/api`, expiring
at the backend-provided grant expiry.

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

All API paths begin with `/api/` and accept JSON. OTP endpoints are public and
throttled. Registration creation and grant issuance require the
`X-Registration-Access-Token` header; the shared value must remain server-side.

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/email-verifications/` | Request an OTP with `{"email": "student@akgec.ac.in"}` |
| `POST` | `/api/email-verifications/resend/` | Resend using `verification_session_id` |
| `POST` | `/api/email-verifications/verify/` | Verify using `verification_session_id` and six-digit `otp` |
| `POST` | `/api/registrations/` | Create a registration using a verified session |
| `POST` | `/api/registration-access/otp/` | Request a recovery OTP |
| `POST` | `/api/registration-access/otp/resend/` | Resend a recovery OTP |
| `POST` | `/api/registration-access/otp/verify/` | Verify a recovery OTP |
| `POST` | `/api/registration-access/` | Issue an access grant (trusted Next.js server only) |
| `POST` | `/api/registrations/{registration_id}/payment-orders/` | Create or replay a Razorpay payment order (Bearer grant + `Idempotency-Key`) |
| `POST` | `/api/payments/verify/` | Verify Checkout signature and settle captured payments (Bearer grant) |
| `POST` | `/api/payments/razorpay/webhook/` | Signed Razorpay webhook ingestion (`X-Razorpay-Signature` + `X-Razorpay-Event-Id`) |

The registration payload requires `full_name`, `student_number`,
`college_email`, `phone_number`, `branch`, `gender`, `residence`, and
`verification_session_id`. `residence` must be `hosteller` or `day_scholar`.
Email is trimmed and lowercased and must use the exact `akgec.ac.in` domain.
The email used at submission must match the verified session.

OTP codes are securely generated, stored as hashes, expire after five
minutes, and are limited to five incorrect attempts. The resend cooldown is
60 seconds; resending replaces the prior code. OTPs are never returned by the
API. Registration creation and session consumption happen atomically.

Successful backend registration returns `201 Created` with a UUID, timestamp,
`awaiting_payment` status, pending confirmation-email status, a
`registration_access_token`, and its grant `expires_at` for the trusted
Next.js server. The proxy keeps the raw token out of the browser response and
stores it in the HttpOnly cookie described above. The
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

Razorpay credentials are likewise read from the environment and are not stored
in source control. `razorpay==2.0.2` is used with automatic retries disabled
for Phase 3 order creation and Phase 4 payment verification/webhook signature
checks. `PaymentAttempt`, `PaymentTransaction`, `PaymentWebhookEvent`, and
`PaymentConfirmationOutbox` use portable Django ORM constraints (migrations
`0005`–`0012`), including single-attempt-per-unresolved-state,
single-accepted-payment, and one-confirmation-outbox-per-registration
constraints, plus application-layer lifecycle/immutability guards; no custom
PostgreSQL triggers are currently checked in. Refunds and frontend payment
UI/proxy integration (Phase 6) are not implemented.

`Registration`, `EmailVerificationChallenge`, `RegistrationAccessGrant`,
`PaymentAttempt`, `PaymentTransaction`, `PaymentWebhookEvent`, and
`PaymentConfirmationOutbox` are read-only in Django Admin (add, change, and
delete are disabled). Sensitive hashes and fencing tokens (`otp_hash`,
`token_hash`, `processing_claim_token`, and `claim_token`) are excluded from
Admin forms.

Migration `0006` refuses rollback while any `PaymentAttempt` is in
`reconciliation_required`, because migration `0005` cannot represent that
state. Migration `0009` removes `reconciliation_required` from the
`uniq_active_payment_attempt_per_reg` partial unique constraint so that a
displaced competing attempt (put into `reconciliation_required` during
late-capture settlement) can coexist with the winning `paid` attempt.
Migration `0009` refuses rollback if any registration has multiple attempts
in the broader old "active" set. The guard preserves the payment state and
raises before the older constraint is restored. Resolve those attempts
explicitly before retrying a rollback; the migration does not automatically
relabel or delete them.

Captured payments are accepted only after their payment attempt is saved as
`paid` in the same settlement transaction. A capture for a `cancelled` or
`expired` attempt is retained as unaccepted captured evidence and moved to
`reconciliation_required`; it does not confirm the registration or displace
another attempt. Migration `0010` persists a monotonic
`manual_reconciliation_required` marker so later Checkout verification and
webhook deliveries cannot accept that capture or clear its manual-review
reason. Migration `0010` refuses rollback while marked attempts exist so this
protection cannot be removed while their captured evidence remains unresolved.
Ordinary unresolved reconciliation attempts and failed-attempt late captures
remain eligible for acceptance after authoritative verification. No automatic
refunds are issued.

The API key is read from the environment and is not stored in source control.
`EMAIL_TIMEOUT` defaults to 10 seconds and bounds the Anymail HTTPS request.
Anymail API request debugging is explicitly disabled so OTP message bodies and
provider responses are not printed by the email backend. Provider rejections
and request failures are returned to the API as a generic `503` response.
Successful API submission means Brevo accepted the message for processing; it
does not guarantee inbox delivery. Brevo can report some delivery issues after
accepting a message, and this backend does not currently process delivery
webhooks.

### Payment confirmation email outbox (Phase 5)

Payment confirmation emails use a durable transactional outbox
(`PaymentConfirmationOutbox`, migration `0012`) instead of Celery, Redis, or
RQ. No historical backfill runs during migration; registrations confirmed
before Phase 5 are not automatically queued.

- **Enqueueing:** `_settle_provider_payment_locked` creates one outbox row
  atomically inside the same database transaction that accepts a captured
  `PaymentTransaction` and transitions `Registration.status` to `confirmed`.
  This is the only path that creates outbox records; Admin retry cannot create
  a missing row. No email is sent while holding settlement or database locks.
- **Worker command:** Process due deliveries from `Backend/`:

```powershell
python manage.py process_confirmation_emails --limit 25
python manage.py process_confirmation_emails --dry-run
```

- **Operational scheduling:** Schedule `process_confirmation_emails`
  externally (for example, a Render Cron Job running every 1–5 minutes) once
  production email delivery is approved and verified.
- **Retry and lease recovery:**
  - `CONFIRMATION_EMAIL_MAX_ATTEMPTS` (default `5`)
  - `CONFIRMATION_EMAIL_RETRY_BASE_SECONDS` (default `60`)
  - `CONFIRMATION_EMAIL_RETRY_MAX_SECONDS` (default `3600`)
  - `CONFIRMATION_EMAIL_LEASE_SECONDS` (default `120`; automatically extended
    to at least `EMAIL_TIMEOUT + 30` seconds)
  - Workers claim rows with `SELECT ... FOR UPDATE SKIP LOCKED` on PostgreSQL
    using a per-claim UUID token and expiring lease.
  - Database locks are released before calling the email provider.
  - Expired `processing` leases are reclaimed by subsequent worker runs; stale
    workers are fenced out and cannot overwrite newer results.
  - Failed sends record a safe error category (`provider_timeout`,
    `provider_error`, `transport_error`, `not_accepted`, or
    `unexpected_send_error`), schedule exponential backoff up to the max
    attempt limit, and never reverse a confirmed registration.
  - Delivery is **at-least-once**. The outbox UUID is an internal delivery
    identifier and is not used as a provider idempotency key. A timeout or
    other ambiguous provider outcome can be followed by a retry even if the
    first request was accepted, so duplicate email is possible with Brevo and
    other configured backends.
- **Admin retry permission:** Grant the explicit
  `registrations.retry_confirmation_email` permission (for example, via a
  Django Admin Group) to operators who may retry an eligible registration's
  existing `failed` outbox record. Missing outbox rows are reported and never
  created by Admin; historical registrations without rows remain untouched.
  Pending, processing, and sent records are not changed. The action never sends
  email synchronously during the Admin request and grants one additional
  attempt per explicit retry of a failed record.
- **Safe local development and testing:** Keep `DEBUG=True` and use Django's
  console backend (or `locmem` in automated tests) so no real student emails
  are sent. Passing startup configuration checks does **not** prove live Brevo
  deliverability.

Phase 4 provides backend-only Razorpay Checkout signature verification and
signed webhook processing, with authoritative provider fetches. Only an
accepted captured payment can move a registration from `awaiting_payment` to
`confirmed`. Registration status alone is not payment evidence; use the
accepted, server-verified `PaymentTransaction` record.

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

## Temporary Render production activation

The temporary `activate_nimbus_production` management command is intended to
run as an authenticated Render one-off job, not through an HTTP endpoint. It
requires `DATABASE_URL`, `NIMBUS_EXPECTED_NEON_HOST`, and
`NIMBUS_EXPECTED_NEON_DATABASE` in the process environment. The `DATABASE_URL`
must identify PostgreSQL, the expected `.neon.tech` host, a database, and
credentials, and include `sslmode=require`, `sslmode=verify-ca`, or
`sslmode=verify-full`. The effective Django database options must preserve the
same secure TLS mode. The command rejects weaker or missing modes.

Before connecting, the command compares the URL and effective Django database
configuration with the expected host and database. It then acquires a
transaction-scoped PostgreSQL advisory lock and, inside that same transaction
and connection, checks the driver's active host, `current_database()`, and
`current_schema()`. It verifies TLS directly on the active client-side Psycopg
connection using `pgconn.ssl_in_use`; it does not rely on `pg_stat_ssl`, which
may report false when a Neon proxy terminates TLS. It refuses to plan or migrate
if the host/database does not match, the schema is not `public`, client-side TLS
is disabled, or the Psycopg TLS API cannot be verified. The same live checks
run again before availability activation.
Credentials and connection details are suppressed. The lock serializes this
command, including with Neon pooled connections; it does not serialize the
web service or unrelated migration tools. It can run as a Render one-off job
or locally from PowerShell in `Backend` using `.venv\Scripts\python.exe`; for
a local run, provide production settings only through process environment
variables, never the local `.env`.

For a local **PLAN-only** preflight, run the saved PowerShell script from the
`Backend` directory:

```powershell
.\scripts\activate_nimbus_production.ps1
```

The script securely prompts for the production database URL, Django secret,
and Brevo key, plus the expected Neon hostname, database name, and sender
address. It sets `NIMBUS_SKIP_DOTENV=1` only for its child Django process, so
that process does not inspect or load `Backend/.env`. The script invokes only
`activate_nimbus_production --plan-only`; it has no APPLY mode and does not
apply migrations or change registration availability. Review its reported
target and migration plan before taking any separately authorized action.

Before using the command, inspect the migration plan with:

```text
python manage.py activate_nimbus_production --plan-only
```

This mode prints migration status and performs target, TLS, and data-safety
checks without applying migrations or changing availability. It takes and
releases the temporary advisory lock, but performs no persistent schema or
application-data writes. The command
refuses pending Event-removal migrations if affected legacy Event,
registration, or OTP-challenge tables contain rows. If the plan is safe, run
the command without `--plan-only` as a separate one-off job. It applies
migrations, verifies the migration graph again, and initializes availability
only if this same run applies the migration that creates the singleton.
Consequently, a rerun after activation will not interpret a disabled/empty
record as a fresh default, even if an administrator cleared both dates.
Existing configured dates and the manual OFF switch are not overwritten.
After activation, close registration by setting only
`is_registration_enabled=False`; leave the dates in place. If the availability
migration was already applied before this command runs, it refuses to infer
that an empty/disabled record should be activated; configure it through Django
Admin instead. The opening time is sampled from the executing process in
`Asia/Kolkata`; the closing time is 31 January 2027 at 11:59 PM IST.

The command applies migrations and availability changes in one PostgreSQL
transaction and refuses reverse or non-atomic migration plans. It checks that
no migrations remain pending before activation. If a migration/database error
occurs, the command reports that the production outcome is **UNKNOWN** and
instructs the operator not to rerun APPLY until the database has been
inspected. This is especially important if the connection is lost while
COMMIT is in progress: the server may have committed even if the client did
not receive confirmation. Do not interpret the error as proof that rollback
succeeded.

To reconcile an UNKNOWN outcome, first select the intended project, branch,
and database in the authenticated Neon SQL Editor. Run only these read-only
queries; do not create missing tables or change rows:

```sql
SELECT current_database(), current_schema();

SELECT app, name, applied
FROM django_migrations
ORDER BY app, name;

SELECT is_registration_enabled, opens_at, closes_at
FROM registrations_registrationavailability
WHERE id = 1;
```

Confirm the first query reports the intended database and `public` schema.
The SQL Editor's `pg_stat_ssl` value does not verify client-to-Neon TLS when
Neon's proxy terminates that connection; the activation command verifies TLS
on its own active Psycopg connection. Compare the migration rows with the
checked-in migration graph and the availability row with the intended state.
A missing table is evidence to record, not permission to create it. If the
state is mixed or unclear, stop and investigate; do not rerun APPLY. Once the
target and state are understood,
`--plan-only` can provide a fresh guarded migration plan. If migrations
committed but availability is still disabled, reconcile through Django Admin
only after reviewing the state; the command intentionally will not infer that
a later rerun should activate an existing empty/disabled singleton.

Run the apply job only while registration writes and other migration
operations are quiesced. The advisory lock serializes this management command,
not the live web service or other migration tools. If `registrations.0004`
was already applied separately, the command will not infer that an
empty/disabled availability record should be enabled; configure it through
Django Admin after reviewing the database state.

Render's one-off job API uses the base web service's latest successful build
and configured environment variables. Render Free services do not support
Shell access, pre-deploy commands, or one-off jobs. One-off jobs require an
eligible paid compute plan and are billed while they run. This repository has
no checked-in `render.yaml`, `Procfile`, or Dockerfile; verify the service's
root directory and existing build/start commands in the Render Dashboard.

Because a new command must be included in the deployed build, deployment of
this temporary code requires explicit approval. Create a plan-only job first
and inspect its logs; then create the apply job. Use Render's authenticated
Create job API (`POST
https://api.render.com/v1/services/{SERVICE_ID}/jobs`) with a `startCommand`
of `python manage.py activate_nimbus_production --plan-only` when the service
root directory is `Backend`, or
`cd Backend && python manage.py activate_nimbus_production --plan-only` when
the root is the repository. Send the second request without `--plan-only`
only after reviewing the first job's results. Select an eligible paid
one-off compute plan; Render currently lists `plan-srv-006` as its smallest
web-service job plan, but verify current availability and billing in Render
before creating a job. Keep the Render API key in an authenticated local
environment and never put it, `DATABASE_URL`, or other credentials in source,
job arguments, or logs.

After successful activation, remove the temporary command and its
target-confirmation variables in a separately approved cleanup change/deploy.
Do not expose a database-management HTTP endpoint.
