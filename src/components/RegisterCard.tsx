"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import {
  AlertCircle,
  ArrowRight,
  Check,
  CheckCircle2,
  ChevronDown,
  Copy,
  CreditCard,
  GraduationCap,
  Hash,
  Layers,
  Loader2,
  Lock,
  Mail,
  Phone,
  Printer,
  RotateCcw,
  ShieldCheck,
  User,
  UserCheck,
} from "lucide-react";
import { PaymentView } from "@/components/PaymentView";
import { RegistrationRecoveryPanel } from "@/components/RegistrationRecoveryPanel";
import SpecularButton from "@/components/SpecularButton";
import { SuccessView } from "@/components/SuccessView";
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
  buildResumedRegistrationRecord,
  savePendingRegistration,
} from "@/lib/storage/registrationSession";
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
  section: "",
  year: FIXED_ELIGIBLE_YEAR,
  gender: "",
  residence: "",
  verificationSessionId: "",
};

function getShellClass(hasError: boolean): string {
  return `enhanced-input-shell group ${
    hasError ? "enhanced-input-shell--error" : ""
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

interface RegisterCardProps {
  isEmbed?: boolean;
}

export function RegisterCard({ isEmbed = false }: RegisterCardProps) {
  const router = useRouter();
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
  const [canOfferRecovery, setCanOfferRecovery] = useState(false);
  const [showRecoveryPanel, setShowRecoveryPanel] = useState(false);
  const [confirmedRecord, setConfirmedRecord] =
    useState<RegistrationRecord | null>(null);
  const [resumedPaymentRecord, setResumedPaymentRecord] =
    useState<RegistrationRecord | null>(null);
  const [embedStage, setEmbedStage] = useState<"form" | "payment" | "success">(
    "form"
  );
  const [paidTransactionId, setPaidTransactionId] = useState("");
  const [copiedId, setCopiedId] = useState(false);
  const [branchMenuOpen, setBranchMenuOpen] = useState(false);
  const branchDropdownRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!branchMenuOpen) return;
    const handlePointerDown = (event: PointerEvent) => {
      if (
        branchDropdownRef.current &&
        !branchDropdownRef.current.contains(event.target as Node)
      ) {
        setBranchMenuOpen(false);
      }
    };
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setBranchMenuOpen(false);
    };
    window.addEventListener("pointerdown", handlePointerDown);
    window.addEventListener("keydown", handleKeyDown);
    return () => {
      window.removeEventListener("pointerdown", handlePointerDown);
      window.removeEventListener("keydown", handleKeyDown);
    };
  }, [branchMenuOpen]);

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

  const handleSubmit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setServerError(null);
    setCanOfferRecovery(false);
    setOtpError(null);

    const validation = validateRegistrationForm(form);
    if (!validation.isValid) {
      setErrors(validation.errors);
      setTouched({
        fullName: true,
        studentNumber: true,
        email: true,
        phone: true,
        branch: true,
        section: true,
        year: true,
        gender: true,
        residence: true,
        verificationSessionId: true,
      });

      if (validation.errors.verificationSessionId) {
        setOtpError(validation.errors.verificationSessionId);
      }
      return;
    }

    if (!isEmailVerified) {
      setOtpError("Verify your @akgec.ac.in email with OTP before submitting.");
      return;
    }

    setIsSubmitting(true);
    const result = await submitRegistration(form);
    setIsSubmitting(false);

    if (!result.success) {
      setServerError(result.message);
      if (
        result.code === "CONFLICT" &&
        /already exists|already registered/i.test(result.message)
      ) {
        setCanOfferRecovery(true);
      }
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
      }
      return;
    }

    savePendingRegistration(result.data);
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
    setCanOfferRecovery(false);
    setShowRecoveryPanel(false);
    setConfirmedRecord(null);
    setResumedPaymentRecord(null);
    setEmbedStage("form");
    setPaidTransactionId("");
  };

  const handleResumePendingPayment = (
    registrationId: string,
    status: string,
    verifiedEmail: string
  ) => {
    const resumedRecord = buildResumedRegistrationRecord(
      form,
      registrationId,
      status,
      verifiedEmail
    );
    savePendingRegistration(resumedRecord);
    setResumedPaymentRecord(resumedRecord);
    setCanOfferRecovery(false);
    setServerError(null);
    if (isEmbed) {
      setShowRecoveryPanel(true);
      setEmbedStage("payment");
      return;
    }
    setShowRecoveryPanel(false);
    router.push("/register/payment");
  };

  const handleProceedToPayment = () => {
    if (!confirmedRecord) return;
    setResumedPaymentRecord(null);
    savePendingRegistration(confirmedRecord);
    if (isEmbed) {
      setEmbedStage("payment");
      return;
    }
    router.push("/register/payment");
  };

  if (isEmbed && embedStage === "payment") {
    const isResumed = resumedPaymentRecord !== null;
    return (
      <PaymentView
        record={resumedPaymentRecord ?? confirmedRecord}
        isEmbed
        onBack={() => {
          setEmbedStage("form");
          if (isResumed) {
            setResumedPaymentRecord(null);
            setShowRecoveryPanel(true);
          }
        }}
        onPaymentConfirmed={(txId) => {
          setPaidTransactionId(txId);
          setEmbedStage("success");
        }}
      />
    );
  }

  if (isEmbed && embedStage === "success") {
    return (
      <SuccessView
        record={resumedPaymentRecord ?? confirmedRecord}
        transactionId={paidTransactionId}
        isEmbed
        onBack={() => setEmbedStage("payment")}
        onReset={handleResetForm}
      />
    );
  }

  const academicDone =
    Boolean(form.branch) &&
    Boolean(form.section.trim()) &&
    Boolean(form.gender) &&
    Boolean(form.residence);
  const currentStep = confirmedRecord ? 3 : isEmailVerified ? 2 : 1;
  const steps = [
    {
      num: "01",
      label: "Identity & OTP",
      done: isEmailVerified || Boolean(confirmedRecord),
      active: currentStep === 1,
    },
    {
      num: "02",
      label: "Academic Details",
      done: Boolean(confirmedRecord) || (isEmailVerified && academicDone),
      active: currentStep === 2,
    },
    {
      num: "03",
      label: "Confirmed",
      done: Boolean(confirmedRecord),
      active: currentStep === 3,
    },
  ] as const;

  return (
    <aside
      id="register"
      aria-labelledby="register-card-title"
      onMouseMove={(e) => {
        const rect = e.currentTarget.getBoundingClientRect();
        e.currentTarget.style.setProperty(
          "--mx",
          `${e.clientX - rect.left}px`
        );
        e.currentTarget.style.setProperty(
          "--my",
          `${e.clientY - rect.top}px`
        );
      }}
      className="glass-surface glass-surface-hover cursor-spotlight animate-fade-up-delay-1 rounded-2xl p-6 sm:p-8"
    >
      {/* 3-Step Animated Progress Indicator */}
      <div className="mb-6 flex items-center justify-between gap-2">
        {steps.map((step, index) => (
          <div
            key={step.num}
            className="flex min-w-0 flex-1 items-center gap-2 last:flex-none"
          >
            <div className="flex flex-col items-center gap-1.5 text-center">
              <span
                className={`flex h-7 w-7 items-center justify-center rounded-full border font-mono text-[11px] font-semibold transition-all duration-300 ${
                  step.done
                    ? "border-emerald-400/60 bg-emerald-500/15 text-emerald-300"
                    : step.active
                      ? "animate-step-pulse border-sky-200/70 bg-white/[0.1] text-white"
                      : "border-white/[0.12] bg-white/[0.02] text-zinc-500"
                }`}
              >
                {step.done && !step.active ? (
                  <Check className="h-3.5 w-3.5" />
                ) : (
                  step.num
                )}
              </span>
              <span
                className={`whitespace-nowrap text-[10px] font-medium tracking-wide transition-colors ${
                  step.active || step.done ? "text-zinc-200" : "text-zinc-500"
                }`}
              >
                {step.label}
              </span>
            </div>

            {index < steps.length - 1 && (
              <div className="mb-5 h-px flex-1 bg-white/[0.1]">
                <div
                  className={`h-full transition-all duration-500 ${
                    step.done ? "w-full bg-emerald-400/60" : "w-0 bg-sky-200/50"
                  }`}
                />
              </div>
            )}
          </div>
        ))}
      </div>

      {/* Header */}
      <div className="mb-6 flex items-baseline justify-between gap-4 border-b border-white/[0.08] pb-4">
        <div>
          <h2
            id="register-card-title"
            className="font-display text-lg font-semibold text-zinc-100"
          >
            {confirmedRecord ? "Registration Confirmed" : "Participant Details"}
          </h2>
          {!confirmedRecord && (
            <p className="mt-1 text-xs text-zinc-400">
              Enter your identity details and verify your AKGEC email with OTP.
            </p>
          )}
        </div>
        <span className="shrink-0 font-mono text-xs text-zinc-400">
          {confirmedRecord
            ? "Complete"
            : isEmailVerified
              ? "02 / 03"
              : "01 / 03"}
        </span>
      </div>

      {confirmedRecord ? (
        <div className="animate-step-in space-y-6">
          <div className="flex items-start gap-3 border-b border-white/[0.08] pb-5">
            <UserCheck className="mt-0.5 h-5 w-5 shrink-0 text-emerald-400" />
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
                # {confirmedRecord.studentNumber}
              </dd>
            </div>
            <div className="col-span-2">
              <dt className="text-xs text-zinc-500">College Email</dt>
              <dd className="mt-0.5 font-mono text-xs text-zinc-200">
                {confirmedRecord.email}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-zinc-500">Phone Number</dt>
              <dd className="mt-0.5 font-mono text-zinc-200">
                +91 {confirmedRecord.phone}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-zinc-500">Branch &amp; Section</dt>
              <dd className="mt-0.5 text-zinc-200">
                {confirmedRecord.branch} · {confirmedRecord.section} (
                {confirmedRecord.year})
              </dd>
            </div>
            <div>
              <dt className="text-xs text-zinc-500">Gender</dt>
              <dd className="mt-0.5 text-zinc-200">
                {confirmedRecord.gender}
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

          <div className="space-y-3 border-t border-white/[0.08] pt-5 print:hidden">
            <div className="flex flex-wrap items-center gap-3">
              <button
                type="button"
                onClick={handleCopyRegistrationId}
                className="inline-flex flex-1 cursor-pointer items-center justify-center gap-1.5 rounded-xl border border-white/10 bg-white/[0.03] px-4 py-2.5 text-xs font-medium text-zinc-200 transition hover:border-white/25 hover:text-white"
              >
                {copiedId ? (
                  <>
                    <Check className="h-3.5 w-3.5 text-emerald-400" />
                    <span>Copied</span>
                  </>
                ) : (
                  <>
                    <Copy className="h-3.5 w-3.5" />
                    <span>Copy Registration ID</span>
                  </>
                )}
              </button>

              <button
                type="button"
                onClick={() => window.print()}
                className="inline-flex cursor-pointer items-center justify-center gap-1.5 rounded-xl border border-white/10 bg-white/[0.03] px-4 py-2.5 text-xs font-medium text-zinc-200 transition hover:border-white/25 hover:text-white"
              >
                <Printer className="h-3.5 w-3.5" />
                Print
              </button>

              <button
                type="button"
                onClick={handleResetForm}
                title="Register another participant"
                className="inline-flex cursor-pointer items-center justify-center gap-1 rounded-xl border border-white/10 px-3 py-2.5 text-xs text-zinc-400 transition hover:border-white/25 hover:text-white"
              >
                <RotateCcw className="h-3.5 w-3.5" />
                New
              </button>
            </div>

            <SpecularButton
              type="button"
              size="lg"
              radius={12}
              tint="#ffffff"
              tintOpacity={0.08}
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
              autoAnimate
              speed={0.32}
              onClick={handleProceedToPayment}
              className="w-full"
            >
              <CreditCard className="h-4 w-4" />
              <span>Click here to Pay</span>
              <ArrowRight className="h-4 w-4" />
            </SpecularButton>
          </div>
        </div>
      ) : showRecoveryPanel ? (
        <RegistrationRecoveryPanel
          initialEmail={form.email}
          onResumePayment={handleResumePendingPayment}
          onBackToForm={() => setShowRecoveryPanel(false)}
        />
      ) : (
        <form onSubmit={handleSubmit} noValidate className="space-y-5">
          {serverError && (
            <div
              role="alert"
              className="animate-step-in space-y-2.5 rounded-xl border border-white/[0.12] bg-black/90 p-3 text-xs text-rose-300 backdrop-blur-xl"
            >
              <div className="flex items-start gap-2.5">
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
                <span>{serverError}</span>
              </div>
              {canOfferRecovery && (
                <button
                  type="button"
                  onClick={() => setShowRecoveryPanel(true)}
                  className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-sky-400/30 bg-sky-400/10 px-3 py-1.5 text-xs font-medium text-sky-200 transition hover:bg-sky-400/20"
                >
                  <span>Already registered? Verify email to resume payment</span>
                  <ArrowRight className="h-3.5 w-3.5" />
                </button>
              )}
            </div>
          )}

          {/* Group 1: Identity & Email Verification */}
          <div className="animate-fade-up space-y-4">
            {/* Full Name */}
            <div>
              <label
                htmlFor="fullName"
                className="mb-1.5 block text-xs font-medium text-zinc-300"
              >
                Full Name
              </label>
              <div className={getShellClass(Boolean(errors.fullName))}>
                <User className="ml-3.5 h-4 w-4 shrink-0 text-zinc-500 transition-colors duration-200 group-focus-within:text-sky-200" />
                <input
                  id="fullName"
                  name="fullName"
                  type="text"
                  autoComplete="name"
                  placeholder="Enter your full name"
                  value={form.fullName}
                  onChange={(e) => updateField("fullName", e.target.value)}
                  onBlur={() => handleBlur("fullName")}
                  className="w-full bg-transparent px-3 py-2.5 text-sm text-zinc-100 placeholder:text-zinc-500 focus:outline-none"
                />
              </div>
              {errors.fullName && (
                <p className="mt-1 text-[11px] text-rose-400">
                  {errors.fullName}
                </p>
              )}
            </div>

            {/* Student Number + Phone Number */}
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label
                  htmlFor="studentNumber"
                  className="mb-1.5 block text-xs font-medium text-zinc-300"
                >
                  Student Number
                </label>
                <div className={getShellClass(Boolean(errors.studentNumber))}>
                  <Hash className="ml-3.5 h-4 w-4 shrink-0 text-zinc-500 transition-colors duration-200 group-focus-within:text-sky-200" />
                  <input
                    id="studentNumber"
                    name="studentNumber"
                    type="text"
                    inputMode="numeric"
                    maxLength={8}
                    placeholder="e.g. 25154046"
                    value={form.studentNumber}
                    onChange={(e) =>
                      updateField("studentNumber", e.target.value)
                    }
                    onBlur={() => handleBlur("studentNumber")}
                    className="w-full bg-transparent px-3 py-2.5 font-mono text-sm text-zinc-100 placeholder:font-sans placeholder:text-zinc-500 focus:outline-none"
                  />
                </div>
                {errors.studentNumber && (
                  <p className="mt-1 text-[11px] text-rose-400">
                    {errors.studentNumber}
                  </p>
                )}
              </div>

              <div>
                <label
                  htmlFor="phone"
                  className="mb-1.5 block text-xs font-medium text-zinc-300"
                >
                  Phone Number
                </label>
                <div className={getShellClass(Boolean(errors.phone))}>
                  <Phone className="ml-3.5 h-4 w-4 shrink-0 text-zinc-500 transition-colors duration-200 group-focus-within:text-sky-200" />
                  <span className="pl-2.5 text-xs text-zinc-500">+91</span>
                  <input
                    id="phone"
                    name="phone"
                    type="tel"
                    autoComplete="tel"
                    placeholder="98765 43210"
                    value={form.phone}
                    onChange={(e) => updateField("phone", e.target.value)}
                    onBlur={() => handleBlur("phone")}
                    className="w-full bg-transparent px-2.5 py-2.5 text-sm text-zinc-100 placeholder:text-zinc-500 focus:outline-none"
                  />
                </div>
                {errors.phone && (
                  <p className="mt-1 text-[11px] text-rose-400">
                    {errors.phone}
                  </p>
                )}
              </div>
            </div>

            {/* Auto-generated College Email + Send OTP */}
            <div>
              <div className="mb-1.5 flex items-center justify-between">
                <label
                  htmlFor="email"
                  className="text-xs font-medium text-zinc-300"
                >
                  College Email
                </label>
                <span className="inline-flex items-center gap-1 text-[11px] text-zinc-500">
                  {isEmailVerified ? (
                    <>
                      <CheckCircle2 className="h-3.5 w-3.5 text-sky-200" />
                      <span className="text-sky-200">Verified</span>
                    </>
                  ) : (
                    <>
                      <Lock className="h-3 w-3 text-zinc-500" />
                      <span>Auto-generated (@akgec.ac.in)</span>
                    </>
                  )}
                </span>
              </div>

              <div className="flex flex-col gap-2.5 sm:flex-row">
                <div className="flex flex-1 items-center rounded-xl border border-white/[0.08] bg-black/50 transition-colors">
                  <Mail className="ml-3.5 h-4 w-4 shrink-0 text-zinc-500" />
                  <input
                    id="email"
                    name="email"
                    type="email"
                    readOnly
                    value={form.email}
                    placeholder="Generated @akgec.ac.in email"
                    className="w-full cursor-default bg-transparent px-3 py-2.5 text-sm text-zinc-200 placeholder:text-zinc-600 focus:outline-none"
                  />
                </div>

                {!isEmailVerified && (
                  <SpecularButton
                    type="button"
                    size="sm"
                    radius={12}
                    tint="#ffffff"
                    tintOpacity={0.07}
                    blur={10}
                    textColor="#f4f4f5"
                    lineColor="#bae6fd"
                    baseColor="#3f3f46"
                    intensity={1.05}
                    idleIntensity={0.35}
                    disabled={isSendingOtp || !form.email}
                    onClick={handleSendOtp}
                    className="shrink-0"
                  >
                    {isSendingOtp ? (
                      <>
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                        <span>Sending...</span>
                      </>
                    ) : otpSent ? (
                      "Resend OTP"
                    ) : (
                      "Send OTP"
                    )}
                  </SpecularButton>
                )}
              </div>

              {errors.email && (
                <p className="mt-1 text-[11px] text-rose-400">{errors.email}</p>
              )}
            </div>

            {/* Smooth Animated OTP Verification Box */}
            {otpSent && !isEmailVerified && (
              <div className="animate-step-in space-y-2.5 rounded-xl border border-white/[0.12] bg-black/90 p-3.5 backdrop-blur-xl">
                <div className="flex items-center justify-between">
                  <label
                    htmlFor="otp"
                    className="inline-flex items-center gap-1.5 text-xs font-medium text-zinc-200"
                  >
                    <ShieldCheck className="h-3.5 w-3.5 text-sky-200" />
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
                      : "Resend code"}
                  </button>
                </div>

                <div className="flex gap-2">
                  <div
                    className={`${getShellClass(Boolean(otpError))} flex-1 bg-black/50`}
                  >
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
                      className="w-full bg-transparent px-3.5 py-2 font-mono text-sm tracking-[0.25em] text-zinc-100 placeholder:text-zinc-600 focus:outline-none"
                    />
                  </div>
                  <button
                    type="button"
                    onClick={handleVerifyOtp}
                    disabled={isVerifyingOtp || otp.length !== 6}
                    className="inline-flex shrink-0 items-center justify-center rounded-xl border border-white/15 bg-white/10 px-4 py-2 text-xs font-semibold text-white transition hover:border-sky-200/40 hover:bg-white/15 disabled:cursor-not-allowed disabled:opacity-45"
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
              <p className="text-[11px] text-sky-200/90">{otpNotice}</p>
            )}
            {otpError && <p className="text-[11px] text-rose-400">{otpError}</p>}
          </div>

          {/* Group 2: Academic & Campus Details */}
          <div className="animate-fade-up-delay-1 relative z-20 space-y-4 border-t border-white/[0.08] pt-5">
            {/* Branch + Section + Year */}
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-[1.4fr_1fr_0.9fr]">
              <div
                ref={branchDropdownRef}
                className="relative col-span-2 sm:col-span-1"
              >
                <label
                  htmlFor="branch"
                  className="mb-1.5 block text-xs font-medium text-zinc-300"
                >
                  Branch
                </label>
                <div className={getShellClass(Boolean(errors.branch))}>
                  <GraduationCap
                    className={`ml-3 h-4 w-4 shrink-0 transition-colors duration-200 ${
                      branchMenuOpen
                        ? "text-sky-200"
                        : "text-zinc-500 group-focus-within:text-sky-200"
                    }`}
                  />
                  <button
                    id="branch"
                    type="button"
                    aria-haspopup="listbox"
                    aria-expanded={branchMenuOpen}
                    onClick={() => setBranchMenuOpen((prev) => !prev)}
                    className="flex w-full min-w-0 cursor-pointer items-center justify-between bg-transparent py-2.5 pr-3 pl-2.5 text-left text-sm focus:outline-none"
                  >
                    <span
                      className={`truncate ${
                        form.branch ? "text-zinc-100" : "text-zinc-500"
                      }`}
                    >
                      {form.branch || "Select Branch"}
                    </span>
                    <ChevronDown
                      className={`ml-2 h-4 w-4 shrink-0 transition-transform duration-200 ${
                        branchMenuOpen
                          ? "rotate-180 text-sky-200"
                          : "text-zinc-500"
                      }`}
                    />
                  </button>
                </div>
                {branchMenuOpen && (
                  <div
                    role="listbox"
                    aria-label="Branch"
                    className="animate-step-in absolute right-0 left-0 top-[calc(100%+6px)] z-30 max-h-56 overflow-y-auto rounded-xl border border-white/[0.12] bg-black/90 p-1.5 shadow-[0_18px_40px_-12px_rgba(0,0,0,0.92)] backdrop-blur-xl"
                  >
                    {BRANCH_OPTIONS.map((branch) => {
                      const selected = form.branch === branch;
                      return (
                        <button
                          key={branch}
                          type="button"
                          role="option"
                          aria-selected={selected}
                          onClick={() => {
                            setTouched((prev) => ({ ...prev, branch: true }));
                            updateField("branch", branch);
                            setBranchMenuOpen(false);
                          }}
                          className={`flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-left text-xs font-medium transition-colors duration-150 ${
                            selected
                              ? "bg-white/[0.11] text-white"
                              : "text-zinc-300 hover:bg-white/[0.06] hover:text-white"
                          }`}
                        >
                          <span className="truncate">{branch}</span>
                          {selected && (
                            <Check className="h-3.5 w-3.5 shrink-0 text-sky-200" />
                          )}
                        </button>
                      );
                    })}
                  </div>
                )}
                {errors.branch && (
                  <p className="mt-1 text-[11px] text-rose-400">
                    {errors.branch}
                  </p>
                )}
              </div>

              <div>
                <label
                  htmlFor="section"
                  className="mb-1.5 block text-xs font-medium text-zinc-300"
                >
                  Section
                </label>
                <div className={getShellClass(Boolean(errors.section))}>
                  <Layers className="ml-3 h-4 w-4 shrink-0 text-zinc-500 transition-colors duration-200 group-focus-within:text-sky-200" />
                  <input
                    id="section"
                    name="section"
                    type="text"
                    placeholder="e.g. CS-2"
                    value={form.section}
                    onChange={(e) => updateField("section", e.target.value)}
                    onBlur={() => handleBlur("section")}
                    className="w-full min-w-0 bg-transparent px-2.5 py-2.5 text-sm text-zinc-100 placeholder:text-zinc-500 focus:outline-none"
                  />
                </div>
                {errors.section && (
                  <p className="mt-1 text-[11px] text-rose-400">
                    {errors.section}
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
                <div className="flex items-center rounded-xl border border-dashed border-white/[0.14] bg-black/50">
                  <Lock className="ml-3 h-3.5 w-3.5 shrink-0 text-zinc-500" />
                  <input
                    id="year"
                    name="year"
                    type="text"
                    readOnly
                    value={FIXED_ELIGIBLE_YEAR}
                    className="w-full cursor-default bg-transparent px-2.5 py-2.5 text-sm text-zinc-300 focus:outline-none"
                  />
                </div>
              </div>
            </div>

            {/* Gender + Residence Tactile Pill Selectors */}
            <div className="grid gap-3 sm:grid-cols-[1.15fr_1fr]">
              <div>
                <span className="mb-2 block text-xs font-medium text-zinc-300">
                  Gender
                </span>
                <div
                  role="radiogroup"
                  aria-label="Gender"
                  className="grid grid-cols-3 gap-2"
                >
                  {GENDER_OPTIONS.map((genderOption) => {
                    const selected = form.gender === genderOption;
                    return (
                      <button
                        key={genderOption}
                        type="button"
                        role="radio"
                        aria-checked={selected}
                        onClick={() => {
                          setTouched((prev) => ({ ...prev, gender: true }));
                          updateField("gender", genderOption);
                        }}
                        className={`whitespace-nowrap rounded-xl border px-2 py-2.5 text-xs font-medium transition-all duration-200 active:scale-[0.97] ${
                          selected
                            ? "border-sky-200/50 bg-white/[0.11] text-white shadow-[0_0_20px_-8px_rgba(186,230,253,0.45)]"
                            : "border-white/[0.1] bg-white/[0.025] text-zinc-400 hover:border-white/25 hover:text-zinc-200"
                        }`}
                      >
                        {genderOption}
                      </button>
                    );
                  })}
                </div>
                {errors.gender && (
                  <p className="mt-1 text-[11px] text-rose-400">
                    {errors.gender}
                  </p>
                )}
              </div>

              <div>
                <span className="mb-2 block text-xs font-medium text-zinc-300">
                  Residence
                </span>
                <div
                  role="radiogroup"
                  aria-label="Residence"
                  className="grid grid-cols-2 gap-2"
                >
                  {RESIDENCE_OPTIONS.map((opt) => {
                    const selected = form.residence === opt.value;
                    return (
                      <button
                        key={opt.value}
                        type="button"
                        role="radio"
                        aria-checked={selected}
                        onClick={() => {
                          setTouched((prev) => ({ ...prev, residence: true }));
                          updateField("residence", opt.value);
                        }}
                        className={`whitespace-nowrap rounded-xl border px-2.5 py-2.5 text-xs font-medium transition-all duration-200 active:scale-[0.97] ${
                          selected
                            ? "border-sky-200/50 bg-white/[0.11] text-white shadow-[0_0_20px_-8px_rgba(186,230,253,0.45)]"
                            : "border-white/[0.1] bg-white/[0.025] text-zinc-400 hover:border-white/25 hover:text-zinc-200"
                        }`}
                      >
                        {opt.label}
                      </button>
                    );
                  })}
                </div>
                {errors.residence && (
                  <p className="mt-1 text-[11px] text-rose-400">
                    {errors.residence}
                  </p>
                )}
              </div>
            </div>
          </div>

          {/* Submit CTA */}
          <div className="animate-fade-up-delay-2 pt-2">
            <SpecularButton
              type="submit"
              size="lg"
              radius={12}
              tint="#ffffff"
              tintOpacity={0.08}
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
              autoAnimate
              speed={0.32}
              disabled={isSubmitting}
              className="w-full"
            >
              {isSubmitting ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  <span>Submitting Registration...</span>
                </>
              ) : (
                <>
                  <span>Submit Registration</span>
                  <ArrowRight className="h-4 w-4" />
                </>
              )}
            </SpecularButton>
          </div>
        </form>
      )}
    </aside>
  );
}
