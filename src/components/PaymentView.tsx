"use client";

import { useMemo, useRef, useState, useSyncExternalStore } from "react";
import { useRouter } from "next/navigation";
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  CreditCard,
  Loader2,
  Lock,
  ShieldCheck,
} from "lucide-react";
import SpecularButton from "@/components/SpecularButton";
import { EVENT_CONFIG } from "@/config/event";
import { isMockApiEnabled } from "@/lib/api/config";
import {
  createPaymentOrder,
  verifyRazorpayPayment,
} from "@/lib/api/registration";
import {
  clearPaymentIdempotencyKey,
  readPaymentIdempotencyKey,
  saveCompletedPayment,
  savePaymentIdempotencyKey,
} from "@/lib/storage/registrationSession";
import type { RegistrationRecord } from "@/types/registration";

interface RazorpayHandlerResponse {
  razorpay_order_id: string;
  razorpay_payment_id: string;
  razorpay_signature: string;
}

interface RazorpayInstance {
  open: () => void;
  on: (event: string, cb: (payload: { error?: { description?: string } }) => void) => void;
}

interface RazorpayConstructor {
  new (options: {
    key: string;
    amount: number;
    currency: string;
    name: string;
    description: string;
    order_id: string;
    prefill?: {
      name?: string;
      email?: string;
      contact?: string;
    };
    theme?: {
      color?: string;
    };
    handler: (response: RazorpayHandlerResponse) => void;
    modal?: {
      ondismiss?: () => void;
    };
  }): RazorpayInstance;
}

declare global {
  interface Window {
    Razorpay?: RazorpayConstructor;
  }
}

interface PaymentViewProps {
  record?: RegistrationRecord | null;
  isEmbed?: boolean;
  onBack?: () => void;
  onPaymentConfirmed?: (transactionId: string) => void;
}

const subscribeNoop = () => () => {};

function readPendingSnapshotRaw(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.sessionStorage.getItem("nimbus3_pending_registration");
  } catch {
    return null;
  }
}

function loadRazorpayCheckoutScript(): Promise<boolean> {
  if (typeof window === "undefined") return Promise.resolve(false);
  if (window.Razorpay) return Promise.resolve(true);

  return new Promise((resolve) => {
    const existing = document.querySelector<HTMLScriptElement>(
      'script[src="https://checkout.razorpay.com/v1/checkout.js"]'
    );
    if (existing) {
      existing.addEventListener("load", () => resolve(Boolean(window.Razorpay)), {
        once: true,
      });
      existing.addEventListener("error", () => resolve(false), { once: true });
      return;
    }

    const script = document.createElement("script");
    script.src = "https://checkout.razorpay.com/v1/checkout.js";
    script.async = true;
    script.onload = () => resolve(Boolean(window.Razorpay));
    script.onerror = () => resolve(false);
    document.body.appendChild(script);
  });
}

function generateIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return `n3-${crypto.randomUUID()}`;
  }
  return `n3-${Date.now()}-${Math.random().toString(36).slice(2, 12)}`;
}

