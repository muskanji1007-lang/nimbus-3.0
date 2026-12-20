import { Footer } from "@/components/Footer";
import { HeroAndAbout } from "@/components/HeroAndAbout";
import { Navbar } from "@/components/Navbar";
import { RegisterCard } from "@/components/RegisterCard";
import { ScheduleSection } from "@/components/ScheduleSection";

export default function Home() {
  return (
    <div id="top" className="relative flex min-h-screen flex-col">
      {/* Architectural Blueprint Grid + Vignette */}
      <div className="pointer-events-none fixed inset-0 -z-10 blueprint-grid" />
      <div className="pointer-events-none fixed inset-0 -z-10 blueprint-vignette" />

      <Navbar />

      <main className="mx-auto w-full max-w-6xl flex-1 px-4 pt-10 sm:px-6 sm:pt-12">
        {/* Asymmetric Two-Column Stitch Layout: Editorial + Specs (Left) | Sticky Register Form (Right) */}
        <div className="grid items-start gap-10 lg:grid-cols-12 lg:gap-10">
          <div className="lg:col-span-7">
            <HeroAndAbout />
          </div>

          <div className="lg:col-span-5">
            <RegisterCard />
          </div>
        </div>

        {/* Full-Width Schedule Program */}
        <div className="mt-14">
          <ScheduleSection />
        </div>
      </main>

      <Footer />
    </div>
  );
}
