"use client";

import { useMemo, useState, useSyncExternalStore } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ArrowLeft,
  ArrowRight,
  Calendar,
  Check,
  CheckCircle2,
  Clock,
  Copy,
  MapPin,
  MessageCircle,
} from "lucide-react";
import { EVENT_CONFIG } from "@/config/event";
import type { CompletedPaymentSession } from "@/lib/storage/registrationSession";
import type { RegistrationRecord } from "@/types/registration";

interface SuccessViewProps {
  record?: RegistrationRecord | null;
  transactionId?: string;
  isEmbed?: boolean;
  onBack?: () => void;
  onReset?: () => void;
}

const subscribeNoop = () => () => {};

function readPaymentSnapshotRaw(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.sessionStorage.getItem("nimbus3_completed_payment");
  } catch {
    return null;
  }
}

function readPendingSnapshotRaw(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.sessionStorage.getItem("nimbus3_pending_registration");
  } catch {
    return null;
  }
}

/** Final Registration Successful view with ID, WhatsApp invite, and event cards. */
export function SuccessView({
  record,
  transactionId,
  isEmbed = false,
  onBack,
  onReset,
}: SuccessViewProps) {
  const router = useRouter();
  const [copiedId, setCopiedId] = useState(false);
  const [showGroupNotice, setShowGroupNotice] = useState(false);

  const rawPayment = useSyncExternalStore(
    subscribeNoop,
    readPaymentSnapshotRaw,
    () => null
  );
  const rawPending = useSyncExternalStore(
    subscribeNoop,
    readPendingSnapshotRaw,
    () => null
  );

  const storedPayment = useMemo<CompletedPaymentSession | null>(() => {
    if (!rawPayment) return null;
    try {
      return JSON.parse(rawPayment) as CompletedPaymentSession;
    } catch {
      return null;
    }
  }, [rawPayment]);

  const storedPending = useMemo<RegistrationRecord | null>(() => {
    if (!rawPending) return null;
    try {
      return JSON.parse(rawPending) as RegistrationRecord;
    } catch {
      return null;
    }
  }, [rawPending]);

  const activeRecord = record ?? storedPayment?.record ?? storedPending;
  const activeTransactionId = transactionId ?? storedPayment?.transactionId;
  const displayRegistrationId =
    activeRecord?.registrationId ?? "NMB3-CONFIRMED";

  const handleCopyRegistrationId = async () => {
    try {
      await navigator.clipboard.writeText(displayRegistrationId);
      setCopiedId(true);
      window.setTimeout(() => setCopiedId(false), 1800);
    } catch {
      // Clipboard blocked in restricted contexts
    }
  };

  const handleBack = () => {
    if (onBack) {
      onBack();
      return;
    }
    router.push(isEmbed ? "/register/embed" : "/register/payment");
  };

  const infoCards = [
    {
      icon: Calendar,
      title: EVENT_CONFIG.eventDetails.dateTitle,
      value: EVENT_CONFIG.eventDetails.dateValue,
    },
    {
      icon: MapPin,
      title: EVENT_CONFIG.eventDetails.venueTitle,
      value: EVENT_CONFIG.eventDetails.venueValue,
    },
    {
      icon: Clock,
      title: EVENT_CONFIG.eventDetails.timeTitle,
      value: EVENT_CONFIG.eventDetails.timeValue,
    },
  ] as const;

  const whatsappUrl = EVENT_CONFIG.payment.whatsappGroupUrl;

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

      {/* Main Success Banner */}
      <section className="glass-surface glass-surface-hover animate-fade-up rounded-2xl p-6 text-center sm:p-8">
        <div className="animate-success-pop mx-auto mb-4 flex h-12 w-12 items-center justify-center rounded-full border border-emerald-400/35 bg-emerald-500/15 text-emerald-400 shadow-[0_0_24px_-6px_rgba(52,211,153,0.45)]">
          <CheckCircle2 className="h-6 w-6" />
        </div>

        <h1 className="font-display text-2xl font-bold tracking-tight text-white">
          Registration Successful!
        </h1>
        <p className="mt-1.5 text-xs font-medium text-emerald-400 sm:text-sm">
          Your registration for {EVENT_CONFIG.eventName} is confirmed.
        </p>

        <div className="mt-6 border-t border-white/[0.08] pt-5">
          <p className="text-xs font-medium text-zinc-400">Registration ID</p>
          <button
            type="button"
            onClick={handleCopyRegistrationId}
            title="Click to copy Registration ID"
            className="mt-1.5 inline-flex cursor-pointer items-center gap-2 rounded-xl border border-white/[0.08] bg-white/[0.03] px-4 py-2 font-mono text-base font-semibold tracking-wider text-zinc-100 transition hover:border-sky-200/40 hover:text-white sm:text-lg"
          >
            <span>{displayRegistrationId}</span>
            {copiedId ? (
              <Check className="h-4 w-4 text-emerald-400" />
            ) : (
              <Copy className="h-3.5 w-3.5 text-zinc-400" />
            )}
          </button>

          {activeTransactionId && (
            <p className="mt-2 font-mono text-[11px] text-zinc-500">
              Payment Ref: {activeTransactionId}
            </p>
          )}
        </div>
      </section>

      {/* WhatsApp Group Card */}
      <section className="glass-surface glass-surface-hover animate-fade-up-delay-1 rounded-2xl p-5 text-center sm:p-6">
        <p className="font-display text-sm font-semibold text-zinc-100 sm:text-base">
          Join Event Whatsapp Group for More Details
        </p>

        {whatsappUrl ? (
          <a
            href={whatsappUrl}
            target="_blank"
            rel="noreferrer"
            className="mt-3 inline-flex items-center gap-2 rounded-xl border border-sky-300/30 bg-sky-400/10 px-4 py-2 text-xs font-medium text-sky-300 transition hover:border-sky-300/60 hover:bg-sky-400/20 hover:text-sky-200"
          >
            <MessageCircle className="h-3.5 w-3.5" />
            whatsapp link
          </a>
        ) : (
          <div className="mt-2.5">
            <button
              type="button"
              onClick={() => setShowGroupNotice((prev) => !prev)}
              className="inline-flex cursor-pointer items-center gap-1.5 text-xs font-medium text-sky-300 transition hover:text-sky-200"
            >
              <MessageCircle className="h-3.5 w-3.5" />
              whatsapp link
            </button>
            {showGroupNotice && (
              <p className="animate-step-in mt-2 text-[11px] text-zinc-400">
                Group invite link will be shared on your verified @akgec.ac.in
                email before the event.
              </p>
            )}
          </div>
        )}
      </section>

      {/* Event Detail Cards */}
      <div className="animate-fade-up-delay-2 grid grid-cols-1 gap-4 sm:grid-cols-3">
        {infoCards.map((item) => {
          const Icon = item.icon;
          return (
            <div
              key={item.title}
              className="glass-surface glass-surface-hover rounded-2xl p-5 text-center transition-transform duration-200 hover:-translate-y-0.5"
            >
              <Icon className="mx-auto h-5 w-5 text-sky-300" />
              <p className="mt-3 text-xs font-medium text-zinc-200">
                {item.title}
              </p>
              <p className="mt-1 text-[11px] text-zinc-400">{item.value}</p>
            </div>
          );
        })}
      </div>

      {/* Bottom Action */}
      <div className="animate-fade-up-delay-3 flex justify-end pt-1">
        {isEmbed && onReset ? (
          <button
            type="button"
            onClick={onReset}
            className="inline-flex cursor-pointer items-center gap-1.5 text-xs font-medium text-zinc-400 transition-colors hover:text-white"
          >
            Register Another Participant
            <ArrowRight className="h-3.5 w-3.5" />
          </button>
        ) : (
          <Link
            href="/"
            className="inline-flex items-center gap-1.5 text-xs font-medium text-zinc-400 transition-colors hover:text-white"
          >
            Back to Home
            <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        )}
      </div>
    </div>
  );
}
