"use client";

import { useState, type FormEvent } from "react";
import {
  AlertCircle,
  Check,
  CheckCircle2,
  Copy,
  Loader2,
  Printer,
  RotateCcw,
  Trash2,
} from "lucide-react";
import { BRANCH_OPTIONS, EVENT_CONFIG, YEAR_OPTIONS } from "@/config/event";
import { isMockApiEnabled } from "@/lib/api/config";
import {
  clearMockRegistrations,
  submitRegistration,
} from "@/lib/api/registration";
import {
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
  email: "",
  phone: "",
  rollNumber: "",
  branch: "",
  year: "",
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

/** Deterministic 5x5 credential glyph derived from the generated passId */
function PassMatrixGlyph({ seed }: { seed: string }) {
  const cells = Array.from({ length: 25 }, (_, i) => {
    const row = Math.floor(i / 5);
    const col = i % 5;
    // Symmetric matrix pattern for visual polish
    const symCol = col > 2 ? 4 - col : col;
    const charCode = seed.charCodeAt((row * 3 + symCol) % seed.length) || 65;
    return (charCode + row + symCol) % 2 === 0;
  });

  return (
    <div
      aria-hidden="true"
      className="grid h-14 w-14 shrink-0 grid-cols-5 gap-0.5 border border-[#2a3235] bg-[#0e1113] p-1.5"
    >
      {cells.map((filled, idx) => (
        <span
          key={idx}
          className={filled ? "bg-[#8aa39b]" : "bg-[#1e2427]"}
        />
      ))}
    </div>
  );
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
  const [cacheNotice, setCacheNotice] = useState<string | null>(null);

  const mockMode = isMockApiEnabled();
  const hasVisibleErrors =
    Boolean(serverError) || Object.values(errors).some(Boolean);
  const stepState: "FORM" | "ERROR" | "CONFIRMED" = confirmedRecord
    ? "CONFIRMED"
    : hasVisibleErrors
      ? "ERROR"
      : "FORM";

  const updateField = <K extends RegistrationField>(
    field: K,
    value: RegistrationPayload[K]
  ) => {
    const next = { ...form, [field]: value };
    setForm(next);
    setServerError(null);
    setCacheNotice(null);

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
    setCacheNotice(null);

    const validation = validateRegistrationForm(form);
    if (!validation.isValid) {
      setErrors(validation.errors);
      setTouched({
        fullName: true,
        email: true,
        phone: true,
        rollNumber: true,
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
    setCacheNotice(null);
  };

  const handleClearMockCache = () => {
    clearMockRegistrations();
    setCacheNotice("Mock cache cleared. You can re-test any email/roll no.");
  };

  return (
    <aside
      id="register"
      aria-labelledby="register-card-title"
      className="industrial-panel lg:sticky lg:top-20"
    >
      {/* Card Header with 3-state Stepper */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#22282b] bg-[#101416] px-5 py-3.5">
        <h2
          id="register-card-title"
          className="font-mono text-sm font-semibold tracking-wide text-[#edf1ef]"
        >
          <span className="text-[#8aa39b]">03 /</span> Register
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
                  PASS PROVISIONED
                </p>
                <p className="mt-1 text-xs leading-relaxed text-[#9aa5a2]">
                  Delegate slot locked for{" "}
                  <span className="text-[#edf1ef]">
                    {confirmedRecord.fullName}
                  </span>
                  . Keep your token below for atrium check-in.
                </p>
              </div>
            </div>

            {/* Credential Ticket */}
            <div className="border border-[#2a3235] bg-[#101416] p-4">
              <div className="flex items-start justify-between gap-4">
                <div className="min-w-0">
                  <p className="font-mono text-[10px] tracking-[0.18em] text-[#66726f]">
                    {EVENT_CONFIG.eventCode} {"//"} DELEGATE_PASS
                  </p>
                  <p className="mt-1 truncate text-base font-bold text-[#edf1ef]">
                    {confirmedRecord.fullName}
                  </p>
                  <p className="mt-0.5 font-mono text-xs text-[#8aa39b]">
                    {confirmedRecord.rollNumber}
                  </p>
                </div>

                <PassMatrixGlyph seed={confirmedRecord.passId} />
              </div>

              <div className="my-3.5 border-t border-dashed border-[#2a3235]" />

              <dl className="grid grid-cols-2 gap-3 font-mono text-xs">
                <div>
                  <dt className="text-[10px] text-[#66726f]">BRANCH / SEC</dt>
                  <dd className="mt-0.5 text-[#edf1ef]">
                    {confirmedRecord.branch} • {confirmedRecord.section}
                  </dd>
                </div>
                <div>
                  <dt className="text-[10px] text-[#66726f]">YEAR</dt>
                  <dd className="mt-0.5 text-[#edf1ef]">
                    {confirmedRecord.year}
                  </dd>
                </div>
                <div>
                  <dt className="text-[10px] text-[#66726f]">PARTICIPATION</dt>
                  <dd className="mt-0.5 text-[#edf1ef]">
                    {confirmedRecord.teamName || "SOLO_DELEGATE"}
                  </dd>
                </div>
                <div>
                  <dt className="text-[10px] text-[#66726f]">PASS_ID</dt>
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
                    COPIED_ID
                  </>
                ) : (
                  <>
                    <Copy className="h-3.5 w-3.5 text-[#8aa39b]" />
                    COPY PASS ID
                  </>
                )}
              </button>
              <button
                type="button"
                onClick={() => window.print()}
                className="flex items-center justify-center gap-1.5 border border-[#2a3235] bg-[#101416] px-3 py-2.5 font-mono text-[11px] font-medium text-[#edf1ef] transition hover:border-[#8aa39b]"
              >
                <Printer className="h-3.5 w-3.5 text-[#8aa39b]" />
                PRINT PASS
              </button>
            </div>

            <button
              type="button"
              onClick={handleResetForm}
              className="flex w-full items-center justify-center gap-2 border border-[#2a3235] bg-[#171c1f] px-4 py-2.5 font-mono text-[11px] tracking-wider text-[#9aa5a2] transition hover:border-[#8aa39b] hover:text-[#edf1ef] print:hidden"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              REGISTER ANOTHER DELEGATE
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

            {/* Email + Phone */}
            <div className="grid gap-3.5 sm:grid-cols-2">
              <div>
                <label
                  htmlFor="email"
                  className="mb-1.5 block font-mono text-[10px] tracking-[0.16em] text-[#9aa5a2]"
                >
                  EMAIL *
                </label>
                <input
                  id="email"
                  name="email"
                  type="email"
                  autoComplete="email"
                  placeholder="aarav@akgec.ac.in"
                  value={form.email}
                  onChange={(e) => updateField("email", e.target.value)}
                  onBlur={() => handleBlur("email")}
                  className={getFieldClassName(Boolean(errors.email))}
                />
                {errors.email && (
                  <p className="mt-1 text-[11px] text-[#e08b82]">
                    {errors.email}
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

            {/* University Roll Number */}
            <div>
              <label
                htmlFor="rollNumber"
                className="mb-1.5 block font-mono text-[10px] tracking-[0.16em] text-[#9aa5a2]"
              >
                UNIVERSITY ROLL NUMBER *
              </label>
              <input
                id="rollNumber"
                name="rollNumber"
                type="text"
                placeholder="2300270100042"
                value={form.rollNumber}
                onChange={(e) => updateField("rollNumber", e.target.value)}
                onBlur={() => handleBlur("rollNumber")}
                className={`${getFieldClassName(Boolean(errors.rollNumber))} font-mono`}
              />
              {errors.rollNumber && (
                <p className="mt-1 text-[11px] text-[#e08b82]">
                  {errors.rollNumber}
                </p>
              )}
            </div>

            {/* Branch + Year + Section */}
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
                  YEAR *
                </label>
                <select
                  id="year"
                  name="year"
                  value={form.year}
                  onChange={(e) =>
                    updateField(
                      "year",
                      e.target.value as RegistrationPayload["year"]
                    )
                  }
                  onBlur={() => handleBlur("year")}
                  className={getFieldClassName(Boolean(errors.year))}
                >
                  <option value="" className="bg-[#101416] text-[#66726f]">
                    Select
                  </option>
                  {YEAR_OPTIONS.map((yr) => (
                    <option
                      key={yr}
                      value={yr}
                      className="bg-[#101416] text-[#edf1ef]"
                    >
                      {yr}
                    </option>
                  ))}
                </select>
                {errors.year && (
                  <p className="mt-1 text-[11px] text-[#e08b82]">
                    {errors.year}
                  </p>
                )}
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
                placeholder="k8s-breakers (leave blank for solo)"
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
                  PROVISIONING PASS...
                </>
              ) : (
                "SUBMIT REGISTRATION"
              )}
            </button>

            <div className="flex flex-wrap items-center justify-between gap-2 pt-0.5">
              <p className="text-[11px] text-[#66726f]">
                Confirmation will be sent to your email.
              </p>

              {mockMode && (
                <button
                  type="button"
                  onClick={handleClearMockCache}
                  className="inline-flex items-center gap-1 font-mono text-[10px] text-[#66726f] transition hover:text-[#edf1ef]"
                >
                  <Trash2 className="h-3 w-3" />
                  RESET MOCK CACHE
                </button>
              )}
            </div>

            {cacheNotice && (
              <p className="font-mono text-[10px] text-[#8aa39b]">
                {cacheNotice}
              </p>
            )}
          </form>
        )}
      </div>
    </aside>
  );
}
