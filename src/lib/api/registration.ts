import { API_CONFIG, isMockApiEnabled } from "@/lib/api/config";
import {
  sanitizeRegistrationPayload,
  validateRegistrationForm,
} from "@/lib/validation/registration";
import type {
  OtpErrorResponse,
  OtpRequestResponse,
  OtpVerifyResponse,
  RegistrationErrorResponse,
  RegistrationPayload,
  RegistrationRecord,
  RegistrationResult,
} from "@/types/registration";

const MOCK_STORAGE_KEY = "ccc_nimbus_3_mock_registrations";

const DRF_FIELD_MAP: Partial<
  Record<string, keyof RegistrationPayload>
> = {
  full_name: "fullName",
  student_number: "studentNumber",
  college_email: "email",
  email: "email",
  phone_number: "phone",
  branch: "branch",
  gender: "gender",
  residence: "residence",
  verification_session_id: "verificationSessionId",
};

function parseDrfErrors(json: Record<string, unknown>): {
  message: string;
  fieldErrors?: Partial<Record<keyof RegistrationPayload, string>>;
} {
  if (typeof json.detail === "string" && json.detail.trim()) {
    return { message: json.detail };
  }

  const fieldErrors: Partial<Record<keyof RegistrationPayload, string>> = {};
  const messages: string[] = [];

  for (const [key, value] of Object.entries(json)) {
    const firstMsg = Array.isArray(value)
      ? String(value[0] ?? "")
      : typeof value === "string"
        ? value
        : "";
    if (!firstMsg) continue;

    messages.push(firstMsg);
    const mappedField = DRF_FIELD_MAP[key];
    if (mappedField) {
      fieldErrors[mappedField] = firstMsg;
    }
  }

  return {
    message: messages[0] || "Request validation failed. Check your details.",
    fieldErrors: Object.keys(fieldErrors).length > 0 ? fieldErrors : undefined,
  };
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
    // Ignore storage quota errors
  }
}

export async function requestEmailOtp(
  email: string
): Promise<OtpRequestResponse | OtpErrorResponse> {
  const normalizedEmail = email.trim().toLowerCase();

  if (isMockApiEnabled()) {
    await new Promise((r) => setTimeout(r, 450));
    return {
      success: true,
      detail: "Mock mode: use OTP 123456 to verify.",
      verificationSessionId: crypto.randomUUID(),
      expiresAt: new Date(Date.now() + 5 * 60_000).toISOString(),
    };
  }

  try {
    const response = await fetch(API_CONFIG.otpRequestPath, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
      },
      body: JSON.stringify({ email: normalizedEmail }),
      signal: AbortSignal.timeout(API_CONFIG.timeoutMs),
    });

    const json = (await response.json().catch(() => ({}))) as Record<
      string,
      unknown
    >;

    if (!response.ok) {
      const parsed = parseDrfErrors(json);
      return {
        success: false,
        statusCode: response.status,
        message: parsed.message,
      };
    }

    return {
      success: true,
      detail: String(
        json.detail ??
          "If the address can receive email, a verification code has been sent."
      ),
      verificationSessionId: String(json.verification_session_id ?? ""),
      expiresAt: String(json.expires_at ?? ""),
    };
  } catch {
    return {
      success: false,
      statusCode: 503,
      message: "Unable to send OTP. Check backend connectivity and try again.",
    };
  }
}

export async function resendEmailOtp(
  verificationSessionId: string
): Promise<OtpRequestResponse | OtpErrorResponse> {
  if (isMockApiEnabled()) {
    await new Promise((r) => setTimeout(r, 400));
    return {
      success: true,
      detail: "Mock mode: new OTP is 123456.",
      verificationSessionId,
      expiresAt: new Date(Date.now() + 5 * 60_000).toISOString(),
    };
  }

  try {
    const response = await fetch(API_CONFIG.otpResendPath, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
      },
      body: JSON.stringify({
        verification_session_id: verificationSessionId,
      }),
      signal: AbortSignal.timeout(API_CONFIG.timeoutMs),
    });

    const json = (await response.json().catch(() => ({}))) as Record<
      string,
      unknown
    >;

    if (!response.ok) {
      const parsed = parseDrfErrors(json);
      return {
        success: false,
        statusCode: response.status,
        message: parsed.message,
      };
    }

    return {
      success: true,
      detail: String(json.detail ?? "A new verification code has been sent."),
      verificationSessionId: String(
        json.verification_session_id ?? verificationSessionId
      ),
      expiresAt: String(json.expires_at ?? ""),
    };
  } catch {
    return {
      success: false,
      statusCode: 503,
      message: "Unable to resend OTP. Please try again shortly.",
    };
  }
}

