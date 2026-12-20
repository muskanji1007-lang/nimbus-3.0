import Image from "next/image";
import Link from "next/link";
import { ArrowLeft, Mail } from "lucide-react";
import { Footer } from "@/components/Footer";
import { Navbar } from "@/components/Navbar";
import { RegisterCard } from "@/components/RegisterCard";
import { EVENT_CONFIG } from "@/config/event";

export default function RegisterPage() {
  return (
    <div id="top" className="relative flex min-h-screen flex-col">
      <div className="pointer-events-none fixed inset-0 -z-10 blueprint-grid" />
      <div className="pointer-events-none fixed inset-0 -z-10 blueprint-vignette" />

      <Navbar />

      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-10 sm:px-6 sm:py-14">
        <div className="mb-8">
          <Link
            href="/"
            className="inline-flex items-center gap-2 font-mono text-[11px] tracking-[0.16em] text-[#9aa5a2] transition hover:text-[#edf1ef]"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            BACK TO OVERVIEW
          </Link>
        </div>

        <div className="grid items-start gap-10 lg:grid-cols-12">
          {/* Left: Event & Society Context */}
          <div className="space-y-7 lg:col-span-5">
            <div className="flex items-center gap-3.5">
              <Image
                src="/ccc-logo.png"
                alt="Cloud Computing Cell AKGEC"
                width={44}
                height={44}
                className="h-11 w-11 object-contain"
              />
              <div>
                <p className="font-mono text-[10px] tracking-[0.18em] text-[#8aa39b]">
                  {EVENT_CONFIG.organization}
                </p>
                <h1 className="mt-1 text-3xl font-extrabold tracking-tight text-[#edf1ef] sm:text-4xl">
                  {EVENT_CONFIG.eventName}
                </h1>
              </div>
            </div>

            <p className="text-sm leading-relaxed text-[#9aa5a2]">
              Registration for {EVENT_CONFIG.eventName} is open exclusively for
              1st Year B.Tech students at AKGEC. Enter your full name and
              student number to auto-generate your official{" "}
              <span className="font-mono text-[#edf1ef]">@akgec.ac.in</span>{" "}
              email.
            </p>

            <div className="divide-y divide-[#1e2427] border border-[#2a3235] bg-[#131719]">
              {EVENT_CONFIG.specs.map((spec) => (
                <div
                  key={spec.index}
                  className="flex items-center justify-between gap-4 px-4 py-3"
                >
                  <span className="font-mono text-[10px] tracking-[0.16em] text-[#66726f]">
                    {spec.index}
                  </span>
                  <span className="font-mono text-xs font-semibold text-[#edf1ef]">
                    {spec.value}
                  </span>
                </div>
              ))}
            </div>

            <div className="border border-[#2a3235] bg-[#101416] p-4">
              <p className="font-mono text-[10px] tracking-[0.16em] text-[#66726f]">
                NEED HELP?
              </p>
              <a
                href={`mailto:${EVENT_CONFIG.contactEmail}`}
                className="mt-2 inline-flex items-center gap-2 font-mono text-xs text-[#8aa39b] transition hover:text-[#edf1ef]"
              >
                <Mail className="h-3.5 w-3.5" />
                {EVENT_CONFIG.contactEmail}
              </a>
            </div>

            <p className="font-mono text-[11px] tracking-[0.22em] text-[#66726f]">
              {EVENT_CONFIG.tagline}
            </p>
          </div>

          {/* Right: Registration Form Card */}
          <div className="lg:col-span-7">
            <RegisterCard />
          </div>
        </div>
      </main>

      <Footer />
    </div>
  );
}
