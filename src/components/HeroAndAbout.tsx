"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowRight } from "lucide-react";
import { HoverLetters } from "@/components/HoverLetters";
import { RevealOnScroll } from "@/components/RevealOnScroll";
import SpecularButton from "@/components/SpecularButton";
import { EVENT_CONFIG } from "@/config/event";

export function HeroAndAbout() {
  const router = useRouter();

  return (
    <div className="space-y-20">
      {/* Editorial Hero */}
      <section aria-labelledby="hero-title" className="space-y-8 pt-8 sm:pt-12">
        <p className="animate-fade-up text-xs font-medium tracking-[0.2em] uppercase text-zinc-400">
          Cloud Computing Cell · AKGEC
        </p>

        <div className="animate-fade-up-delay-1 space-y-4">
          <h1
            id="hero-title"
            className="font-display text-5xl font-bold tracking-[-0.035em] sm:text-7xl lg:leading-[0.98]"
          >
            <HoverLetters text={EVENT_CONFIG.eventName} variant="hero" />
          </h1>

          <p className="max-w-xl text-base leading-relaxed text-zinc-400 sm:text-lg">
            {EVENT_CONFIG.heroSubtitle}
          </p>
        </div>

        {/* Specular Primary CTA */}
        <div className="animate-fade-up-delay-2 flex flex-wrap items-center gap-5">
          <SpecularButton
            size="lg"
            radius={14}
            tint="#ffffff"
            tintOpacity={0.07}
            blur={12}
            textColor="#fafafa"
            lineColor="#bae6fd"
            baseColor="#3f3f46"
            intensity={1.15}
            idleIntensity={0.4}
            shineSize={12}
            shineFade={36}
            thickness={1.2}
            glow={1}
            autoAnimate
            speed={0.35}
            onClick={() => router.push("/register")}
          >
            <span>Register Now</span>
            <ArrowRight className="h-4 w-4" />
          </SpecularButton>

          <Link
            href="/#about"
            className="text-sm font-medium text-zinc-400 transition-colors hover:text-white"
          >
            Explore details →
          </Link>
        </div>

        {/* Clean inline event metadata strip (no bento boxes) */}
        <div className="animate-fade-up-delay-3 grid gap-6 border-t border-white/[0.08] pt-7 sm:grid-cols-3">
          <div>
            <p className="text-xs text-zinc-500">Format</p>
            <p className="mt-1 text-sm font-medium text-zinc-100">
              2-Day Hands-on Workshop
            </p>
          </div>
          <div>
            <p className="text-xs text-zinc-500">Venue</p>
            <p className="mt-1 text-sm font-medium text-zinc-100">
              CS / IT Block, AKGEC
            </p>
          </div>
          <div>
            <p className="text-xs text-zinc-500">Eligibility</p>
            <p className="mt-1 text-sm font-medium text-zinc-100">
              1st Year B.Tech Students
            </p>
          </div>
        </div>
      </section>

      {/* About Section */}
      <section
        id="about"
        aria-labelledby="about-heading"
        className="scroll-mt-24"
      >
        <RevealOnScroll>
          <div className="glass-surface glass-surface-hover rounded-2xl p-7 sm:p-9">
            <div className="grid gap-6 sm:grid-cols-12">
              <div className="sm:col-span-4">
                <p className="text-xs font-medium tracking-[0.16em] uppercase text-zinc-500">
                  About the Society
                </p>
                <p className="mt-3 text-xs font-medium tracking-[0.18em] text-zinc-400">
                  THINK · DEVELOP · DEPLOY
                </p>
              </div>

              <div className="space-y-4 sm:col-span-8">
                <h2
                  id="about-heading"
                  className="font-display text-xl font-semibold tracking-tight text-zinc-100 sm:text-2xl"
                >
                  <HoverLetters
                    text={EVENT_CONFIG.about.heading}
                    variant="heading"
                  />
                </h2>

                {EVENT_CONFIG.about.paragraphs.map((paragraph) => (
                  <p
                    key={paragraph.slice(0, 24)}
                    className="text-sm leading-relaxed text-zinc-400"
                  >
                    {paragraph}
                  </p>
                ))}
              </div>
            </div>
          </div>
        </RevealOnScroll>
      </section>
    </div>
  );
}
