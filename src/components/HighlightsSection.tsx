import { EVENT_CONFIG } from "@/config/event";

export function HighlightsSection() {
  return (
    <section
      id="highlights"
      aria-labelledby="highlights-heading"
      className="pt-4"
    >
      <div className="mb-8">
        <p className="font-mono text-[10px] tracking-[0.2em] text-[#38bdf8]">
          02 / HIGHLIGHTS
        </p>
        <h2
          id="highlights-heading"
          className="mt-1.5 text-2xl font-bold tracking-tight text-[#f1f7ff] sm:text-3xl"
        >
          Event Highlights
        </h2>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {EVENT_CONFIG.highlights.map((item) => (
          <div
            key={item.index}
            className="nimbus-glass group flex flex-col justify-between rounded-xl p-5 transition-all duration-300 hover:-translate-y-1.5 hover:border-[#38bdf8]/55 hover:shadow-[0_14px_38px_rgba(46,184,255,0.14)]"
          >
            <div>
              <span className="inline-flex rounded-md border border-[#38bdf8]/30 bg-[#0b1b30] px-2 py-0.5 font-mono text-[11px] tracking-[0.16em] text-[#38bdf8] transition group-hover:border-[#38bdf8]/60">
                {item.index}
              </span>
              <h3 className="mt-3.5 text-base font-semibold text-[#f1f7ff]">
                {item.title}
              </h3>
              <p className="mt-2 text-xs leading-relaxed text-[#94a9c4]">
                {item.description}
              </p>
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}
