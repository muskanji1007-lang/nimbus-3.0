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
} from "@/config/event";
import {
  generateCollegeEmail,
  submitRegistration,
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
} from "@/types/registration";

const INITIAL_FORM: RegistrationPayload = {
  fullName: "",
  studentNumber: "",
  email: "",
  phone: "",
  branch: "",
  year: FIXED_ELIGIBLE_YEAR,
  section: "",
  teamName: "",
  motivation: "",
};

const STEP_1_FIELDS: RegistrationField[] = [
  "fullName",
  "studentNumber",
  "email",
  "phone",
];

function getFieldClassName(hasError: boolean): string {
  return `w-full rounded-lg border bg-[#0c111b] px-3.5 py-2.5 text-sm text-[#f3f6fa] placeholder:text-[#58657a] transition duration-150 focus:outline-none focus:ring-1 ${
    hasError
      ? "border-rose-500/70 focus:border-rose-400 focus:ring-rose-500/30"
      : "border-white/10 hover:border-white/20 focus:border-[#2eb8ff] focus:ring-[#2eb8ff]/30"
  }`;
}

export function RegisterCard() {
  const [step, setStep] = useState<1 | 2>(1);
  const [form, setForm] = useState<RegistrationPayload>(INITIAL_FORM);
  const [errors, setErrors] = useState<FieldErrors>({});
  const [touched, setTouched] = useState<
    Partial<Record<RegistrationField, boolean>>
  >({});
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [serverError, setServerError] = useState<string | null>(null);
  const [confirmedRecord, setConfirmedRecord] =
    useState<RegistrationRecord | null>(null);
  const [copiedId, setCopiedId] = useState(false);

  // Sync generated @akgec.ac.in email from backend API when in live mode
  useEffect(() => {
    let active = true;

    if (
      form.fullName.trim().length >= 2 &&
      /^\d{7,8}$/.test(form.studentNumber)
    ) {
      generateCollegeEmail(form.fullName, form.studentNumber).then((email) => {
        if (active && email) {
          setForm((prev) => (prev.email === email ? prev : { ...prev, email }));
        }
      });
    }

    return () => {
      active = false;
    };
  }, [form.fullName, form.studentNumber]);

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

  const handleNextStep = () => {
    setServerError(null);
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
        section: true,
        teamName: true,
        motivation: true,
      });

      const hasStep1Err = STEP_1_FIELDS.some((f) => validation.errors[f]);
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
        if (STEP_1_FIELDS.some((f) => result.fieldErrors?.[f])) {
          setStep(1);
        }
      }
      return;
    }

    setConfirmedRecord(result.data);
  };

  const handleCopyPassId = async () => {
    if (!confirmedRecord) return;
    try {
      await navigator.clipboard.writeText(confirmedRecord.passId);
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
            {confirmedRecord ? "Registration Confirmed" : "Participant Details"}
          </h2>
        </div>

        <span className="rounded-md border border-white/10 bg-[#0c111b] px-2.5 py-1 text-[11px] font-medium text-[#8e9bb0]">
          {confirmedRecord ? "Confirmed" : `0${step} / 02`}
        </span>
      </div>

      {confirmedRecord ? (
        <div className="animate-step-in space-y-6">
          <div className="flex items-start gap-3 border-b border-white/[0.08] pb-5">
            <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-[#2eb8ff]" />
            <div>
              <p className="text-sm font-medium text-[#f3f6fa]">
                Your seat for {EVENT_CONFIG.eventName} is reserved.
              </p>
              <p className="mt-1 text-xs text-[#8e9bb0]">
                Keep your Pass ID for check-in at {EVENT_CONFIG.specs[1].value}.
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
              <dt className="text-xs text-[#58657a]">Branch &amp; Section</dt>
              <dd className="mt-0.5 text-[#f3f6fa]">
                {confirmedRecord.branch} · {confirmedRecord.section} (
                {confirmedRecord.year})
              </dd>
            </div>
            <div>
              <dt className="text-xs text-[#58657a]">Pass ID</dt>
              <dd className="mt-0.5 font-mono font-semibold text-[#2eb8ff]">
                {confirmedRecord.passId}
              </dd>
            </div>
          </dl>

          <div className="flex flex-wrap items-center gap-2.5 border-t border-white/[0.08] pt-5 print:hidden">
            <button
              type="button"
              onClick={handleCopyPassId}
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
                  Copy Pass ID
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

              <div>
                <label
                  htmlFor="email"
                  className="mb-1.5 block text-xs font-medium text-[#8e9bb0]"
                >
                  College Email (Auto-filled)
                </label>
                <input
                  id="email"
                  name="email"
                  type="email"
                  readOnly
                  value={form.email}
                  placeholder="College Email (Auto-filled)"
                  className="w-full cursor-default rounded-lg border border-white/10 bg-[#070a11] px-3.5 py-2.5 text-sm text-[#7dd3fc] placeholder:text-[#58657a] focus:outline-none"
                />
                {errors.email && (
                  <p className="mt-1 text-[11px] text-rose-400">
                    {errors.email}
                  </p>
                )}
              </div>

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

              <button
                type="button"
                onClick={handleNextStep}
                className="mt-2 flex w-full items-center justify-center gap-2 rounded-lg bg-[#2eb8ff] px-4 py-3 text-sm font-bold text-[#03101c] transition hover:bg-[#56c7ff]"
              >
                Continue to Step 2
                <ArrowRight className="h-4 w-4" />
              </button>
            </div>
          ) : (
            <div key="step-2" className="animate-step-in space-y-4">
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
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
                      Select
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

                <div className="col-span-2 sm:col-span-1">
                  <label
                    htmlFor="section"
                    className="mb-1.5 block text-xs font-medium text-[#8e9bb0]"
                  >
                    Section
                  </label>
                  <input
                    id="section"
                    name="section"
                    type="text"
                    placeholder="CS-2"
                    value={form.section}
                    onChange={(e) => updateField("section", e.target.value)}
                    onBlur={() => handleBlur("section")}
                    className={getFieldClassName(Boolean(errors.section))}
                  />
                  {errors.section && (
                    <p className="mt-1 text-[11px] text-rose-400">
                      {errors.section}
                    </p>
                  )}
                </div>
              </div>

              <div>
                <label
                  htmlFor="teamName"
                  className="mb-1.5 block text-xs font-medium text-[#8e9bb0]"
                >
                  Team Name (Optional)
                </label>
                <input
                  id="teamName"
                  name="teamName"
                  type="text"
                  placeholder="Optional"
                  value={form.teamName || ""}
                  onChange={(e) => updateField("teamName", e.target.value)}
                  onBlur={() => handleBlur("teamName")}
                  className={getFieldClassName(Boolean(errors.teamName))}
                />
                {errors.teamName && (
                  <p className="mt-1 text-[11px] text-rose-400">
                    {errors.teamName}
                  </p>
                )}
              </div>

              <div>
                <div className="mb-1.5 flex items-center justify-between">
                  <label
                    htmlFor="motivation"
                    className="text-xs font-medium text-[#8e9bb0]"
                  >
                    Why do you want to join?
                  </label>
                  <span className="text-[11px] text-[#58657a]">
                    {form.motivation.length}/400
                  </span>
                </div>
                <textarea
                  id="motivation"
                  name="motivation"
                  rows={3}
                  maxLength={400}
                  placeholder="Share briefly what excites you about Nimbus 3.0..."
                  value={form.motivation}
                  onChange={(e) => updateField("motivation", e.target.value)}
                  onBlur={() => handleBlur("motivation")}
                  className={`${getFieldClassName(Boolean(errors.motivation))} resize-none`}
                />
                {errors.motivation && (
                  <p className="mt-1 text-[11px] text-rose-400">
                    {errors.motivation}
                  </p>
                )}
              </div>

              <div className="flex items-center gap-3 pt-1">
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
                  className="flex flex-1 items-center justify-center gap-2 rounded-lg bg-[#2eb8ff] px-4 py-3 text-sm font-bold text-[#03101c] transition hover:bg-[#56c7ff] disabled:cursor-not-allowed disabled:opacity-60"
                >
                  {isSubmitting ? (
                    <>
                      <Loader2 className="h-4 w-4 animate-spin" />
                      Submitting...
                    </>
                  ) : (
                    <>
                      Submit Registration
                      <ArrowRight className="h-4 w-4" />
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
