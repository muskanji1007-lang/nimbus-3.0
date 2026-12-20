import type {
  RegistrationField,
  RegistrationPayload,
} from "@/types/registration";

export type FieldErrors = Partial<Record<RegistrationField, string>>;

const EMAIL_REGEX = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;
const PHONE_REGEX = /^[6-9]\d{9}$/;

export function normalizePhone(raw: string): string {
  const digits = raw.replace(/\D/g, "");
  if (digits.length === 12 && digits.startsWith("91")) {
    return digits.slice(2);
  }
  if (digits.length === 11 && digits.startsWith("0")) {
    return digits.slice(1);
  }
  return digits;
}

export function sanitizeRegistrationPayload(
  payload: RegistrationPayload
): RegistrationPayload {
  return {
    fullName: payload.fullName.trim().replace(/\s+/g, " "),
    email: payload.email.trim().toLowerCase(),
    phone: normalizePhone(payload.phone),
    rollNumber: payload.rollNumber.trim().toUpperCase(),
    branch: payload.branch.trim(),
    year: payload.year,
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

    case "email": {
      const value = payload.email.trim();
      if (!value) return "Email address is required.";
      if (!EMAIL_REGEX.test(value)) return "Enter a valid college or personal email.";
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

    case "rollNumber": {
      const value = payload.rollNumber.trim();
      if (!value) return "University roll number is required.";
      if (value.length < 5) return "Enter a valid university roll number.";
      return undefined;
    }

    case "branch": {
      if (!payload.branch.trim()) return "Select your branch.";
      return undefined;
    }

    case "year": {
      if (!payload.year) return "Select your year.";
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
    "email",
    "phone",
    "rollNumber",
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
