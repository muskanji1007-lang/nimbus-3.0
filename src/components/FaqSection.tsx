"use client";

import { useState } from "react";
import Link from "next/link";
import { ArrowRight, Minus, Plus } from "lucide-react";
import { HoverLetters } from "@/components/HoverLetters";
import { RevealOnScroll } from "@/components/RevealOnScroll";
import { EVENT_CONFIG } from "@/config/event";

export function FaqSection() {
  const [openIndex, setOpenIndex] = useState<number | null>(0);

  return (
    <section
      id="faq"
      aria-labelledby="faq-heading"
      className="scroll-mt-24 pt-2 pb-16"
    >
      <RevealOnScroll>
        <div className="mb-7">
          <p className="text-[11px] font-medium tracking-[0.16em] text-[#2eb8ff]">
            FAQ
          </p>
          <h2
            id="faq-heading"
            className="mt-1 text-2xl font-bold tracking-tight text-[#f3f6fa] sm:text-3xl"
          >
            <HoverLetters text="Frequently Asked Questions" variant="heading" />
          </h2>
        </div>

        <div className="figma-card divide-y divide-white/[0.07] overflow-hidden rounded-2xl">
          {EVENT_CONFIG.faqs.map((faq, index) => {
            const isOpen = openIndex === index;
            return (
              <div key={faq.question}>
                <button
                  type="button"
                  aria-expanded={isOpen}
                  onClick={() => setOpenIndex(isOpen ? null : index)}
                  className="flex w-full items-center justify-between gap-4 px-5 py-4 text-left transition duration-200 hover:bg-white/[0.025]"
                >
                  <span className="text-sm font-medium text-[#f3f6fa] sm:text-base">
                    {faq.question}
                  </span>
                  <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-white/10 bg-[#0c111b] text-[#2eb8ff] transition-transform duration-200">
                    {isOpen ? (
                      <Minus className="h-3.5 w-3.5" />
                    ) : (
                      <Plus className="h-3.5 w-3.5" />
                    )}
                  </span>
                </button>

                {/* Smooth CSS height transition */}
                <div
                  className={`grid transition-[grid-template-rows,opacity] duration-300 ease-out ${
                    isOpen
                      ? "grid-rows-[1fr] opacity-100"
                      : "grid-rows-[0fr] opacity-0"
                  }`}
                >
                  <div className="overflow-hidden">
                    <div className="border-t border-white/[0.06] bg-black/40 px-5 py-4 text-xs leading-relaxed text-[#8e9bb0] sm:text-sm">
                      {faq.answer}
                    </div>
                  </div>
                </div>
              </div>
            );
          })}
        </div>

        {/* Bottom Register CTA */}
        <div className="figma-card mt-10 flex flex-col items-start justify-between gap-4 rounded-2xl p-6 transition duration-300 hover:border-[#2eb8ff]/35 sm:flex-row sm:items-center">
          <div>
            <p className="text-[11px] font-medium tracking-[0.16em] text-[#2eb8ff]">
              {EVENT_CONFIG.tagline}
            </p>
            <p className="mt-1 text-base font-semibold text-[#f3f6fa]">
              Ready to participate in {EVENT_CONFIG.eventName}?
            </p>
          </div>

          <Link
            href="/register"
            className="group inline-flex items-center gap-2 rounded-lg bg-[#2eb8ff] px-5 py-3 text-xs font-bold tracking-[0.08em] text-[#03101c] transition duration-200 hover:-translate-y-0.5 hover:bg-[#56c7ff]"
          >
            Open Registration
            <ArrowRight className="h-4 w-4 transition-transform duration-200 group-hover:translate-x-1" />
          </Link>
        </div>
      </RevealOnScroll>
    </section>
  );
}
