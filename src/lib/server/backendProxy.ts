import { NextResponse } from "next/server";
import { randomUUID } from "node:crypto";

const DEFAULT_BACKEND_URL = "https://nimbus-3-0-backend.onrender.com";
const ACCESS_COOKIE_NAME = "nimbus_registration_access";
const OPERATIONS: Record<string, string> = {
  "/api/email-verifications/": "otp.request",
  "/api/email-verifications/resend/": "otp.resend",
  "/api/email-verifications/verify/": "otp.verify",
  "/api/registrations/": "registration.create",
  "/api/payments/verify/": "payment.verify",
  "/api/registration-access/otp/": "registration_access.otp_request",
  "/api/registration-access/otp/resend/": "registration_access.otp_resend",
  "/api/registration-access/otp/verify/": "registration_access.otp_verify",
  "/api/registration-access/": "registration_access.grant",
  "/api/registration-access/status/": "registration_access.status",
};

interface ForwardPostOptions {
  includeServerToken?: boolean;
  setAccessCookieFromResponse?: boolean;
  forwardAccessCookie?: boolean;
  forwardIdempotencyKey?: boolean;
}

function readCookieValue(cookieHeader: string | null, name: string): string | null {
  if (!cookieHeader) return null;
  for (const part of cookieHeader.split(";")) {
    const [rawKey, ...rest] = part.trim().split("=");
    if (rawKey === name) {
      const value = rest.join("=").trim();
      return value ? decodeURIComponent(value) : null;
    }
  }
  return null;
}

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

export function getBackendBaseUrl(): string {
  const raw =
    process.env.BACKEND_API_URL ||
    process.env.NEXT_PUBLIC_API_BASE_URL ||
    DEFAULT_BACKEND_URL;
  return raw.replace(/\/+$/, "");
}

export interface ForwardGetOptions {
  includeServerToken?: boolean;
  forwardAccessCookie?: boolean;
}

/**
 * Forwards same-origin GET requests (such as registration-recovery status)
 * to the Django backend using the server token and HttpOnly access cookie.
 */
export async function forwardGetToBackend(
  backendPath: string,
  request: Request,
  options: ForwardGetOptions = {}
): Promise<NextResponse> {
  const requestId = randomUUID();
  const operation = OPERATIONS[backendPath] ?? "backend.proxy";
  const headers: Record<string, string> = {
    Accept: "application/json",
    "X-Request-ID": requestId,
  };

  logProxyEvent("info", "proxy.request_received", {
    request_id: requestId,
    operation,
  });

  if (options.includeServerToken) {
    const serverToken = process.env.REGISTRATION_ACCESS_SERVER_TOKEN?.trim();
    if (!serverToken) {
      return NextResponse.json(
        {
          detail:
            "Registration service secret (REGISTRATION_ACCESS_SERVER_TOKEN) is not configured on the server.",
        },
        { status: 500 }
      );
    }
    headers["X-Registration-Access-Token"] = serverToken;
  }

  if (options.forwardAccessCookie) {
    const accessToken = readCookieValue(
      request.headers.get("cookie"),
      ACCESS_COOKIE_NAME
    );
    if (!accessToken) {
      return NextResponse.json(
        {
          detail: "Valid registration access token is required.",
        },
        { status: 401 }
      );
    }
    headers["Authorization"] = `Bearer ${accessToken}`;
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
      method: "GET",
      headers,
      cache: "no-store",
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
            ? "Backend server returned an internal error."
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

/**
 * Forwards browser POST requests from same-origin /api/* routes to the
 * Django backend with required trailing slashes, avoiding browser CORS blocks.
 */
export async function forwardPostToBackend(
  backendPath: string,
  request: Request,
  options: ForwardPostOptions = {}
): Promise<NextResponse> {
  const requestId = randomUUID();
  const operation =
    OPERATIONS[backendPath] ??
    (backendPath.endsWith("/payment-orders/")
      ? "payment.order_create"
      : "backend.proxy");
  const requestStartedAt = performance.now();

  logProxyEvent("info", "proxy.request_received", {
    request_id: requestId,
    operation,
  });

  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    Accept: "application/json",
    "X-Request-ID": requestId,
  };

  if (options.includeServerToken) {
    const serverToken = process.env.REGISTRATION_ACCESS_SERVER_TOKEN?.trim();
    if (!serverToken) {
      return NextResponse.json(
        {
          detail:
            "Registration service secret (REGISTRATION_ACCESS_SERVER_TOKEN) is not configured on the server.",
        },
        { status: 500 }
      );
    }
    headers["X-Registration-Access-Token"] = serverToken;
  }

  if (options.forwardAccessCookie) {
    const accessToken = readCookieValue(
      request.headers.get("cookie"),
      ACCESS_COOKIE_NAME
    );
    if (!accessToken) {
      return NextResponse.json(
        {
          detail:
            "Your payment authorization session has expired. Please register again to start a fresh payment session.",
        },
        { status: 401 }
      );
    }
    headers["Authorization"] = `Bearer ${accessToken}`;
  }

  if (options.forwardIdempotencyKey) {
    const idempotencyKey = request.headers.get("idempotency-key")?.trim();
    if (idempotencyKey) {
      headers["Idempotency-Key"] = idempotencyKey;
    }
  }

  let body: unknown;
  try {
    const rawBody = await request.text();
    body = rawBody ? JSON.parse(rawBody) : {};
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
      headers,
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

    let accessTokenToSet: string | null = null;
    let accessExpiresAt: string | null = null;
    if (
      options.setAccessCookieFromResponse &&
      upstream.ok &&
      data &&
      typeof data === "object" &&
      !Array.isArray(data)
    ) {
      const record = { ...(data as Record<string, unknown>) };
      if (typeof record.registration_access_token === "string") {
        accessTokenToSet = record.registration_access_token;
        delete record.registration_access_token;
      }
      if (typeof record.expires_at === "string") {
        accessExpiresAt = record.expires_at;
      }
      data = record;
    }

    const response = NextResponse.json(data, { status: upstream.status });
    if (accessTokenToSet) {
      const parsedExpiry = accessExpiresAt ? new Date(accessExpiresAt) : null;
      const hasValidExpiry =
        parsedExpiry !== null && !Number.isNaN(parsedExpiry.getTime());
      response.cookies.set(ACCESS_COOKIE_NAME, accessTokenToSet, {
        httpOnly: true,
        sameSite: "lax",
        secure: process.env.NODE_ENV === "production",
        path: "/api",
        ...(hasValidExpiry ? { expires: parsedExpiry } : { maxAge: 900 }),
      });
    }

    return response;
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
