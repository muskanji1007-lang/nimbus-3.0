"use client";

import { useEffect, useState, type FormEvent } from "react";
import Image from "next/image";
import {
  AlertCircle,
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

function getFieldClassName(hasError: boolean): string {
  return `w-full border bg-[#101416] px-3 py-2.5 text-sm text-[#edf1ef] placeholder:text-[#525d5a] transition focus:outline-none ${
    hasError
      ? "border-[#a85a52] focus:border-[#e08b82]"
      : "border-[#2a3235] hover:border-[#3d484c] focus:border-[#8aa39b]"
  }`;
}

export function RegisterCard() {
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

  const hasVisibleErrors =
    Boolean(serverError) || Object.values(errors).some(Boolean);
  const stepState: "FORM" | "ERROR" | "CONFIRMED" = confirmedRecord
    ? "CONFIRMED"
    : hasVisibleErrors
      ? "ERROR"
      : "FORM";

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

  const handleSubmit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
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
  };

  return (
    <aside
      id="register"
      aria-labelledby="register-card-title"
      className="industrial-panel lg:sticky lg:top-20"
    >
      {/* Card Header */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#22282b] bg-[#101416] px-5 py-3.5">
        <h2
          id="register-card-title"
          className="font-mono text-sm font-semibold tracking-wide text-[#edf1ef]"
        >
          Register
        </h2>

        <div
          aria-label="Registration status"
          className="flex items-center border border-[#2a3235] bg-[#0e1113] font-mono text-[10px] tracking-[0.15em]"
        >
          <span
            className={`px-2 py-1 ${
              stepState === "FORM"
                ? "bg-[#1f2629] text-[#edf1ef]"
                : "text-[#66726f]"
            }`}
          >
            FORM
          </span>
          <span
            className={`border-x border-[#2a3235] px-2 py-1 ${
              stepState === "ERROR"
                ? "bg-[#a85a52]/25 text-[#e08b82]"
                : "text-[#66726f]"
            }`}
          >
            ERROR
          </span>
          <span
            className={`px-2 py-1 ${
              stepState === "CONFIRMED"
                ? "bg-[#8aa39b]/20 text-[#8aa39b]"
                : "text-[#66726f]"
            }`}
          >
            CONFIRMED
          </span>
        </div>
      </div>

      <div className="p-5 sm:p-6">
        {confirmedRecord ? (
          <div className="space-y-5">
            <div className="flex items-start gap-3 border border-[#8aa39b]/45 bg-[#8aa39b]/10 p-3.5">
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-[#8aa39b]" />
              <div>
                <p className="font-mono text-xs font-semibold tracking-wider text-[#edf1ef]">
                  Registration Confirmed
                </p>
                <p className="mt-1 text-xs leading-relaxed text-[#9aa5a2]">
                  Your slot for{" "}
                  <span className="text-[#edf1ef]">
                    {EVENT_CONFIG.eventName}
                  </span>{" "}
                  is recorded under{" "}
                  <span className="text-[#edf1ef]">
                    {confirmedRecord.fullName}
                  </span>
                  . Keep your Pass ID below for event check-in.
                </p>
              </div>
            </div>

            {/* Delegate Pass Summary */}
            <div className="border border-[#2a3235] bg-[#101416] p-4">
              <div className="flex items-start justify-between gap-4">
                <div className="min-w-0">
                  <p className="font-mono text-[10px] tracking-[0.18em] text-[#66726f]">
                    {EVENT_CONFIG.eventName} · {EVENT_CONFIG.shortOrg}
                  </p>
                  <p className="mt-1 truncate text-base font-bold text-[#edf1ef]">
                    {confirmedRecord.fullName}
                  </p>
                  <p className="mt-0.5 truncate font-mono text-xs text-[#8aa39b]">
                    {confirmedRecord.email}
                  </p>
                </div>

                <Image
                  src="/ccc-logo.png"
                  alt="CCC AKGEC"
                  width={40}
                  height={40}
                  className="h-10 w-10 shrink-0 object-contain opacity-90"
                />
              </div>

              <div className="my-3.5 border-t border-dashed border-[#2a3235]" />

              <dl className="grid grid-cols-2 gap-3 font-mono text-xs">
                <div>
                  <dt className="text-[10px] text-[#66726f]">STUDENT NO.</dt>
                  <dd className="mt-0.5 text-[#edf1ef]">
                    {confirmedRecord.studentNumber}
                  </dd>
                </div>
                <div>
                  <dt className="text-[10px] text-[#66726f]">YEAR</dt>
                  <dd className="mt-0.5 text-[#edf1ef]">
                    {confirmedRecord.year}
                  </dd>
                </div>
                <div>
                  <dt className="text-[10px] text-[#66726f]">BRANCH &amp; SEC</dt>
                  <dd className="mt-0.5 text-[#edf1ef]">
                    {confirmedRecord.branch} • {confirmedRecord.section}
                  </dd>
                </div>
                <div>
                  <dt className="text-[10px] text-[#66726f]">PASS ID</dt>
                  <dd className="mt-0.5 font-bold text-[#8aa39b]">
                    {confirmedRecord.passId}
                  </dd>
                </div>
              </dl>
            </div>

            <div className="grid grid-cols-2 gap-2.5 print:hidden">
              <button
                type="button"
                onClick={handleCopyPassId}
                className="flex items-center justify-center gap-1.5 border border-[#2a3235] bg-[#101416] px-3 py-2.5 font-mono text-[11px] font-medium text-[#edf1ef] transition hover:border-[#8aa39b]"
              >
                {copiedId ? (
                  <>
                    <Check className="h-3.5 w-3.5 text-[#8aa39b]" />
                    Copied
                  </>
                ) : (
                  <>
                    <Copy className="h-3.5 w-3.5 text-[#8aa39b]" />
                    Copy Pass ID
                  </>
                )}
              </button>
              <button
                type="button"
                onClick={() => window.print()}
                className="flex items-center justify-center gap-1.5 border border-[#2a3235] bg-[#101416] px-3 py-2.5 font-mono text-[11px] font-medium text-[#edf1ef] transition hover:border-[#8aa39b]"
              >
                <Printer className="h-3.5 w-3.5 text-[#8aa39b]" />
                Print Pass
              </button>
            </div>

            <button
              type="button"
              onClick={handleResetForm}
              className="flex w-full items-center justify-center gap-2 border border-[#2a3235] bg-[#171c1f] px-4 py-2.5 font-mono text-[11px] tracking-wider text-[#9aa5a2] transition hover:border-[#8aa39b] hover:text-[#edf1ef] print:hidden"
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
                className="flex items-start gap-2.5 border border-[#a85a52] bg-[#a85a52]/15 p-3 text-xs text-[#e08b82]"
              >
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
                <span>{serverError}</span>
              </div>
            )}

            {/* Full Name */}
            <div>
              <label
                htmlFor="fullName"
                className="mb-1.5 block font-mono text-[10px] tracking-[0.16em] text-[#9aa5a2]"
              >
                FULL NAME *
              </label>
              <input
                id="fullName"
                name="fullName"
                type="text"
                autoComplete="name"
                placeholder="Aarav Sharma"
                value={form.fullName}
                onChange={(e) => updateField("fullName", e.target.value)}
                onBlur={() => handleBlur("fullName")}
                className={getFieldClassName(Boolean(errors.fullName))}
              />
              {errors.fullName && (
                <p className="mt-1 text-[11px] text-[#e08b82]">
                  {errors.fullName}
                </p>
              )}
            </div>

            {/* Student Number + Phone */}
            <div className="grid gap-3.5 sm:grid-cols-2">
              <div>
                <label
                  htmlFor="studentNumber"
                  className="mb-1.5 block font-mono text-[10px] tracking-[0.16em] text-[#9aa5a2]"
                >
                  STUDENT NUMBER *
                </label>
                <input
                  id="studentNumber"
                  name="studentNumber"
                  type="text"
                  inputMode="numeric"
                  maxLength={8}
                  placeholder="2610042"
                  value={form.studentNumber}
                  onChange={(e) => updateField("studentNumber", e.target.value)}
                  onBlur={() => handleBlur("studentNumber")}
                  className={`${getFieldClassName(Boolean(errors.studentNumber))} font-mono`}
                />
                {errors.studentNumber && (
                  <p className="mt-1 text-[11px] text-[#e08b82]">
                    {errors.studentNumber}
                  </p>
                )}
              </div>

              <div>
                <label
                  htmlFor="phone"
                  className="mb-1.5 block font-mono text-[10px] tracking-[0.16em] text-[#9aa5a2]"
                >
                  PHONE / WHATSAPP *
                </label>
                <div className="relative">
                  <span className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 font-mono text-xs text-[#66726f]">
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
                  <p className="mt-1 text-[11px] text-[#e08b82]">
                    {errors.phone}
                  </p>
                )}
              </div>
            </div>

            {/* Auto-Generated AKGEC College Email */}
            <div>
              <div className="mb-1.5 flex items-center justify-between">
                <label
                  htmlFor="email"
                  className="font-mono text-[10px] tracking-[0.16em] text-[#9aa5a2]"
                >
                  AKGEC COLLEGE EMAIL
                </label>
                <span className="font-mono text-[10px] text-[#8aa39b]">
                  AUTO-GENERATED
                </span>
              </div>
              <input
                id="email"
                name="email"
                type="email"
                readOnly
                value={form.email}
                placeholder="firstname + studentno@akgec.ac.in"
                className="w-full cursor-default border border-[#2a3235] bg-[#0c0f11] px-3 py-2.5 font-mono text-sm text-[#8aa39b] placeholder:text-[#525d5a] focus:outline-none"
              />
              {errors.email && (
                <p className="mt-1 text-[11px] text-[#e08b82]">
                  {errors.email}
                </p>
              )}
            </div>

            {/* Branch + Year (Fixed 1st Year) + Section */}
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
              <div>
                <label
                  htmlFor="branch"
                  className="mb-1.5 block font-mono text-[10px] tracking-[0.16em] text-[#9aa5a2]"
                >
                  BRANCH *
                </label>
                <select
                  id="branch"
                  name="branch"
                  value={form.branch}
                  onChange={(e) => updateField("branch", e.target.value)}
                  onBlur={() => handleBlur("branch")}
                  className={getFieldClassName(Boolean(errors.branch))}
                >
                  <option value="" className="bg-[#101416] text-[#66726f]">
                    Select
                  </option>
                  {BRANCH_OPTIONS.map((branch) => (
                    <option
                      key={branch}
                      value={branch}
                      className="bg-[#101416] text-[#edf1ef]"
                    >
                      {branch}
                    </option>
                  ))}
                </select>
                {errors.branch && (
                  <p className="mt-1 text-[11px] text-[#e08b82]">
                    {errors.branch}
                  </p>
                )}
              </div>

              <div>
                <label
                  htmlFor="year"
                  className="mb-1.5 block font-mono text-[10px] tracking-[0.16em] text-[#9aa5a2]"
                >
                  YEAR
                </label>
                <input
                  id="year"
                  name="year"
                  type="text"
                  readOnly
                  value={FIXED_ELIGIBLE_YEAR}
                  className="w-full cursor-default border border-[#2a3235] bg-[#0c0f11] px-3 py-2.5 text-sm font-medium text-[#edf1ef] focus:outline-none"
                />
              </div>

              <div className="col-span-2 sm:col-span-1">
                <label
                  htmlFor="section"
                  className="mb-1.5 block font-mono text-[10px] tracking-[0.16em] text-[#9aa5a2]"
                >
                  SECTION *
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
                  <p className="mt-1 text-[11px] text-[#e08b82]">
                    {errors.section}
                  </p>
                )}
              </div>
            </div>

            {/* Team Name (Optional) */}
            <div>
              <label
                htmlFor="teamName"
                className="mb-1.5 block font-mono text-[10px] tracking-[0.16em] text-[#9aa5a2]"
              >
                TEAM NAME (OPTIONAL)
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
                <p className="mt-1 text-[11px] text-[#e08b82]">
                  {errors.teamName}
                </p>
              )}
            </div>

            {/* Why do you want to join? */}
            <div>
              <div className="mb-1.5 flex items-center justify-between">
                <label
                  htmlFor="motivation"
                  className="font-mono text-[10px] tracking-[0.16em] text-[#9aa5a2]"
                >
                  WHY DO YOU WANT TO JOIN? *
                </label>
                <span className="font-mono text-[10px] text-[#66726f]">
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
                <p className="mt-1 text-[11px] text-[#e08b82]">
                  {errors.motivation}
                </p>
              )}
            </div>

            {/* Submit Button */}
            <button
              type="submit"
              disabled={isSubmitting}
              className="flex w-full items-center justify-center gap-2 bg-[#8aa39b] px-4 py-3 font-mono text-xs font-bold tracking-[0.18em] text-[#0d1112] transition hover:bg-[#9db5ad] disabled:cursor-not-allowed disabled:opacity-60"
            >
              {isSubmitting ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  SUBMITTING...
                </>
              ) : (
                "SUBMIT REGISTRATION"
              )}
            </button>

            <p className="pt-0.5 text-[11px] text-[#66726f]">
              Confirmation will be sent to your @akgec.ac.in email.
            </p>
          </form>
        )}
      </div>
    </aside>
  );
}
