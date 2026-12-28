"use client";

import { useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  Loader2,
  ReceiptText,
  ShieldCheck,
} from "lucide-react";
import SpecularButton from "@/components/SpecularButton";
import { EVENT_CONFIG } from "@/config/event";
import {
  readPendingRegistration,
  saveCompletedPayment,
} from "@/lib/storage/registrationSession";
import type { RegistrationRecord } from "@/types/registration";

interface PaymentViewProps {
  record?: RegistrationRecord | null;
  isEmbed?: boolean;
  onBack?: () => void;
  onPaymentConfirmed?: (transactionId: string) => void;
}

/** Stylized vector QR placeholder framed with animated scan highlight. */
function UpiQrPreview() {
  return (
    <div className="relative mx-auto flex h-44 w-44 items-center justify-center overflow-hidden rounded-2xl bg-zinc-100 p-4 shadow-[0_0_32px_-12px_rgba(186,230,253,0.45)]">
      <div
        aria-hidden="true"
        className="animate-qr-scan pointer-events-none absolute inset-x-2 top-0 h-0.5 rounded-full bg-gradient-to-r from-transparent via-sky-500 to-transparent shadow-[0_0_10px_2px_rgba(56,189,248,0.65)]"
      />
      <svg
        viewBox="0 0 120 120"
        className="h-full w-full text-zinc-900"
        role="img"
        aria-label="UPI QR Code"
      >
        <rect x="6" y="6" width="32" height="32" rx="4" fill="none" stroke="currentColor" strokeWidth="6" />
        <rect x="15" y="15" width="14" height="14" rx="2" fill="currentColor" />
        <rect x="82" y="6" width="32" height="32" rx="4" fill="none" stroke="currentColor" strokeWidth="6" />
        <rect x="91" y="15" width="14" height="14" rx="2" fill="currentColor" />
        <rect x="6" y="82" width="32" height="32" rx="4" fill="none" stroke="currentColor" strokeWidth="6" />
        <rect x="15" y="91" width="14" height="14" rx="2" fill="currentColor" />
        <rect x="48" y="8" width="8" height="8" rx="1.5" fill="currentColor" />
        <rect x="64" y="8" width="8" height="8" rx="1.5" fill="currentColor" />
        <rect x="48" y="24" width="16" height="8" rx="1.5" fill="currentColor" />
        <rect x="10" y="48" width="8" height="16" rx="1.5" fill="currentColor" />
        <rect x="26" y="56" width="12" height="8" rx="1.5" fill="currentColor" />
        <rect x="48" y="48" width="24" height="24" rx="4" fill="currentColor" />
        <rect x="54" y="54" width="12" height="12" rx="2" fill="#f4f4f5" />
        <rect x="82" y="48" width="12" height="8" rx="1.5" fill="currentColor" />
        <rect x="102" y="48" width="10" height="18" rx="1.5" fill="currentColor" />
        <rect x="82" y="64" width="12" height="10" rx="1.5" fill="currentColor" />
        <rect x="48" y="82" width="8" height="12" rx="1.5" fill="currentColor" />
        <rect x="64" y="82" width="18" height="8" rx="1.5" fill="currentColor" />
        <rect x="92" y="82" width="20" height="10" rx="1.5" fill="currentColor" />
        <rect x="48" y="102" width="16" height="10" rx="1.5" fill="currentColor" />
        <rect x="74" y="98" width="12" height="14" rx="1.5" fill="currentColor" />
        <rect x="96" y="100" width="16" height="12" rx="1.5" fill="currentColor" />
      </svg>
    </div>
  );
}

