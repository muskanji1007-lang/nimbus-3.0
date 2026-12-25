"use client";

import { useEffect, type MouseEvent } from "react";
import Image from "next/image";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { EVENT_CONFIG } from "@/config/event";

const NAV_SECTIONS = [
  { id: "about", label: "About" },
  { id: "highlights", label: "Highlights" },
  { id: "faq", label: "FAQ" },
] as const;

function scrollToSectionById(id: string) {
  const el = document.getElementById(id);
  if (!el) return;
  el.scrollIntoView({ behavior: "smooth", block: "start" });
}

export function Navbar() {
  const pathname = usePathname();
  const router = useRouter();
  const isRegisterPage = pathname === "/register";

  // Ensure cross-page navigation to /#about, /#highlights, /#faq lands cleanly
  useEffect(() => {
    if (pathname !== "/") return;
    const hash = window.location.hash.replace(/^#/, "");
    if (!hash) return;

    const timer = window.setTimeout(() => {
      scrollToSectionById(hash);
    }, 120);

    return () => window.clearTimeout(timer);
  }, [pathname]);

  const handleSectionClick = (
    e: MouseEvent<HTMLAnchorElement>,
    sectionId: string
  ) => {
    e.preventDefault();
    if (pathname === "/") {
      window.history.pushState(null, "", `/#${sectionId}`);
      scrollToSectionById(sectionId);
      return;
    }

    router.push(`/#${sectionId}`, { scroll: false });
  };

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
          {NAV_SECTIONS.map((section) => (
            <a
              key={section.id}
              href={`/#${section.id}`}
              onClick={(e) => handleSectionClick(e, section.id)}
              className="hidden cursor-pointer transition hover:text-white sm:inline"
            >
              {section.label}
            </a>
          ))}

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
