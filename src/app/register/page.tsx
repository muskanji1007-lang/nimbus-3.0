import Link from "next/link";
import { ArrowLeft } from "lucide-react";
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

      <main className="mx-auto flex w-full max-w-5xl flex-1 flex-col justify-center px-5 py-10 sm:px-6 sm:py-14">
        <div className="animate-fade-up mb-8">
          <Link
            href="/"
            className="inline-flex items-center gap-2 text-xs font-medium text-zinc-400 transition-colors hover:text-white"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to overview
          </Link>
        </div>

        <div className="grid items-start gap-12 lg:grid-cols-12">
          {/* Left: Clean Editorial Context */}
          <div className="animate-fade-up space-y-6 pt-2 lg:col-span-5">
            <p className="text-xs font-medium tracking-[0.18em] uppercase text-zinc-400">
              Cloud Computing Cell · AKGEC
            </p>

            <div>
              <h1 className="font-display text-4xl font-bold tracking-[-0.03em] sm:text-5xl">
                <HoverLetters text={EVENT_CONFIG.eventName} variant="hero" />
              </h1>
              <p className="mt-3 text-xs font-medium tracking-[0.2em] text-zinc-500">
                {EVENT_CONFIG.tagline}
              </p>
              <p className="mt-4 max-w-md text-sm leading-relaxed text-zinc-400">
                Open exclusively for 1st Year B.Tech students at AKGEC. Enter
                your name and student number to generate your{" "}
                <span className="text-zinc-200">@akgec.ac.in</span> email and
                verify with OTP.
              </p>
            </div>

            <div className="space-y-1.5 border-t border-white/[0.08] pt-5 text-xs text-zinc-400">
              <p>CS / IT Block · AKGEC Campus</p>
              <a
                href={`mailto:${EVENT_CONFIG.contactEmail}`}
                className="inline-block text-zinc-300 transition-colors hover:text-white"
              >
                {EVENT_CONFIG.contactEmail}
              </a>
            </div>
          </div>

          {/* Right: Smoked-Glass 2-Step Form */}
          <div className="lg:col-span-7">
            <RegisterCard />
          </div>
        </div>
      </main>

      <Footer />
    </div>
  );
}
