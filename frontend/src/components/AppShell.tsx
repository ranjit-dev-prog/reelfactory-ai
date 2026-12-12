"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Calendar,
  Clapperboard,
  Compass,
  Cpu,
  FileText,
  FileVideo,
  Film,
  Home,
  LayoutDashboard,
  Menu,
  Palette,
  Scissors,
  Settings,
  Sparkles,
  X,
} from "lucide-react";
import { useState } from "react";

const NAV_ITEMS = [
  { href: "/", label: "Chatbot Studio", icon: Sparkles },
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/topics", label: "Topic Discovery", icon: Compass },
  { href: "/scripts", label: "Script Editor", icon: FileText },
  { href: "/studio", label: "Scene Manager & Preview", icon: Clapperboard },
  { href: "/clips", label: "Clip Library", icon: FileVideo },
  { href: "/editor", label: "Video Editor", icon: Scissors },
  { href: "/models", label: "AI Models & Engine", icon: Cpu },
  { href: "/library", label: "Content History", icon: Film },
  { href: "/calendar", label: "Content Calendar", icon: Calendar },
  { href: "/brand", label: "Brand Settings", icon: Palette },
  { href: "/settings", label: "Settings", icon: Settings },
];

export function AppShell({
  title,
  subtitle,
  actions,
  children,
}: {
  title: string;
  subtitle?: string;
  actions?: React.ReactNode;
  children: React.ReactNode;
}) {
  const pathname = usePathname();
  const [mobileOpen, setMobileOpen] = useState(false);

  const sidebarContent = (
    <div className="flex h-full flex-col justify-between border-r border-white/10 bg-[#08080a] p-4">
      <div>
        <Link
          href="/"
          className="flex items-center gap-2.5 rounded-xl px-2 py-2 text-white hover:bg-white/[0.05]"
        >
          <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-white/20 bg-white/[0.06] text-white">
            <Sparkles className="h-4 w-4" />
          </div>
          <div>
            <div className="font-mono text-xs font-semibold tracking-widest text-white">
              REELFACTORY
            </div>
            <div className="text-[11px] text-zinc-400">Open Studio Workspace</div>
          </div>
        </Link>

        <div className="mt-6 space-y-1">
          <div className="px-2 pb-1 text-[11px] font-medium uppercase tracking-wider text-zinc-500">
            Production Workspace
          </div>
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active =
              item.href === "/"
                ? pathname === "/"
                : pathname === item.href || pathname?.startsWith(`${item.href}/`);
            return (
              <Link
                key={item.href}
                href={item.href}
                onClick={() => setMobileOpen(false)}
                className={`flex min-h-[42px] items-center justify-between rounded-lg px-3 py-2 text-sm font-medium transition-colors ${
                  active
                    ? "border border-white/20 bg-white/[0.08] text-white"
                    : "border border-transparent text-zinc-400 hover:bg-white/[0.04] hover:text-white"
                }`}
              >
                <span className="flex items-center gap-2.5">
                  <Icon className="h-4 w-4 shrink-0" />
                  <span>{item.label}</span>
                </span>
              </Link>
            );
          })}
        </div>
      </div>

      <div className="space-y-2 border-t border-white/10 pt-4">
        <Link
          href="/"
          className="flex min-h-[40px] items-center gap-2 rounded-lg px-3 py-2 text-xs text-zinc-400 hover:bg-white/[0.04] hover:text-white"
        >
          <Home className="h-3.5 w-3.5" />
          Back to Chatbot Studio
        </Link>
        <div className="rounded-xl border border-white/10 bg-white/[0.03] p-3 text-xs">
          <div className="font-medium text-white">Zero-Login Studio</div>
          <p className="mt-1 text-[11px] leading-relaxed text-zinc-400">
            Direct FFmpeg + Edge-TTS + Gemini vertical reel pipeline with instant access.
          </p>
        </div>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen overflow-x-hidden bg-[#050505] text-white">
      <aside className="hidden w-64 shrink-0 lg:block">{sidebarContent}</aside>

      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div
            className="fixed inset-0 bg-black/75 backdrop-blur-sm"
            onClick={() => setMobileOpen(false)}
          />
          <div className="relative z-10 w-64">{sidebarContent}</div>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex flex-wrap items-center justify-between gap-3 border-b border-white/10 bg-[#050505]/85 px-4 py-3 backdrop-blur-xl md:px-8">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileOpen(!mobileOpen)}
              className="flex min-h-[42px] min-w-[42px] items-center justify-center rounded-lg border border-white/15 bg-white/[0.04] p-2 text-zinc-200 lg:hidden"
              aria-label="Toggle navigation"
            >
              {mobileOpen ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
            </button>
            <div>
              <h1 className="text-lg font-semibold tracking-tight text-white md:text-xl">
                {title}
              </h1>
              {subtitle && (
                <p className="text-xs text-zinc-400 md:text-sm">{subtitle}</p>
              )}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {actions}
            <span className="inline-flex items-center gap-1.5 rounded-full border border-white/15 bg-white/[0.04] px-3 py-1.5 text-xs font-medium text-zinc-200">
              <span className="h-2 w-2 rounded-full bg-white" />
              Open Workspace
            </span>
          </div>
        </header>

        <main className="flex-1 px-4 py-6 md:px-8">{children}</main>
      </div>
    </div>
  );
}
