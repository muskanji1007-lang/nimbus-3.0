"use client";

import { useEffect, useState, type FormEvent } from "react";
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  Check,
  CheckCircle2,
  Copy,
  Loader2,
  Printer,
  RotateCcw,
} from "lucide-react";
import {
  BRANCH_OPTIONS,
  EVENT_CONFIG,
  FIXED_ELIGIBLE_YEAR,
  GENDER_OPTIONS,
  RESIDENCE_OPTIONS,
} from "@/config/event";
import {
  requestEmailOtp,
  resendEmailOtp,
  submitRegistration,
  verifyEmailOtp,
} from "@/lib/api/registration";
import {
  buildAkgecEmail,
  normalizeStudentNumber,
  validateRegistrationField,
  validateRegistrationForm,
  type FieldErrors,
} from "@/lib/validation/registration";
import type {
  RegistrationField,
  RegistrationPayload,
  RegistrationRecord,
  ResidenceType,
} from "@/types/registration";

const INITIAL_FORM: RegistrationPayload = {
  fullName: "",
  studentNumber: "",
  email: "",
  phone: "",
  branch: "",
  year: FIXED_ELIGIBLE_YEAR,
  gender: "",
  residence: "",
  verificationSessionId: "",
};

const STEP_1_FIELDS: RegistrationField[] = [
  "fullName",
  "studentNumber",
  "email",
];

function getFieldClassName(hasError: boolean): string {
  return `w-full rounded-lg border bg-[#0c111b] px-3.5 py-2.5 text-sm text-[#f3f6fa] placeholder:text-[#58657a] transition duration-150 focus:outline-none focus:ring-1 ${
    hasError
      ? "border-rose-500/70 focus:border-rose-400 focus:ring-rose-500/30"
      : "border-white/10 hover:border-white/20 focus:border-[#2eb8ff] focus:ring-[#2eb8ff]/30"
  }`;
}

function formatBackendStatus(status: string): string {
  return status
    .split("_")
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}

function formatResidence(residence: ResidenceType): string {
  return residence === "hosteller" ? "Hosteller" : "Day Scholar";
}

