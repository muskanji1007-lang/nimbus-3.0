import { NextResponse } from "next/server";
import { randomUUID } from "node:crypto";

const DEFAULT_BACKEND_URL = "https://nimbus-3-0-backend.onrender.com";
const OPERATIONS: Record<string, string> = {
  "/api/email-verifications/": "otp.request",
  "/api/email-verifications/resend/": "otp.resend",
  "/api/email-verifications/verify/": "otp.verify",
  "/api/registrations/": "registration.create",
};

type ProxyEvent =
  | "proxy.request_received"
  | "proxy.invalid_json"
  | "proxy.backend_fetch_started"
  | "proxy.backend_fetch_completed"
  | "proxy.backend_fetch_failed";

type ProxyLogFields = {
  request_id: string;
  operation: string;
  elapsed_ms?: number;
  upstream_status?: number;
  error_category?: "timeout" | "fetch_error" | "response_error";
  http_status?: number;
};

function logProxyEvent(
  level: "info" | "error",
  event: ProxyEvent,
  fields: ProxyLogFields
) {
  const message = JSON.stringify({ event, ...fields });
  if (level === "error") {
    console.error(message);
  } else {
    console.info(message);
  }
}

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
  const requestId = randomUUID();
  const operation = OPERATIONS[backendPath] ?? "backend.proxy";
  const requestStartedAt = performance.now();

  logProxyEvent("info", "proxy.request_received", {
    request_id: requestId,
    operation,
  });

  let body: unknown;
  try {
    body = await request.json();
  } catch {
    logProxyEvent("info", "proxy.invalid_json", {
      request_id: requestId,
      operation,
      http_status: 400,
      elapsed_ms: Math.round(performance.now() - requestStartedAt),
    });
    return NextResponse.json(
      { detail: "Invalid JSON request body." },
      { status: 400 }
    );
  }

  const targetUrl = `${getBackendBaseUrl()}${backendPath}`;

  const fetchStartedAt = performance.now();
  let responseStage: "fetch" | "response" = "fetch";
  logProxyEvent("info", "proxy.backend_fetch_started", {
    request_id: requestId,
    operation,
  });

  try {
    const upstream = await fetch(targetUrl, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
        "X-Request-ID": requestId,
      },
      body: JSON.stringify(body),
      cache: "no-store",
      // Render free tier can take 20-45s on cold start
      signal: AbortSignal.timeout(45_000),
    });

    responseStage = "response";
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

    logProxyEvent("info", "proxy.backend_fetch_completed", {
      request_id: requestId,
      operation,
      upstream_status: upstream.status,
      elapsed_ms: Math.round(performance.now() - fetchStartedAt),
    });
    return NextResponse.json(data, { status: upstream.status });
  } catch (error) {
    const isTimeout =
      error instanceof DOMException && error.name === "TimeoutError";
    logProxyEvent("error", "proxy.backend_fetch_failed", {
      request_id: requestId,
      operation,
      error_category: isTimeout
            ? "timeout"
            : responseStage === "fetch"
              ? "fetch_error"
              : "response_error",
      elapsed_ms: Math.round(performance.now() - fetchStartedAt),
    });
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
