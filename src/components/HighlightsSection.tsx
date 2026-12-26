import { HoverLetters } from "@/components/HoverLetters";
import { RevealOnScroll } from "@/components/RevealOnScroll";
import { EVENT_CONFIG } from "@/config/event";

export function HighlightsSection() {
  return (
    <section
      id="highlights"
      aria-labelledby="highlights-heading"
      className="scroll-mt-24 pt-2"
    >
      <RevealOnScroll>
        <div className="mb-7">
          <p className="text-[11px] font-medium tracking-[0.16em] text-[#2eb8ff]">
            HIGHLIGHTS
          </p>
          <h2
            id="highlights-heading"
            className="mt-1 text-2xl font-bold tracking-tight text-[#f3f6fa] sm:text-3xl"
          >
            <HoverLetters text="Event Highlights" variant="heading" />
          </h2>
        </div>
      </RevealOnScroll>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {EVENT_CONFIG.highlights.map((item, idx) => (
          <RevealOnScroll key={item.index} delayMs={idx * 85} className="h-full">
            <div className="figma-card group flex h-full flex-col justify-between rounded-xl p-5 transition duration-300 hover:-translate-y-1.5 hover:border-[#2eb8ff]/40">
              <div>
                <span className="inline-block text-xs font-semibold text-[#2eb8ff] transition-transform duration-300 group-hover:translate-x-0.5">
                  {item.index}
                </span>
                <h3 className="mt-2.5 text-base font-semibold text-[#f3f6fa]">
                  {item.title}
                </h3>
                <p className="mt-2 text-xs leading-relaxed text-[#8e9bb0]">
                  {item.description}
                </p>
              </div>
            </div>
          </RevealOnScroll>
        ))}
      </div>
    </section>
  );
}
