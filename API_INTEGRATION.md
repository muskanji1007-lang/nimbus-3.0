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
3. Restart `npm run dev`.

### Expected Request Payload (`POST`)
Sent from `src/lib/api/registration.ts` (`submitToLiveApi`):
```json
{
  "eventCode": "CCC-NMB-3.0",
  "fullName": "Aarav Sharma",
  "studentNumber": "2610042",
  "collegeEmail": "aarav2610042@akgec.ac.in",
  "email": "aarav2610042@akgec.ac.in",
  "phone": "9876543210",
  "branch": "CSE",
  "year": "1st Year",
  "section": "CS-2",
  "teamName": "k8s-breakers",
  "motivation": "Building self-hosted Kubernetes clusters and automating deployment pipelines."
}
```
Also calls `POST /api/otp/generate-email` (`{ fullName, studentNumber }`) in live mode with automatic local fallback (`<firstName><studentNumber>@akgec.ac.in`).

---

## 2. Customizing Copy & Theme

- **Design Tokens**: `src/app/globals.css` (`:root` variables)
- **Event Copy, Highlights, FAQs & Branches**: `src/config/event.ts`
