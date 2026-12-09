import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "ReelFactory AI — Curiosity.exe Vertical Video Studio",
  description:
    "Zero-investment AI-assisted vertical short-video production platform for Reels and Shorts.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="dark">
      <body className="min-h-screen bg-obsidian text-slate-100 antialiased">
        {children}
      </body>
    </html>
  );
}

