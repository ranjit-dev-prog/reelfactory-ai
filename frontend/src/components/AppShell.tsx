"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  AlertTriangle,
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
import { useEffect, useState } from "react";
import { isRemoteOriginWithLocalhostApi } from "@/lib/api";

const NAV_ITEMS = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/topics", label: "Topic Discovery", icon: Compass },
  { href: "/scripts", label: "AI Script Generator", icon: FileText },
  { href: "/studio", label: "AI Reels Generator", icon: Clapperboard },
  { href: "/clips", label: "Clip Library", icon: FileVideo },
  { href: "/editor", label: "Video Editor", icon: Scissors },
  { href: "/models", label: "AI Models & Engine", icon: Cpu },
  { href: "/library", label: "Export History", icon: Film },
  { href: "/calendar", label: "Content Calendar", icon: Calendar, badge: "Phase 9" },
  { href: "/brand", label: "Brand Settings", icon: Palette },
  { href: "/settings", label: "Account & API Config", icon: Settings },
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
  const [showRemoteLocalWarning, setShowRemoteLocalWarning] = useState(false);

  useEffect(() => {
    setShowRemoteLocalWarning(isRemoteOriginWithLocalhostApi());
  }, [pathname]);

  const sidebarContent = (
    <div className="flex h-full flex-col justify-between bg-panel border-r border-panelBorder p-4">
      <div>
        <Link
          href="/"
          className="flex items-center gap-2.5 rounded-lg px-2 py-2 text-slate-100 hover:bg-slate-800/50"
        >
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-sky-500/20 border border-sky-400/30 text-sky-400">
            <Sparkles className="h-4 w-4" />
          </div>
          <div>
            <div className="text-sm font-semibold tracking-tight">ReelFactory AI</div>
            <div className="text-[11px] text-slate-400">Curiosity.exe Studio</div>
          </div>
        </Link>

        <div className="mt-6 space-y-1">
          <div className="px-2 pb-1 text-[11px] font-medium uppercase tracking-wider text-slate-500">
            Production Workspace
          </div>
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = pathname === item.href || pathname?.startsWith(`${item.href}/`);
            return (
              <Link
                key={item.href}
                href={item.href}
                onClick={() => setMobileOpen(false)}
                className={`flex min-h-[44px] items-center justify-between rounded-lg px-3 py-2 text-sm font-medium transition-colors ${
                  active
                    ? "bg-sky-500/15 text-sky-300 border border-sky-500/30"
                    : "text-slate-300 hover:bg-slate-800/60 hover:text-white border border-transparent"
                }`}
              >
                <span className="flex items-center gap-2.5">
                  <Icon className="h-4 w-4 shrink-0" />
                  <span>{item.label}</span>
                </span>
                {item.badge && (
                  <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-slate-400">
                    {item.badge}
                  </span>
                )}
              </Link>
            );
          })}
        </div>
      </div>

      <div className="space-y-2 border-t border-panelBorder pt-4">
        <Link
          href="/"
          className="flex items-center gap-2 rounded-lg px-3 py-2 text-xs text-slate-400 hover:bg-slate-800/50 hover:text-slate-200"
        >
          <Home className="h-3.5 w-3.5" />
          Landing Overview
        </Link>
        <div className="rounded-lg bg-slate-900/90 border border-slate-800 p-3 text-xs">
          <div className="font-medium text-slate-200">Zero-Investment Mode</div>
          <p className="mt-1 text-[11px] leading-relaxed text-slate-400">
            Local FFmpeg 9:16 + SQLite + free/optional AI engines. Optimized for 8 GB RAM CPU.
          </p>
        </div>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen overflow-x-hidden bg-obsidian text-slate-100">
      {/* Desktop Sidebar */}
      <aside className="hidden w-64 shrink-0 lg:block">{sidebarContent}</aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div
            className="fixed inset-0 bg-black/70"
            onClick={() => setMobileOpen(false)}
          />
          <div className="relative z-10 w-64">{sidebarContent}</div>
        </div>
      )}

      {/* Main Content */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex flex-wrap items-center justify-between gap-4 border-b border-panelBorder bg-obsidian/90 px-4 py-3.5 backdrop-blur md:px-8">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileOpen(!mobileOpen)}
              className="flex min-h-[44px] min-w-[44px] items-center justify-center rounded-lg border border-slate-800 bg-panel p-2 text-slate-300 lg:hidden"
              aria-label="Toggle navigation"
            >
              {mobileOpen ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
            </button>
            <div>
              <h1 className="text-lg font-semibold tracking-tight text-white md:text-xl">
                {title}
              </h1>
              {subtitle && (
                <p className="text-xs text-slate-400 md:text-sm">{subtitle}</p>
              )}
            </div>
          </div>
          {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
        </header>

        <main className="flex-1 px-4 py-6 md:px-8">
          {showRemoteLocalWarning && pathname !== "/settings" && (
            <div className="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-500/40 bg-amber-500/10 px-4 py-3 text-xs text-amber-100">
              <div className="flex items-start gap-2.5">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
                <div>
                  <div className="font-semibold text-amber-200">
                    Cloud Backend URL Required for Mobile / Remote Access
                  </div>
                  <p className="mt-0.5 text-amber-100/80">
                    This hosted frontend is still pointing at <code>127.0.0.1:8000</code>, which phones cannot reach. Deploy the Cloud Run backend and set your HTTPS API URL.
                  </p>
                </div>
              </div>
              <div className="flex items-center gap-2">
                <Link
                  href="/settings"
                  className="inline-flex min-h-[44px] items-center rounded-lg bg-amber-400 px-3.5 py-2 text-xs font-semibold text-slate-950 hover:bg-amber-300"
                >
                  Configure Cloud API URL
                </Link>
                <button
                  type="button"
                  onClick={() => setShowRemoteLocalWarning(false)}
                  className="min-h-[44px] rounded-lg border border-amber-500/30 px-2.5 py-2 text-xs text-amber-200 hover:bg-amber-500/15"
                >
                  Dismiss
                </button>
              </div>
            </div>
          )}
          {children}
        </main>
      </div>
    </div>
  );
}
