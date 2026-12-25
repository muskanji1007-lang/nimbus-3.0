import { NextResponse } from "next/server";

const DEFAULT_BACKEND_URL = "https://nimbus-3-0-backend.onrender.com";

function getBackendBaseUrl(): string {
  const raw =
    process.env.BACKEND_API_URL ||
    process.env.NEXT_PUBLIC_API_BASE_URL ||
    DEFAULT_BACKEND_URL;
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
      // Render free tier can take 20-45s on cold start
      signal: AbortSignal.timeout(45_000),
    });

    const rawText = await upstream.text();
    let data: unknown = null;
    try {
      data = rawText ? JSON.parse(rawText) : {};
    } catch {
      data = {
        detail:
          upstream.status >= 500
            ? "Backend server returned an internal error. Please verify migrations and database configuration on the backend."
            : upstream.statusText || "Unexpected response from backend.",
      };
    }

    return NextResponse.json(data, { status: upstream.status });
  } catch (error) {
    const isTimeout =
      error instanceof DOMException && error.name === "TimeoutError";
    return NextResponse.json(
      {
        detail: isTimeout
          ? "Backend server took too long to wake up. Please try again in a moment."
          : "Unable to connect to the NIMBUS 3.0 backend server.",
      },
      { status: 503 }
    );
  }
}
