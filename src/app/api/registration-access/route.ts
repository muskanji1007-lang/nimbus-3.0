import { forwardPostToBackend } from "@/lib/server/backendProxy";

export const maxDuration = 60;

export async function POST(request: Request) {
  return forwardPostToBackend("/api/registration-access/", request, {
    includeServerToken: true,
    setAccessCookieFromResponse: true,
  });
}
