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
import SpecularButton from "@/components/SpecularButton";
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
  return `w-full rounded-xl border bg-white/[0.035] px-4 py-2.5 text-sm text-zinc-100 placeholder:text-zinc-500 transition duration-200 focus:outline-none ${
    hasError
      ? "border-rose-500/70 focus:border-rose-400"
      : "border-white/[0.11] hover:border-white/20 focus:border-sky-200/50 focus:bg-white/[0.055]"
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

  const [otp, setOtp] = useState("");
  const [otpSent, setOtpSent] = useState(false);
  const [isEmailVerified, setIsEmailVerified] = useState(false);
  const [isSendingOtp, setIsSendingOtp] = useState(false);
  const [isVerifyingOtp, setIsVerifyingOtp] = useState(false);
  const [resendCooldown, setResendCooldown] = useState(0);
  const [otpNotice, setOtpNotice] = useState<string | null>(null);
  const [otpError, setOtpError] = useState<string | null>(null);

  const [isSubmitting, setIsSubmitting] = useState(false);
  const [serverError, setServerError] = useState<string | null>(null);
  const [confirmedRecord, setConfirmedRecord] =
    useState<RegistrationRecord | null>(null);
  const [copiedId, setCopiedId] = useState(false);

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

  const handleVerifyOtp = async (advanceOnSuccess = false) => {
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

    if (advanceOnSuccess) {
      setStep(2);
    }
  };

  const handleStep1PrimaryAction = async () => {
    setServerError(null);
    setOtpError(null);

    if (!otpSent && !isEmailVerified) {
      await handleSendOtp();
      return;
    }

    if (otpSent && !isEmailVerified) {
      await handleVerifyOtp(true);
      return;
    }

    const stepErrors: FieldErrors = {};
    const stepTouched: Partial<Record<RegistrationField, boolean>> = {};

    for (const field of STEP_1_FIELDS) {
      stepTouched[field] = true;
      const err = validateRegistrationField(field, form);
      if (err) stepErrors[field] = err;
    }

    setTouched((prev) => ({ ...prev, ...stepTouched }));
    setErrors((prev) => ({ ...prev, ...stepErrors }));

    if (Object.keys(stepErrors).length === 0) {
      setStep(2);
    }
  };

  const handleSubmit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (step === 1) {
      await handleStep1PrimaryAction();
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
      className="glass-surface animate-fade-up-delay-1 rounded-2xl p-6 sm:p-8"
    >
      {/* Understated Header */}
      <div className="mb-6 flex items-baseline justify-between gap-4 border-b border-white/[0.08] pb-4">
        <h2
          id="register-card-title"
          className="font-display text-lg font-semibold text-zinc-100"
        >
          {confirmedRecord ? "Registration Confirmed" : "Participant Details"}
        </h2>
        <span className="text-xs text-zinc-500">
          {confirmedRecord ? "Complete" : `Step ${step} of 2`}
        </span>
      </div>

      {confirmedRecord ? (
        <div className="animate-step-in space-y-6">
          <div className="flex items-start gap-3 border-b border-white/[0.08] pb-5">
            <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-sky-200" />
            <div>
              <p className="text-sm font-medium text-zinc-100">
                Your registration for {EVENT_CONFIG.eventName} is recorded.
              </p>
              <p className="mt-1 text-xs text-zinc-400">
                Status: {formatBackendStatus(confirmedRecord.status)}. Save your
                Registration ID below.
              </p>
            </div>
          </div>

          <dl className="grid grid-cols-2 gap-x-4 gap-y-4 text-sm">
            <div>
              <dt className="text-xs text-zinc-500">Name</dt>
              <dd className="mt-0.5 font-medium text-zinc-100">
                {confirmedRecord.fullName}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-zinc-500">Student Number</dt>
              <dd className="mt-0.5 font-mono text-zinc-200">
                {confirmedRecord.studentNumber}
              </dd>
            </div>
            <div className="col-span-2">
              <dt className="text-xs text-zinc-500">College Email</dt>
              <dd className="mt-0.5 font-mono text-xs text-zinc-200">
                {confirmedRecord.email}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-zinc-500">Branch &amp; Year</dt>
              <dd className="mt-0.5 text-zinc-200">
                {confirmedRecord.branch} · {confirmedRecord.year}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-zinc-500">Residence</dt>
              <dd className="mt-0.5 text-zinc-200">
                {formatResidence(confirmedRecord.residence)}
              </dd>
            </div>
            <div className="col-span-2">
              <dt className="text-xs text-zinc-500">Registration ID</dt>
              <dd className="mt-0.5 break-all font-mono text-xs font-medium text-sky-200">
                {confirmedRecord.registrationId}
              </dd>
            </div>
          </dl>

          <div className="flex flex-wrap items-center gap-3 border-t border-white/[0.08] pt-5 print:hidden">
            <SpecularButton
              size="md"
              radius={12}
              tint="#ffffff"
              tintOpacity={0.07}
              blur={10}
              textColor="#fafafa"
              lineColor="#bae6fd"
              baseColor="#3f3f46"
              onClick={handleCopyRegistrationId}
              className="flex-1"
            >
              {copiedId ? (
                <>
                  <Check className="h-3.5 w-3.5" />
                  <span>Copied</span>
                </>
              ) : (
                <>
                  <Copy className="h-3.5 w-3.5" />
                  <span>Copy Registration ID</span>
                </>
              )}
            </SpecularButton>

            <button
              type="button"
              onClick={() => window.print()}
              className="inline-flex items-center justify-center gap-1.5 rounded-xl border border-white/10 bg-white/[0.03] px-4 py-3 text-xs font-medium text-zinc-200 transition hover:border-white/25"
            >
              <Printer className="h-3.5 w-3.5" />
              Print
            </button>

            <button
              type="button"
              onClick={handleResetForm}
              className="inline-flex items-center justify-center gap-1.5 rounded-xl border border-white/10 px-3.5 py-3 text-xs text-zinc-400 transition hover:border-white/25 hover:text-white"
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
              className="flex items-start gap-2.5 rounded-xl border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-300"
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
                  className="mb-1.5 block text-xs font-medium text-zinc-300"
                >
                  Full Name
                </label>
                <input
                  id="fullName"
                  name="fullName"
                  type="text"
                  autoComplete="name"
                  placeholder="Enter your name"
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
                  className="mb-1.5 block text-xs font-medium text-zinc-300"
                >
                  Student Number
                </label>
                <input
                  id="studentNumber"
                  name="studentNumber"
                  type="text"
                  inputMode="numeric"
                  maxLength={8}
                  placeholder="e.g. 25154046"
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

              <div>
                <div className="mb-1.5 flex items-center justify-between">
                  <label
                    htmlFor="email"
                    className="text-xs font-medium text-zinc-300"
                  >
                    College Email
                  </label>
                  <span className="text-[11px] text-zinc-500">
                    {isEmailVerified ? "Verified" : "Auto-filled"}
                  </span>
                </div>

                <input
                  id="email"
                  name="email"
                  type="email"
                  readOnly
                  value={form.email}
                  placeholder="Generated @akgec.ac.in email"
                  className="w-full cursor-default rounded-xl border border-white/[0.08] bg-black/50 px-4 py-2.5 text-sm text-zinc-300 placeholder:text-zinc-600 focus:outline-none"
                />

                {errors.email && (
                  <p className="mt-1 text-[11px] text-rose-400">
                    {errors.email}
                  </p>
                )}
              </div>

              {otpSent && !isEmailVerified && (
                <div className="animate-step-in space-y-2 rounded-xl border border-white/[0.1] bg-white/[0.02] p-3.5">
                  <div className="flex items-center justify-between">
                    <label
                      htmlFor="otp"
                      className="text-xs font-medium text-zinc-300"
                    >
                      Enter 6-Digit OTP
                    </label>
                    <button
                      type="button"
                      onClick={handleResendOtp}
                      disabled={isSendingOtp || resendCooldown > 0}
                      className="text-[11px] font-medium text-zinc-300 transition hover:text-white disabled:cursor-not-allowed disabled:text-zinc-600"
                    >
                      {resendCooldown > 0
                        ? `Resend in ${resendCooldown}s`
                        : "Resend OTP"}
                    </button>
                  </div>

                  <input
                    id="otp"
                    name="otp"
                    type="text"
                    inputMode="numeric"
                    maxLength={6}
                    placeholder="000000"
                    value={otp}
                    onChange={(e) => {
                      setOtp(e.target.value.replace(/\D/g, "").slice(0, 6));
                      setOtpError(null);
                    }}
                    className={`${getFieldClassName(Boolean(otpError))} font-mono tracking-[0.25em]`}
                  />
                </div>
              )}

              {otpNotice && !otpError && (
                <p className="text-[11px] text-sky-200/90">{otpNotice}</p>
              )}
              {otpError && (
                <p className="text-[11px] text-rose-400">{otpError}</p>
              )}

              <div className="pt-2">
                <SpecularButton
                  type="submit"
                  size="lg"
                  radius={12}
                  tint="#ffffff"
                  tintOpacity={0.07}
                  blur={10}
                  textColor="#fafafa"
                  lineColor="#bae6fd"
                  baseColor="#3f3f46"
                  intensity={1.1}
                  idleIntensity={0.4}
                  shineSize={12}
                  shineFade={36}
                  thickness={1.2}
                  glow={1}
                  disabled={isSendingOtp || isVerifyingOtp}
                  className="w-full"
                >
                  {isSendingOtp ? (
                    <>
                      <Loader2 className="h-4 w-4 animate-spin" />
                      <span>Sending OTP...</span>
                    </>
                  ) : isVerifyingOtp ? (
                    <>
                      <Loader2 className="h-4 w-4 animate-spin" />
                      <span>Verifying OTP...</span>
                    </>
                  ) : !otpSent && !isEmailVerified ? (
                    <>
                      <span>Send Verification OTP</span>
                      <ArrowRight className="h-4 w-4" />
                    </>
                  ) : !isEmailVerified ? (
                    <>
                      <span>Verify OTP &amp; Continue</span>
                      <ArrowRight className="h-4 w-4" />
                    </>
                  ) : (
                    <>
                      <span>Continue to Step 2</span>
                      <ArrowRight className="h-4 w-4" />
                    </>
                  )}
                </SpecularButton>
              </div>
            </div>
          ) : (
            <div key="step-2" className="animate-step-in space-y-4">
              <div>
                <label
                  htmlFor="phone"
                  className="mb-1.5 block text-xs font-medium text-zinc-300"
                >
                  Phone / WhatsApp
                </label>
                <div className="relative">
                  <span className="pointer-events-none absolute top-1/2 left-4 -translate-y-1/2 text-xs text-zinc-500">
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
                    className={`${getFieldClassName(Boolean(errors.phone))} pl-12`}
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
                    className="mb-1.5 block text-xs font-medium text-zinc-300"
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
                    <option value="" className="bg-zinc-950 text-zinc-500">
                      Select Branch
                    </option>
                    {BRANCH_OPTIONS.map((branch) => (
                      <option
                        key={branch}
                        value={branch}
                        className="bg-zinc-950 text-zinc-100"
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
                    className="mb-1.5 block text-xs font-medium text-zinc-300"
                  >
                    Year
                  </label>
                  <input
                    id="year"
                    name="year"
                    type="text"
                    readOnly
                    value={FIXED_ELIGIBLE_YEAR}
                    className="w-full cursor-default rounded-xl border border-white/[0.08] bg-black/50 px-4 py-2.5 text-sm text-zinc-300 focus:outline-none"
                  />
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label
                    htmlFor="gender"
                    className="mb-1.5 block text-xs font-medium text-zinc-300"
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
                    <option value="" className="bg-zinc-950 text-zinc-500">
                      Select Gender
                    </option>
                    {GENDER_OPTIONS.map((gender) => (
                      <option
                        key={gender}
                        value={gender}
                        className="bg-zinc-950 text-zinc-100"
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
                    className="mb-1.5 block text-xs font-medium text-zinc-300"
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
                    <option value="" className="bg-zinc-950 text-zinc-500">
                      Select Residence
                    </option>
                    {RESIDENCE_OPTIONS.map((opt) => (
                      <option
                        key={opt.value}
                        value={opt.value}
                        className="bg-zinc-950 text-zinc-100"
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
                  className="inline-flex items-center justify-center gap-1.5 rounded-xl border border-white/10 bg-white/[0.03] px-4 py-3.5 text-xs font-medium text-zinc-300 transition hover:border-white/25 hover:text-white"
                >
                  <ArrowLeft className="h-3.5 w-3.5" />
                  Back
                </button>

                <SpecularButton
                  type="submit"
                  size="lg"
                  radius={12}
                  tint="#ffffff"
                  tintOpacity={0.07}
                  blur={10}
                  textColor="#fafafa"
                  lineColor="#bae6fd"
                  baseColor="#3f3f46"
                  intensity={1.15}
                  idleIntensity={0.4}
                  shineSize={12}
                  shineFade={36}
                  thickness={1.2}
                  glow={1}
                  disabled={isSubmitting}
                  className="flex-1"
                >
                  {isSubmitting ? (
                    <>
                      <Loader2 className="h-4 w-4 animate-spin" />
                      <span>Submitting...</span>
                    </>
                  ) : (
                    <>
                      <span>Submit Registration</span>
                      <ArrowRight className="h-4 w-4" />
                    </>
                  )}
                </SpecularButton>
              </div>
            </div>
          )}
        </form>
      )}
    </aside>
  );
}
