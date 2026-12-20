# CCC Nimbus 3.0 — Backend & Design Handoff

## 1. Plugging in the Backend API (When Ready)

1. Copy `.env.example` to `.env.local`:
   ```bash
   cp .env.example .env.local
   ```
2. Set your backend base URL and endpoint path:
   ```env
   NEXT_PUBLIC_API_BASE_URL=https://your-backend-url.com
   NEXT_PUBLIC_API_REGISTER_PATH=/api/v1/registrations
   ```
3. Restart `npm run dev`. The status badge in the footer/navbar switches automatically from `MOCK_API` to `LIVE_API`.

### Expected Request Payload (`POST`)
Sent from `src/lib/api/registration.ts` (`submitToLiveApi`):
```json
{
  "eventCode": "CCC-NMB-3.0",
  "fullName": "Aarav Sharma",
  "email": "aarav@akgec.ac.in",
  "phone": "9876543210",
  "rollNumber": "2300270100042",
  "branch": "CSE",
  "year": "2nd Year",
  "section": "CS-2",
  "teamName": "k8s-breakers",
  "motivation": "Building self-hosted Kubernetes clusters and automating deployment pipelines."
}
```
If the backend uses different key names or response fields, update only `submitToLiveApi` inside `src/lib/api/registration.ts`.

---

## 2. Customizing Copy, Schedule & Theme

- **Design Tokens**: `src/app/globals.css` (`:root` variables)
- **Event Copy, Dates, Venue & Schedule**: `src/config/event.ts`
