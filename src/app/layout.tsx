import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import "./globals.css";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: "NIMBUS 3.0 | Cloud Computing Cell, AKGEC",
  description:
    "Official registration portal for NIMBUS 3.0 — a technical event on cloud, DevOps, and infrastructure by Cloud Computing Cell, AKGEC Ghaziabad.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}
    >
      <body className="min-h-full flex flex-col bg-[#0e1113] text-[#edf1ef] selection:bg-[#8aa39b]/30 selection:text-white">
        {children}
      </body>
    </html>
  );
}
