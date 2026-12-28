import type { Metadata } from "next";
import { MeshBackground } from "@/components/MeshBackground";
import { RegisterView } from "@/components/RegisterView";
import { EVENT_CONFIG } from "@/config/event";

export const metadata: Metadata = {
  title: `${EVENT_CONFIG.eventName} Registration | ${EVENT_CONFIG.shortOrg}`,
  description: `Embeddable registration portal for ${EVENT_CONFIG.eventName} — ${EVENT_CONFIG.organization}.`,
};

export default function RegisterEmbedPage() {
  return (
    <div className="relative flex min-h-screen flex-col">
      <MeshBackground />
      <RegisterView showBackLink={false} isEmbed />
    </div>
  );
}
