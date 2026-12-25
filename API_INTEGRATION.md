# NIMBUS 3.0 — Frontend ↔ Django Backend Integration

The frontend is wired to the deployed Django REST Framework API (`https://nimbus-3-0-backend.onrender.com`) via Next.js server-side proxy routes (`src/app/api/*`), which avoids browser CORS issues and enforces required trailing slashes.

## 1. Environment Setup (`.env.local` / Vercel)

Copy `.env.example` to `.env.local` (or set in Vercel Environment Variables):
```env
BACKEND_API_URL=https://nimbus-3-0-backend.onrender.com
NEXT_PUBLIC_USE_MOCK_API=false
```

## 2. Wired Backend Endpoints

| Frontend Proxy Route | Django Target | Purpose |
|---|---|---|
| `POST /api/email-verifications` | `POST /api/email-verifications/` | Sends 6-digit OTP to `@akgec.ac.in` email (`verification_session_id`) |
| `POST /api/email-verifications/resend` | `POST /api/email-verifications/resend/` | Resends OTP (60s cooldown) |
| `POST /api/email-verifications/verify` | `POST /api/email-verifications/verify/` | Verifies 6-digit OTP |
| `POST /api/registrations` | `POST /api/registrations/` | Creates registration (`registration_id`, `status: awaiting_payment`) |

## 3. Backend Readiness Checklist

- Ensure migrations (`python manage.py migrate`) have been applied on the Render database.
- Ensure the singleton **Registration availability** record at `/admin/registrations/registrationavailability/` has `is_registration_enabled = True` with valid `opens_at` and `closes_at` dates.
- Ensure production SMTP credentials are configured on Render for OTP emails.
