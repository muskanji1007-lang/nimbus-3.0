import Image from "next/image";
import Link from "next/link";
import { EVENT_CONFIG } from "@/config/event";

export function Footer() {
  return (
    <footer className="border-t border-white/[0.08] bg-black/90 py-8 backdrop-blur-xl print:hidden">
      <div className="mx-auto flex max-w-5xl flex-col items-start justify-between gap-5 px-5 sm:flex-row sm:items-center sm:px-6">
        <Link href="/" className="flex items-center gap-3">
          <Image
            src="/ccc-logo.png"
            alt="Cloud Computing Cell AKGEC"
            width={24}
            height={24}
            className="h-6 w-6 object-contain opacity-85"
          />
          <div>
            <p className="text-xs font-medium text-zinc-200">
              Cloud Computing Cell · AKGEC
            </p>
            <span className="mt-0.5 block text-[11px] text-zinc-500">
              {EVENT_CONFIG.contactEmail}
            </span>
          </div>
        </Link>

        <div className="flex flex-wrap items-center gap-5 text-xs text-zinc-400">
          {EVENT_CONFIG.socials.map((social) => (
            <a
              key={social.label}
              href={social.href}
              target="_blank"
              rel="noreferrer"
              className="capitalize transition-colors hover:text-white"
            >
              {social.label.toLowerCase()}
            </a>
          ))}
        </div>

        <p className="text-xs text-zinc-500">{EVENT_CONFIG.copyright}</p>
      </div>
    </footer>
  );
}
