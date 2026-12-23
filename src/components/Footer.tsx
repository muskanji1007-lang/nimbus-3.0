import Image from "next/image";
import Link from "next/link";
import { EVENT_CONFIG } from "@/config/event";

export function Footer() {
  return (
    <footer className="border-t border-white/[0.07] bg-black py-8 print:hidden">
      <div className="mx-auto flex max-w-6xl flex-col items-start justify-between gap-5 px-4 sm:flex-row sm:items-center sm:px-6">
        <Link href="/" className="flex items-center gap-3">
          <Image
            src="/ccc-logo.png"
            alt="Cloud Computing Cell AKGEC"
            width={26}
            height={26}
            className="h-6 w-6 object-contain opacity-85"
          />
          <div>
            <p className="text-xs font-semibold tracking-[0.1em] text-[#f3f6fa]">
              {EVENT_CONFIG.organization}
            </p>
            <span className="mt-0.5 block text-[11px] text-[#58657a]">
              {EVENT_CONFIG.contactEmail}
            </span>
          </div>
        </Link>

        <div className="flex flex-wrap items-center gap-5 text-xs text-[#8e9bb0]">
          {EVENT_CONFIG.socials.map((social) => (
            <a
              key={social.label}
              href={social.href}
              target="_blank"
              rel="noreferrer"
              className="transition hover:text-white"
            >
              {social.label}
            </a>
          ))}
        </div>

        <p className="text-[11px] text-[#58657a]">{EVENT_CONFIG.copyright}</p>
      </div>
    </footer>
  );
}
