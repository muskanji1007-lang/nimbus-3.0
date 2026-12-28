import type { RegistrationRecord } from "@/types/registration";

const PENDING_REGISTRATION_KEY = "nimbus3_pending_registration";
const COMPLETED_PAYMENT_KEY = "nimbus3_completed_payment";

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
