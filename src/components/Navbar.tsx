"use client";

import { EVENT_CONFIG } from "@/config/event";
import { isMockApiEnabled } from "@/lib/api/config";

export function Navbar() {
  const mockMode = isMockApiEnabled();

  return (
    <header className="sticky top-0 z-50 border-b border-[#22282b] bg-[#0e1113]/90 backdrop-blur-md print:hidden">
      <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-3.5 sm:px-6">
        <a href="#top" className="group flex items-center gap-3">
          <span
            aria-hidden="true"
            className="h-2.5 w-2.5 border border-[#8aa39b] bg-[#8aa39b]/25 transition group-hover:bg-[#8aa39b]"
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

        <div className="flex items-center gap-6">
          <nav
            aria-label="Primary"
            className="hidden items-center gap-6 font-mono text-[11px] tracking-[0.18em] text-[#9aa5a2] sm:flex"
          >
            <a
              href="#about"
              className="transition hover:text-[#edf1ef]"
            >
              ABOUT
            </a>
            <a
              href="#schedule"
              className="transition hover:text-[#edf1ef]"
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

          <span
            title={
              mockMode
                ? "Running with local mock adapter until backend API URL is configured"
                : "Connected to live backend API"
            }
            className={`inline-flex items-center gap-1.5 border px-2 py-1 font-mono text-[10px] tracking-wider ${
              mockMode
                ? "border-[#2a3235] bg-[#131719] text-[#9aa5a2]"
                : "border-[#8aa39b]/40 bg-[#8aa39b]/10 text-[#8aa39b]"
            }`}
          >
            <span
              className={`h-1.5 w-1.5 rounded-full ${
                mockMode ? "bg-amber-400/80" : "bg-[#8aa39b]"
              }`}
            />
            {mockMode ? "MOCK_API" : "LIVE_API"}
          </span>
        </div>
      </div>
    </header>
  );
}