export function RegisterCard() {
  const [step, setStep] = useState<1 | 2>(1);
  const [form, setForm] = useState<RegistrationPayload>(INITIAL_FORM);
  const [errors, setErrors] = useState<FieldErrors>({});
  const [touched, setTouched] = useState<
    Partial<Record<RegistrationField, boolean>>
  >({});

  // OTP state
  const [otp, setOtp] = useState("");
  const [otpSent, setOtpSent] = useState(false);
  const [isEmailVerified, setIsEmailVerified] = useState(false);
  const [isSendingOtp, setIsSendingOtp] = useState(false);
  const [isVerifyingOtp, setIsVerifyingOtp] = useState(false);
  const [resendCooldown, setResendCooldown] = useState(0);
  const [otpNotice, setOtpNotice] = useState<string | null>(null);
  const [otpError, setOtpError] = useState<string | null>(null);

  // Submission state
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [serverError, setServerError] = useState<string | null>(null);
  const [confirmedRecord, setConfirmedRecord] =
    useState<RegistrationRecord | null>(null);
  const [copiedId, setCopiedId] = useState(false);

  // 60-second resend countdown
  useEffect(() => {
    if (resendCooldown <= 0) return;
    const timer = window.setInterval(() => {
      setResendCooldown((prev) => (prev <= 1 ? 0 : prev - 1));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [resendCooldown]);

  const updateField = <K extends RegistrationField>(
    field: K,
    value: RegistrationPayload[K]
  ) => {
    const sanitizedValue =
      field === "studentNumber"
        ? (normalizeStudentNumber(String(value)) as RegistrationPayload[K])
        : value;

    const next: RegistrationPayload = {
      ...form,
      [field]: sanitizedValue,
    };

    // Reset OTP verification whenever Full Name or Student Number changes
    if (field === "fullName" || field === "studentNumber") {
      next.email = buildAkgecEmail(next.fullName, next.studentNumber);
      next.verificationSessionId = "";
      setOtp("");
      setOtpSent(false);
      setIsEmailVerified(false);
      setResendCooldown(0);
      setOtpNotice(null);
      setOtpError(null);
    }

    setForm(next);
    setServerError(null);

    if (touched[field]) {
      const error = validateRegistrationField(field, next);
      setErrors((prev) => ({ ...prev, [field]: error }));
    }
  };

  const handleBlur = (field: RegistrationField) => {
    setTouched((prev) => ({ ...prev, [field]: true }));
    const error = validateRegistrationField(field, form);
    setErrors((prev) => ({ ...prev, [field]: error }));
  };

  const handleSendOtp = async () => {
    setOtpError(null);
    setOtpNotice(null);
    setServerError(null);

    const nameErr = validateRegistrationField("fullName", form);
    const numErr = validateRegistrationField("studentNumber", form);
    const emailErr = validateRegistrationField("email", form);

    if (nameErr || numErr || emailErr) {
      setTouched((prev) => ({
        ...prev,
        fullName: true,
        studentNumber: true,
        email: true,
      }));
      setErrors((prev) => ({
        ...prev,
        fullName: nameErr,
        studentNumber: numErr,
        email: emailErr,
      }));
      return;
    }

    setIsSendingOtp(true);
    const result = await requestEmailOtp(form.email);
    setIsSendingOtp(false);

    if (!result.success) {
      setOtpError(result.message);
      return;
    }

    setForm((prev) => ({
      ...prev,
      verificationSessionId: result.verificationSessionId,
    }));
    setOtpSent(true);
    setIsEmailVerified(false);
    setResendCooldown(60);
    setOtpNotice(result.detail);
  };

  const handleResendOtp = async () => {
    if (!form.verificationSessionId || resendCooldown > 0) return;
    setOtpError(null);
    setOtpNotice(null);

    setIsSendingOtp(true);
    const result = await resendEmailOtp(form.verificationSessionId);
    setIsSendingOtp(false);

    if (!result.success) {
      setOtpError(result.message);
      return;
    }

    setResendCooldown(60);
    setOtpNotice(result.detail);
  };

  const handleVerifyOtp = async () => {
    setOtpError(null);
    setOtpNotice(null);

    if (!form.verificationSessionId) {
      setOtpError("Request an OTP first.");
      return;
    }
    if (!/^\d{6}$/.test(otp)) {
      setOtpError("Enter the 6-digit numeric OTP sent to your email.");
      return;
    }

    setIsVerifyingOtp(true);
    const result = await verifyEmailOtp(form.verificationSessionId, otp);
    setIsVerifyingOtp(false);

    if (!result.success) {
      setOtpError(result.message);
      return;
    }

    setIsEmailVerified(true);
    setErrors((prev) => ({ ...prev, verificationSessionId: undefined }));
    setOtpNotice(result.detail);
  };

  const handleNextStep = () => {
    setServerError(null);
    setOtpError(null);
    const stepErrors: FieldErrors = {};
    const stepTouched: Partial<Record<RegistrationField, boolean>> = {};

    for (const field of STEP_1_FIELDS) {
      stepTouched[field] = true;
      const err = validateRegistrationField(field, form);
      if (err) stepErrors[field] = err;
    }

    setTouched((prev) => ({ ...prev, ...stepTouched }));
    setErrors((prev) => ({ ...prev, ...stepErrors }));

    if (Object.keys(stepErrors).length > 0) {
      return;
    }

    if (!isEmailVerified || !form.verificationSessionId) {
      setOtpError("Verify your @akgec.ac.in email with OTP before continuing.");
      return;
    }

    setStep(2);
  };

  const handleSubmit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (step === 1) {
      handleNextStep();
      return;
    }

    setServerError(null);
    const validation = validateRegistrationForm(form);
    if (!validation.isValid) {
      setErrors(validation.errors);
      setTouched({
        fullName: true,
        studentNumber: true,
        email: true,
        phone: true,
        branch: true,
        year: true,
        gender: true,
        residence: true,
        verificationSessionId: true,
      });

      const hasStep1Err =
        STEP_1_FIELDS.some((f) => validation.errors[f]) ||
        Boolean(validation.errors.verificationSessionId);
      if (hasStep1Err) {
        setStep(1);
      }
      return;
    }

    setIsSubmitting(true);
    const result = await submitRegistration(form);
    setIsSubmitting(false);

    if (!result.success) {
      setServerError(result.message);
      if (result.fieldErrors) {
        setErrors((prev) => ({ ...prev, ...result.fieldErrors }));
      }

      if (
        result.code === "UNVERIFIED_SESSION" ||
        result.code === "EXPIRED_SESSION"
      ) {
        setIsEmailVerified(false);
        setOtpSent(false);
        setOtp("");
        setForm((prev) => ({ ...prev, verificationSessionId: "" }));
        setStep(1);
      } else if (
        result.fieldErrors &&
        STEP_1_FIELDS.some((f) => result.fieldErrors?.[f])
      ) {
        setStep(1);
      }
      return;
    }

    setConfirmedRecord(result.data);
  };

  const handleCopyRegistrationId = async () => {
    if (!confirmedRecord) return;
    try {
      await navigator.clipboard.writeText(confirmedRecord.registrationId);
      setCopiedId(true);
      setTimeout(() => setCopiedId(false), 1800);
    } catch {
      // Clipboard blocked in restricted contexts
    }
  };

  const handleResetForm = () => {
    setForm(INITIAL_FORM);
    setErrors({});
    setTouched({});
    setOtp("");
    setOtpSent(false);
    setIsEmailVerified(false);
    setResendCooldown(0);
    setOtpNotice(null);
    setOtpError(null);
    setServerError(null);
    setConfirmedRecord(null);
    setStep(1);
  };

  return (
    <aside
      id="register"
      aria-labelledby="register-card-title"
      className="figma-card animate-fade-up-delay-1 rounded-2xl p-6 sm:p-7"
    >
      {/* Header matching Figma REGISTRATION PORTAL */}
      <div className="mb-6 flex items-center justify-between gap-3">
        <div>
          <p className="text-[11px] font-semibold tracking-[0.14em] text-[#8e9bb0]">
            REGISTRATION PORTAL
          </p>
          <h2
            id="register-card-title"
            className="mt-1 text-lg font-semibold text-[#f3f6fa]"
          >
            {confirmedRecord ? "Registration Submitted" : "Participant Details"}
          </h2>
        </div>

        <span className="rounded-md border border-white/10 bg-[#0c111b] px-2.5 py-1 text-[11px] font-medium text-[#8e9bb0]">
          {confirmedRecord ? "Submitted" : `0${step} / 02`}
        </span>
      </div>

      {confirmedRecord ? (
        <div className="animate-step-in space-y-6">
          <div className="flex items-start gap-3 border-b border-white/[0.08] pb-5">
            <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-[#2eb8ff]" />
            <div>
              <p className="text-sm font-medium text-[#f3f6fa]">
                Your registration for {EVENT_CONFIG.eventName} is recorded.
              </p>
              <p className="mt-1 text-xs text-[#8e9bb0]">
                Status: {formatBackendStatus(confirmedRecord.status)}. Keep your
                Registration ID below for reference.
              </p>
            </div>
          </div>

          <dl className="grid grid-cols-2 gap-x-4 gap-y-4 text-sm">
            <div>
              <dt className="text-xs text-[#58657a]">Name</dt>
              <dd className="mt-0.5 font-medium text-[#f3f6fa]">
                {confirmedRecord.fullName}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-[#58657a]">Student Number</dt>
              <dd className="mt-0.5 font-mono text-[#f3f6fa]">
                {confirmedRecord.studentNumber}
              </dd>
            </div>
            <div className="col-span-2">
              <dt className="text-xs text-[#58657a]">College Email</dt>
              <dd className="mt-0.5 font-mono text-xs text-[#7dd3fc]">
                {confirmedRecord.email}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-[#58657a]">Branch &amp; Year</dt>
              <dd className="mt-0.5 text-[#f3f6fa]">
                {confirmedRecord.branch} · {confirmedRecord.year}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-[#58657a]">Residence</dt>
              <dd className="mt-0.5 text-[#f3f6fa]">
                {formatResidence(confirmedRecord.residence)}
              </dd>
            </div>
            <div className="col-span-2">
              <dt className="text-xs text-[#58657a]">Registration ID</dt>
              <dd className="mt-0.5 break-all font-mono text-xs font-semibold text-[#2eb8ff]">
                {confirmedRecord.registrationId}
              </dd>
            </div>
          </dl>

          <div className="flex flex-wrap items-center gap-2.5 border-t border-white/[0.08] pt-5 print:hidden">
            <button
              type="button"
              onClick={handleCopyRegistrationId}
              className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-lg bg-[#2eb8ff] px-3 py-2.5 text-xs font-bold text-[#03101c] transition hover:bg-[#56c7ff]"
            >
              {copiedId ? (
                <>
                  <Check className="h-3.5 w-3.5" />
                  Copied
                </>
              ) : (
                <>
                  <Copy className="h-3.5 w-3.5" />
                  Copy Registration ID
                </>
              )}
            </button>
            <button
              type="button"
              onClick={() => window.print()}
              className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-white/10 bg-[#0c111b] px-4 py-2.5 text-xs font-medium text-[#f3f6fa] transition hover:border-white/25"
            >
              <Printer className="h-3.5 w-3.5" />
              Print
            </button>
            <button
              type="button"
              onClick={handleResetForm}
              className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-white/10 bg-transparent px-3 py-2.5 text-xs text-[#8e9bb0] transition hover:border-white/25 hover:text-white"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              New
            </button>
          </div>
        </div>
      ) : (
        <form onSubmit={handleSubmit} noValidate className="space-y-4">
          {serverError && (
            <div
              role="alert"
              className="flex items-start gap-2.5 rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-300"
            >
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{serverError}</span>
            </div>
          )}

          {step === 1 ? (
            <div key="step-1" className="animate-step-in space-y-4">
              <div>
                <label
                  htmlFor="fullName"
                  className="mb-1.5 block text-xs font-medium text-[#8e9bb0]"
                >
                  Full Name
                </label>
                <input
                  id="fullName"
                  name="fullName"
                  type="text"
                  autoComplete="name"
                  placeholder="Enter Name"
                  value={form.fullName}
                  onChange={(e) => updateField("fullName", e.target.value)}
                  onBlur={() => handleBlur("fullName")}
                  className={getFieldClassName(Boolean(errors.fullName))}
                />
                {errors.fullName && (
                  <p className="mt-1 text-[11px] text-rose-400">
                    {errors.fullName}
                  </p>
                )}
              </div>

              <div>
                <label
                  htmlFor="studentNumber"
                  className="mb-1.5 block text-xs font-medium text-[#8e9bb0]"
                >
                  Student Number
                </label>
                <input
                  id="studentNumber"
                  name="studentNumber"
                  type="text"
                  inputMode="numeric"
                  maxLength={8}
                  placeholder="Enter Student Number"
                  value={form.studentNumber}
                  onChange={(e) => updateField("studentNumber", e.target.value)}
                  onBlur={() => handleBlur("studentNumber")}
                  className={getFieldClassName(Boolean(errors.studentNumber))}
                />
                {errors.studentNumber && (
                  <p className="mt-1 text-[11px] text-rose-400">
                    {errors.studentNumber}
                  </p>
                )}
              </div>

              {/* College Email + Send OTP */}
              <div>
                <div className="mb-1.5 flex items-center justify-between">
                  <label
                    htmlFor="email"
                    className="text-xs font-medium text-[#8e9bb0]"
                  >
                    College Email (Auto-filled)
                  </label>
                  {isEmailVerified && (
                    <span className="inline-flex items-center gap-1 text-[11px] font-medium text-[#2eb8ff]">
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      Verified
                    </span>
                  )}
                </div>

                <div className="flex gap-2">
                  <input
                    id="email"
                    name="email"
                    type="email"
                    readOnly
                    value={form.email}
                    placeholder="College Email (Auto-filled)"
                    className="min-w-0 flex-1 cursor-default rounded-lg border border-white/10 bg-[#070a11] px-3.5 py-2.5 text-sm text-[#7dd3fc] placeholder:text-[#58657a] focus:outline-none"
                  />

                  {!isEmailVerified && (
                    <button
                      type="button"
                      onClick={handleSendOtp}
                      disabled={isSendingOtp || !form.email}
                      className="shrink-0 rounded-lg border border-[#2eb8ff]/40 bg-[#0c1a2e] px-3.5 py-2.5 text-xs font-semibold text-[#7dd3fc] transition hover:border-[#2eb8ff] hover:bg-[#2eb8ff] hover:text-[#03101c] disabled:cursor-not-allowed disabled:opacity-50"
                    >
                      {isSendingOtp ? (
                        <Loader2 className="h-4 w-4 animate-spin" />
                      ) : otpSent ? (
                        "Re-send"
                      ) : (
                        "Send OTP"
                      )}
                    </button>
                  )}
                </div>

                {errors.email && (
                  <p className="mt-1 text-[11px] text-rose-400">
                    {errors.email}
                  </p>
                )}
              </div>

              {/* OTP Input Row */}
              {otpSent && !isEmailVerified && (
                <div className="animate-step-in space-y-2 rounded-lg border border-white/10 bg-[#070a11] p-3.5">
                  <div className="flex items-center justify-between">
                    <label
                      htmlFor="otp"
                      className="text-xs font-medium text-[#8e9bb0]"
                    >
                      Email Verification OTP
                    </label>
                    <button
                      type="button"
                      onClick={handleResendOtp}
                      disabled={isSendingOtp || resendCooldown > 0}
                      className="text-[11px] font-medium text-[#2eb8ff] transition hover:text-[#56c7ff] disabled:cursor-not-allowed disabled:text-[#58657a]"
                    >
                      {resendCooldown > 0
                        ? `Resend in ${resendCooldown}s`
                        : "Resend OTP"}
                    </button>
                  </div>

                  <div className="flex gap-2">
                    <input
                      id="otp"
                      name="otp"
                      type="text"
                      inputMode="numeric"
                      maxLength={6}
                      placeholder="6-digit OTP"
                      value={otp}
                      onChange={(e) => {
                        setOtp(e.target.value.replace(/\D/g, "").slice(0, 6));
                        setOtpError(null);
                      }}
                      className={`${getFieldClassName(Boolean(otpError))} flex-1 font-mono tracking-[0.2em]`}
                    />
                    <button
                      type="button"
                      onClick={handleVerifyOtp}
                      disabled={isVerifyingOtp || otp.length !== 6}
                      className="shrink-0 rounded-lg bg-[#2eb8ff] px-4 py-2.5 text-xs font-bold text-[#03101c] transition hover:bg-[#56c7ff] disabled:cursor-not-allowed disabled:opacity-50"
                    >
                      {isVerifyingOtp ? (
                        <Loader2 className="h-4 w-4 animate-spin" />
                      ) : (
                        "Verify"
                      )}
                    </button>
                  </div>
                </div>
              )}

              {otpNotice && !otpError && (
                <p className="text-[11px] text-[#7dd3fc]">{otpNotice}</p>
              )}
              {otpError && (
                <p className="text-[11px] text-rose-400">{otpError}</p>
              )}

              <button
                type="button"
                onClick={handleNextStep}
                className="group mt-2 flex w-full items-center justify-center gap-2 rounded-lg bg-[#2eb8ff] px-4 py-3 text-sm font-bold text-[#03101c] transition hover:-translate-y-0.5 hover:bg-[#56c7ff]"
              >
                Continue to Step 2
                <ArrowRight className="h-4 w-4 transition-transform duration-200 group-hover:translate-x-1" />
              </button>
            </div>
          ) : (
            <div key="step-2" className="animate-step-in space-y-4">
              <div>
                <label
                  htmlFor="phone"
                  className="mb-1.5 block text-xs font-medium text-[#8e9bb0]"
                >
                  Phone / WhatsApp
                </label>
                <div className="relative">
                  <span className="pointer-events-none absolute top-1/2 left-3.5 -translate-y-1/2 text-xs text-[#58657a]">
                    +91
                  </span>
                  <input
                    id="phone"
                    name="phone"
                    type="tel"
                    autoComplete="tel"
                    placeholder="98765 43210"
                    value={form.phone}
                    onChange={(e) => updateField("phone", e.target.value)}
                    onBlur={() => handleBlur("phone")}
                    className={`${getFieldClassName(Boolean(errors.phone))} pl-11`}
                  />
                </div>
                {errors.phone && (
                  <p className="mt-1 text-[11px] text-rose-400">
                    {errors.phone}
                  </p>
                )}
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label
                    htmlFor="branch"
                    className="mb-1.5 block text-xs font-medium text-[#8e9bb0]"
                  >
                    Branch
                  </label>
                  <select
                    id="branch"
                    name="branch"
                    value={form.branch}
                    onChange={(e) => updateField("branch", e.target.value)}
                    onBlur={() => handleBlur("branch")}
                    className={getFieldClassName(Boolean(errors.branch))}
                  >
                    <option value="" className="bg-[#0c111b] text-[#58657a]">
                      Select Branch
                    </option>
                    {BRANCH_OPTIONS.map((branch) => (
                      <option
                        key={branch}
                        value={branch}
                        className="bg-[#0c111b] text-[#f3f6fa]"
                      >
                        {branch}
                      </option>
                    ))}
                  </select>
                  {errors.branch && (
                    <p className="mt-1 text-[11px] text-rose-400">
                      {errors.branch}
                    </p>
                  )}
                </div>

                <div>
                  <label
                    htmlFor="year"
                    className="mb-1.5 block text-xs font-medium text-[#8e9bb0]"
                  >
                    Year
                  </label>
                  <input
                    id="year"
                    name="year"
                    type="text"
                    readOnly
                    value={FIXED_ELIGIBLE_YEAR}
                    className="w-full cursor-default rounded-lg border border-white/10 bg-[#070a11] px-3.5 py-2.5 text-sm text-[#f3f6fa] focus:outline-none"
                  />
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label
                    htmlFor="gender"
                    className="mb-1.5 block text-xs font-medium text-[#8e9bb0]"
                  >
                    Gender
                  </label>
                  <select
                    id="gender"
                    name="gender"
                    value={form.gender}
                    onChange={(e) => updateField("gender", e.target.value)}
                    onBlur={() => handleBlur("gender")}
                    className={getFieldClassName(Boolean(errors.gender))}
                  >
                    <option value="" className="bg-[#0c111b] text-[#58657a]">
                      Select Gender
                    </option>
                    {GENDER_OPTIONS.map((gender) => (
                      <option
                        key={gender}
                        value={gender}
                        className="bg-[#0c111b] text-[#f3f6fa]"
                      >
                        {gender}
                      </option>
                    ))}
                  </select>
                  {errors.gender && (
                    <p className="mt-1 text-[11px] text-rose-400">
                      {errors.gender}
                    </p>
                  )}
                </div>

                <div>
                  <label
                    htmlFor="residence"
                    className="mb-1.5 block text-xs font-medium text-[#8e9bb0]"
                  >
                    Residence
                  </label>
                  <select
                    id="residence"
                    name="residence"
                    value={form.residence}
                    onChange={(e) =>
                      updateField(
                        "residence",
                        e.target.value as RegistrationPayload["residence"]
                      )
                    }
                    onBlur={() => handleBlur("residence")}
                    className={getFieldClassName(Boolean(errors.residence))}
                  >
                    <option value="" className="bg-[#0c111b] text-[#58657a]">
                      Select Residence
                    </option>
                    {RESIDENCE_OPTIONS.map((opt) => (
                      <option
                        key={opt.value}
                        value={opt.value}
                        className="bg-[#0c111b] text-[#f3f6fa]"
                      >
                        {opt.label}
                      </option>
                    ))}
                  </select>
                  {errors.residence && (
                    <p className="mt-1 text-[11px] text-rose-400">
                      {errors.residence}
                    </p>
                  )}
                </div>
              </div>

              <div className="flex items-center gap-3 pt-2">
                <button
                  type="button"
                  onClick={() => {
                    setServerError(null);
                    setStep(1);
                  }}
                  className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-white/10 bg-[#0c111b] px-4 py-3 text-xs font-medium text-[#8e9bb0] transition hover:border-white/25 hover:text-white"
                >
                  <ArrowLeft className="h-3.5 w-3.5" />
                  Back
                </button>

                <button
                  type="submit"
                  disabled={isSubmitting}
                  className="group flex flex-1 items-center justify-center gap-2 rounded-lg bg-[#2eb8ff] px-4 py-3 text-sm font-bold text-[#03101c] transition hover:-translate-y-0.5 hover:bg-[#56c7ff] disabled:cursor-not-allowed disabled:opacity-60"
                >
                  {isSubmitting ? (
                    <>
                      <Loader2 className="h-4 w-4 animate-spin" />
                      Submitting...
                    </>
                  ) : (
                    <>
                      Submit Registration
                      <ArrowRight className="h-4 w-4 transition-transform duration-200 group-hover:translate-x-1" />
                    </>
                  )}
                </button>
              </div>
            </div>
          )}

          {/* 2-segment progress pill */}
          <div
            aria-hidden="true"
            className="flex items-center justify-center gap-2 pt-2"
          >
            <span
              className={`h-1 rounded-full transition-all duration-300 ${
                step === 1 ? "w-7 bg-[#2eb8ff]" : "w-3.5 bg-white/15"
              }`}
            />
            <span
              className={`h-1 rounded-full transition-all duration-300 ${
                step === 2 ? "w-7 bg-[#2eb8ff]" : "w-3.5 bg-white/15"
              }`}
            />
          </div>
        </form>
      )}
    </aside>
  );
}
