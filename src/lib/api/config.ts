export const API_CONFIG = {
  // Same-origin Next.js proxy endpoints forwarding to Django (/api/.../)
  otpRequestPath: "/api/email-verifications",
  otpResendPath: "/api/email-verifications/resend",
  otpVerifyPath: "/api/email-verifications/verify",
  registerPath: "/api/registrations",
  accessOtpRequestPath: "/api/registration-access/otp",
  accessOtpResendPath: "/api/registration-access/otp/resend",
  accessOtpVerifyPath: "/api/registration-access/otp/verify",
  accessGrantPath: "/api/registration-access",
  accessStatusPath: "/api/registration-access/status",
  paymentOrderPath: (registrationId: string) =>
    `/api/registrations/${encodeURIComponent(registrationId)}/payment-orders`,
  paymentVerifyPath: "/api/payments/verify",
  timeoutMs: 45_000,
} as const;

/**
 * Live Django API is active by default via the Next.js server-side proxy.
 * Set NEXT_PUBLIC_USE_MOCK_API=true in .env.local only for offline UI testing.
 */
export function isMockApiEnabled(): boolean {
  return process.env.NEXT_PUBLIC_USE_MOCK_API === "true";
}
