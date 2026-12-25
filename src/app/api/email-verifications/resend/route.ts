import { forwardPostToBackend } from "@/lib/server/backendProxy";

export async function POST(request: Request) {
  return forwardPostToBackend("/api/email-verifications/resend/", request);
}
