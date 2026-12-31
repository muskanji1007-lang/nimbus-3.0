"use client";

import { useEffect, useState } from "react";
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  Loader2,
  Mail,
  ShieldCheck,
} from "lucide-react";
import SpecularButton from "@/components/SpecularButton";
import {
  getRecoveryRegistrationStatus,
  issueRegistrationAccess,
  requestAccessOtp,
  resendAccessOtp,
  verifyAccessOtp,
} from "@/lib/api/registration";

interface RegistrationRecoveryPanelProps {
  initialEmail: string;
  onResumePayment: (
    registrationId: string,
    status: string,
    verifiedEmail: string
  ) => void;
  onBackToForm: () => void;
}

type RecoveryOutcome =
  | { kind: "none" }
  | { kind: "confirmed"; registrationId: string }
  | { kind: "cancelled"; registrationId: string }
  | { kind: "not_found" };

export function RegistrationRecoveryPanel({
  initialEmail,
  onResumePayment,
  onBackToForm,
}: RegistrationRecoveryPanelProps) {
  const [email, setEmail] = useState(initialEmail.trim().toLowerCase());
  const [verifiedEmail, setVerifiedEmail] = useState("");
  const [sessionId, setSessionId] = useState("");
  const [otp, setOtp] = useState("");
  const [otpSent, setOtpSent] = useState(false);
  const [accessGranted, setAccessGranted] = useState(false);
  const [cooldown, setCooldown] = useState(0);
  const [isSending, setIsSending] = useState(false);
  const [isVerifying, setIsVerifying] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [outcome, setOutcome] = useState<RecoveryOutcome>({ kind: "none" });

  useEffect(() => {
    if (cooldown <= 0) return;
    const timer = window.setInterval(() => {
      setCooldown((prev) => (prev > 1 ? prev - 1 : 0));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [cooldown]);

  const handleSendOtp = async () => {
    if (accessGranted) return;
    const normalized = email.trim().toLowerCase();
    if (!normalized || !normalized.endsWith("@akgec.ac.in")) {
      setError("Enter your valid @akgec.ac.in college email address.");
      return;
    }

    setError(null);
    setNotice(null);
    setOutcome({ kind: "none" });
    setIsSending(true);

    const result =
      otpSent && sessionId
        ? await resendAccessOtp(sessionId)
        : await requestAccessOtp(normalized);

    setIsSending(false);

    if (!result.success) {
      setError(result.message);
      return;
    }

    setEmail(normalized);
    setSessionId(result.verificationSessionId);
    setOtpSent(true);
    setCooldown(60);
    setOtp("");
    setNotice(result.detail);
  };

  const resolveStatusWithGrant = async (resolvedEmail: string) => {
    const statusResult = await getRecoveryRegistrationStatus();

    if (!statusResult.success) {
      if (statusResult.statusCode === 401) {
        // Decoy token, expired grant, or no matching registration for this email.
        setAccessGranted(false);
        setVerifiedEmail("");
        setOtpSent(false);
        setSessionId("");
        setOtp("");
        setOutcome({ kind: "not_found" });
        return;
      }
      // Keep accessGranted=true so retries call /status/ directly without
      // attempting to re-verify or re-consume the already-used OTP session.
      setError(statusResult.message);
      return;
    }

    if (statusResult.status === "awaiting_payment") {
      onResumePayment(
        statusResult.registrationId,
        statusResult.status,
        resolvedEmail
      );
      return;
    }

    if (statusResult.status === "confirmed") {
      setOutcome({
        kind: "confirmed",
        registrationId: statusResult.registrationId,
      });
      return;
    }

    if (statusResult.status === "cancelled") {
      setOutcome({
        kind: "cancelled",
        registrationId: statusResult.registrationId,
      });
      return;
    }

    setError(
      `Your existing registration is currently in status "${statusResult.status}". Please contact support for assistance.`
    );
  };

  const handleVerifyAndContinue = async () => {
    if (accessGranted) {
      setError(null);
      setNotice(null);
      setIsVerifying(true);
      await resolveStatusWithGrant(verifiedEmail || email.trim().toLowerCase());
      setIsVerifying(false);
      return;
    }

    const trimmedOtp = otp.trim();
    if (!/^[0-9]{6}$/.test(trimmedOtp)) {
      setError("Enter the 6-digit recovery code sent to your email.");
      return;
    }
    if (!sessionId) {
      setError("Request a recovery code first.");
      return;
    }

    const normalizedEmail = email.trim().toLowerCase();
    setError(null);
    setNotice(null);
    setIsVerifying(true);

    const verifyResult = await verifyAccessOtp(sessionId, trimmedOtp);
    if (!verifyResult.success || !verifyResult.verified) {
      setIsVerifying(false);
      setError(
        verifyResult.success
          ? "Verification code could not be verified."
          : verifyResult.message
      );
      return;
    }

    // Exchanges verified recovery OTP for an HttpOnly cookie (token never enters JS).
    const grantResult = await issueRegistrationAccess(sessionId);
    if (!grantResult.success) {
      setIsVerifying(false);
      setError(grantResult.message);
      return;
    }

    setAccessGranted(true);
    setVerifiedEmail(normalizedEmail);
    await resolveStatusWithGrant(normalizedEmail);
    setIsVerifying(false);
  };

  if (outcome.kind === "confirmed") {
    return (
      <div className="animate-step-in space-y-5">
        <div className="flex items-start gap-3 rounded-xl border border-emerald-500/20 bg-emerald-500/10 p-4">
          <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-emerald-400" />
          <div className="space-y-1">
            <p className="text-sm font-semibold text-zinc-100">
              Already Registered &amp; Confirmed
            </p>
            <p className="text-xs leading-relaxed text-zinc-300">
              Your registration is already complete and payment has been
              verified. No additional payment is needed.
            </p>
            <p className="pt-1 break-all font-mono text-[11px] text-sky-200">
              Registration ID: {outcome.registrationId}
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={onBackToForm}
          className="inline-flex cursor-pointer items-center gap-2 text-xs font-medium text-zinc-400 transition-colors hover:text-white"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to registration form
        </button>
      </div>
    );
  }

  if (outcome.kind === "cancelled") {
    return (
      <div className="animate-step-in space-y-5">
        <div className="flex items-start gap-3 rounded-xl border border-amber-500/20 bg-amber-500/10 p-4">
          <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-amber-300" />
          <div className="space-y-1">
            <p className="text-sm font-semibold text-zinc-100">
              Registration Cancelled
            </p>
            <p className="text-xs leading-relaxed text-zinc-300">
              The existing registration for this email is cancelled and cannot
              proceed to payment. Please contact the organizers for help.
            </p>
            <p className="pt-1 break-all font-mono text-[11px] text-zinc-300">
              Registration ID: {outcome.registrationId}
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={onBackToForm}
          className="inline-flex cursor-pointer items-center gap-2 text-xs font-medium text-zinc-400 transition-colors hover:text-white"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to registration form
        </button>
      </div>
    );
  }

  return (
    <div className="animate-step-in space-y-5">
      <div className="space-y-1.5 border-b border-white/[0.08] pb-4">
        <h2 className="font-display text-base font-semibold text-zinc-100">
          Continue Existing Registration
        </h2>
        <p className="text-xs leading-relaxed text-zinc-400">
          Verify your <span className="text-zinc-200">@akgec.ac.in</span> email
          to check your registration status and resume payment if it is still
          pending.
        </p>
      </div>

      {outcome.kind === "not_found" && (
        <div
          role="alert"
          className="flex items-start gap-2.5 rounded-xl border border-amber-500/25 bg-black/90 p-3 text-xs text-amber-200"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
          <span>
            No existing registration was found for this email address. Please
            verify your student number or contact support if you believe this is
            a mistake.
          </span>
        </div>
      )}

      {error && (
        <div
          role="alert"
          className="flex items-start gap-2.5 rounded-xl border border-white/[0.12] bg-black/90 p-3 text-xs text-rose-300"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {notice && !error && (
        <p className="rounded-xl border border-sky-400/15 bg-sky-400/[0.05] px-3 py-2 text-xs text-sky-200/90">
          {notice}
        </p>
      )}

      <div className="space-y-3">
        <div>
          <label
            htmlFor="recoveryEmail"
            className="mb-1.5 block text-xs font-medium text-zinc-300"
          >
            College Email
          </label>
          <div className="enhanced-input-shell group">
            <Mail className="ml-3.5 h-4 w-4 shrink-0 text-zinc-500 transition-colors group-focus-within:text-sky-200" />
            <input
              id="recoveryEmail"
              type="email"
              value={email}
              disabled={otpSent || accessGranted}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="student@akgec.ac.in"
              className="w-full bg-transparent px-3 py-2.5 font-mono text-sm text-zinc-100 placeholder:text-zinc-500 focus:outline-none disabled:opacity-60"
            />
          </div>
        </div>

        {!accessGranted && (
          <button
            type="button"
            onClick={handleSendOtp}
            disabled={isSending || (otpSent && cooldown > 0)}
            className="inline-flex w-full cursor-pointer items-center justify-center gap-2 rounded-xl border border-white/15 bg-white/[0.04] px-4 py-2.5 text-xs font-medium text-zinc-100 transition hover:border-white/25 hover:bg-white/[0.08] disabled:cursor-not-allowed disabled:opacity-50"
          >
            {isSending ? (
              <>
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                <span>Sending code...</span>
              </>
            ) : otpSent ? (
              cooldown > 0 ? (
                <span>Resend recovery code in {cooldown}s</span>
              ) : (
                <span>Resend recovery code</span>
              )
            ) : (
              <span>Send recovery verification code</span>
            )}
          </button>
        )}
      </div>

      {(otpSent || accessGranted) && (
        <div className="space-y-3 border-t border-white/[0.08] pt-4">
          {!accessGranted ? (
            <div>
              <label
                htmlFor="recoveryOtp"
                className="mb-1.5 block text-xs font-medium text-zinc-300"
              >
                6-Digit Recovery Code
              </label>
              <div className="enhanced-input-shell group">
                <ShieldCheck className="ml-3.5 h-4 w-4 shrink-0 text-zinc-500 transition-colors group-focus-within:text-sky-200" />
                <input
                  id="recoveryOtp"
                  type="text"
                  inputMode="numeric"
                  maxLength={6}
                  autoComplete="one-time-code"
                  placeholder="Enter 6-digit OTP"
                  value={otp}
                  onChange={(e) =>
                    setOtp(e.target.value.replace(/\D/g, "").slice(0, 6))
                  }
                  className="w-full bg-transparent px-3 py-2.5 font-mono text-sm tracking-[0.2em] text-zinc-100 placeholder:tracking-normal placeholder:text-zinc-500 focus:outline-none"
                />
              </div>
            </div>
          ) : (
            <p className="rounded-xl border border-emerald-400/20 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-200">
              Email verified. Retry checking your registration status below.
            </p>
          )}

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
            disabled={isVerifying}
            onClick={handleVerifyAndContinue}
            className="w-full"
          >
            {isVerifying ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" />
                <span>Checking registration...</span>
              </>
            ) : accessGranted ? (
              <>
                <span>Retry status check</span>
                <ArrowRight className="h-4 w-4" />
              </>
            ) : (
              <>
                <span>Verify &amp; Continue</span>
                <ArrowRight className="h-4 w-4" />
              </>
            )}
          </SpecularButton>
        </div>
      )}

      <button
        type="button"
        onClick={onBackToForm}
        className="inline-flex cursor-pointer items-center gap-2 text-xs font-medium text-zinc-400 transition-colors hover:text-white"
      >
        <ArrowLeft className="h-3.5 w-3.5" />
        Back to registration form
      </button>
    </div>
  );
}
