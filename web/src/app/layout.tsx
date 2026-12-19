import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import { Suspense } from "react";
import { Shell } from "@/components/shell";
import { LiveProvider } from "@/lib/live";
import "./globals.css";

const geistSans = Geist({ variable: "--font-geist-sans", subsets: ["latin"] });
const geistMono = Geist_Mono({ variable: "--font-geist-mono", subsets: ["latin"] });

export const metadata: Metadata = {
  title: "AgentOps Guard · Operations console",
  description: "Supervised multi-agent incident handling on HDFS logs",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" className={`${geistSans.variable} ${geistMono.variable} antialiased`}>
      <body>
        <Suspense fallback={<div className="min-h-screen bg-bg" />}>
          <LiveProvider>
            <Shell>{children}</Shell>
          </LiveProvider>
        </Suspense>
      </body>
    </html>
  );
}
