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
