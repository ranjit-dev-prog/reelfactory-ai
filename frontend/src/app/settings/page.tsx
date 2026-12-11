"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  KeyRound,
  LogOut,
  Shield,
  Sparkles,
  UserCheck,
  XCircle,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { api, AuthUser, setApiToken, SystemStatus } from "@/lib/api";
import { useSaaS } from "@/components/SaaSProvider";

export default function SettingsPage() {
  const { notify, theme, toggleTheme } = useSaaS();
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [authUser, setAuthUser] = useState<AuthUser | null>(null);
  const [authMode, setAuthMode] = useState<"login" | "register">("login");
  const [authName, setAuthName] = useState("");
  const [authEmail, setAuthEmail] = useState("");
  const [authPassword, setAuthPassword] = useState("");
  const [curPassword, setCurPassword] = useState("");
  const [nextPassword, setNextPassword] = useState("");
  const [pwBusy, setPwBusy] = useState(false);
  const [authBusy, setAuthBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function loadAccount() {
    setLoading(true);
    setError(null);
    try {
      const [a, sys] = await Promise.all([api.getAuthStatus(), api.getSystemStatus()]);
      setAuthUser(a.user || null);
      setStatus(sys);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load account settings.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadAccount();
  }, []);

  async function handleAuthSubmit(e: React.FormEvent) {
    e.preventDefault();
    setAuthBusy(true);
    setError(null);
    try {
      const res =
        authMode === "register"
          ? await api.register({ name: authName.trim(), email: authEmail.trim(), password: authPassword })
          : await api.login({ email: authEmail.trim(), password: authPassword });
      setApiToken(res.access_token);
      setAuthUser(res.user);
      setAuthPassword("");
      notify({
        type: "success",
        title: authMode === "register" ? "Account created" : "Signed in",
        description: `Welcome, ${res.user.name}.`,
      });
      loadAccount();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed.");
    } finally {
      setAuthBusy(false);
    }
  }

  async function handleChangePassword(e: React.FormEvent) {
    e.preventDefault();
    setPwBusy(true);
    setError(null);
    try {
      const res = await api.changePassword({
        current_password: curPassword,
        new_password: nextPassword,
      });
      setApiToken(res.access_token);
      setCurPassword("");
      setNextPassword("");
      notify({
        type: "success",
        title: "Password updated",
        description: "Your password has been changed and active sessions rotated.",
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Password change failed.");
    } finally {
      setPwBusy(false);
    }
  }

  async function handleLogout() {
    setError(null);
    try {
      await api.logout();
    } catch {
      // ignore if offline
    }
    setApiToken("");
    setAuthUser(null);
    notify({ type: "info", title: "Signed out" });
  }

  return (
    <AppShell
      title="Account & Settings"
      subtitle="Manage your profile, security credentials, appearance, and workspace status."
    >
      {error && (
        <div className="mb-6 flex max-w-3xl items-center gap-2 rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
          <AlertTriangle className="h-4 w-4 shrink-0 text-rose-400" />
          <span>{error}</span>
        </div>
      )}

      <div className="max-w-3xl space-y-6">
        <section className="rounded-xl border border-panelBorder bg-panel p-5">
          <h2 className="flex items-center gap-2 text-base font-semibold text-white">
            <UserCheck className="h-4 w-4 text-sky-400" />
            Creator Profile &amp; Security
          </h2>

          {loading && !authUser ? (
            <p className="mt-3 text-xs text-slate-400">Checking account session...</p>
          ) : authUser ? (
            <div className="mt-4 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-xs text-emerald-200">
                <div>
                  Signed in as <strong>{authUser.name}</strong> ({authUser.email}) • Role:{" "}
                  <span className="font-semibold uppercase">{authUser.role}</span>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  {authUser.role === "admin" && (
                    <Link
                      href="/admin"
                      className="inline-flex min-h-[38px] items-center gap-1 rounded-lg bg-sky-500 px-3 py-1.5 text-xs font-semibold text-slate-950 hover:bg-sky-400"
                    >
                      <Shield className="h-3.5 w-3.5" />
                      Admin Console
                    </Link>
                  )}
                  <button
                    type="button"
                    onClick={handleLogout}
                    className="inline-flex min-h-[38px] items-center gap-1.5 rounded-lg border border-slate-700 bg-obsidian px-3 py-1.5 text-xs text-slate-200 hover:bg-slate-800"
                  >
                    <LogOut className="h-3.5 w-3.5" />
                    Sign Out
                  </button>
                </div>
              </div>

              <div className="border-t border-panelBorder pt-4">
                <h3 className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-slate-200">
                  <KeyRound className="h-3.5 w-3.5 text-sky-400" />
                  Update Password
                </h3>
                <form onSubmit={handleChangePassword} className="grid gap-2.5 sm:grid-cols-12">
                  <input
                    type="password"
                    required
                    value={curPassword}
                    onChange={(e) => setCurPassword(e.target.value)}
                    placeholder="Current password"
                    className="min-h-[44px] sm:col-span-5 rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-xs text-white"
                  />
                  <input
                    type="password"
                    required
                    minLength={6}
                    value={nextPassword}
                    onChange={(e) => setNextPassword(e.target.value)}
                    placeholder="New password (min 6 chars)"
                    className="min-h-[44px] sm:col-span-5 rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-xs text-white"
                  />
                  <button
                    type="submit"
                    disabled={pwBusy}
                    className="min-h-[44px] sm:col-span-2 rounded-lg border border-sky-500/40 bg-sky-500/15 px-3 py-2 text-xs font-semibold text-sky-300 hover:bg-sky-500/25 disabled:opacity-50"
                  >
                    {pwBusy ? "Saving..." : "Save"}
                  </button>
                </form>
              </div>
            </div>
          ) : (
            <form onSubmit={handleAuthSubmit} className="mt-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex gap-2 text-xs">
                  <button
                    type="button"
                    onClick={() => setAuthMode("login")}
                    className={`min-h-[38px] rounded-lg px-3.5 py-1.5 font-medium ${
                      authMode === "login"
                        ? "bg-sky-500 text-slate-950"
                        : "border border-slate-700 bg-obsidian text-slate-300"
                    }`}
                  >
                    Sign In
                  </button>
                  <button
                    type="button"
                    onClick={() => setAuthMode("register")}
                    className={`min-h-[38px] rounded-lg px-3.5 py-1.5 font-medium ${
                      authMode === "register"
                        ? "bg-sky-500 text-slate-950"
                        : "border border-slate-700 bg-obsidian text-slate-300"
                    }`}
                  >
                    Create Account
                  </button>
                </div>
                <Link href="/forgot-password" className="text-xs text-sky-400 hover:underline">
                  Forgot password?
                </Link>
              </div>

              <div className="grid gap-2.5 sm:grid-cols-12">
                {authMode === "register" && (
                  <input
                    type="text"
                    required
                    minLength={2}
                    value={authName}
                    onChange={(e) => setAuthName(e.target.value)}
                    placeholder="Full Name"
                    className="min-h-[44px] sm:col-span-3 rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-xs text-white"
                  />
                )}
                <input
                  type="email"
                  required
                  value={authEmail}
                  onChange={(e) => setAuthEmail(e.target.value)}
                  placeholder="Email address"
                  className={`min-h-[44px] ${authMode === "register" ? "sm:col-span-4" : "sm:col-span-5"} rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-xs text-white`}
                />
                <input
                  type="password"
                  required
                  minLength={6}
                  value={authPassword}
                  onChange={(e) => setAuthPassword(e.target.value)}
                  placeholder="Password (min 6 chars)"
                  className={`min-h-[44px] ${authMode === "register" ? "sm:col-span-3" : "sm:col-span-5"} rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-xs text-white`}
                />
                <button
                  type="submit"
                  disabled={authBusy}
                  className="min-h-[44px] sm:col-span-2 rounded-lg bg-sky-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-sky-400 disabled:opacity-60"
                >
                  {authMode === "register" ? "Register" : "Sign In"}
                </button>
              </div>
            </form>
          )}
        </section>

        <section className="rounded-xl border border-panelBorder bg-panel p-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-base font-semibold text-white">Interface Theme</h2>
              <p className="mt-1 text-xs text-slate-400">
                Switch between dark studio mode and crisp daylight contrast across every device.
              </p>
            </div>
            <button
              type="button"
              onClick={toggleTheme}
              className="min-h-[42px] rounded-lg border border-panelBorder bg-obsidian px-4 py-2 text-xs font-medium text-slate-200 hover:border-sky-500/40"
            >
              Active: {theme === "dark" ? "Dark Theme" : "Light Theme"} (Toggle)
            </button>
          </div>
        </section>

        {status && (
          <section className="rounded-xl border border-panelBorder bg-panel p-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="flex items-center gap-2 text-base font-semibold text-white">
                <Sparkles className="h-4 w-4 text-sky-400" />
                Studio Capabilities Status
              </h2>
              <Link href="/models" className="inline-flex items-center gap-1 text-xs text-sky-400 hover:underline">
                View AI Model Matrix
                <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            </div>
            <div className="mt-4 grid gap-3 sm:grid-cols-2 text-xs">
              {[
                {
                  name: "Cloud Video Rendering",
                  ok: status.ffmpeg_available,
                  detail: status.ffmpeg_available ? "MP4 pipeline online" : "Unavailable",
                },
                {
                  name: "Neural Voiceover",
                  ok: status.edge_tts_installed,
                  detail: status.edge_tts_installed ? "Multi-voice TTS ready" : "Unavailable",
                },
                {
                  name: "AI Script & Topics",
                  ok: status.gemini_configured || status.ollama_model_ready,
                  detail: status.gemini_configured
                    ? `Cloud AI ready (${status.gemini_model})`
                    : "Public fact mode active",
                },
                {
                  name: "Cloud Persistence",
                  ok: status.database_healthy !== false,
                  detail: status.database_healthy === false ? "Degraded" : "Synchronized across devices",
                },
              ].map((cap) => (
                <div key={cap.name} className="rounded-lg border border-panelBorder bg-obsidian p-3">
                  <div className="flex items-center justify-between">
                    <span className="font-medium text-white">{cap.name}</span>
                    {cap.ok ? (
                      <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                    ) : (
                      <XCircle className="h-4 w-4 text-slate-500" />
                    )}
                  </div>
                  <div className="mt-1 text-[11px] text-slate-400">{cap.detail}</div>
                </div>
              ))}
            </div>
          </section>
        )}
      </div>
    </AppShell>
  );
}
