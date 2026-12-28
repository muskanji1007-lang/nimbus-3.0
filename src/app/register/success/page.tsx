import type { Metadata } from "next";
import { Footer } from "@/components/Footer";
import { MeshBackground } from "@/components/MeshBackground";
import { Navbar } from "@/components/Navbar";
import { SuccessView } from "@/components/SuccessView";
import { EVENT_CONFIG } from "@/config/event";

export const metadata: Metadata = {
  title: `Registration Successful | ${EVENT_CONFIG.eventName}`,
  description: `Confirmed registration pass and event schedule for ${EVENT_CONFIG.eventName}.`,
};

export default function RegisterSuccessPage() {
  return (
    <div className="relative flex min-h-screen flex-col">
      <MeshBackground />
      <Navbar />
      <main className="mx-auto flex w-full max-w-5xl flex-1 flex-col justify-center px-5 py-10 sm:px-6 sm:py-14">
        <SuccessView />
      </main>
      <Footer />
    </div>
  );
}
