import type {
  RegistrationPayload,
  RegistrationRecord,
  ResidenceType,
} from "@/types/registration";

const PENDING_REGISTRATION_KEY = "nimbus3_pending_registration";
const COMPLETED_PAYMENT_KEY = "nimbus3_completed_payment";
const PAYMENT_IDEMPOTENCY_PREFIX = "nimbus3_payment_idem_";

/**
 * Builds a RegistrationRecord for a recovered AWAITING_PAYMENT registration.
 * Form identity details are reused ONLY when the normalized original form email
 * matches the OTP-verified recovery email, preventing stale/other-student data
 * from being attached to a recovered registration or Razorpay Checkout prefill.
 */
export function buildResumedRegistrationRecord(
  form: RegistrationPayload,
  registrationId: string,
  status: string,
  verifiedEmail: string
): RegistrationRecord {
  const normalizedVerifiedEmail = verifiedEmail.trim().toLowerCase();
  const matchesFormEmail =
    form.email.trim().toLowerCase() === normalizedVerifiedEmail;

  return {
    registrationId,
    registeredAt: "",
    status,
    confirmationEmailStatus: "pending",
    fullName: matchesFormEmail ? form.fullName.trim() : "",
    studentNumber: matchesFormEmail ? form.studentNumber.trim() : "",
    email: normalizedVerifiedEmail,
    phone: matchesFormEmail ? form.phone.trim() : "",
    branch: matchesFormEmail ? form.branch : "",
    section: matchesFormEmail ? form.section : "",
    year: form.year,
    gender: matchesFormEmail ? form.gender : "",
    residence: (matchesFormEmail && form.residence
      ? form.residence
      : "day_scholar") as ResidenceType,
  };
}

export function readPaymentIdempotencyKey(registrationId: string): string | null {
  if (typeof window === "undefined" || !registrationId) return null;
  try {
    const value = window.sessionStorage.getItem(
      `${PAYMENT_IDEMPOTENCY_PREFIX}${registrationId}`
    );
    return value && value.length >= 16 ? value : null;
  } catch {
    return null;
  }
}

export function savePaymentIdempotencyKey(
  registrationId: string,
  key: string
): void {
  if (typeof window === "undefined" || !registrationId || !key) return;
  try {
    window.sessionStorage.setItem(
      `${PAYMENT_IDEMPOTENCY_PREFIX}${registrationId}`,
      key
    );
  } catch {
    // Ignore restricted sessionStorage errors
  }
}

export function clearPaymentIdempotencyKey(registrationId: string): void {
  if (typeof window === "undefined" || !registrationId) return;
  try {
    window.sessionStorage.removeItem(
      `${PAYMENT_IDEMPOTENCY_PREFIX}${registrationId}`
    );
  } catch {
    // Ignore restricted sessionStorage errors
  }
}

export interface CompletedPaymentSession {
  record: RegistrationRecord | null;
  transactionId: string;
  paidAt: string;
}

/** Stores confirmed registration record before the payment step. */
export function savePendingRegistration(record: RegistrationRecord): void {
  if (typeof window === "undefined") return;
  try {
    window.sessionStorage.setItem(
      PENDING_REGISTRATION_KEY,
      JSON.stringify(record)
    );
  } catch {
    // Ignore restricted sessionStorage errors
  }
}

/** Reads the most recent confirmed registration record from sessionStorage. */
export function readPendingRegistration(): RegistrationRecord | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.sessionStorage.getItem(PENDING_REGISTRATION_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<RegistrationRecord>;
    return typeof parsed?.registrationId === "string"
      ? (parsed as RegistrationRecord)
      : null;
  } catch {
    return null;
  }
}

/** Stores verified payment transaction reference alongside registration data. */
export function saveCompletedPayment(
  record: RegistrationRecord | null,
  transactionId: string
): CompletedPaymentSession {
  const payload: CompletedPaymentSession = {
    record,
    transactionId: transactionId.trim(),
    paidAt: new Date().toISOString(),
  };

  if (typeof window !== "undefined") {
    try {
      window.sessionStorage.setItem(
        COMPLETED_PAYMENT_KEY,
        JSON.stringify(payload)
      );
    } catch {
      // Ignore restricted sessionStorage errors
    }
  }

  return payload;
}

/** Reads saved payment confirmation state for the final success view. */
export function readCompletedPayment(): CompletedPaymentSession | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.sessionStorage.getItem(COMPLETED_PAYMENT_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<CompletedPaymentSession>;
    if (typeof parsed?.transactionId !== "string") return null;
    return {
      record: parsed.record ?? null,
      transactionId: parsed.transactionId,
      paidAt: parsed.paidAt ?? "",
    };
  } catch {
    return null;
  }
}
