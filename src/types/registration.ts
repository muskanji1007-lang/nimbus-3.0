export type YearOfStudy = "1st Year" | "2nd Year" | "3rd Year" | "4th Year";

export type RegistrationMode = "mock" | "live";

export interface RegistrationPayload {
  fullName: string;
  email: string;
  phone: string;
  rollNumber: string;
  branch: string;
  year: YearOfStudy | "";
  section: string;
  teamName?: string;
  motivation: string;
}

export interface RegistrationRecord extends RegistrationPayload {
  passId: string;
  registeredAt: string;
  status: "CONFIRMED" | "PENDING_VERIFICATION";
  eventCode: string;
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
    | "DUPLICATE_EMAIL"
    | "NETWORK_ERROR"
    | "SERVER_ERROR"
    | "TIMEOUT";
  message: string;
  fieldErrors?: Partial<Record<keyof RegistrationPayload, string>>;
}

export type RegistrationResult =
  | RegistrationSuccessResponse
  | RegistrationErrorResponse;

export type RegistrationField = keyof RegistrationPayload;
