# NIMBUS 3.0 — Frontend ↔ Django Backend Integration

The frontend is wired to the Django REST Framework API inside `Backend/` via Next.js server-side proxy routes (`src/app/api/*`), which avoids browser CORS issues and enforces required trailing slashes.

## 1. Environment Setup (`.env.local`)

Copy `.env.example` to `.env.local`:
```env
BACKEND_API_URL=http://127.0.0.1:8000
NEXT_PUBLIC_USE_MOCK_API=false
```
If your Django backend is deployed (e.g., Render/Railway/VPS), set `BACKEND_API_URL` to that base URL (no trailing slash).

## 2. Wired Backend Endpoints

| Frontend Proxy Route | Django Target | Purpose |
|---|---|---|
| `POST /api/email-verifications` | `POST /api/email-verifications/` | Sends 6-digit OTP to `@akgec.ac.in` email (`verification_session_id`) |
| `POST /api/email-verifications/resend` | `POST /api/email-verifications/resend/` | Resends OTP (60s cooldown) |
| `POST /api/email-verifications/verify` | `POST /api/email-verifications/verify/` | Verifies 6-digit OTP |
| `POST /api/registrations` | `POST /api/registrations/` | Creates registration (`registration_id`, `status: awaiting_payment`) |

## 3. Registration Gate Reminder

As documented in `Backend/API_DOCUMENTATION.md`, Django blocks all OTP and registration calls with `409 Conflict` until an administrator enables the singleton **Registration availability** record at `/admin/registrations/registrationavailability/` (`is_registration_enabled = True`, valid `opens_at` and `closes_at`).
