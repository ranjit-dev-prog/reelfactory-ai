"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  KeyRound,
  Loader2,
  Lock,
  Mail,
  Sparkles,
  User,
} from "lucide-react";
import { api, setApiToken } from "@/lib/api";
import { useSaaS } from "@/components/SaaSProvider";

export default function LoginPage() {
  const router = useRouter();
  const { notify } = useSaaS();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [resetHintOpen, setResetHintOpen] = useState(false);

  useEffect(() => {
    api
      .getAuthStatus()
      .then((res) => {
        if (res.user) {
          router.replace("/dashboard");
        }
      })
      .catch(() => {
        // stay on auth page
      });
  }, [router]);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res =
        mode === "register"
          ? await api.register({ name: name.trim(), email: email.trim(), password })
          : await api.login({ email: email.trim(), password });
      setApiToken(res.access_token);
      notify({
        type: "success",
        title: mode === "register" ? "Account created" : "Signed in",
        description: `Welcome back, ${res.user.name}.`,
      });
      router.push("/dashboard");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex min-h-screen flex-col justify-center bg-obsidian px-4 py-12 text-slate-100">
      <div className="mx-auto w-full max-w-md">
        <Link href="/" className="mb-8 flex items-center justify-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-sky-500/30 bg-sky-500/15 text-sky-400">
            <Sparkles className="h-4 w-4" />
          </div>
          <div className="text-left">
            <div className="text-base font-semibold tracking-tight text-white">ReelFactory AI</div>
            <div className="text-xs text-slate-400">Cloud Video Production Workspace</div>
          </div>
        </Link>

        <div className="rounded-2xl border border-panelBorder bg-panel p-6 shadow-xl sm:p-8">
          <div className="flex gap-2 rounded-lg border border-panelBorder bg-obsidian p-1 text-xs">
            <button
              type="button"
              onClick={() => {
                setMode("login");
                setError(null);
              }}
              className={`min-h-[40px] flex-1 rounded-md font-medium transition-colors ${
                mode === "login" ? "bg-sky-500 text-slate-950" : "text-slate-400 hover:text-white"
              }`}
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={() => {
                setMode("register");
                setError(null);
              }}
              className={`min-h-[40px] flex-1 rounded-md font-medium transition-colors ${
                mode === "register" ? "bg-sky-500 text-slate-950" : "text-slate-400 hover:text-white"
              }`}
            >
              Create Account
            </button>
          </div>

          <h1 className="mt-5 text-xl font-semibold tracking-tight text-white">
            {mode === "login" ? "Sign in to your studio" : "Create your creator account"}
          </h1>
          <p className="mt-1 text-xs text-slate-400">
            {mode === "register"
              ? "The first account created in a workspace automatically receives Admin privileges."
              : "Access your AI Reels projects, Clip Library, and cloud FFmpeg exports from any device."}
          </p>

          {error && (
            <div className="mt-4 flex items-start gap-2 rounded-lg border border-rose-500/30 bg-rose-500/10 px-3.5 py-2.5 text-xs text-rose-200">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
              <span>{error}</span>
            </div>
          )}

          <form onSubmit={handleSubmit} className="mt-5 space-y-4">
            {mode === "register" && (
              <div>
                <label className="mb-1.5 block text-xs font-medium text-slate-300">Full Name</label>
                <div className="relative">
                  <User className="pointer-events-none absolute left-3 top-3.5 h-4 w-4 text-slate-500" />
                  <input
                    type="text"
                    required
                    minLength={2}
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    placeholder="Alex Morgan"
                    className="min-h-[44px] w-full rounded-lg border border-slate-700 bg-obsidian pl-9 pr-3 text-sm text-white focus:border-sky-500 focus:outline-none"
                  />
                </div>
              </div>
            )}

            <div>
              <label className="mb-1.5 block text-xs font-medium text-slate-300">Work Email</label>
              <div className="relative">
                <Mail className="pointer-events-none absolute left-3 top-3.5 h-4 w-4 text-slate-500" />
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="you@company.com"
                  className="min-h-[44px] w-full rounded-lg border border-slate-700 bg-obsidian pl-9 pr-3 text-sm text-white focus:border-sky-500 focus:outline-none"
                />
              </div>
            </div>

            <div>
              <div className="mb-1.5 flex items-center justify-between">
                <label className="text-xs font-medium text-slate-300">Password</label>
                {mode === "login" && (
                  <button
                    type="button"
                    onClick={() => setResetHintOpen((v) => !v)}
                    className="text-[11px] text-sky-400 hover:underline"
                  >
                    Password help?
                  </button>
                )}
              </div>
              <div className="relative">
                <Lock className="pointer-events-none absolute left-3 top-3.5 h-4 w-4 text-slate-500" />
                <input
                  type="password"
                  required
                  minLength={mode === "register" ? 6 : 1}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Minimum 6 characters"
                  className="min-h-[44px] w-full rounded-lg border border-slate-700 bg-obsidian pl-9 pr-3 text-sm text-white focus:border-sky-500 focus:outline-none"
                />
              </div>
            </div>

            {resetHintOpen && (
              <div className="rounded-lg border border-panelBorder bg-obsidian p-3 text-xs text-slate-400">
                <div className="flex items-center gap-1.5 font-medium text-slate-200">
                  <KeyRound className="h-3.5 w-3.5 text-sky-400" />
                  Password Management
                </div>
                <p className="mt-1">
                  Signed-in users can rotate their password anytime in Settings. If locked out of an enterprise workspace, contact your workspace administrator.
                </p>
              </div>
            )}

            <button
              type="submit"
              disabled={busy}
              className="inline-flex min-h-[44px] w-full items-center justify-center gap-2 rounded-lg bg-sky-500 px-4 py-2.5 text-sm font-semibold text-slate-950 hover:bg-sky-400 disabled:opacity-60"
            >
              {busy ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <>
                  <span>{mode === "login" ? "Sign In" : "Create Workspace Account"}</span>
                  <ArrowRight className="h-4 w-4" />
                </>
              )}
            </button>
          </form>

          <div className="mt-5 flex items-center justify-between border-t border-panelBorder pt-4 text-xs text-slate-400">
            <Link href="/settings" className="hover:text-sky-400">
              API &amp; Engine Settings
            </Link>
            <Link href="/dashboard" className="hover:text-sky-400">
              Open Dashboard
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
}
