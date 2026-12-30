import { forwardPostToBackend } from "@/lib/server/backendProxy";

export const maxDuration = 60;

export async function POST(
  request: Request,
  context: { params: Promise<{ registrationId: string }> }
) {
  const { registrationId } = await context.params;
  return forwardPostToBackend(
    `/api/registrations/${encodeURIComponent(registrationId)}/payment-orders/`,
    request,
    {
      forwardAccessCookie: true,
      forwardIdempotencyKey: true,
    }
  );
}
