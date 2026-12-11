"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { AlertTriangle, ArrowLeft, CheckCircle2, KeyRound, Loader2, Lock, Mail, Sparkles } from "lucide-react";
import { api, setApiToken } from "@/lib/api";
import { useSaaS } from "@/components/SaaSProvider";

function ForgotPasswordForm() {
  const router = useRouter();
  const params = useSearchParams();
  const { notify } = useSaaS();

  const [step, setStep] = useState<"request" | "reset">("request");
  const [email, setEmail] = useState("");
  const [resetToken, setResetToken] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);

  useEffect(() => {
    const qEmail = params.get("email");
    const qToken = params.get("token");
    if (qEmail) setEmail(qEmail);
    if (qToken) {
      setResetToken(qToken);
      setStep("reset");
    }
  }, [params]);

  async function handleRequestReset(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setInfo(null);
    try {
      const res = await api.forgotPassword(email.trim());
      setInfo(res.message);
      setStep("reset");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not process reset request.");
    } finally {
      setBusy(false);
    }
  }

  async function handleResetPassword(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await api.resetPassword({
        email: email.trim(),
        reset_token: resetToken.trim(),
        new_password: newPassword,
      });
      setApiToken(res.access_token);
      notify({
        type: "success",
        title: "Password updated",
        description: `Signed in cleanly as ${res.user.name}.`,
      });
      router.push("/dashboard");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to reset password.");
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
            <div className="text-xs text-slate-400">Password Recovery</div>
          </div>
        </Link>

        <div className="rounded-2xl border border-panelBorder bg-panel p-6 shadow-xl sm:p-8">
          <div className="flex gap-2 rounded-lg border border-panelBorder bg-obsidian p-1 text-xs">
            <button
              type="button"
              onClick={() => {
                setStep("request");
                setError(null);
              }}
              className={`min-h-[40px] flex-1 rounded-md font-medium transition-colors ${
                step === "request" ? "bg-sky-500 text-slate-950" : "text-slate-400 hover:text-white"
              }`}
            >
              Request Reset
            </button>
            <button
              type="button"
              onClick={() => {
                setStep("reset");
                setError(null);
              }}
              className={`min-h-[40px] flex-1 rounded-md font-medium transition-colors ${
                step === "reset" ? "bg-sky-500 text-slate-950" : "text-slate-400 hover:text-white"
              }`}
            >
              Enter Code
            </button>
          </div>

          <h1 className="mt-5 text-xl font-semibold tracking-tight text-white">
            {step === "request" ? "Reset your password" : "Complete password reset"}
          </h1>
          <p className="mt-1 text-xs text-slate-400">
            {step === "request"
              ? "Request a 15-minute verification code via SMTP email (if enabled) or your workspace Administrator."
              : "Enter the single-use verification code and choose a new password."}
          </p>

          {error && (
            <div className="mt-4 flex items-start gap-2 rounded-lg border border-rose-500/30 bg-rose-500/10 px-3.5 py-2.5 text-xs text-rose-200">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
              <span>{error}</span>
            </div>
          )}

          {info && (
            <div className="mt-4 flex items-start gap-2 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3.5 py-2.5 text-xs text-emerald-200">
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
              <span>{info}</span>
            </div>
          )}

          {step === "request" ? (
            <form onSubmit={handleRequestReset} className="mt-5 space-y-4">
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
              <button
                type="submit"
                disabled={busy}
                className="inline-flex min-h-[44px] w-full items-center justify-center gap-2 rounded-lg bg-sky-500 px-4 py-2.5 text-sm font-semibold text-slate-950 hover:bg-sky-400 disabled:opacity-60"
              >
                {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : "Request Verification Code"}
              </button>
            </form>
          ) : (
            <form onSubmit={handleResetPassword} className="mt-5 space-y-4">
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
                <label className="mb-1.5 block text-xs font-medium text-slate-300">Verification Code</label>
                <div className="relative">
                  <KeyRound className="pointer-events-none absolute left-3 top-3.5 h-4 w-4 text-slate-500" />
                  <input
                    type="text"
                    required
                    minLength={8}
                    value={resetToken}
                    onChange={(e) => setResetToken(e.target.value)}
                    placeholder="rfr_..."
                    className="min-h-[44px] w-full rounded-lg border border-slate-700 bg-obsidian pl-9 pr-3 font-mono text-sm text-white focus:border-sky-500 focus:outline-none"
                  />
                </div>
              </div>
              <div>
                <label className="mb-1.5 block text-xs font-medium text-slate-300">New Password</label>
                <div className="relative">
                  <Lock className="pointer-events-none absolute left-3 top-3.5 h-4 w-4 text-slate-500" />
                  <input
                    type="password"
                    required
                    minLength={6}
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                    placeholder="Minimum 6 characters"
                    className="min-h-[44px] w-full rounded-lg border border-slate-700 bg-obsidian pl-9 pr-3 text-sm text-white focus:border-sky-500 focus:outline-none"
                  />
                </div>
              </div>
              <button
                type="submit"
                disabled={busy}
                className="inline-flex min-h-[44px] w-full items-center justify-center gap-2 rounded-lg bg-sky-500 px-4 py-2.5 text-sm font-semibold text-slate-950 hover:bg-sky-400 disabled:opacity-60"
              >
                {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : "Set New Password & Sign In"}
              </button>
            </form>
          )}

          <div className="mt-5 flex items-center justify-between border-t border-panelBorder pt-4 text-xs text-slate-400">
            <Link href="/login" className="inline-flex items-center gap-1 hover:text-sky-400">
              <ArrowLeft className="h-3.5 w-3.5" />
              Back to Sign In
            </Link>
            <Link href="/settings" className="hover:text-sky-400">
              API &amp; Engine Settings
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
}

export default function ForgotPasswordPage() {
  return (
    <Suspense fallback={<div className="min-h-screen bg-obsidian p-8 text-xs text-slate-400">Loading recovery workflow...</div>}>
      <ForgotPasswordForm />
    </Suspense>
  );
}
