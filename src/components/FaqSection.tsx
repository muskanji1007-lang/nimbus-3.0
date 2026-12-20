"use client";

import { useState } from "react";
import Link from "next/link";
import { ArrowRight, Minus, Plus } from "lucide-react";
import { EVENT_CONFIG } from "@/config/event";

export function FaqSection() {
  const [openIndex, setOpenIndex] = useState<number | null>(0);

  return (
    <section
      id="faq"
      aria-labelledby="faq-heading"
      className="border-t border-[#22282b] pt-12 pb-16"
    >
      <div className="mb-8">
        <p className="font-mono text-[10px] tracking-[0.2em] text-[#66726f]">
          03 / FAQ
        </p>
        <h2
          id="faq-heading"
          className="mt-1.5 text-2xl font-bold tracking-tight text-[#edf1ef] sm:text-3xl"
        >
          Frequently Asked Questions
        </h2>
      </div>

      <div className="divide-y divide-[#1e2427] border border-[#2a3235] bg-[#131719]">
        {EVENT_CONFIG.faqs.map((faq, index) => {
          const isOpen = openIndex === index;
          return (
            <div key={faq.question}>
              <button
                type="button"
                aria-expanded={isOpen}
                onClick={() => setOpenIndex(isOpen ? null : index)}
                className="flex w-full items-center justify-between gap-4 px-5 py-4 text-left transition hover:bg-[#171c1f]"
              >
                <span className="text-sm font-medium text-[#edf1ef] sm:text-base">
                  {faq.question}
                </span>
                {isOpen ? (
                  <Minus className="h-4 w-4 shrink-0 text-[#8aa39b]" />
                ) : (
                  <Plus className="h-4 w-4 shrink-0 text-[#66726f]" />
                )}
              </button>

              {isOpen && (
                <div className="border-t border-[#1e2427] bg-[#101416] px-5 py-4 text-xs leading-relaxed text-[#9aa5a2] sm:text-sm">
                  {faq.answer}
                </div>
              )}
            </div>
          );
        })}
      </div>

      {/* Bottom Register CTA */}
      <div className="mt-10 flex flex-col items-start justify-between gap-4 border border-[#2a3235] bg-[#131719] p-6 sm:flex-row sm:items-center">
        <div>
          <p className="font-mono text-[10px] tracking-[0.18em] text-[#8aa39b]">
            {EVENT_CONFIG.tagline}
          </p>
          <p className="mt-1 text-base font-semibold text-[#edf1ef]">
            Ready to participate in {EVENT_CONFIG.eventName}?
          </p>
        </div>

        <Link
          href="/register"
          className="inline-flex items-center gap-2 bg-[#8aa39b] px-5 py-3 font-mono text-xs font-bold tracking-[0.16em] text-[#0d1112] transition hover:bg-[#9db5ad]"
        >
          OPEN REGISTRATION
          <ArrowRight className="h-4 w-4" />
        </Link>
      </div>
    </section>
  );
}
