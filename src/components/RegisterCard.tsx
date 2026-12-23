"use client";

import { useEffect, useState, type FormEvent } from "react";
import Image from "next/image";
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
  return `w-full rounded-xl border bg-[#070d19]/90 px-3.5 py-2.5 text-sm text-[#f1f7ff] placeholder:text-[#5d728f] transition duration-200 focus:outline-none focus:ring-2 ${
    hasError
      ? "border-[#fb7185]/70 focus:border-[#fb7185] focus:ring-[#fb7185]/20"
      : "border-[#38bdf8]/20 hover:border-[#38bdf8]/45 focus:border-[#2eb8ff] focus:ring-[#2eb8ff]/20"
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
      className="nimbus-glass animate-fade-up-delay-1 overflow-hidden rounded-2xl"
    >
      {/* Card Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#38bdf8]/15 bg-[#070d19]/75 px-6 py-4">
        <div>
          <p className="font-mono text-[10px] tracking-[0.2em] text-[#38bdf8]">
            REGISTRATION PORTAL
          </p>
          <h2
            id="register-card-title"
            className="mt-0.5 text-lg font-bold text-[#f1f7ff]"
          >
            {confirmedRecord
              ? "Pass Provisioned"
              : "Participant Registration"}
          </h2>
        </div>

        <span className="rounded-full border border-[#38bdf8]/35 bg-[#0b1b30] px-3 py-1 font-mono text-[11px] font-semibold tracking-wider text-[#7dd3fc]">
          {confirmedRecord ? "CONFIRMED" : `0${step} / 02`}
        </span>
      </div>

      <div className="p-6 sm:p-7">
        {confirmedRecord ? (
          <div className="animate-step-in space-y-5">
            <div className="flex items-start gap-3 rounded-xl border border-[#38bdf8]/35 bg-[#2eb8ff]/10 p-4">
              <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-[#38bdf8]" />
              <div>
                <p className="font-mono text-xs font-semibold tracking-wider text-[#f1f7ff]">
                  Registration Confirmed
                </p>
                <p className="mt-1 text-xs leading-relaxed text-[#94a9c4]">
                  Your slot for{" "}
                  <span className="text-[#f1f7ff]">
                    {EVENT_CONFIG.eventName}
                  </span>{" "}
                  is confirmed for{" "}
                  <span className="text-[#f1f7ff]">
                    {confirmedRecord.fullName}
                  </span>
                  . Keep your Pass ID below for event check-in.
                </p>
              </div>
            </div>

            {/* Delegate Pass Card */}
            <div className="rounded-xl border border-[#38bdf8]/25 bg-[#070d19]/90 p-5">
              <div className="flex items-start justify-between gap-4">
                <div className="min-w-0">
                  <p className="font-mono text-[10px] tracking-[0.18em] text-[#5d728f]">
                    {EVENT_CONFIG.eventName} · {EVENT_CONFIG.shortOrg}
                  </p>
                  <p className="mt-1 truncate text-lg font-bold text-[#f1f7ff]">
                    {confirmedRecord.fullName}
                  </p>
                  <p className="mt-0.5 truncate font-mono text-xs text-[#38bdf8]">
                    {confirmedRecord.email}
                  </p>
                </div>

                <Image
                  src="/ccc-logo.png"
                  alt="CCC AKGEC"
                  width={40}
                  height={40}
                  className="h-10 w-10 shrink-0 object-contain opacity-95"
                />
              </div>

              <div className="my-4 border-t border-dashed border-[#38bdf8]/20" />

              <dl className="grid grid-cols-2 gap-3.5 font-mono text-xs">
                <div>
                  <dt className="text-[10px] text-[#5d728f]">STUDENT NO.</dt>
                  <dd className="mt-0.5 text-[#f1f7ff]">
                    {confirmedRecord.studentNumber}
                  </dd>
                </div>
                <div>
                  <dt className="text-[10px] text-[#5d728f]">YEAR</dt>
                  <dd className="mt-0.5 text-[#f1f7ff]">
                    {confirmedRecord.year}
                  </dd>
                </div>
                <div>
                  <dt className="text-[10px] text-[#5d728f]">BRANCH &amp; SEC</dt>
                  <dd className="mt-0.5 text-[#f1f7ff]">
                    {confirmedRecord.branch} • {confirmedRecord.section}
                  </dd>
                </div>
                <div>
                  <dt className="text-[10px] text-[#5d728f]">PASS ID</dt>
                  <dd className="mt-0.5 font-bold text-[#38bdf8]">
                    {confirmedRecord.passId}
                  </dd>
                </div>
              </dl>
            </div>

            <div className="grid grid-cols-2 gap-3 print:hidden">
              <button
                type="button"
                onClick={handleCopyPassId}
                className="flex items-center justify-center gap-1.5 rounded-xl border border-[#38bdf8]/25 bg-[#070d19] px-3 py-2.5 font-mono text-[11px] font-medium text-[#f1f7ff] transition hover:border-[#38bdf8]"
              >
                {copiedId ? (
                  <>
                    <Check className="h-3.5 w-3.5 text-[#38bdf8]" />
                    Copied
                  </>
                ) : (
                  <>
                    <Copy className="h-3.5 w-3.5 text-[#38bdf8]" />
                    Copy Pass ID
                  </>
                )}
              </button>
              <button
                type="button"
                onClick={() => window.print()}
                className="flex items-center justify-center gap-1.5 rounded-xl border border-[#38bdf8]/25 bg-[#070d19] px-3 py-2.5 font-mono text-[11px] font-medium text-[#f1f7ff] transition hover:border-[#38bdf8]"
              >
                <Printer className="h-3.5 w-3.5 text-[#38bdf8]" />
                Print Pass
              </button>
            </div>

            <button
              type="button"
              onClick={handleResetForm}
              className="flex w-full items-center justify-center gap-2 rounded-xl border border-[#38bdf8]/20 bg-[#0a1120] px-4 py-2.5 font-mono text-[11px] tracking-wider text-[#94a9c4] transition hover:border-[#38bdf8]/50 hover:text-[#f1f7ff] print:hidden"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              REGISTER ANOTHER
            </button>
          </div>
        ) : (
          <form onSubmit={handleSubmit} noValidate className="space-y-4">
            {serverError && (
              <div
                role="alert"
                className="flex items-start gap-2.5 rounded-xl border border-[#fb7185]/50 bg-[#fb7185]/10 p-3 text-xs text-[#fda4af]"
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
                    className="mb-1.5 block text-xs font-medium text-[#94a9c4]"
                  >
                    Full Name *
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
                    <p className="mt-1 text-[11px] text-[#fda4af]">
                      {errors.fullName}
                    </p>
                  )}
                </div>

                <div>
                  <label
                    htmlFor="studentNumber"
                    className="mb-1.5 block text-xs font-medium text-[#94a9c4]"
                  >
                    Student Number *
                  </label>
                  <input
                    id="studentNumber"
                    name="studentNumber"
                    type="text"
                    inputMode="numeric"
                    maxLength={8}
                    placeholder="Enter Student Number (e.g. 2610042)"
                    value={form.studentNumber}
                    onChange={(e) =>
                      updateField("studentNumber", e.target.value)
                    }
                    onBlur={() => handleBlur("studentNumber")}
                    className={`${getFieldClassName(Boolean(errors.studentNumber))} font-mono`}
                  />
                  {errors.studentNumber && (
                    <p className="mt-1 text-[11px] text-[#fda4af]">
                      {errors.studentNumber}
                    </p>
                  )}
                </div>

                <div>
                  <div className="mb-1.5 flex items-center justify-between">
                    <label
                      htmlFor="email"
                      className="text-xs font-medium text-[#94a9c4]"
                    >
                      College Email (Auto-filled)
                    </label>
                    <span className="font-mono text-[10px] text-[#38bdf8]">
                      @akgec.ac.in
                    </span>
                  </div>
                  <input
                    id="email"
                    name="email"
                    type="email"
                    readOnly
                    value={form.email}
                    placeholder="College Email (Auto-filled)"
                    className="w-full cursor-default rounded-xl border border-[#38bdf8]/20 bg-[#050a14] px-3.5 py-2.5 font-mono text-sm text-[#7dd3fc] placeholder:text-[#5d728f] focus:outline-none"
                  />
                  {errors.email && (
                    <p className="mt-1 text-[11px] text-[#fda4af]">
                      {errors.email}
                    </p>
                  )}
                </div>

                <div>
                  <label
                    htmlFor="phone"
                    className="mb-1.5 block text-xs font-medium text-[#94a9c4]"
                  >
                    Phone / WhatsApp *
                  </label>
                  <div className="relative">
                    <span className="pointer-events-none absolute top-1/2 left-3.5 -translate-y-1/2 font-mono text-xs text-[#5d728f]">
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
                    <p className="mt-1 text-[11px] text-[#fda4af]">
                      {errors.phone}
                    </p>
                  )}
                </div>

                <button
                  type="button"
                  onClick={handleNextStep}
                  className="cta-sheen mt-2 flex w-full items-center justify-center gap-2 rounded-xl bg-[#2eb8ff] px-4 py-3 text-sm font-bold text-[#03101c] shadow-[0_0_24px_rgba(46,184,255,0.32)] transition duration-200 hover:bg-[#5cd0ff]"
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
                      className="mb-1.5 block text-xs font-medium text-[#94a9c4]"
                    >
                      Branch *
                    </label>
                    <select
                      id="branch"
                      name="branch"
                      value={form.branch}
                      onChange={(e) => updateField("branch", e.target.value)}
                      onBlur={() => handleBlur("branch")}
                      className={getFieldClassName(Boolean(errors.branch))}
                    >
                      <option
                        value=""
                        className="bg-[#070d19] text-[#5d728f]"
                      >
                        Select
                      </option>
                      {BRANCH_OPTIONS.map((branch) => (
                        <option
                          key={branch}
                          value={branch}
                          className="bg-[#070d19] text-[#f1f7ff]"
                        >
                          {branch}
                        </option>
                      ))}
                    </select>
                    {errors.branch && (
                      <p className="mt-1 text-[11px] text-[#fda4af]">
                        {errors.branch}
                      </p>
                    )}
                  </div>

                  <div>
                    <label
                      htmlFor="year"
                      className="mb-1.5 block text-xs font-medium text-[#94a9c4]"
                    >
                      Year
                    </label>
                    <input
                      id="year"
                      name="year"
                      type="text"
                      readOnly
                      value={FIXED_ELIGIBLE_YEAR}
                      className="w-full cursor-default rounded-xl border border-[#38bdf8]/20 bg-[#050a14] px-3.5 py-2.5 text-sm font-medium text-[#f1f7ff] focus:outline-none"
                    />
                  </div>

                  <div className="col-span-2 sm:col-span-1">
                    <label
                      htmlFor="section"
                      className="mb-1.5 block text-xs font-medium text-[#94a9c4]"
                    >
                      Section *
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
                      <p className="mt-1 text-[11px] text-[#fda4af]">
                        {errors.section}
                      </p>
                    )}
                  </div>
                </div>

                <div>
                  <label
                    htmlFor="teamName"
                    className="mb-1.5 block text-xs font-medium text-[#94a9c4]"
                  >
                    Team Name (Optional)
                  </label>
                  <input
                    id="teamName"
                    name="teamName"
                    type="text"
                    placeholder="k8s-breakers"
                    value={form.teamName || ""}
                    onChange={(e) => updateField("teamName", e.target.value)}
                    onBlur={() => handleBlur("teamName")}
                    className={getFieldClassName(Boolean(errors.teamName))}
                  />
                  {errors.teamName && (
                    <p className="mt-1 text-[11px] text-[#fda4af]">
                      {errors.teamName}
                    </p>
                  )}
                </div>

                <div>
                  <div className="mb-1.5 flex items-center justify-between">
                    <label
                      htmlFor="motivation"
                      className="text-xs font-medium text-[#94a9c4]"
                    >
                      Why do you want to join? *
                    </label>
                    <span className="font-mono text-[10px] text-[#5d728f]">
                      {form.motivation.length}/400
                    </span>
                  </div>
                  <textarea
                    id="motivation"
                    name="motivation"
                    rows={3}
                    maxLength={400}
                    placeholder="Building self-hosted Kubernetes clusters and automating deployment pipelines..."
                    value={form.motivation}
                    onChange={(e) => updateField("motivation", e.target.value)}
                    onBlur={() => handleBlur("motivation")}
                    className={`${getFieldClassName(Boolean(errors.motivation))} resize-none`}
                  />
                  {errors.motivation && (
                    <p className="mt-1 text-[11px] text-[#fda4af]">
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
                    className="inline-flex items-center justify-center gap-1.5 rounded-xl border border-[#38bdf8]/25 bg-[#070d19] px-4 py-3 text-xs font-semibold text-[#94a9c4] transition hover:border-[#38bdf8]/60 hover:text-[#f1f7ff]"
                  >
                    <ArrowLeft className="h-3.5 w-3.5" />
                    Back
                  </button>

                  <button
                    type="submit"
                    disabled={isSubmitting}
                    className="cta-sheen flex flex-1 items-center justify-center gap-2 rounded-xl bg-[#2eb8ff] px-4 py-3 text-sm font-bold text-[#03101c] shadow-[0_0_24px_rgba(46,184,255,0.35)] transition duration-200 hover:bg-[#5cd0ff] disabled:cursor-not-allowed disabled:opacity-60"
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

            {/* 2-segment progress bar matching Figma design */}
            <div
              aria-hidden="true"
              className="flex items-center justify-center gap-2 pt-2"
            >
              <span
                className={`h-1 rounded-full transition-all duration-300 ${
                  step === 1 ? "w-7 bg-[#2eb8ff]" : "w-3.5 bg-[#1e3a5f]"
                }`}
              />
              <span
                className={`h-1 rounded-full transition-all duration-300 ${
                  step === 2 ? "w-7 bg-[#2eb8ff]" : "w-3.5 bg-[#1e3a5f]"
                }`}
              />
            </div>
          </form>
        )}
      </div>
    </aside>
  );
}
