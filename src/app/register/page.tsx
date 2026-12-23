import Image from "next/image";
import Link from "next/link";
import { ArrowLeft, Mail, Sparkles } from "lucide-react";
import { Footer } from "@/components/Footer";
import { MeshBackground } from "@/components/MeshBackground";
import { Navbar } from "@/components/Navbar";
import { RegisterCard } from "@/components/RegisterCard";
import { EVENT_CONFIG } from "@/config/event";

export default function RegisterPage() {
  return (
    <div id="top" className="relative flex min-h-screen flex-col">
      <MeshBackground />

      <Navbar />

      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-10 sm:px-6 sm:py-14">
        <div className="animate-fade-up mb-8">
          <Link
            href="/"
            className="inline-flex items-center gap-2 font-mono text-[11px] tracking-[0.16em] text-[#94a9c4] transition hover:text-[#38bdf8]"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            BACK TO OVERVIEW
          </Link>
        </div>

        <div className="grid items-start gap-10 lg:grid-cols-12">
          {/* Left: Senior Figma Hero Context */}
          <div className="animate-fade-up space-y-6 lg:col-span-5">
            <div className="inline-flex items-center gap-2 rounded-full border border-[#38bdf8]/35 bg-[#09182c]/85 px-3.5 py-1.5 font-mono text-[11px] tracking-[0.14em] text-[#7dd3fc]">
              <Sparkles className="h-3.5 w-3.5 text-[#38bdf8]" />
              TECHNICAL SOCIETY · {EVENT_CONFIG.shortOrg}
            </div>

            <div className="flex items-center gap-4">
              <Image
                src="/ccc-logo.png"
                alt="Cloud Computing Cell AKGEC"
                width={46}
                height={46}
                className="h-11 w-11 object-contain"
              />
              <h1 className="font-display bg-gradient-to-r from-white via-[#bae6fd] to-[#2eb8ff] bg-clip-text text-3xl font-black tracking-wider text-transparent sm:text-4xl">
                {EVENT_CONFIG.eventName}
              </h1>
            </div>

            <p className="font-mono text-xs font-semibold tracking-[0.22em] text-[#38bdf8]">
              {EVENT_CONFIG.tagline}
            </p>

            <p className="text-sm leading-relaxed text-[#94a9c4]">
              Exclusively for 1st Year B.Tech students at AKGEC. Enter your
              Full Name and Student Number to auto-generate your{" "}
              <span className="font-mono text-[#7dd3fc]">@akgec.ac.in</span>{" "}
              email and claim your pass.
            </p>

            <div className="nimbus-glass divide-y divide-[#38bdf8]/15 overflow-hidden rounded-xl">
              {EVENT_CONFIG.specs.map((spec) => (
                <div
                  key={spec.index}
                  className="flex items-center justify-between gap-4 px-4 py-3"
                >
                  <span className="font-mono text-[10px] tracking-[0.16em] text-[#5d728f]">
                    {spec.index}
                  </span>
                  <span className="font-mono text-xs font-semibold text-[#f1f7ff]">
                    {spec.value}
                  </span>
                </div>
              ))}
            </div>

            <div className="nimbus-glass rounded-xl p-4">
              <p className="font-mono text-[10px] tracking-[0.16em] text-[#5d728f]">
                NEED HELP?
              </p>
              <a
                href={`mailto:${EVENT_CONFIG.contactEmail}`}
                className="mt-2 inline-flex items-center gap-2 font-mono text-xs text-[#7dd3fc] transition hover:text-white"
              >
                <Mail className="h-3.5 w-3.5 text-[#38bdf8]" />
                {EVENT_CONFIG.contactEmail}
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
