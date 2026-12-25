import { NextResponse } from "next/server";

function getBackendBaseUrl(): string {
  const raw =
    process.env.BACKEND_API_URL ||
    process.env.NEXT_PUBLIC_API_BASE_URL ||
    "http://127.0.0.1:8000";
  return raw.replace(/\/+$/, "");
}

/**
 * Forwards browser POST requests from same-origin /api/* routes to the
 * Django backend with required trailing slashes, avoiding browser CORS blocks.
 */
export async function forwardPostToBackend(
  backendPath: string,
  request: Request
): Promise<NextResponse> {
  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return NextResponse.json(
      { detail: "Invalid JSON request body." },
      { status: 400 }
    );
  }

  const targetUrl = `${getBackendBaseUrl()}${backendPath}`;

  try {
    const upstream = await fetch(targetUrl, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
      },
      body: JSON.stringify(body),
      cache: "no-store",
      signal: AbortSignal.timeout(15_000),
    });

    const data = await upstream.json().catch(() => ({
      detail: upstream.statusText || "Unexpected response from backend.",
    }));

    return NextResponse.json(data, { status: upstream.status });
  } catch (error) {
    const isTimeout =
      error instanceof DOMException && error.name === "TimeoutError";
    return NextResponse.json(
      {
        detail: isTimeout
          ? "Backend server timed out. Please try again."
          : "Unable to connect to the NIMBUS 3.0 backend server. Ensure Django is running or BACKEND_API_URL is configured.",
      },
      { status: 503 }
    );
  }
}
