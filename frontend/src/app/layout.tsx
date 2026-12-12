import type { Metadata } from "next";
import "./globals.css";
import { SaaSProvider } from "@/components/SaaSProvider";

export const metadata: Metadata = {
  title: "REELFACTORY // STUDIO — AI Short-Video Chatbot",
  description:
    "Monochrome glassmorphism AI studio: enter a prompt to generate script, voiceover, clips, subtitles, and 9:16 MP4 reels.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="dark" suppressHydrationWarning>
      <body className="min-h-screen bg-[#050505] font-sans text-white antialiased">
        <SaaSProvider>{children}</SaaSProvider>
      </body>
    </html>
  );
}
