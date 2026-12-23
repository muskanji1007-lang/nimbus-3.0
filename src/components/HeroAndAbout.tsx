import Link from "next/link";
import { ArrowRight, Sparkles } from "lucide-react";
import { EVENT_CONFIG } from "@/config/event";

export function HeroAndAbout() {
  return (
    <div className="space-y-16">
      {/* Hero Header */}
      <section aria-labelledby="hero-title" className="space-y-7 pt-4">
        <div className="animate-fade-up inline-flex items-center gap-2 rounded-full border border-[#38bdf8]/35 bg-[#09182c]/85 px-4 py-1.5 font-mono text-[11px] tracking-[0.16em] text-[#7dd3fc] shadow-[0_0_24px_rgba(46,184,255,0.14)]">
          <Sparkles className="h-3.5 w-3.5 text-[#38bdf8]" />
          TECHNICAL SOCIETY · {EVENT_CONFIG.shortOrg}
        </div>

        <div className="animate-fade-up-delay-1">
          <h1
            id="hero-title"
            className="font-display bg-gradient-to-r from-white via-[#bae6fd] to-[#2eb8ff] bg-clip-text text-5xl font-black tracking-wider text-transparent drop-shadow-[0_0_28px_rgba(46,184,255,0.28)] sm:text-6xl lg:text-[4.5rem] lg:leading-[1.02]"
          >
            {EVENT_CONFIG.eventName}
          </h1>
          <p className="mt-3 font-mono text-xs font-semibold tracking-[0.26em] text-[#38bdf8]">
            {EVENT_CONFIG.tagline}
          </p>
          <p className="mt-4 max-w-2xl text-base leading-relaxed text-[#94a9c4] sm:text-lg">
            {EVENT_CONFIG.heroSubtitle}
          </p>
        </div>

        {/* Primary Action */}
        <div className="animate-fade-up-delay-2 flex flex-wrap items-center gap-3.5">
          <Link
            href="/register"
            className="cta-sheen inline-flex items-center gap-2 rounded-xl bg-[#2eb8ff] px-6 py-3.5 font-mono text-xs font-bold tracking-[0.14em] text-[#03101c] shadow-[0_0_28px_rgba(46,184,255,0.35)] transition duration-200 hover:-translate-y-0.5 hover:bg-[#5cd0ff] hover:shadow-[0_0_36px_rgba(46,184,255,0.55)]"
          >
            REGISTER NOW
            <ArrowRight className="h-4 w-4" />
          </Link>
          <Link
            href="/#about"
            className="rounded-xl border border-[#38bdf8]/25 bg-[#0a1120]/80 px-5 py-3.5 font-mono text-xs tracking-[0.14em] text-[#94a9c4] backdrop-blur-md transition duration-200 hover:-translate-y-0.5 hover:border-[#38bdf8]/60 hover:text-[#f1f7ff]"
          >
            LEARN MORE
          </Link>
        </div>

        {/* 3-Column Event Specification Grid */}
        <div className="animate-fade-up-delay-3 grid gap-4 sm:grid-cols-3">
          {EVENT_CONFIG.specs.map((spec) => (
            <div
              key={spec.index}
              className="nimbus-glass rounded-xl p-5 transition duration-300 hover:-translate-y-1 hover:border-[#38bdf8]/50"
            >
              <p className="font-mono text-[10px] tracking-[0.18em] text-[#38bdf8]">
                {spec.index}
              </p>
              <p className="mt-2 font-mono text-sm font-bold tracking-wider text-[#f1f7ff]">
                {spec.value}
              </p>
              <p className="mt-1 text-xs text-[#94a9c4]">{spec.sub}</p>
            </div>
          ))}
        </div>
      </section>

      {/* Section 01 - About the Cell */}
      <section
        id="about"
        aria-labelledby="about-heading"
        className="pt-4"
      >
        <div className="nimbus-glass rounded-2xl p-6 transition duration-300 hover:border-[#38bdf8]/35 sm:p-8">
          <div className="grid gap-6 sm:grid-cols-12">
            <div className="sm:col-span-3">
              <p className="font-mono text-[10px] tracking-[0.2em] text-[#38bdf8]">
                SECTION
              </p>
              <p className="font-display mt-1 text-4xl font-bold text-[#bae6fd] sm:text-5xl">
                {EVENT_CONFIG.about.sectionNumber}
              </p>
              <p className="mt-2 font-mono text-[10px] tracking-[0.18em] text-[#5d728f]">
                {EVENT_CONFIG.about.sectionLabel}
              </p>
            </div>

            <div className="space-y-4 sm:col-span-9">
              <h2
                id="about-heading"
                className="text-xl font-semibold leading-snug text-[#f1f7ff] sm:text-2xl"
              >
                {EVENT_CONFIG.about.heading}
              </h2>

              {EVENT_CONFIG.about.paragraphs.map((paragraph) => (
                <p
                  key={paragraph.slice(0, 24)}
                  className="text-sm leading-relaxed text-[#94a9c4]"
                >
                  {paragraph}
                </p>
              ))}

              {/* Key Metrics Strip */}
              <div className="grid grid-cols-3 gap-4 border-t border-[#38bdf8]/15 pt-5">
                {EVENT_CONFIG.about.stats.map((stat) => (
                  <div key={stat.label}>
                    <p className="font-display text-2xl font-bold text-[#38bdf8] sm:text-3xl">
                      {stat.value}
                    </p>
                    <p className="mt-1 font-mono text-[10px] tracking-[0.16em] text-[#94a9c4]">
                      {stat.label}
                    </p>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      </section>
    </div>
  );
}
