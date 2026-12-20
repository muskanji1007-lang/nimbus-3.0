import { FaqSection } from "@/components/FaqSection";
import { Footer } from "@/components/Footer";
import { HeroAndAbout } from "@/components/HeroAndAbout";
import { HighlightsSection } from "@/components/HighlightsSection";
import { Navbar } from "@/components/Navbar";

export default function Home() {
  return (
    <div id="top" className="relative flex min-h-screen flex-col">
      <div className="pointer-events-none fixed inset-0 -z-10 blueprint-grid" />
      <div className="pointer-events-none fixed inset-0 -z-10 blueprint-vignette" />

      <Navbar />

      <main className="mx-auto w-full max-w-6xl flex-1 space-y-14 px-4 pt-10 sm:px-6 sm:pt-14">
        <HeroAndAbout />
        <HighlightsSection />
        <FaqSection />
      </main>

      <Footer />
    </div>
  );
}
