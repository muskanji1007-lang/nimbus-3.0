import { FIXED_ELIGIBLE_YEAR } from "@/config/event";
import type {
  RegistrationField,
  RegistrationPayload,
} from "@/types/registration";

export type FieldErrors = Partial<Record<RegistrationField, string>>;

const AKGEC_EMAIL_REGEX = /^[a-z0-9]+@akgec\.ac\.in$/;
const STUDENT_NUMBER_REGEX = /^\d{7,8}$/;
const PHONE_REGEX = /^[6-9]\d{9}$/;

/**
 * Generates official AKGEC college email using the society backend rule:
 * <firstName><studentNumber>@akgec.ac.in
 */
export function buildAkgecEmail(
  fullName: string,
  studentNumber: string
): string {
  const firstWord = (fullName || "")
    .trim()
    .split(/\s+/)[0]
    ?.toLowerCase()
    .replace(/[^a-z0-9]/g, "");
  const cleanStudentNo = (studentNumber || "").replace(/\D/g, "").slice(0, 8);

  if (!firstWord || !cleanStudentNo) {
    return "";
  }

  return `${firstWord}${cleanStudentNo}@akgec.ac.in`;
}

export function normalizeStudentNumber(raw: string): string {
  return raw.replace(/\D/g, "").slice(0, 8);
}

export function normalizePhone(raw: string): string {
  const digits = raw.replace(/\D/g, "");
  if (digits.length === 12 && digits.startsWith("91")) {
    return digits.slice(2);
  }
  if (digits.length === 11 && digits.startsWith("0")) {
    return digits.slice(1);
  }
  return digits.slice(0, 10);
}

export function sanitizeRegistrationPayload(
  payload: RegistrationPayload
): RegistrationPayload {
  const fullName = payload.fullName.trim().replace(/\s+/g, " ");
  const studentNumber = normalizeStudentNumber(payload.studentNumber);
  const generatedEmail = buildAkgecEmail(fullName, studentNumber);

  return {
    fullName,
    studentNumber,
    email: (payload.email || generatedEmail).trim().toLowerCase(),
    phone: normalizePhone(payload.phone),
    branch: payload.branch.trim(),
    year: FIXED_ELIGIBLE_YEAR,
    section: payload.section.trim().toUpperCase(),
    teamName: payload.teamName?.trim() || "",
    motivation: payload.motivation.trim().replace(/\s+/g, " "),
  };
}

export function validateRegistrationField(
  field: RegistrationField,
  payload: RegistrationPayload
): string | undefined {
  switch (field) {
    case "fullName": {
      const value = payload.fullName.trim();
      if (!value) return "Full name is required.";
      if (value.length < 2) return "Enter at least 2 characters.";
      if (value.length > 80) return "Name cannot exceed 80 characters.";
      return undefined;
    }

    case "studentNumber": {
      const digits = normalizeStudentNumber(payload.studentNumber);
      if (!digits) return "Student number is required.";
      if (!STUDENT_NUMBER_REGEX.test(digits)) {
        return "Enter a valid 7 or 8 digit AKGEC student number.";
      }
      return undefined;
    }

    case "email": {
      const generated = buildAkgecEmail(
        payload.fullName,
        payload.studentNumber
      );
      const value = (payload.email || generated).trim().toLowerCase();
      if (!value || !AKGEC_EMAIL_REGEX.test(value)) {
        return "Enter valid Full Name & Student Number to generate your @akgec.ac.in email.";
      }
      return undefined;
    }

    case "phone": {
      const digits = normalizePhone(payload.phone);
      if (!digits) return "Phone / WhatsApp number is required.";
      if (!PHONE_REGEX.test(digits)) {
        return "Enter a valid 10-digit Indian mobile number.";
      }
      return undefined;
    }

    case "branch": {
      if (!payload.branch.trim()) return "Select your B.Tech branch.";
      return undefined;
    }

    case "year": {
      if (payload.year !== FIXED_ELIGIBLE_YEAR) {
        return "NIMBUS 3.0 is open only for 1st Year students.";
      }
      return undefined;
    }

    case "section": {
      const value = payload.section.trim();
      if (!value) return "Section is required (e.g., CS-2).";
      if (value.length > 16) return "Enter a valid section.";
      return undefined;
    }

    case "teamName": {
      const value = payload.teamName?.trim() || "";
      if (value.length > 40) return "Team name cannot exceed 40 characters.";
      return undefined;
    }

    case "motivation": {
      const value = payload.motivation.trim();
      if (!value) return "Share a brief line on why you want to join.";
      if (value.length < 10) return "Write at least 10 characters.";
      if (value.length > 400) return "Keep response under 400 characters.";
      return undefined;
    }

    default:
      return undefined;
  }
}

export function validateRegistrationForm(payload: RegistrationPayload): {
  isValid: boolean;
  errors: FieldErrors;
} {
  const fields: RegistrationField[] = [
    "fullName",
    "studentNumber",
    "email",
    "phone",
    "branch",
    "year",
    "section",
    "teamName",
    "motivation",
  ];

  const errors: FieldErrors = {};
  for (const field of fields) {
    const error = validateRegistrationField(field, payload);
    if (error) {
      errors[field] = error;
    }
  }

  return {
    isValid: Object.keys(errors).length === 0,
    errors,
  };
}
