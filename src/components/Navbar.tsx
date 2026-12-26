"use client";

import { useEffect, type MouseEvent } from "react";
import Image from "next/image";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import SpecularButton from "@/components/SpecularButton";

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
    <header className="sticky top-0 z-50 border-b border-white/[0.08] bg-black/75 backdrop-blur-xl print:hidden">
      <div className="mx-auto flex max-w-5xl items-center justify-between px-5 py-3.5 sm:px-6">
        <Link href="/" className="group flex items-center gap-3">
          <Image
            src="/ccc-logo.png"
            alt="Cloud Computing Cell AKGEC logo"
            width={28}
            height={28}
            className="h-7 w-7 object-contain transition-transform duration-200 group-hover:scale-105"
            priority
          />
          <span className="text-sm font-medium tracking-tight text-zinc-100">
            Cloud Computing Cell
          </span>
        </Link>

        <nav
          aria-label="Primary"
          className="flex items-center gap-5 text-sm text-zinc-400 sm:gap-7"
        >
          {NAV_SECTIONS.map((section) => (
            <a
              key={section.id}
              href={`/#${section.id}`}
              onClick={(e) => handleSectionClick(e, section.id)}
              className="hidden cursor-pointer transition-colors hover:text-white sm:inline"
            >
              {section.label}
            </a>
          ))}

          {!isRegisterPage && (
            <SpecularButton
              size="sm"
              radius={10}
              tint="#ffffff"
              tintOpacity={0.07}
              blur={10}
              textColor="#f4f4f5"
              lineColor="#e0f2fe"
              baseColor="#3f3f46"
              intensity={1}
              idleIntensity={0.4}
              shineSize={12}
              shineFade={34}
              thickness={1.1}
              glow={0.9}
              onClick={() => router.push("/register")}
            >
              Register
            </SpecularButton>
          )}
        </nav>
      </div>
    </header>
  );
}
