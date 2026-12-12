"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Database,
  RefreshCw,
  Server,
  Trash2,
  XCircle,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { api, SystemStatus } from "@/lib/api";
import { useSaaS } from "@/components/SaaSProvider";

export default function SettingsPage() {
  const { notify } = useSaaS();
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function loadStatus() {
    setLoading(true);
    setError(null);
    try {
      const sys = await api.getSystemStatus();
      setStatus(sys);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load studio diagnostics.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void loadStatus();
  }, []);

  async function handleCleanup() {
    try {
      const res = await api.runCleanup();
      notify({
        type: "success",
        title: "Temporary files cleaned",
        description: `Removed ${res.removed_temp_items} stale item(s).`,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Cleanup failed.");
    }
  }

  async function handleBackup() {
    try {
      const res = await api.backupDatabase();
      notify({
        type: "success",
        title: "Database backup saved",
        description: res.backup_path,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Backup failed.");
    }
  }

  return (
    <AppShell
      title="Studio Diagnostics & Runtime"
      subtitle="No-login open studio configuration, engine health, and local storage hygiene."
      actions={
        <button
          type="button"
          onClick={() => void loadStatus()}
          className="inline-flex min-h-[38px] items-center gap-1.5 rounded-lg border border-white/15 bg-white/[0.04] px-3 py-1.5 text-xs text-zinc-200 hover:bg-white/[0.08]"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh
        </button>
      }
    >
      {error && (
        <div className="mb-6 flex max-w-3xl items-center gap-2 rounded-xl border border-white/20 bg-white/[0.05] px-4 py-3 text-sm text-zinc-200">
          <AlertTriangle className="h-4 w-4 shrink-0 text-white" />
          <span>{error}</span>
        </div>
      )}

      <div className="max-w-3xl space-y-6">
        <section className="rounded-2xl border border-white/10 bg-white/[0.04] p-5 backdrop-blur-xl">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="flex items-center gap-2 text-base font-semibold text-white">
                <Server className="h-4 w-4 text-zinc-300" />
                Open Workspace Mode
              </h2>
              <p className="mt-1 text-xs text-zinc-400">
                Authentication is disabled. Every visitor lands directly inside the video generator with zero session storage.
              </p>
            </div>
            <Link
              href="/"
              className="inline-flex items-center gap-1.5 rounded-xl bg-white px-3.5 py-2 text-xs font-semibold text-black hover:bg-neutral-200"
            >
              <span>Chatbot Studio</span>
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>
        </section>

        <section className="rounded-2xl border border-white/10 bg-white/[0.04] p-5 backdrop-blur-xl">
          <h2 className="text-base font-semibold text-white">AI &amp; Render Engine Readiness</h2>
          {loading ? (
            <p className="mt-3 text-xs text-zinc-400">Checking backend engines...</p>
          ) : status ? (
            <div className="mt-4 grid grid-cols-1 gap-3 text-xs sm:grid-cols-2">
              {[
                { label: "FFmpeg Renderer", ok: status.ffmpeg_available },
                { label: "Gemini API Key", ok: status.gemini_configured },
                { label: "Edge-TTS Voices", ok: status.edge_tts_installed },
                { label: "Database Healthy", ok: Boolean(status.database_healthy) },
              ].map((item) => (
                <div
                  key={item.label}
                  className="flex items-center justify-between rounded-xl border border-white/10 bg-black/40 px-3.5 py-2.5"
                >
                  <span className="text-zinc-300">{item.label}</span>
                  {item.ok ? (
                    <span className="inline-flex items-center gap-1 text-white">
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      Ready
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1 text-zinc-500">
                      <XCircle className="h-3.5 w-3.5" />
                      Optional / Fallback
                    </span>
                  )}
                </div>
              ))}
            </div>
          ) : null}

          <div className="mt-4 flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => void handleCleanup()}
              className="inline-flex items-center gap-1.5 rounded-lg border border-white/15 bg-white/[0.05] px-3 py-2 text-xs font-medium text-white hover:bg-white/[0.1]"
            >
              <Trash2 className="h-3.5 w-3.5" />
              Clean Temp Files
            </button>
            <button
              type="button"
              onClick={() => void handleBackup()}
              className="inline-flex items-center gap-1.5 rounded-lg border border-white/15 bg-white/[0.05] px-3 py-2 text-xs font-medium text-white hover:bg-white/[0.1]"
            >
              <Database className="h-3.5 w-3.5" />
              Backup Database
            </button>
          </div>
        </section>
      </div>
    </AppShell>
  );
}
