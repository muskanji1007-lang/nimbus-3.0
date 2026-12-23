"use client";

import Image from "next/image";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { EVENT_CONFIG } from "@/config/event";

export function Navbar() {
  const pathname = usePathname();
  const isRegisterPage = pathname === "/register";

  return (
    <header className="sticky top-0 z-50 border-b border-white/[0.07] bg-black/80 backdrop-blur-md print:hidden">
      <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-3.5 sm:px-6">
        <Link href="/" className="group flex items-center gap-3">
          <Image
            src="/ccc-logo.png"
            alt="Cloud Computing Cell AKGEC logo"
            width={30}
            height={30}
            className="h-7 w-7 object-contain transition-transform duration-200 group-hover:scale-105"
            priority
          />
          <span className="text-xs font-semibold tracking-[0.12em] text-[#f3f6fa]">
            {EVENT_CONFIG.organization}
          </span>
        </Link>

        <nav
          aria-label="Primary"
          className="flex items-center gap-5 text-xs tracking-[0.1em] text-[#8e9bb0] sm:gap-7"
        >
          <Link
            href="/#about"
            className="hidden transition hover:text-white sm:inline"
          >
            About
          </Link>
          <Link
            href="/#highlights"
            className="hidden transition hover:text-white sm:inline"
          >
            Highlights
          </Link>
          <Link
            href="/#faq"
            className="hidden transition hover:text-white sm:inline"
          >
            FAQ
          </Link>
          {!isRegisterPage && (
            <Link
              href="/register"
              className="rounded-lg bg-[#2eb8ff] px-4 py-1.5 font-semibold text-[#03101c] transition hover:bg-[#56c7ff]"
            >
              Register
            </Link>
          )}
        </nav>
      </div>
    </header>
  );
}
