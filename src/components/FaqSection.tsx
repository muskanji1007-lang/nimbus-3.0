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
      className="pt-4 pb-16"
    >
      <div className="mb-8">
        <p className="font-mono text-[10px] tracking-[0.2em] text-[#38bdf8]">
          03 / FAQ
        </p>
        <h2
          id="faq-heading"
          className="mt-1.5 text-2xl font-bold tracking-tight text-[#f1f7ff] sm:text-3xl"
        >
          Frequently Asked Questions
        </h2>
      </div>

      <div className="nimbus-glass divide-y divide-[#38bdf8]/15 overflow-hidden rounded-2xl">
        {EVENT_CONFIG.faqs.map((faq, index) => {
          const isOpen = openIndex === index;
          return (
            <div key={faq.question}>
              <button
                type="button"
                aria-expanded={isOpen}
                onClick={() => setOpenIndex(isOpen ? null : index)}
                className="flex w-full items-center justify-between gap-4 px-5 py-4 text-left transition duration-200 hover:bg-[#0e1b31]/70"
              >
                <span className="text-sm font-medium text-[#f1f7ff] sm:text-base">
                  {faq.question}
                </span>
                <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-[#38bdf8]/25 bg-[#070d19] text-[#38bdf8] transition">
                  {isOpen ? (
                    <Minus className="h-3.5 w-3.5" />
                  ) : (
                    <Plus className="h-3.5 w-3.5" />
                  )}
                </span>
              </button>

              {isOpen && (
                <div className="animate-step-in border-t border-[#38bdf8]/10 bg-[#070d19]/75 px-5 py-4 text-xs leading-relaxed text-[#94a9c4] sm:text-sm">
                  {faq.answer}
                </div>
              )}
            </div>
          );
        })}
      </div>

      {/* Bottom Register CTA */}
      <div className="nimbus-glass mt-10 flex flex-col items-start justify-between gap-4 rounded-2xl p-6 transition duration-300 hover:border-[#38bdf8]/45 sm:flex-row sm:items-center">
        <div>
          <p className="font-mono text-[10px] tracking-[0.2em] text-[#38bdf8]">
            {EVENT_CONFIG.tagline}
          </p>
          <p className="mt-1 text-base font-semibold text-[#f1f7ff]">
            Ready to participate in {EVENT_CONFIG.eventName}?
          </p>
        </div>

        <Link
          href="/register"
          className="cta-sheen inline-flex items-center gap-2 rounded-xl bg-[#2eb8ff] px-5 py-3 font-mono text-xs font-bold tracking-[0.14em] text-[#03101c] shadow-[0_0_24px_rgba(46,184,255,0.3)] transition duration-200 hover:-translate-y-0.5 hover:bg-[#5cd0ff]"
        >
          OPEN REGISTRATION
          <ArrowRight className="h-4 w-4" />
        </Link>
      </div>
    </section>
  );
}
