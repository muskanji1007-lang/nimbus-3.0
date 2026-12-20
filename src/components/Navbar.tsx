"use client";

import Image from "next/image";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { EVENT_CONFIG } from "@/config/event";

export function Navbar() {
  const pathname = usePathname();
  const isRegisterPage = pathname === "/register";

  return (
    <header className="sticky top-0 z-50 border-b border-[#22282b] bg-[#0e1113]/95 backdrop-blur-md print:hidden">
      <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-3.5 sm:px-6">
        <Link href="/" className="group flex items-center gap-3">
          <Image
            src="/ccc-logo.png"
            alt="Cloud Computing Cell AKGEC logo"
            width={32}
            height={32}
            className="h-8 w-8 object-contain transition-transform group-hover:scale-105"
            priority
          />
          <span className="font-mono text-xs font-semibold tracking-[0.14em] text-[#edf1ef]">
            {EVENT_CONFIG.organization}
          </span>
        </Link>

        <nav
          aria-label="Primary"
          className="flex items-center gap-5 font-mono text-[11px] tracking-[0.18em] text-[#9aa5a2] sm:gap-7"
        >
          <Link
            href="/#about"
            className="hidden transition hover:text-[#edf1ef] sm:inline"
          >
            ABOUT
          </Link>
          <Link
            href="/#highlights"
            className="hidden transition hover:text-[#edf1ef] sm:inline"
          >
            HIGHLIGHTS
          </Link>
          <Link
            href="/#faq"
            className="hidden transition hover:text-[#edf1ef] sm:inline"
          >
            FAQ
          </Link>
          <Link
            href="/register"
            className={`border px-3.5 py-1.5 transition ${
              isRegisterPage
                ? "border-[#8aa39b] bg-[#8aa39b] font-bold text-[#0d1112]"
                : "border-[#8aa39b]/60 bg-[#8aa39b]/10 text-[#edf1ef] hover:border-[#8aa39b] hover:bg-[#8aa39b] hover:text-[#0d1112]"
            }`}
          >
            REGISTER
          </Link>
        </nav>
      </div>
    </header>
  );
}
