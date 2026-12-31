import { API_CONFIG, isMockApiEnabled } from "@/lib/api/config";
import {
  sanitizeRegistrationPayload,
  validateRegistrationForm,
} from "@/lib/validation/registration";
import type {
  OtpErrorResponse,
  OtpRequestResponse,
  OtpVerifyResponse,
  PaymentApiErrorResponse,
  PaymentOrderSuccessResponse,
  PaymentVerifySuccessResponse,
  RecoveryAccessGrantResponse,
  RecoveryStatusSuccessResponse,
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

/** Creates or idempotently replays a Razorpay order for a pending registration. */
export async function createPaymentOrder(
  registrationId: string,
  idempotencyKey: string
): Promise<PaymentOrderSuccessResponse | PaymentApiErrorResponse> {
  if (isMockApiEnabled()) {
    return {
      success: true,
      attemptId: `mock-attempt-${Date.now()}`,
      razorpayOrderId: `order_mock_${Date.now()}`,
      razorpayKeyId: "rzp_test_mock",
      amountPaise: 9900,
      currency: "INR",
      status: "order_created",
      accessExpiresAt: new Date(Date.now() + 15 * 60_000).toISOString(),
    };
  }

  try {
    const response = await fetch(API_CONFIG.paymentOrderPath(registrationId), {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
        "Idempotency-Key": idempotencyKey,
      },
      body: JSON.stringify({}),
      signal: AbortSignal.timeout(API_CONFIG.timeoutMs),
    });

    const json = (await response.json().catch(() => ({}))) as Record<
      string,
      unknown
    >;

    if (!response.ok) {
      return {
        success: false,
        statusCode: response.status,
        errorCode:
          typeof json.error_code === "string" ? json.error_code : undefined,
        message:
          typeof json.detail === "string" && json.detail.trim()
            ? json.detail
            : "Unable to create Razorpay payment order.",
      };
    }

    return {
      success: true,
      attemptId: String(json.attempt_id ?? ""),
      razorpayOrderId: String(json.razorpay_order_id ?? ""),
      razorpayKeyId: String(json.razorpay_key_id ?? ""),
      amountPaise: Number(json.amount_paise ?? 9900),
      currency: String(json.currency ?? "INR"),
      status: String(json.status ?? "order_created"),
      accessExpiresAt: String(json.access_expires_at ?? ""),
    };
  } catch (error) {
    const isTimeout =
      error instanceof DOMException && error.name === "TimeoutError";
    return {
      success: false,
      statusCode: 0,
      message: isTimeout
        ? "Server took too long to create payment order. Please try again."
        : "Unable to reach the payment server.",
    };
  }
}

/** Verifies Razorpay Checkout signature & settles captured payment via backend. */
export async function verifyRazorpayPayment(payload: {
  razorpay_order_id: string;
  razorpay_payment_id: string;
  razorpay_signature: string;
}): Promise<PaymentVerifySuccessResponse | PaymentApiErrorResponse> {
  if (isMockApiEnabled()) {
    return {
      success: true,
      attemptId: "mock-attempt",
      transactionId: `mock-tx-${Date.now()}`,
      razorpayOrderId: payload.razorpay_order_id,
      razorpayPaymentId: payload.razorpay_payment_id,
      amountPaise: 9900,
      currency: "INR",
      paymentStatus: "captured",
      accepted: true,
      registrationStatus: "confirmed",
    };
  }

  try {
    const response = await fetch(API_CONFIG.paymentVerifyPath, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
      },
      body: JSON.stringify(payload),
      signal: AbortSignal.timeout(API_CONFIG.timeoutMs),
    });

    const json = (await response.json().catch(() => ({}))) as Record<
      string,
      unknown
    >;

    if (!response.ok || json.accepted !== true) {
      return {
        success: false,
        statusCode: response.status,
        errorCode:
          typeof json.error_code === "string" ? json.error_code : undefined,
        message:
          typeof json.detail === "string" && json.detail.trim()
            ? json.detail
            : "Payment verification could not confirm your registration.",
      };
    }

    return {
      success: true,
      attemptId: String(json.attempt_id ?? ""),
      transactionId: String(json.transaction_id ?? ""),
      razorpayOrderId: String(json.razorpay_order_id ?? ""),
      razorpayPaymentId: String(json.razorpay_payment_id ?? ""),
      amountPaise: Number(json.amount_paise ?? 9900),
      currency: String(json.currency ?? "INR"),
      paymentStatus: String(json.payment_status ?? "captured"),
      accepted: true,
      registrationStatus: String(json.registration_status ?? "confirmed"),
    };
  } catch (error) {
    const isTimeout =
      error instanceof DOMException && error.name === "TimeoutError";
    return {
      success: false,
      statusCode: 0,
      message: isTimeout
        ? "Payment verification timed out. If money was debited, wait a moment and check status."
        : "Unable to reach the payment verification server.",
    };
  }
}

