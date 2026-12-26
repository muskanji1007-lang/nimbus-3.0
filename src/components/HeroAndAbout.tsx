import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { HoverLetters } from "@/components/HoverLetters";
import { RevealOnScroll } from "@/components/RevealOnScroll";
import { EVENT_CONFIG } from "@/config/event";

export function HeroAndAbout() {
  return (
    <div className="space-y-16">
      {/* Hero Header */}
      <section aria-labelledby="hero-title" className="space-y-6 pt-6">
        <div className="animate-fade-up inline-flex items-center gap-2 rounded-full border border-white/10 bg-[#090d15]/90 px-3.5 py-1.5 text-[11px] font-medium tracking-[0.14em] text-[#7dd3fc]">
          <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-[#2eb8ff]" />
          TECHNICAL SOCIETY · {EVENT_CONFIG.shortOrg}
        </div>

        <div className="animate-fade-up-delay-1">
          <h1
            id="hero-title"
            className="font-display animate-title-glow text-5xl font-black tracking-wider sm:text-6xl lg:text-[4.5rem] lg:leading-[1.02]"
          >
            <HoverLetters text={EVENT_CONFIG.eventName} variant="hero" />
          </h1>
          <p className="mt-3 text-xs font-semibold tracking-[0.22em] text-[#8e9bb0]">
            {EVENT_CONFIG.tagline}
          </p>
          <p className="mt-4 max-w-2xl text-base leading-relaxed text-[#8e9bb0] sm:text-lg">
            {EVENT_CONFIG.heroSubtitle}
          </p>
        </div>

        {/* Primary Action */}
        <div className="animate-fade-up-delay-2 flex flex-wrap items-center gap-3.5">
          <Link
            href="/register"
            className="group inline-flex items-center gap-2 rounded-lg bg-[#2eb8ff] px-6 py-3 text-xs font-bold tracking-[0.08em] text-[#03101c] transition duration-200 hover:-translate-y-0.5 hover:bg-[#56c7ff]"
          >
            Register Now
            <ArrowRight className="h-4 w-4 transition-transform duration-200 group-hover:translate-x-1" />
          </Link>
          <Link
            href="/#about"
            className="rounded-lg border border-white/10 bg-[#090d15]/90 px-5 py-3 text-xs font-medium text-[#8e9bb0] transition duration-200 hover:-translate-y-0.5 hover:border-white/25 hover:text-white"
          >
            Learn More
          </Link>
        </div>

        {/* 3-Column Event Specs */}
        <div className="animate-fade-up-delay-3 grid gap-4 pt-2 sm:grid-cols-3">
          {EVENT_CONFIG.specs.map((spec) => (
            <div
              key={spec.index}
              className="figma-card rounded-xl p-5 transition duration-300 hover:-translate-y-1 hover:border-[#2eb8ff]/40"
            >
              <p className="text-[11px] font-medium tracking-[0.12em] text-[#2eb8ff]">
                {spec.index}
              </p>
              <p className="mt-2 text-sm font-semibold text-[#f3f6fa]">
                {spec.value}
              </p>
              <p className="mt-1 text-xs text-[#8e9bb0]">{spec.sub}</p>
            </div>
          ))}
        </div>
      </section>

      {/* About Section */}
      <section
        id="about"
        aria-labelledby="about-heading"
        className="scroll-mt-24 pt-4"
      >
        <RevealOnScroll>
          <div className="figma-card rounded-2xl p-6 transition duration-300 hover:border-white/15 sm:p-8">
            <div className="grid gap-6 sm:grid-cols-12">
              <div className="sm:col-span-3">
                <p className="text-[11px] font-medium tracking-[0.16em] text-[#2eb8ff]">
                  ABOUT
                </p>
                <p className="font-display mt-1 text-4xl font-bold text-[#f3f6fa] sm:text-5xl">
                  {EVENT_CONFIG.about.sectionNumber}
                </p>
                <p className="mt-2 text-[11px] tracking-[0.14em] text-[#58657a]">
                  {EVENT_CONFIG.about.sectionLabel}
                </p>
              </div>

              <div className="space-y-4 sm:col-span-9">
                <h2
                  id="about-heading"
                  className="text-xl font-semibold leading-snug text-[#f3f6fa] sm:text-2xl"
                >
                  <HoverLetters
                    text={EVENT_CONFIG.about.heading}
                    variant="heading"
                  />
                </h2>

                {EVENT_CONFIG.about.paragraphs.map((paragraph) => (
                  <p
                    key={paragraph.slice(0, 24)}
                    className="text-sm leading-relaxed text-[#8e9bb0]"
                  >
                    {paragraph}
                  </p>
                ))}

                <div className="grid grid-cols-3 gap-4 border-t border-white/[0.07] pt-5">
                  {EVENT_CONFIG.about.stats.map((stat) => (
                    <div key={stat.label}>
                      <p className="font-display text-2xl font-bold text-[#2eb8ff] sm:text-3xl">
                        {stat.value}
                      </p>
                      <p className="mt-1 text-[11px] tracking-[0.12em] text-[#8e9bb0]">
                        {stat.label}
                      </p>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </RevealOnScroll>
      </section>
    </div>
  );
}
