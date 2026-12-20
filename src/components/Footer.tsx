import Image from "next/image";
import { EVENT_CONFIG } from "@/config/event";

export function Footer() {
  return (
    <footer className="border-t border-[#22282b] bg-[#0b0e10] py-8 print:hidden">
      <div className="mx-auto flex max-w-6xl flex-col items-start justify-between gap-5 px-4 sm:flex-row sm:items-center sm:px-6">
        <div className="flex items-center gap-3">
          <Image
            src="/ccc-logo.png"
            alt="Cloud Computing Cell AKGEC"
            width={28}
            height={28}
            className="h-7 w-7 object-contain opacity-85"
          />
          <div>
            <p className="font-mono text-xs font-semibold tracking-[0.14em] text-[#edf1ef]">
              {EVENT_CONFIG.organization}
            </p>
            <a
              href={`mailto:${EVENT_CONFIG.contactEmail}`}
              className="mt-0.5 inline-block font-mono text-[11px] text-[#66726f] transition hover:text-[#8aa39b]"
            >
              {EVENT_CONFIG.contactEmail}
            </a>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-5 font-mono text-[10px] tracking-[0.16em] text-[#66726f]">
          {EVENT_CONFIG.socials.map((social) => (
            <a
              key={social.label}
              href={social.href}
              target="_blank"
              rel="noreferrer"
              className="transition hover:text-[#edf1ef]"
            >
              {social.label}
            </a>
          ))}
        </div>

        <p className="font-mono text-[10px] tracking-[0.14em] text-[#66726f]">
          {EVENT_CONFIG.copyright}
        </p>
      </div>
    </footer>
  );
}
