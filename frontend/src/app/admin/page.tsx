"use client";

import { useEffect, useState } from "react";
import {
  AlertTriangle,
  Bot,
  CheckCircle2,
  Database,
  Loader2,
  RefreshCw,
  Send,
  Trash2,
  XCircle,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { api, OllamaHealth, SystemStatus } from "@/lib/api";
import { useSaaS } from "@/components/SaaSProvider";

export default function AdminDashboardPage() {
  const { notify } = useSaaS();
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [ollamaHealth, setOllamaHealth] = useState<OllamaHealth | null>(null);
  const [aiPrompt, setAiPrompt] = useState("Write one 12-word hook about cosmic black holes.");
  const [aiResponse, setAiResponse] = useState("");
  const [aiTesting, setAiTesting] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function loadAll() {
    setLoading(true);
    setError(null);
    try {
      const [sys, oHealth] = await Promise.all([
        api.getSystemStatus(),
        api.getOllamaHealth().catch(() => null),
      ]);
      setStatus(sys);
      setOllamaHealth(oHealth);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load diagnostics.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void loadAll();
  }, []);

  async function handleBackup() {
    try {
      const res = await api.backupDatabase();
      notify({ type: "success", title: "Database snapshot saved", description: res.backup_path });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Backup failed.");
    }
  }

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

  async function handleAiGatewayTest(e: React.FormEvent) {
    e.preventDefault();
    if (!aiPrompt.trim()) return;
    setAiTesting(true);
    setError(null);
    try {
      const res = await api.generateAiGateway({ prompt: aiPrompt.trim() });
      setAiResponse(`[${res.engine_used}] ${res.response}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "AI Gateway request failed.");
    } finally {
      setAiTesting(false);
    }
  }

  return (
    <AppShell
      title="Operations & Diagnostics"
      subtitle="Runtime telemetry, Ollama probe, database snapshot, and temporary artifact cleanup."
      actions={
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => void handleCleanup()}
            className="inline-flex min-h-[40px] items-center gap-1.5 rounded-lg border border-white/15 bg-white/[0.04] px-3 py-1.5 text-xs text-zinc-200 hover:bg-white/[0.08]"
          >
            <Trash2 className="h-3.5 w-3.5" />
            Clean Temp
          </button>
          <button
            type="button"
            onClick={() => void handleBackup()}
            className="inline-flex min-h-[40px] items-center gap-1.5 rounded-lg bg-white px-3 py-1.5 text-xs font-semibold text-black hover:bg-neutral-200"
          >
            <Database className="h-3.5 w-3.5" />
            Backup DB
          </button>
          <button
            type="button"
            onClick={() => void loadAll()}
            className="inline-flex min-h-[40px] items-center gap-1.5 rounded-lg border border-white/15 bg-white/[0.04] px-3 py-1.5 text-xs text-zinc-200 hover:bg-white/[0.08]"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </button>
        </div>
      }
    >
      {error && (
        <div className="mb-5 flex items-center gap-2 rounded-xl border border-white/20 bg-white/[0.05] px-4 py-3 text-sm text-zinc-200">
          <AlertTriangle className="h-4 w-4 shrink-0 text-white" />
          <span>{error}</span>
        </div>
      )}

      {loading ? (
        <div className="py-12 text-center text-sm text-zinc-400">Loading studio telemetry...</div>
      ) : (
        <div className="space-y-6">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-xl border border-white/10 bg-white/[0.04] p-4">
              <div className="text-xs text-zinc-400">Database Backend</div>
              <div className="mt-1.5 flex items-center gap-1.5 text-sm font-semibold text-white">
                {status?.database_healthy ? (
                  <CheckCircle2 className="h-4 w-4 text-white" />
                ) : (
                  <XCircle className="h-4 w-4 text-zinc-500" />
                )}
                <span>{status?.database_backend || "sqlite_wal"}</span>
              </div>
            </div>

            <div className="rounded-xl border border-white/10 bg-white/[0.04] p-4">
              <div className="text-xs text-zinc-400">Storage Backend</div>
              <div className="mt-1.5 text-sm font-semibold text-white">
                {status?.storage_backend || "local"}
              </div>
            </div>

            <div className="rounded-xl border border-white/10 bg-white/[0.04] p-4">
              <div className="text-xs text-zinc-400">Queue Mode</div>
              <div className="mt-1.5 text-sm font-semibold text-white">
                {status?.queue_backend || "local"}
              </div>
            </div>

            <div className="rounded-xl border border-white/10 bg-white/[0.04] p-4">
              <div className="text-xs text-zinc-400">Ollama Model</div>
              <div className="mt-1.5 text-sm font-semibold text-white">
                {ollamaHealth?.model_available
                  ? `${ollamaHealth.configured_model} (Ready)`
                  : ollamaHealth?.configured_model || "Optional"}
              </div>
            </div>
          </div>

          <section className="rounded-xl border border-white/10 bg-white/[0.04] p-5">
            <h2 className="flex items-center gap-2 text-base font-semibold text-white">
              <Bot className="h-4 w-4 text-zinc-300" />
              AI Gateway Health Check
            </h2>
            <form onSubmit={handleAiGatewayTest} className="mt-3 flex flex-col gap-2 sm:flex-row">
              <input
                type="text"
                value={aiPrompt}
                onChange={(e) => setAiPrompt(e.target.value)}
                className="min-h-[42px] flex-1 rounded-lg border border-white/15 bg-black/50 px-3 py-2 text-xs text-white focus:border-white/40 focus:outline-none"
                placeholder="Test prompt..."
              />
              <button
                type="submit"
                disabled={aiTesting}
                className="inline-flex min-h-[42px] items-center justify-center gap-1.5 rounded-lg bg-white px-4 py-2 text-xs font-semibold text-black hover:bg-neutral-200 disabled:opacity-60"
              >
                {aiTesting ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Send className="h-3.5 w-3.5" />}
                Run Check
              </button>
            </form>
            {aiResponse && (
              <div className="mt-3 rounded-lg border border-white/10 bg-black/50 p-3 text-xs leading-relaxed text-zinc-200">
                {aiResponse}
              </div>
            )}
          </section>
        </div>
      )}
    </AppShell>
  );
}
