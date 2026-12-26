"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { ArrowRight, Minus, Plus } from "lucide-react";
import { HoverLetters } from "@/components/HoverLetters";
import { RevealOnScroll } from "@/components/RevealOnScroll";
import SpecularButton from "@/components/SpecularButton";
import { EVENT_CONFIG } from "@/config/event";

export function FaqSection() {
  const router = useRouter();
  const [openIndex, setOpenIndex] = useState<number | null>(0);

  return (
    <section
      id="faq"
      aria-labelledby="faq-heading"
      className="scroll-mt-24 pb-16"
    >
      <RevealOnScroll>
        <div className="mb-7">
          <p className="text-xs font-medium tracking-[0.16em] uppercase text-zinc-500">
            Details
          </p>
          <h2
            id="faq-heading"
            className="font-display mt-1.5 text-2xl font-semibold tracking-tight text-zinc-100 sm:text-3xl"
          >
            <HoverLetters text="Frequently Asked Questions" variant="heading" />
          </h2>
        </div>

        <div className="glass-surface divide-y divide-white/[0.08] overflow-hidden rounded-2xl">
          {EVENT_CONFIG.faqs.map((faq, index) => {
            const isOpen = openIndex === index;
            return (
              <div key={faq.question}>
                <button
                  type="button"
                  aria-expanded={isOpen}
                  onClick={() => setOpenIndex(isOpen ? null : index)}
                  className="flex w-full items-center justify-between gap-4 px-6 py-4.5 text-left transition-colors duration-200 hover:bg-white/[0.025]"
                >
                  <span className="text-sm font-medium text-zinc-100 sm:text-base">
                    {faq.question}
                  </span>
                  <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-white/10 bg-white/[0.03] text-zinc-300">
                    {isOpen ? (
                      <Minus className="h-3.5 w-3.5" />
                    ) : (
                      <Plus className="h-3.5 w-3.5" />
                    )}
                  </span>
                </button>

                <div
                  className={`grid transition-[grid-template-rows,opacity] duration-300 ease-out ${
                    isOpen
                      ? "grid-rows-[1fr] opacity-100"
                      : "grid-rows-[0fr] opacity-0"
                  }`}
                >
                  <div className="overflow-hidden">
                    <div className="border-t border-white/[0.06] bg-white/[0.015] px-6 py-4 text-sm leading-relaxed text-zinc-400">
                      {faq.answer}
                    </div>
                  </div>
                </div>
              </div>
            );
          })}
        </div>

        {/* Bottom CTA */}
        <div className="glass-surface glass-surface-hover mt-10 flex flex-col items-start justify-between gap-5 rounded-2xl p-6 sm:flex-row sm:items-center sm:p-7">
          <div>
            <p className="text-xs font-medium tracking-[0.16em] uppercase text-zinc-500">
              {EVENT_CONFIG.tagline}
            </p>
            <p className="mt-1 text-base font-medium text-zinc-100">
              Ready to reserve your seat for {EVENT_CONFIG.eventName}?
            </p>
          </div>

          <SpecularButton
            size="md"
            radius={12}
            tint="#ffffff"
            tintOpacity={0.07}
            blur={10}
            textColor="#fafafa"
            lineColor="#bae6fd"
            baseColor="#3f3f46"
            intensity={1.1}
            idleIntensity={0.4}
            shineSize={12}
            shineFade={36}
            thickness={1.2}
            glow={1}
            onClick={() => router.push("/register")}
          >
            <span>Open Registration</span>
            <ArrowRight className="h-4 w-4" />
          </SpecularButton>
        </div>
      </RevealOnScroll>
    </section>
  );
}
