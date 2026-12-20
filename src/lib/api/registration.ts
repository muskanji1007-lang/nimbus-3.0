import { EVENT_CONFIG } from "@/config/event";
import { API_CONFIG, isMockApiEnabled } from "@/lib/api/config";
import {
  sanitizeRegistrationPayload,
  validateRegistrationForm,
} from "@/lib/validation/registration";
import type {
  RegistrationErrorResponse,
  RegistrationPayload,
  RegistrationRecord,
  RegistrationResult,
} from "@/types/registration";

const MOCK_STORAGE_KEY = "ccc_nimbus_3_mock_registrations";

function generateMockPassId(rollNumber: string): string {
  const cleanRoll = rollNumber.replace(/[^A-Z0-9]/gi, "").slice(-4) || "0000";
  const randomSuffix = Math.random().toString(36).substring(2, 6).toUpperCase();
  return `NMB3-${cleanRoll}-${randomSuffix}`;
}

function readMockStore(): RegistrationRecord[] {
  if (typeof window === "undefined") return [];
  try {
    const raw = window.localStorage.getItem(MOCK_STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

function writeMockStore(records: RegistrationRecord[]): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(MOCK_STORAGE_KEY, JSON.stringify(records));
  } catch {
    // Ignore storage quota errors in restricted browsing modes
  }
}

export function clearMockRegistrations(): void {
  if (typeof window === "undefined") return;
  window.localStorage.removeItem(MOCK_STORAGE_KEY);
}

async function submitToMockAdapter(
  payload: RegistrationPayload
): Promise<RegistrationResult> {
  await new Promise((resolve) => setTimeout(resolve, 750));

  const existing = readMockStore();
  const duplicate = existing.find(
    (entry) =>
      entry.email.toLowerCase() === payload.email.toLowerCase() ||
      entry.rollNumber.toUpperCase() === payload.rollNumber.toUpperCase()
  );

  if (duplicate) {
    const isEmailMatch =
      duplicate.email.toLowerCase() === payload.email.toLowerCase();
    return {
      success: false,
      code: "DUPLICATE_EMAIL",
      message: `Already registered under Pass ID ${duplicate.passId}.`,
      fieldErrors: isEmailMatch
        ? { email: "This email is already registered for NIMBUS 3.0." }
        : { rollNumber: "This roll number is already registered." },
    };
  }

  const record: RegistrationRecord = {
    ...payload,
    passId: generateMockPassId(payload.rollNumber),
    registeredAt: new Date().toISOString(),
    status: "CONFIRMED",
    eventCode: EVENT_CONFIG.eventCode,
  };

  writeMockStore([record, ...existing]);

  return {
    success: true,
    mode: "mock",
    message:
      "Registration confirmed in local mock mode. Set NEXT_PUBLIC_API_BASE_URL when the backend API goes live.",
    data: record,
  };
}

/**
 * Live backend adapter.
 * Adjust the payload keys or response mapping here when the backend team
 * delivers their endpoint contract.
 */
async function submitToLiveApi(
  payload: RegistrationPayload
): Promise<RegistrationResult> {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), API_CONFIG.timeoutMs);

  try {
    const endpoint = `${API_CONFIG.baseUrl}${API_CONFIG.registerPath}`;
    const response = await fetch(endpoint, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
      },
      body: JSON.stringify({
        eventCode: EVENT_CONFIG.eventCode,
        fullName: payload.fullName,
        email: payload.email,
        phone: payload.phone,
        rollNumber: payload.rollNumber,
        branch: payload.branch,
        year: payload.year,
        section: payload.section,
        teamName: payload.teamName || undefined,
        motivation: payload.motivation,
      }),
      signal: controller.signal,
    });

    const json = (await response.json().catch(() => ({}))) as Record<
      string,
      unknown
    >;

    if (!response.ok) {
      const code: RegistrationErrorResponse["code"] =
        response.status === 409
          ? "DUPLICATE_EMAIL"
          : response.status === 400 || response.status === 422
            ? "VALIDATION_ERROR"
            : "SERVER_ERROR";

      return {
        success: false,
        code,
        message:
          (typeof json.message === "string" && json.message) ||
          (typeof json.error === "string" && json.error) ||
          `Registration failed with status ${response.status}.`,
        fieldErrors:
          (json.fieldErrors as RegistrationErrorResponse["fieldErrors"]) ||
          undefined,
      };
    }

    const rawData =
      (json.data as Record<string, unknown> | undefined) ?? json;

    const record: RegistrationRecord = {
      fullName: String(rawData.fullName ?? payload.fullName),
      email: String(rawData.email ?? payload.email),
      phone: String(rawData.phone ?? payload.phone),
      rollNumber: String(rawData.rollNumber ?? payload.rollNumber),
      branch: String(rawData.branch ?? payload.branch),
      year: (rawData.year as RegistrationRecord["year"]) ?? payload.year,
      section: String(rawData.section ?? payload.section),
      teamName: String(rawData.teamName ?? payload.teamName ?? ""),
      motivation: String(rawData.motivation ?? payload.motivation),
      passId: String(
        rawData.passId ?? rawData.id ?? generateMockPassId(payload.rollNumber)
      ),
      registeredAt: String(rawData.registeredAt ?? new Date().toISOString()),
      status:
        rawData.status === "PENDING_VERIFICATION"
          ? "PENDING_VERIFICATION"
          : "CONFIRMED",
      eventCode: String(rawData.eventCode ?? EVENT_CONFIG.eventCode),
    };

    return {
      success: true,
      mode: "live",
      message:
        (typeof json.message === "string" && json.message) ||
        "Registration confirmed!",
      data: record,
    };
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") {
      return {
        success: false,
        code: "TIMEOUT",
        message: "Server took too long to respond. Please try again.",
      };
    }

    return {
      success: false,
      code: "NETWORK_ERROR",
      message:
        "Unable to reach the registration server. Check your connection or API URL.",
    };
  } finally {
    clearTimeout(timeout);
  }
}

export async function submitRegistration(
  rawPayload: RegistrationPayload
): Promise<RegistrationResult> {
  const sanitized = sanitizeRegistrationPayload(rawPayload);
  const validation = validateRegistrationForm(sanitized);

  if (!validation.isValid) {
    return {
      success: false,
      code: "VALIDATION_ERROR",
      message: "Please fix the highlighted fields before submitting.",
      fieldErrors: validation.errors,
    };
  }

  if (isMockApiEnabled()) {
    return submitToMockAdapter(sanitized);
  }

  return submitToLiveApi(sanitized);
}
