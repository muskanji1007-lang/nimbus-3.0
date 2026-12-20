"use client";

import Image from "next/image";
import { EVENT_CONFIG } from "@/config/event";

export function Navbar() {
  return (
    <header className="sticky top-0 z-50 border-b border-[#22282b] bg-[#0e1113]/95 backdrop-blur-md print:hidden">
      <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-3.5 sm:px-6">
        <a href="#top" className="group flex items-center gap-3">
          <Image
            src="/ccc-logo.png"
            alt="Cloud Computing Cell AKGEC logo"
            width={34}
            height={34}
            className="h-8 w-8 object-contain transition-transform group-hover:scale-105"
            priority
          />
          <div className="flex flex-col">
            <span className="font-mono text-[11px] font-semibold tracking-[0.14em] text-[#edf1ef]">
              {EVENT_CONFIG.organization}
            </span>
            <span className="font-mono text-[10px] tracking-[0.16em] text-[#66726f]">
              {EVENT_CONFIG.establishedLine}
            </span>
          </div>
        </a>

        <nav
          aria-label="Primary"
          className="flex items-center gap-5 font-mono text-[11px] tracking-[0.18em] text-[#9aa5a2] sm:gap-7"
        >
          <a href="#about" className="hidden transition hover:text-[#edf1ef] sm:inline">
            ABOUT
          </a>
          <a
            href="#schedule"
            className="hidden transition hover:text-[#edf1ef] sm:inline"
          >
            SCHEDULE
          </a>
          <a
            href="#register"
            className="border border-[#8aa39b]/50 bg-[#8aa39b]/10 px-3 py-1.5 text-[#edf1ef] transition hover:border-[#8aa39b] hover:bg-[#8aa39b] hover:text-[#0d1112]"
          >
            REGISTER
          </a>
        </nav>
      </div>
    </header>
  );
}
