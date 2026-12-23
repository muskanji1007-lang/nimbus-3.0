import Image from "next/image";
import Link from "next/link";
import { EVENT_CONFIG } from "@/config/event";

export function Footer() {
  return (
    <footer className="border-t border-[#38bdf8]/15 bg-[#03060c]/90 py-8 backdrop-blur-md print:hidden">
      <div className="mx-auto flex max-w-6xl flex-col items-start justify-between gap-5 px-4 sm:flex-row sm:items-center sm:px-6">
        <Link href="/" className="group flex items-center gap-3">
          <Image
            src="/ccc-logo.png"
            alt="Cloud Computing Cell AKGEC"
            width={28}
            height={28}
            className="h-7 w-7 object-contain opacity-90 transition-transform duration-300 group-hover:scale-105"
          />
          <div>
            <p className="font-mono text-xs font-semibold tracking-[0.14em] text-[#f1f7ff]">
              {EVENT_CONFIG.organization}
            </p>
            <span className="mt-0.5 block font-mono text-[11px] text-[#5d728f]">
              {EVENT_CONFIG.contactEmail}
            </span>
          </div>
        </Link>

        <div className="flex flex-wrap items-center gap-5 font-mono text-[10px] tracking-[0.16em] text-[#94a9c4]">
          {EVENT_CONFIG.socials.map((social) => (
            <a
              key={social.label}
              href={social.href}
              target="_blank"
              rel="noreferrer"
              className="transition duration-200 hover:text-[#38bdf8]"
            >
              {social.label}
            </a>
          ))}
        </div>

        <p className="font-mono text-[10px] tracking-[0.14em] text-[#5d728f]">
          {EVENT_CONFIG.copyright}
        </p>
      </div>
    </footer>
  );
}