export async function verifyEmailOtp(
  verificationSessionId: string,
  otp: string
): Promise<OtpVerifyResponse | OtpErrorResponse> {
  if (isMockApiEnabled()) {
    await new Promise((r) => setTimeout(r, 400));
    if (otp !== "123456") {
      return {
        success: false,
        statusCode: 400,
        message: "Mock mode: enter 123456 to verify.",
      };
    }
    return {
      success: true,
      detail: "Email verified successfully.",
      verified: true,
      verificationSessionId,
    };
  }

  try {
    const response = await fetch(API_CONFIG.otpVerifyPath, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
      },
      body: JSON.stringify({
        verification_session_id: verificationSessionId,
        otp,
      }),
      signal: AbortSignal.timeout(API_CONFIG.timeoutMs),
    });

    const json = (await response.json().catch(() => ({}))) as Record<
      string,
      unknown
    >;

    if (!response.ok) {
      const parsed = parseDrfErrors(json);
      return {
        success: false,
        statusCode: response.status,
        message: parsed.message,
      };
    }

    return {
      success: true,
      detail: String(json.detail ?? "Email verified successfully."),
      verified: Boolean(json.verified),
      verificationSessionId: String(
        json.verification_session_id ?? verificationSessionId
      ),
    };
  } catch {
    return {
      success: false,
      statusCode: 503,
      message: "Unable to verify OTP right now. Please try again.",
    };
  }
}

async function submitToMockAdapter(
  payload: RegistrationPayload
): Promise<RegistrationResult> {
  await new Promise((r) => setTimeout(r, 600));

  const existing = readMockStore();
  const duplicate = existing.find(
    (entry) =>
      entry.email.toLowerCase() === payload.email.toLowerCase() ||
      entry.studentNumber === payload.studentNumber
  );

  if (duplicate) {
    return {
      success: false,
      code: "CONFLICT",
      message: "This email or student number is already registered.",
    };
  }

  const record: RegistrationRecord = {
    registrationId: crypto.randomUUID(),
    registeredAt: new Date().toISOString(),
    status: "awaiting_payment",
    confirmationEmailStatus: "pending",
    fullName: payload.fullName,
    studentNumber: payload.studentNumber,
    email: payload.email,
    phone: payload.phone,
    branch: payload.branch,
    section: payload.section,
    year: payload.year,
    gender: payload.gender,
    residence: payload.residence as RegistrationRecord["residence"],
  };

  writeMockStore([record, ...existing]);

  return {
    success: true,
    mode: "mock",
    message: "Registration created successfully (mock mode).",
    data: record,
  };
}

async function submitToLiveApi(
  payload: RegistrationPayload
): Promise<RegistrationResult> {
  try {
    const response = await fetch(API_CONFIG.registerPath, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
      },
      body: JSON.stringify({
        full_name: payload.fullName,
        student_number: payload.studentNumber,
        college_email: payload.email,
        phone_number: payload.phone,
        branch: payload.branch,
        gender: payload.gender,
        residence: payload.residence,
        verification_session_id: payload.verificationSessionId,
      }),
      signal: AbortSignal.timeout(API_CONFIG.timeoutMs),
    });

    const json = (await response.json().catch(() => ({}))) as Record<
      string,
      unknown
    >;

    if (!response.ok) {
      const parsed = parseDrfErrors(json);
      const code: RegistrationErrorResponse["code"] =
        response.status === 409
          ? "CONFLICT"
          : response.status === 403
            ? "UNVERIFIED_SESSION"
            : response.status === 410
              ? "EXPIRED_SESSION"
              : response.status === 429
                ? "RATE_LIMITED"
                : response.status === 400
                  ? "VALIDATION_ERROR"
                  : "SERVER_ERROR";

      return {
        success: false,
        code,
        message: parsed.message,
        fieldErrors: parsed.fieldErrors,
      };
    }

    const record: RegistrationRecord = {
      registrationId: String(json.registration_id ?? ""),
      registeredAt: String(json.registered_at ?? new Date().toISOString()),
      status: String(json.status ?? "awaiting_payment"),
      confirmationEmailStatus: String(
        json.confirmation_email_status ?? "pending"
      ),
      fullName: payload.fullName,
      studentNumber: payload.studentNumber,
      email: payload.email,
      phone: payload.phone,
      branch: payload.branch,
      section: payload.section,
      year: payload.year,
      gender: payload.gender,
      residence: payload.residence as RegistrationRecord["residence"],
    };

    return {
      success: true,
      mode: "live",
      message: String(json.detail ?? "Registration created successfully."),
      data: record,
    };
  } catch (error) {
    if (error instanceof DOMException && error.name === "TimeoutError") {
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
        "Unable to reach the registration server. Please check your connection.",
    };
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
