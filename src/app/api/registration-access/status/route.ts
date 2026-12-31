import { forwardGetToBackend } from "@/lib/server/backendProxy";

export const maxDuration = 60;

export async function GET(request: Request) {
  return forwardGetToBackend("/api/registration-access/status/", request, {
    includeServerToken: true,
    forwardAccessCookie: true,
  });
}
