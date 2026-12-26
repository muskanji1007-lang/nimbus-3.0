import Link from "next/link";
import { ArrowLeft, Mail, MapPin } from "lucide-react";
import { Footer } from "@/components/Footer";
import { HoverLetters } from "@/components/HoverLetters";
import { MeshBackground } from "@/components/MeshBackground";
import { Navbar } from "@/components/Navbar";
import { RegisterCard } from "@/components/RegisterCard";
import { EVENT_CONFIG } from "@/config/event";

export default function RegisterPage() {
  return (
    <div id="top" className="relative flex min-h-screen flex-col">
      <MeshBackground />

      <Navbar />

      <main className="mx-auto flex w-full max-w-6xl flex-1 flex-col justify-center px-4 py-10 sm:px-6 sm:py-14">
        <div className="animate-fade-up mb-8">
          <Link
            href="/"
            className="inline-flex items-center gap-2 text-xs font-medium text-[#8e9bb0] transition hover:text-white"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to Overview
          </Link>
        </div>

        <div className="grid items-center gap-12 lg:grid-cols-12">
          {/* Left: Minimal Figma Hero Context */}
          <div className="animate-fade-up space-y-6 lg:col-span-5">
            <div className="inline-flex items-center gap-2 rounded-full border border-white/10 bg-[#090d15]/90 px-3.5 py-1.5 text-[11px] font-medium tracking-[0.14em] text-[#7dd3fc]">
              <span className="h-1.5 w-1.5 rounded-full bg-[#2eb8ff]" />
              TECHNICAL SOCIETY · {EVENT_CONFIG.shortOrg}
            </div>

            <div>
              <h1 className="font-display animate-title-glow text-4xl font-black tracking-wider sm:text-5xl">
                <HoverLetters text={EVENT_CONFIG.eventName} variant="hero" />
              </h1>
              <p className="mt-3 text-xs font-semibold tracking-[0.22em] text-[#f3f6fa]">
                {EVENT_CONFIG.tagline}
              </p>
              <p className="mt-3 max-w-md text-sm leading-relaxed text-[#8e9bb0]">
                Exclusively for 1st Year B.Tech students at AKGEC. Fill your
                details to generate your official{" "}
                <span className="text-[#f3f6fa]">@akgec.ac.in</span> email and
                reserve your seat.
              </p>
            </div>

            {/* Two clean rounded pills matching senior's Figma layout */}
            <div className="max-w-sm space-y-2.5">
              <div className="flex items-center gap-3 rounded-xl border border-white/[0.08] bg-[#090d15]/90 px-4 py-3 text-xs text-[#8e9bb0]">
                <MapPin className="h-4 w-4 shrink-0 text-[#2eb8ff]" />
                <span>CS / IT Block, AKGEC · 1st Year B.Tech</span>
              </div>
              <a
                href={`mailto:${EVENT_CONFIG.contactEmail}`}
                className="flex items-center gap-3 rounded-xl border border-white/[0.08] bg-[#090d15]/90 px-4 py-3 text-xs text-[#8e9bb0] transition hover:border-white/20 hover:text-white"
              >
                <Mail className="h-4 w-4 shrink-0 text-[#2eb8ff]" />
                <span>{EVENT_CONFIG.contactEmail}</span>
              </a>
            </div>
          </div>

          {/* Right: 2-Step Registration Portal */}
          <div className="lg:col-span-7">
            <RegisterCard />
          </div>
        </div>
      </main>

      <Footer />
    </div>
  );
}
