import { EVENT_CONFIG } from "@/config/event";

export function HighlightsSection() {
  return (
    <section
      id="highlights"
      aria-labelledby="highlights-heading"
      className="border-t border-[#22282b] pt-12"
    >
      <div className="mb-8">
        <p className="font-mono text-[10px] tracking-[0.2em] text-[#66726f]">
          02 / HIGHLIGHTS
        </p>
        <h2
          id="highlights-heading"
          className="mt-1.5 text-2xl font-bold tracking-tight text-[#edf1ef] sm:text-3xl"
        >
          Event Highlights
        </h2>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {EVENT_CONFIG.highlights.map((item) => (
          <div
            key={item.index}
            className="industrial-panel flex flex-col justify-between p-5 transition hover:border-[#8aa39b]/60"
          >
            <div>
              <span className="font-mono text-[11px] tracking-[0.18em] text-[#8aa39b]">
                {item.index}
              </span>
              <h3 className="mt-3 text-base font-semibold text-[#edf1ef]">
                {item.title}
              </h3>
              <p className="mt-2 text-xs leading-relaxed text-[#9aa5a2]">
                {item.description}
              </p>
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}
