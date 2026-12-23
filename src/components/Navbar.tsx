"use client";

import Image from "next/image";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { EVENT_CONFIG } from "@/config/event";

export function Navbar() {
  const pathname = usePathname();
  const isRegisterPage = pathname === "/register";

  return (
    <header className="sticky top-0 z-50 border-b border-[#38bdf8]/15 bg-[#03060c]/80 backdrop-blur-xl print:hidden">
      <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-3.5 sm:px-6">
        <Link href="/" className="group flex items-center gap-3">
          <Image
            src="/ccc-logo.png"
            alt="Cloud Computing Cell AKGEC logo"
            width={32}
            height={32}
            className="h-8 w-8 object-contain transition-transform duration-300 group-hover:scale-105"
            priority
          />
          <span className="font-mono text-xs font-semibold tracking-[0.14em] text-[#f1f7ff]">
            {EVENT_CONFIG.organization}
          </span>
        </Link>

        <nav
          aria-label="Primary"
          className="flex items-center gap-5 font-mono text-[11px] tracking-[0.16em] text-[#94a9c4] sm:gap-7"
        >
          <Link
            href="/#about"
            className="hidden transition duration-200 hover:text-[#38bdf8] sm:inline"
          >
            ABOUT
          </Link>
          <Link
            href="/#highlights"
            className="hidden transition duration-200 hover:text-[#38bdf8] sm:inline"
          >
            HIGHLIGHTS
          </Link>
          <Link
            href="/#faq"
            className="hidden transition duration-200 hover:text-[#38bdf8] sm:inline"
          >
            FAQ
          </Link>
          <Link
            href="/register"
            className={`cta-sheen rounded-lg px-4 py-2 font-bold transition duration-200 ${
              isRegisterPage
                ? "bg-[#5cd0ff] text-[#03101c] shadow-[0_0_24px_rgba(46,184,255,0.45)]"
                : "bg-[#2eb8ff] text-[#03101c] shadow-[0_0_20px_rgba(46,184,255,0.28)] hover:bg-[#5cd0ff] hover:shadow-[0_0_28px_rgba(46,184,255,0.5)]"
            }`}
          >
            REGISTER
          </Link>
        </nav>
      </div>
    </header>
  );
}
