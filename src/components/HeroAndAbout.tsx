import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { EVENT_CONFIG } from "@/config/event";

export function HeroAndAbout() {
  return (
    <div className="space-y-16">
      {/* Hero Header */}
      <section aria-labelledby="hero-title" className="space-y-7 pt-2">
        <div>
          <p className="font-mono text-[11px] tracking-[0.2em] text-[#8aa39b]">
            {EVENT_CONFIG.organization}
          </p>
          <h1
            id="hero-title"
            className="mt-3 text-5xl font-extrabold tracking-tight text-[#edf1ef] sm:text-6xl lg:text-[4.5rem] lg:leading-[0.95]"
          >
            {EVENT_CONFIG.eventName}
          </h1>
          <p className="mt-4 max-w-2xl text-base leading-relaxed text-[#9aa5a2] sm:text-lg">
            {EVENT_CONFIG.heroSubtitle}
          </p>
        </div>

        {/* Primary Action */}
        <div className="flex flex-wrap items-center gap-3.5">
          <Link
            href="/register"
            className="inline-flex items-center gap-2 bg-[#8aa39b] px-6 py-3 font-mono text-xs font-bold tracking-[0.16em] text-[#0d1112] transition hover:bg-[#9db5ad]"
          >
            REGISTER NOW
            <ArrowRight className="h-4 w-4" />
          </Link>
          <Link
            href="/#about"
            className="border border-[#2a3235] bg-[#131719] px-5 py-3 font-mono text-xs tracking-[0.16em] text-[#9aa5a2] transition hover:border-[#8aa39b] hover:text-[#edf1ef]"
          >
            LEARN MORE
          </Link>
        </div>

        {/* 3-Column Event Specification Grid */}
        <div className="grid border border-[#2a3235] bg-[#131719] sm:grid-cols-3">
          {EVENT_CONFIG.specs.map((spec, index) => (
            <div
              key={spec.index}
              className={`p-4 ${
                index > 0
                  ? "border-t border-[#1e2427] sm:border-t-0 sm:border-l"
                  : ""
              }`}
            >
              <p className="font-mono text-[10px] tracking-[0.18em] text-[#66726f]">
                {spec.index}
              </p>
              <p className="mt-2 font-mono text-xs font-bold tracking-wider text-[#edf1ef] sm:text-sm">
                {spec.value}
              </p>
              <p className="mt-1 text-xs text-[#9aa5a2]">{spec.sub}</p>
            </div>
          ))}
        </div>
      </section>

      {/* Section 01 - About the Cell */}
      <section
        id="about"
        aria-labelledby="about-heading"
        className="border-t border-[#22282b] pt-12"
      >
        <div className="grid gap-6 sm:grid-cols-12">
          <div className="sm:col-span-3">
            <p className="font-mono text-[10px] tracking-[0.2em] text-[#66726f]">
              SECTION
            </p>
            <p className="mt-1 font-mono text-4xl font-bold text-[#9aa5a2] sm:text-5xl">
              {EVENT_CONFIG.about.sectionNumber}
            </p>
            <p className="mt-2 font-mono text-[10px] tracking-[0.18em] text-[#66726f]">
              {EVENT_CONFIG.about.sectionLabel}
            </p>
          </div>

          <div className="space-y-4 sm:col-span-9">
            <h2
              id="about-heading"
              className="text-xl font-semibold leading-snug text-[#edf1ef] sm:text-2xl"
            >
              {EVENT_CONFIG.about.heading}
            </h2>

            {EVENT_CONFIG.about.paragraphs.map((paragraph) => (
              <p
                key={paragraph.slice(0, 24)}
                className="text-sm leading-relaxed text-[#9aa5a2]"
              >
                {paragraph}
              </p>
            ))}

            {/* Key Metrics Strip */}
            <div className="grid grid-cols-3 gap-4 border-t border-[#1e2427] pt-5">
              {EVENT_CONFIG.about.stats.map((stat) => (
                <div key={stat.label}>
                  <p className="font-mono text-2xl font-bold text-[#edf1ef] sm:text-3xl">
                    {stat.value}
                  </p>
                  <p className="mt-1 font-mono text-[10px] tracking-[0.16em] text-[#66726f]">
                    {stat.label}
                  </p>
                </div>
              ))}
            </div>
          </div>
        </div>
      </section>
    </div>
  );
}
