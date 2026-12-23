import type { Metadata } from "next";
import { Geist, Geist_Mono, Orbitron } from "next/font/google";
import "./globals.css";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

const orbitron = Orbitron({
  variable: "--font-orbitron",
  subsets: ["latin"],
  weight: ["700", "800", "900"],
});

export const metadata: Metadata = {
  title: "NIMBUS 3.0 | Cloud Computing Cell, AKGEC",
  description:
    "Official registration portal for NIMBUS 3.0 — a technical event on cloud, DevOps, and infrastructure by Cloud Computing Cell, AKGEC.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      data-scroll-behavior="smooth"
      className={`${geistSans.variable} ${geistMono.variable} ${orbitron.variable} h-full antialiased`}
    >
      <body className="min-h-full flex flex-col bg-[#03060c] text-[#f1f7ff] selection:bg-[#2eb8ff]/30 selection:text-white">
        {children}
      </body>
    </html>
  );
}
