import { HoverLetters } from "@/components/HoverLetters";
import { RevealOnScroll } from "@/components/RevealOnScroll";
import { EVENT_CONFIG } from "@/config/event";

export function HighlightsSection() {
  return (
    <section
      id="highlights"
      aria-labelledby="highlights-heading"
      className="scroll-mt-24"
    >
      <RevealOnScroll>
        <div className="mb-7">
          <p className="text-xs font-medium tracking-[0.16em] uppercase text-zinc-500">
            Program Overview
          </p>
          <h2
            id="highlights-heading"
            className="font-display mt-1.5 text-2xl font-semibold tracking-tight text-zinc-100 sm:text-3xl"
          >
            <HoverLetters text="Event Highlights" variant="heading" />
          </h2>
        </div>

        {/* Hairline 2x2 architectural grid instead of 4 generic bento boxes */}
        <div className="glass-surface grid overflow-hidden rounded-2xl sm:grid-cols-2">
          {EVENT_CONFIG.highlights.map((item, idx) => (
            <div
              key={item.index}
              className={`group p-6 transition-colors duration-300 hover:bg-white/[0.03] sm:p-7 ${
                idx >= 2 ? "border-t border-white/[0.08]" : ""
              } ${idx === 1 ? "border-t border-white/[0.08] sm:border-t-0" : ""} ${
                idx % 2 === 1 ? "sm:border-l sm:border-white/[0.08]" : ""
              }`}
            >
              <h3 className="text-base font-semibold text-zinc-100 transition-colors group-hover:text-sky-100">
                {item.title}
              </h3>
              <p className="mt-2 text-sm leading-relaxed text-zinc-400">
                {item.description}
              </p>
            </div>
          ))}
        </div>
      </RevealOnScroll>
    </section>
  );
}
