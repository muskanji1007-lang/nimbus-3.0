export type YearOfStudy = "1st Year";

export type ResidenceType = "hosteller" | "day_scholar";

export type RegistrationMode = "mock" | "live";

export interface RegistrationPayload {
  fullName: string;
  studentNumber: string;
  email: string;
  phone: string;
  branch: string;
  section: string;
  year: YearOfStudy;
  gender: string;
  residence: ResidenceType | "";
  verificationSessionId: string;
}

export interface RegistrationRecord {
  registrationId: string;
  registeredAt: string;
  status: string;
  confirmationEmailStatus: string;
  fullName: string;
  studentNumber: string;
  email: string;
  phone: string;
  branch: string;
  section: string;
  year: YearOfStudy;
  gender: string;
  residence: ResidenceType;
}

export interface OtpRequestResponse {
  success: true;
  detail: string;
  verificationSessionId: string;
  expiresAt: string;
}

export interface OtpVerifyResponse {
  success: true;
  detail: string;
  verified: boolean;
  verificationSessionId: string;
}

export interface OtpErrorResponse {
  success: false;
  statusCode: number;
  message: string;
}

export interface RegistrationSuccessResponse {
  success: true;
  mode: RegistrationMode;
  message: string;
  data: RegistrationRecord;
}

export interface RegistrationErrorResponse {
  success: false;
  code:
    | "VALIDATION_ERROR"
    | "UNVERIFIED_SESSION"
    | "EXPIRED_SESSION"
    | "CONFLICT"
    | "RATE_LIMITED"
    | "NETWORK_ERROR"
    | "SERVER_ERROR"
    | "TIMEOUT";
  message: string;
  fieldErrors?: Partial<Record<keyof RegistrationPayload, string>>;
}

export type RegistrationResult =
  | RegistrationSuccessResponse
  | RegistrationErrorResponse;

export interface PaymentOrderSuccessResponse {
  success: true;
  attemptId: string;
  razorpayOrderId: string;
  razorpayKeyId: string;
  amountPaise: number;
  currency: string;
  status: string;
  accessExpiresAt: string;
}

export interface PaymentVerifySuccessResponse {
  success: true;
  attemptId: string;
  transactionId: string;
  razorpayOrderId: string;
  razorpayPaymentId: string;
  amountPaise: number;
  currency: string;
  paymentStatus: string;
  accepted: boolean;
  registrationStatus: string;
}

export interface PaymentApiErrorResponse {
  success: false;
  statusCode: number;
  errorCode?: string;
  message: string;
}

export interface RecoveryAccessGrantResponse {
  success: true;
  detail: string;
  expiresAt: string;
  scope: string;
}

export interface RecoveryStatusSuccessResponse {
  success: true;
  registrationId: string;
  status: string;
}

export type RegistrationField = keyof RegistrationPayload;
