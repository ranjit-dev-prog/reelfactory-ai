import type { Metadata } from "next";
import "./globals.css";
import { SaaSProvider } from "@/components/SaaSProvider";

export const metadata: Metadata = {
  title: "ReelFactory AI — Cloud Short-Video Production Platform",
  description:
    "Cloud-ready AI-assisted video generation and FFmpeg multi-aspect editing studio for short-form creators and teams.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="dark" suppressHydrationWarning>
      <body className="min-h-screen bg-obsidian font-sans antialiased transition-colors">
        <SaaSProvider>{children}</SaaSProvider>
      </body>
    </html>
  );
}
