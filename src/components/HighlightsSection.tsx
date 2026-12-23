import { EVENT_CONFIG } from "@/config/event";

export function HighlightsSection() {
  return (
    <section
      id="highlights"
      aria-labelledby="highlights-heading"
      className="pt-2"
    >
      <div className="mb-7">
        <p className="text-[11px] font-medium tracking-[0.16em] text-[#2eb8ff]">
          HIGHLIGHTS
        </p>
        <h2
          id="highlights-heading"
          className="mt-1 text-2xl font-bold tracking-tight text-[#f3f6fa] sm:text-3xl"
        >
          Event Highlights
        </h2>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {EVENT_CONFIG.highlights.map((item) => (
          <div
            key={item.index}
            className="figma-card flex flex-col justify-between rounded-xl p-5 transition duration-200 hover:-translate-y-1 hover:border-white/20"
          >
            <div>
              <span className="text-xs font-semibold text-[#2eb8ff]">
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
        ))}
      </div>
    </section>
  );
}
