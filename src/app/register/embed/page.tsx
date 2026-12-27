import type { Metadata } from "next";
import { RegisterCard } from "@/components/RegisterCard";
import { EVENT_CONFIG } from "@/config/event";

export const metadata: Metadata = {
  title: `${EVENT_CONFIG.eventName} Registration | ${EVENT_CONFIG.shortOrg}`,
  description: `Embeddable registration form for ${EVENT_CONFIG.eventName} — ${EVENT_CONFIG.organization}.`,
};

export default function RegisterEmbedPage() {
  return (
    <main className="flex min-h-screen w-full items-start justify-center bg-black px-3 py-4 sm:px-5 sm:py-6">
      <div className="my-auto w-full max-w-xl">
        <RegisterCard />
      </div>
    </main>
  );
}