/** Requests a recovery OTP for an existing registration via its college email. */
export async function requestAccessOtp(
  email: string
): Promise<OtpRequestResponse | OtpErrorResponse> {
  const normalizedEmail = email.trim().toLowerCase();

  if (isMockApiEnabled()) {
    await new Promise((r) => setTimeout(r, 400));
    return {
      success: true,
      detail: "Mock mode: use OTP 123456 to verify access recovery.",
      verificationSessionId: crypto.randomUUID(),
      expiresAt: new Date(Date.now() + 5 * 60_000).toISOString(),
    };
  }

  try {
    const response = await fetch(API_CONFIG.accessOtpRequestPath, {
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
          "If the address can receive email, a verification message has been accepted for delivery."
      ),
      verificationSessionId: String(json.verification_session_id ?? ""),
      expiresAt: String(json.expires_at ?? ""),
    };
  } catch {
    return {
      success: false,
      statusCode: 503,
      message:
        "Unable to send recovery OTP. Check backend connectivity and try again.",
    };
  }
}

/** Resends a recovery OTP for an active recovery verification session. */
export async function resendAccessOtp(
  verificationSessionId: string
): Promise<OtpRequestResponse | OtpErrorResponse> {
  if (isMockApiEnabled()) {
    await new Promise((r) => setTimeout(r, 350));
    return {
      success: true,
      detail: "Mock mode: new recovery OTP is 123456.",
      verificationSessionId,
      expiresAt: new Date(Date.now() + 5 * 60_000).toISOString(),
    };
  }

  try {
    const response = await fetch(API_CONFIG.accessOtpResendPath, {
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
      detail: String(
        json.detail ?? "A new verification message has been accepted for delivery."
      ),
      verificationSessionId: String(
        json.verification_session_id ?? verificationSessionId
      ),
      expiresAt: String(json.expires_at ?? ""),
    };
  } catch {
    return {
      success: false,
      statusCode: 503,
      message: "Unable to resend recovery OTP. Please try again shortly.",
    };
  }
}

/** Verifies a 6-digit recovery OTP for an active recovery session. */
export async function verifyAccessOtp(
  verificationSessionId: string,
  otp: string
): Promise<OtpVerifyResponse | OtpErrorResponse> {
  if (isMockApiEnabled()) {
    await new Promise((r) => setTimeout(r, 350));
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
    const response = await fetch(API_CONFIG.accessOtpVerifyPath, {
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
      message: "Unable to verify recovery OTP right now. Please try again.",
    };
  }
}

/**
 * Exchanges a verified recovery OTP session for an HttpOnly access grant cookie.
 * The raw token is stripped by the Next.js server proxy and never reaches browser JS.
 */
export async function issueRegistrationAccess(
  verificationSessionId: string
): Promise<RecoveryAccessGrantResponse | OtpErrorResponse> {
  if (isMockApiEnabled()) {
    return {
      success: true,
      detail: "Registration access request processed.",
      expiresAt: new Date(Date.now() + 15 * 60_000).toISOString(),
      scope: "registration_payment",
    };
  }

  try {
    const response = await fetch(API_CONFIG.accessGrantPath, {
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
      detail: String(json.detail ?? "Registration access request processed."),
      expiresAt: String(json.expires_at ?? ""),
      scope: String(json.scope ?? "registration_payment"),
    };
  } catch {
    return {
      success: false,
      statusCode: 503,
      message: "Unable to establish registration access. Please try again.",
    };
  }
}

/**
 * Resolves the registration ID and status strictly from the HttpOnly access cookie.
 * Returns statusCode 401 when no active registration matches (including decoy tokens).
 */
export async function getRecoveryRegistrationStatus(): Promise<
  RecoveryStatusSuccessResponse | OtpErrorResponse
> {
  if (isMockApiEnabled()) {
    const existing = readMockStore();
    const latest = existing[0];
    if (!latest) {
      return {
        success: false,
        statusCode: 401,
        message: "Valid registration access token is required.",
      };
    }
    return {
      success: true,
      registrationId: latest.registrationId,
      status: latest.status,
    };
  }

  try {
    const response = await fetch(API_CONFIG.accessStatusPath, {
      method: "GET",
      headers: {
        Accept: "application/json",
      },
      cache: "no-store",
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
      registrationId: String(json.registration_id ?? ""),
      status: String(json.status ?? ""),
    };
  } catch {
    return {
      success: false,
      statusCode: 503,
      message: "Unable to check registration status right now. Please try again.",
    };
  }
}