/** Payment verification step matching the NIMBUS 3.0 smoked-glass aesthetic. */
export function PaymentView({
  record,
  isEmbed = false,
  onBack,
  onPaymentConfirmed,
}: PaymentViewProps) {
  const router = useRouter();
  const [transactionId, setTransactionId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [isConfirming, setIsConfirming] = useState(false);

  const handleBack = () => {
    if (onBack) {
      onBack();
      return;
    }
    router.push(isEmbed ? "/register/embed" : "/register");
  };

  const handleConfirmPayment = (e: FormEvent) => {
    e.preventDefault();
    const normalized = transactionId.trim().toUpperCase();
    if (!normalized) {
      setError("Enter your UPI Transaction ID / UTR number.");
      return;
    }
    if (!/^[A-Z0-9-]{8,40}$/.test(normalized)) {
      setError("Transaction ID must be 8–40 letters or digits.");
      return;
    }

    setError(null);
    setIsConfirming(true);

    const activeRecord = record ?? readPendingRegistration();
    saveCompletedPayment(activeRecord, normalized);

    window.setTimeout(() => {
      setIsConfirming(false);
      if (onPaymentConfirmed) {
        onPaymentConfirmed(normalized);
        return;
      }
      router.push(isEmbed ? "/register/embed" : "/register/success");
    }, 350);
  };

  return (
    <div className={isEmbed ? "space-y-4" : "mx-auto w-full max-w-2xl space-y-5"}>
      <div>
        <button
          type="button"
          onClick={handleBack}
          className="inline-flex cursor-pointer items-center gap-2 text-xs font-medium text-zinc-400 transition-colors hover:text-white"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Back
        </button>
      </div>

      {/* Summary Card */}
      <section className="glass-surface glass-surface-hover animate-fade-up rounded-2xl p-6 sm:px-8 sm:py-6">
        <div className="border-b border-white/[0.08] pb-4">
          <h1 className="font-display text-lg font-semibold text-zinc-100">
            Payment for registration
          </h1>
          <p className="mt-1 text-xs text-zinc-400">
            Complete your {EVENT_CONFIG.eventName} registration fee via UPI.
          </p>
        </div>

        <div className="mt-4 flex items-center justify-between gap-4">
          <span className="text-sm font-medium text-zinc-300">Total Amount</span>
          <span className="font-display text-2xl font-bold tracking-tight text-white">
            {EVENT_CONFIG.payment.amountLabel}
          </span>
        </div>
      </section>

      {/* UPI QR Card */}
      <section className="glass-surface glass-surface-hover animate-fade-up-delay-1 rounded-2xl p-6 text-center sm:p-8">
        <p className="mb-4 text-xs font-medium tracking-wide text-zinc-400">
          {EVENT_CONFIG.payment.qrTitle}
        </p>

        <UpiQrPreview />

        <p className="mt-4 text-xs font-medium text-zinc-300">
          {EVENT_CONFIG.payment.upiLabel}
        </p>
        <p className="mt-1 text-[11px] text-zinc-500">
          GPay · PhonePe · Paytm · Any UPI App
        </p>
      </section>

      {/* Transaction Verification Card */}
      <section className="glass-surface glass-surface-hover animate-fade-up-delay-2 rounded-2xl p-6 sm:p-8">
        <form onSubmit={handleConfirmPayment} noValidate className="space-y-4">
          <div className="flex items-center justify-between gap-2">
            <h2 className="font-display text-base font-semibold text-zinc-100">
              Payment Verification
            </h2>
            <span className="inline-flex items-center gap-1 text-[11px] text-zinc-400">
              <ShieldCheck className="h-3.5 w-3.5 text-sky-200" />
              UPI Ref / UTR
            </span>
          </div>

          <div>
            <label htmlFor="transactionId" className="sr-only">
              Transaction ID
            </label>
            <div
              className={`enhanced-input-shell group ${
                error ? "enhanced-input-shell--error" : ""
              }`}
            >
              <ReceiptText className="ml-3.5 h-4 w-4 shrink-0 text-zinc-500 transition-colors duration-200 group-focus-within:text-sky-200" />
              <input
                id="transactionId"
                name="transactionId"
                type="text"
                placeholder="Enter Transaction ID"
                value={transactionId}
                onChange={(e) => {
                  setTransactionId(e.target.value);
                  if (error) setError(null);
                }}
                className="w-full min-w-0 bg-transparent px-3 py-2.5 font-mono text-sm text-zinc-100 placeholder:font-sans placeholder:text-zinc-500 focus:outline-none"
              />
            </div>
            {error && (
              <p className="mt-1.5 flex items-center gap-1.5 text-[11px] text-rose-400">
                <AlertCircle className="h-3.5 w-3.5 shrink-0" />
                {error}
              </p>
            )}
          </div>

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
            disabled={isConfirming}
            className="w-full"
          >
            {isConfirming ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" />
                <span>Confirming Payment...</span>
              </>
            ) : (
              <>
                <span>Confirm Payment</span>
                <ArrowRight className="h-4 w-4" />
              </>
            )}
          </SpecularButton>
        </form>
      </section>
    </div>
  );
}
