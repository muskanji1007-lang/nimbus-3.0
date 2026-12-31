import { randomUUID, timingSafeEqual } from "node:crypto";
import { NextResponse } from "next/server";
import { getBackendBaseUrl } from "@/lib/server/backendProxy";

export const maxDuration = 60;

const BACKEND_PROCESS_PATH = "/api/internal/confirmation-emails/process/";
const BATCH_LIMIT = 2;
const UPSTREAM_TIMEOUT_MS = 25_000;
const COUNT_FIELDS = [
  "processed",
  "sent",
  "retried",
  "failed",
  "fenced",
] as const;

type CronEvent =
  | "cron.request_received"
  | "cron.backend_fetch_completed"
  | "cron.backend_fetch_failed";

type CronLogFields = {
  request_id: string;
  operation: "confirmation_email.process";
  elapsed_ms?: number;
  upstream_status?: number;
  error_category?: "timeout" | "fetch_error" | "response_error";
  http_status?: number;
};

function logCronEvent(
  level: "info" | "error",
  event: CronEvent,
  fields: CronLogFields
) {
  const message = JSON.stringify({ event, ...fields });
  if (level === "error") {
    console.error(message);
  } else {
    console.info(message);
  }
}

function secretsMatch(a: string, b: string): boolean {
  const bytesA = Buffer.from(a, "utf8");
  const bytesB = Buffer.from(b, "utf8");
  if (bytesA.length !== bytesB.length) {
    return false;
  }
  return timingSafeEqual(bytesA, bytesB);
}

function isValidBearerToken(
  authorizationHeader: string | null,
  expectedSecret: string
): boolean {
  if (!authorizationHeader || !authorizationHeader.startsWith("Bearer ")) {
    return false;
  }
  const supplied = authorizationHeader.slice("Bearer ".length).trim();
  if (!supplied) {
    return false;
  }
  return secretsMatch(supplied, expectedSecret);
}

function extractCounts(
  payload: unknown
): Record<(typeof COUNT_FIELDS)[number], number> | null {
  if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
    return null;
  }
  const record = payload as Record<string, unknown>;
  const counts = {} as Record<(typeof COUNT_FIELDS)[number], number>;
  for (const field of COUNT_FIELDS) {
    const value = record[field];
    if (typeof value !== "number" || !Number.isInteger(value) || value < 0) {
      return null;
    }
    counts[field] = value;
  }
  return counts;
}

function genericUpstreamErrorDetail(status: number): string {
  if (status === 400) return "Confirmation email worker rejected the request.";
  if (status === 403) return "Confirmation email worker authentication failed.";
  if (status === 429) return "Confirmation email worker rate limit exceeded.";
  if (status >= 500) {
    return "Confirmation email worker is temporarily unavailable.";
  }
  return "Confirmation email worker request failed.";
}

export async function POST(request: Request): Promise<NextResponse> {
  const requestId = randomUUID();
  const operation = "confirmation_email.process" as const;

  logCronEvent("info", "cron.request_received", {
    request_id: requestId,
    operation,
  });

  const cronSecret = process.env.CRON_SECRET?.trim() ?? "";
  const backendCronToken =
    process.env.CONFIRMATION_EMAIL_CRON_TOKEN?.trim() ?? "";
  if (
    !cronSecret ||
    !backendCronToken ||
    secretsMatch(cronSecret, backendCronToken)
  ) {
    return NextResponse.json(
      { detail: "Confirmation email scheduler is not configured." },
      { status: 503 }
    );
  }

  if (!isValidBearerToken(request.headers.get("authorization"), cronSecret)) {
    return NextResponse.json(
      { detail: "Scheduler authentication required." },
      { status: 401, headers: { "WWW-Authenticate": "Bearer" } }
    );
  }

  const targetUrl = `${getBackendBaseUrl()}${BACKEND_PROCESS_PATH}`;
  const fetchStartedAt = performance.now();
  let responseStage: "fetch" | "response" = "fetch";

  try {
    const upstream = await fetch(targetUrl, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
        "X-Request-ID": requestId,
        "X-Confirmation-Email-Cron-Token": backendCronToken,
      },
      body: JSON.stringify({ limit: BATCH_LIMIT }),
      cache: "no-store",
      signal: AbortSignal.timeout(UPSTREAM_TIMEOUT_MS),
    });

    responseStage = "response";
    const rawText = await upstream.text();
    let parsed: unknown = null;
    try {
      parsed = rawText ? JSON.parse(rawText) : null;
    } catch {
      parsed = null;
    }

    logCronEvent("info", "cron.backend_fetch_completed", {
      request_id: requestId,
      operation,
      upstream_status: upstream.status,
      elapsed_ms: Math.round(performance.now() - fetchStartedAt),
    });

    if (upstream.ok) {
      const counts = extractCounts(parsed);
      if (!counts) {
        return NextResponse.json(
          { detail: "Unexpected response from confirmation email worker." },
          { status: 502 }
        );
      }
      return NextResponse.json(counts, { status: upstream.status });
    }

    // Map an unexpected upstream 401 (e.g., backend Deployment Protection) to
    // 502 so it is distinguishable from a scheduler bearer-token 401 here.
    if (upstream.status === 401) {
      return NextResponse.json(
        {
          detail:
            "Confirmation email worker rejected upstream authentication.",
        },
        { status: 502 }
      );
    }

    return NextResponse.json(
      { detail: genericUpstreamErrorDetail(upstream.status) },
      { status: upstream.status }
    );
  } catch (error) {
    const isTimeout =
      error instanceof DOMException && error.name === "TimeoutError";
    logCronEvent("error", "cron.backend_fetch_failed", {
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
          ? "Confirmation email worker timed out before finishing."
          : "Unable to connect to the confirmation email worker.",
      },
      { status: 503 }
    );
  }
}
