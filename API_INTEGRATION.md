# NIMBUS 3.0 Frontend and Backend Integration

The frontend is built with Next.js. It integrates with the Django API described
in [Backend/API_DOCUMENTATION.md](./Backend/API_DOCUMENTATION.md). Event
presentation information remains static frontend content; API requests do not
send event IDs or event codes.

## API base URL configuration

The browser API client reads `NEXT_PUBLIC_API_BASE_URL`. Set this variable in
the Vercel project's Environment Variables for each required deployment
environment, then redeploy because Next.js inlines public variables at build
time.

Example format (replace the placeholder with the deployed Django backend's
origin; do not include `/api` or a trailing slash):

```env
NEXT_PUBLIC_API_BASE_URL=https://your-backend-host.example
```

The repository root `.env.example` contains this placeholder. It must be
replaced with the actual public backend origin before a live integration test.
Do not use `BACKEND_API_URL`; it is not browser-exposed. The frontend does not
default to localhost or a particular hosting provider.

## Implemented request flow

The registration form now collects the backend's documented fields and uses
this sequence:

1. `POST /api/email-verifications/` with `{"email": "student@akgec.ac.in"}`.
2. `POST /api/email-verifications/verify/` with the returned
   `verification_session_id` and six-digit OTP.
3. Optionally, `POST /api/email-verifications/resend/` with that session ID.
4. `POST /api/registrations/` with:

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

The `residence` value must be `hosteller` or `day_scholar`. Email must be an
exact `@akgec.ac.in` address and match the verified session. Other validation,
expiry, cooldown, attempt-limit, throttling and error behavior follows the
backend API documentation.

On successful registration, the backend returns its real `registration_id`
and `awaiting_payment` status. The frontend displays that registration as
received and awaiting payment, not as confirmed. It does not create a Pass ID.
Payment verification and final confirmation email functionality are not
implemented.

## CORS and deployment requirements

The backend allows `https://nimbus-30.vercel.app` by default through the
`CORS_ALLOWED_ORIGINS` allowlist. Configure the backend deployment with the
same exact frontend origin if overriding the allowlist. A Vercel preview
deployment has a different origin and must be explicitly allowlisted if
browser testing from that preview is needed. CORS does not replace
`DJANGO_ALLOWED_HOSTS`.

Live integration cannot be verified until the backend has a public deployment
URL and that origin is configured as `NEXT_PUBLIC_API_BASE_URL` in Vercel.
The frontend currently reports URL configuration, network, timeout, API, and
field-validation errors distinctly; a successful local build is not evidence
of a live backend connection.

## Event presentation content

- **Design tokens:** `src/app/globals.css` (`:root` variables)
- **Event copy and static content:** `src/config/event.ts`