/** Razorpay Checkout payment step matching the NIMBUS 3.0 smoked-glass aesthetic. */
export function PaymentView({
  record,
  isEmbed = false,
  onBack,
  onPaymentConfirmed,
}: PaymentViewProps) {
  const router = useRouter();
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isProcessing, setIsProcessing] = useState(false);
  const [displayAmountInr, setDisplayAmountInr] = useState<number>(
    EVENT_CONFIG.payment.amountInr
  );
  const idempotencyKeyRef = useRef<string | null>(null);

  const rawPending = useSyncExternalStore(
    subscribeNoop,
    readPendingSnapshotRaw,
    () => null
  );

  const storedPending = useMemo<RegistrationRecord | null>(() => {
    if (!rawPending) return null;
    try {
      return JSON.parse(rawPending) as RegistrationRecord;
    } catch {
      return null;
    }
  }, [rawPending]);

  const activeRecord = record ?? storedPending;

  const handleBack = () => {
    if (onBack) {
      onBack();
      return;
    }
    router.push(isEmbed ? "/register/embed" : "/register");
  };

  const completeSuccessTransition = (paymentRef: string) => {
    if (activeRecord?.registrationId) {
      clearPaymentIdempotencyKey(activeRecord.registrationId);
    }
    saveCompletedPayment(activeRecord, paymentRef);
    idempotencyKeyRef.current = null;
    setIsProcessing(false);
    if (onPaymentConfirmed) {
      onPaymentConfirmed(paymentRef);
      return;
    }
    router.push(isEmbed ? "/register/embed" : "/register/success");
  };

  const handlePayWithRazorpay = async () => {
    if (!activeRecord?.registrationId) {
      setError(
        "Complete participant registration first to create your Razorpay order."
      );
      return;
    }

    setError(null);
    setStatusMessage("Creating Razorpay order...");
    setIsProcessing(true);

    if (!idempotencyKeyRef.current) {
      const storedKey = readPaymentIdempotencyKey(activeRecord.registrationId);
      const nextKey = storedKey ?? generateIdempotencyKey();
      idempotencyKeyRef.current = nextKey;
      savePaymentIdempotencyKey(activeRecord.registrationId, nextKey);
    }

    const orderResult = await createPaymentOrder(
      activeRecord.registrationId,
      idempotencyKeyRef.current
    );

    if (!orderResult.success) {
      if (orderResult.errorCode === "idempotency_key_conflict") {
        clearPaymentIdempotencyKey(activeRecord.registrationId);
        idempotencyKeyRef.current = null;
      }
      setIsProcessing(false);
      setStatusMessage(null);
      setError(orderResult.message);
      return;
    }

    if (orderResult.amountPaise > 0) {
      setDisplayAmountInr(Math.round(orderResult.amountPaise / 100));
    }

    if (isMockApiEnabled() || orderResult.razorpayKeyId === "rzp_test_mock") {
      setStatusMessage("Verifying mock payment...");
      const verifyResult = await verifyRazorpayPayment({
        razorpay_order_id: orderResult.razorpayOrderId,
        razorpay_payment_id: `pay_mock_${Date.now()}`,
        razorpay_signature: "0".repeat(64),
      });
      if (!verifyResult.success) {
        setIsProcessing(false);
        setStatusMessage(null);
        setError(verifyResult.message);
        return;
      }
      completeSuccessTransition(verifyResult.razorpayPaymentId);
      return;
    }

    setStatusMessage("Opening Razorpay Checkout...");
    const scriptReady = await loadRazorpayCheckoutScript();
    if (!scriptReady || !window.Razorpay) {
      setIsProcessing(false);
      setStatusMessage(null);
      setError(
        "Unable to load Razorpay Checkout. Check your internet connection or disable ad-blockers and retry."
      );
      return;
    }

    const prefill: { name?: string; email?: string; contact?: string } = {};
    if (activeRecord.fullName) prefill.name = activeRecord.fullName;
    if (activeRecord.email) prefill.email = activeRecord.email;
    if (activeRecord.phone) prefill.contact = activeRecord.phone;

    const checkout = new window.Razorpay({
      key: orderResult.razorpayKeyId,
      amount: orderResult.amountPaise,
      currency: orderResult.currency,
      name: EVENT_CONFIG.eventName,
      description: `${EVENT_CONFIG.shortOrg} · Workshop Registration`,
      order_id: orderResult.razorpayOrderId,
      ...(Object.keys(prefill).length > 0 ? { prefill } : {}),
      theme: {
        color: "#38bdf8",
      },
      handler: async (response) => {
        setStatusMessage("Verifying captured payment with backend...");
        const verifyResult = await verifyRazorpayPayment({
          razorpay_order_id: response.razorpay_order_id,
          razorpay_payment_id: response.razorpay_payment_id,
          razorpay_signature: response.razorpay_signature,
        });

        if (!verifyResult.success) {
          setIsProcessing(false);
          setStatusMessage(null);
          setError(verifyResult.message);
          return;
        }

        completeSuccessTransition(verifyResult.razorpayPaymentId);
      },
      modal: {
        ondismiss: () => {
          setIsProcessing(false);
          setStatusMessage(null);
        },
      },
    });

    checkout.on("payment.failed", (failure) => {
      setIsProcessing(false);
      setStatusMessage(null);
      setError(
        failure.error?.description ||
          "Payment could not be completed. Please try again."
      );
    });

    checkout.open();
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
        <div className="flex items-baseline justify-between gap-4 border-b border-white/[0.08] pb-4">
          <div>
            <h1 className="font-display text-lg font-semibold text-zinc-100">
              Payment for registration
            </h1>
            <p className="mt-1 text-xs text-zinc-400">
              Complete your {EVENT_CONFIG.eventName} registration fee via Razorpay.
            </p>
          </div>
          <span className="shrink-0 font-mono text-xs text-zinc-400">
            03 / 03
          </span>
        </div>

        <div className="mt-4 flex items-center justify-between gap-4">
          <span className="text-sm font-medium text-zinc-300">Total Amount</span>
          <span className="font-display text-2xl font-bold tracking-tight text-white">
            ₹{displayAmountInr}
          </span>
        </div>

        {activeRecord && (
          <div className="mt-4 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-white/[0.08] bg-white/[0.02] px-3.5 py-2.5 text-xs">
            {activeRecord.fullName ? (
              <span className="text-zinc-400">
                Participant:{" "}
                <span className="font-medium text-zinc-200">
                  {activeRecord.fullName}
                </span>
              </span>
            ) : (
              <span className="text-zinc-400">Registration ID</span>
            )}
            <span className="font-mono text-[11px] text-sky-200">
              {activeRecord.registrationId}
            </span>
          </div>
        )}
      </section>

      {/* Razorpay Checkout Action Card */}
      <section className="glass-surface glass-surface-hover animate-fade-up-delay-1 rounded-2xl p-6 sm:p-8">
        <div className="space-y-5">
          <div className="flex items-center justify-between gap-2 border-b border-white/[0.08] pb-4">
            <div>
              <h2 className="font-display text-base font-semibold text-zinc-100">
                Razorpay Checkout
              </h2>
              <p className="mt-1 text-xs text-zinc-400">
                UPI · Cards · NetBanking · Wallets
              </p>
            </div>
            <span className="inline-flex items-center gap-1.5 rounded-full border border-white/10 bg-white/[0.03] px-3 py-1 text-[11px] text-zinc-300">
              <ShieldCheck className="h-3.5 w-3.5 text-sky-200" />
              {EVENT_CONFIG.payment.gatewayLabel}
            </span>
          </div>

          {error && (
            <div
              role="alert"
              className="animate-step-in flex items-start gap-2.5 rounded-xl border border-white/[0.12] bg-black/90 p-3 text-xs text-rose-300 backdrop-blur-xl"
            >
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          {statusMessage && !error && (
            <p className="text-center text-xs text-sky-200/90">
              {statusMessage}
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
            disabled={isProcessing}
            onClick={handlePayWithRazorpay}
            className="w-full"
          >
            {isProcessing ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" />
                <span>Processing Razorpay...</span>
              </>
            ) : (
              <>
                <CreditCard className="h-4 w-4" />
                <span>Pay ₹{displayAmountInr} with Razorpay</span>
                <ArrowRight className="h-4 w-4" />
              </>
            )}
          </SpecularButton>

          <p className="flex items-center justify-center gap-1.5 text-[11px] text-zinc-500">
            <Lock className="h-3 w-3" />
            Payment is verified server-side before confirming your pass.
          </p>
        </div>
      </section>
    </div>
  );
}
