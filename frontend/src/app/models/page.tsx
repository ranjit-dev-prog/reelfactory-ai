"use client";

import { useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, Cpu, RefreshCw, XCircle } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { AiProviderStatus, api } from "@/lib/api";

export default function ModelsPage() {
  const [providers, setProviders] = useState<AiProviderStatus[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function loadProviders() {
    setLoading(true);
    setError(null);
    try {
      const list = await api.listAiProviders();
      setProviders(list);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load AI provider status.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadProviders();
  }, []);

  const readyCount = providers.filter((p) => p.available).length;

  return (
    <AppShell
      title="AI Model Selection & Provider Matrix"
      subtitle="Live runtime verification of text, speech, vision, subtitle, and video generation models."
      actions={
        <button
          type="button"
          onClick={loadProviders}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-panel px-3 py-1.5 text-xs text-slate-200 hover:bg-slate-800"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh Live Status
        </button>
      }
    >
      {error && (
        <div className="mb-4 flex items-center gap-2 rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
          <AlertTriangle className="h-4 w-4 shrink-0 text-rose-400" />
          <span>{error}</span>
        </div>
      )}

      <div className="mb-6 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-panelBorder bg-panel p-4 text-xs text-slate-300">
        <div className="flex items-center gap-2">
          <Cpu className="h-4 w-4 text-sky-400" />
          <span>
            Models appear <strong className="text-emerald-300">Ready</strong> only after verifying active API keys, installed Python/FFmpeg runtimes, or pulled Ollama weights. Unavailable cloud video generators are never mocked.
          </span>
        </div>
        <span className="rounded-full bg-slate-800 px-3 py-1 font-medium text-sky-300">
          {readyCount} / {providers.length} Active
        </span>
      </div>

      {loading ? (
        <div className="py-12 text-sm text-slate-400">Probing configured AI providers...</div>
      ) : (
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {providers.map((p) => (
            <div
              key={p.id}
              className={`flex flex-col justify-between rounded-xl border p-4 ${
                p.available
                  ? "border-emerald-500/30 bg-panel"
                  : "border-slate-800 bg-panel/70 opacity-85"
              }`}
            >
              <div>
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <h2 className="text-sm font-semibold text-white">{p.name}</h2>
                    <div className="mt-0.5 font-mono text-[11px] text-sky-400">{p.model}</div>
                  </div>
                  {p.available ? (
                    <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2 py-0.5 text-[11px] font-medium text-emerald-300">
                      <CheckCircle2 className="h-3 w-3" />
                      Ready
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1 rounded-full bg-slate-800 px-2 py-0.5 text-[11px] text-slate-400">
                      <XCircle className="h-3 w-3" />
                      Inactive
                    </span>
                  )}
                </div>

                <div className="mt-3 flex flex-wrap gap-1.5">
                  {p.capabilities.map((cap) => (
                    <span
                      key={cap}
                      className="rounded bg-obsidian px-2 py-0.5 text-[10px] font-medium text-slate-300 border border-slate-800"
                    >
                      {cap}
                    </span>
                  ))}
                </div>

                <p className="mt-3 text-xs text-slate-300">{p.status}</p>
                <p className="mt-1 text-[11px] leading-relaxed text-slate-400">{p.notes}</p>
              </div>

              <div className="mt-4 border-t border-slate-800/80 pt-2.5 text-[11px] text-slate-400">
                Est. Cost: <span className="text-slate-200">{p.estimated_cost}</span>
              </div>
            </div>
          ))}
        </div>
      )}
    </AppShell>
  );
}
