"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import {
  AlertTriangle,
  Check,
  Clapperboard,
  Compass,
  Loader2,
  Plus,
  Trash2,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { api, Topic, TOPIC_CATEGORIES } from "@/lib/api";
import { useSaaS } from "@/components/SaaSProvider";

export default function TopicsPage() {
  const { notify, confirm } = useSaaS();
  const router = useRouter();
  const [topics, setTopics] = useState<Topic[]>([]);
  const [selectedCategory, setSelectedCategory] = useState<string>(TOPIC_CATEGORIES[0]);
  const [seedKeyword, setSeedKeyword] = useState("");
  const [provider, setProvider] = useState<"auto" | "gemini" | "ollama" | "wikipedia">("auto");
  const [generating, setGenerating] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Manual topic form
  const [manualTitle, setManualTitle] = useState("");
  const [manualHook, setManualHook] = useState("");
  const [manualSaving, setManualSaving] = useState(false);

  async function loadTopics() {
    try {
      setError(null);
      const data = await api.listTopics();
      setTopics(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load topics.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadTopics();
  }, []);

  async function handleGenerate10() {
    setGenerating(true);
    setError(null);
    try {
      const created = await api.generateTopics({
        category: selectedCategory,
        count: 10,
        seed_keyword: seedKeyword.trim() || undefined,
        provider,
      });
      setTopics((prev) => [...created, ...prev]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Topic generation failed.");
    } finally {
      setGenerating(false);
    }
  }

  async function handleManualAdd(e: React.FormEvent) {
    e.preventDefault();
    if (!manualTitle.trim()) return;
    setManualSaving(true);
    setError(null);
    try {
      const item = await api.createTopic({
        title: manualTitle.trim(),
        category: selectedCategory,
        hook: manualHook.trim() || undefined,
      });
      setTopics((prev) => [item, ...prev]);
      setManualTitle("");
      setManualHook("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save topic.");
    } finally {
      setManualSaving(false);
    }
  }

  async function handleSendToStudio(topic: Topic) {
    try {
      const proj = await api.createProject({
        title: topic.title,
        category: topic.category,
        topic_id: topic.id,
        target_audience: topic.target_audience,
      });
      router.push(`/studio?project=${proj.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start project.");
    }
  }

  async function handleApprove(topicId: string) {
    setError(null);
    try {
      const updated = await api.approveTopic(topicId);
      setTopics((prev) => prev.map((t) => (t.id === topicId ? updated : t)));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to approve topic.");
    }
  }

  async function handleDelete(topicId: string) {
    const ok = await confirm({
      title: "Delete Topic?",
      description: "Remove this topic from your editorial backlog?",
      confirmLabel: "Delete Topic",
      destructive: true,
    });
    if (!ok) return;
    setError(null);
    try {
      await api.deleteTopic(topicId);
      setTopics((prev) => prev.filter((t) => t.id !== topicId));
      notify({ type: "info", title: "Topic deleted" });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete topic.");
    }
  }

  return (
    <AppShell
      title="Topic Discovery"
      subtitle="Generate 10 non-duplicate short-video topics per request across 8 Curiosity.exe categories."
    >
      {error && (
        <div className="mb-5 flex items-center gap-2 rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
          <AlertTriangle className="h-4 w-4 shrink-0 text-rose-400" />
          <span>{error}</span>
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-12">
        {/* Discovery Controls */}
        <div className="space-y-6 lg:col-span-5">
          <div className="rounded-xl border border-panelBorder bg-panel p-5">
            <h2 className="text-sm font-semibold text-white">Discover 10 Fresh Topics</h2>
            <p className="mt-1 text-xs text-slate-400">
              Automatically deduplicates against your existing persistent topic backlog.
            </p>

            <div className="mt-4 space-y-3">
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-400">
                  Category
                </label>
                <select
                  value={selectedCategory}
                  onChange={(e) => setSelectedCategory(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-sm text-white"
                >
                  {TOPIC_CATEGORIES.map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="mb-1 block text-xs font-medium text-slate-400">
                  Optional Seed Keyword
                </label>
                <input
                  type="text"
                  value={seedKeyword}
                  onChange={(e) => setSeedKeyword(e.target.value)}
                  placeholder="e.g., black holes, neural lace, CRISPR"
                  className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-sm text-white placeholder-slate-500"
                />
              </div>

              <div>
                <label className="mb-1 block text-xs font-medium text-slate-400">
                  Engine Source
                </label>
                <select
                  value={provider}
                  onChange={(e) =>
                    setProvider(e.target.value as "auto" | "gemini" | "ollama" | "wikipedia")
                  }
                  className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-sm text-white"
                >
                  <option value="auto">Auto (Gemini → Local Ollama → Wikipedia API)</option>
                  <option value="gemini">Google Gemini Free Tier</option>
                  <option value="ollama">Local Ollama</option>
                  <option value="wikipedia">Wikipedia Public API (No Key)</option>
                </select>
              </div>

              <button
                type="button"
                onClick={handleGenerate10}
                disabled={generating}
                className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-sky-500 px-4 py-2.5 text-sm font-semibold text-slate-950 hover:bg-sky-400 disabled:opacity-60"
              >
                {generating ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <Compass className="h-4 w-4" />
                )}
                Generate 10 Topics
              </button>
            </div>
          </div>

          <form
            onSubmit={handleManualAdd}
            className="rounded-xl border border-panelBorder bg-panel p-5 space-y-3"
          >
            <h2 className="text-sm font-semibold text-white">Add Custom Topic</h2>
            <input
              type="text"
              value={manualTitle}
              onChange={(e) => setManualTitle(e.target.value)}
              placeholder="Enter exact topic title..."
              required
              className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-sm text-white placeholder-slate-500"
            />
            <input
              type="text"
              value={manualHook}
              onChange={(e) => setManualHook(e.target.value)}
              placeholder="Optional 3-second hook..."
              className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-sm text-white placeholder-slate-500"
            />
            <button
              type="submit"
              disabled={manualSaving}
              className="inline-flex w-full items-center justify-center gap-2 rounded-lg border border-slate-700 bg-obsidian px-4 py-2 text-sm font-medium text-slate-200 hover:bg-slate-800"
            >
              <Plus className="h-4 w-4" />
              Save Topic
            </button>
          </form>
        </div>

        {/* Topic Backlog */}
        <div className="lg:col-span-7">
          <div className="rounded-xl border border-panelBorder bg-panel p-5">
            <div className="mb-4 flex items-center justify-between">
              <h2 className="text-sm font-semibold text-white">
                Discovered & Saved Topics ({topics.length})
              </h2>
            </div>

            {loading ? (
              <div className="py-10 text-center text-sm text-slate-400">Loading topics...</div>
            ) : topics.length === 0 ? (
              <div className="rounded-lg border border-dashed border-slate-800 p-8 text-center text-sm text-slate-400">
                No topics discovered yet. Click &quot;Generate 10 Topics&quot; or add a custom topic.
              </div>
            ) : (
              <div className="space-y-3">
                {topics.map((t) => (
                  <div
                    key={t.id}
                    className="rounded-lg border border-slate-800 bg-obsidian p-4"
                  >
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div>
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="rounded bg-sky-500/15 px-2 py-0.5 text-[11px] font-medium text-sky-300">
                            {t.category}
                          </span>
                          <span className="rounded bg-slate-800 px-2 py-0.5 text-[11px] text-slate-400">
                            {t.suggested_duration_sec}s
                          </span>
                          <span className="rounded bg-slate-800 px-2 py-0.5 text-[11px] text-slate-400">
                            {t.source_engine}
                          </span>
                        </div>
                        <h3 className="mt-2 text-sm font-semibold text-white">{t.title}</h3>
                      </div>

                      <div className="flex items-center gap-1.5">
                        {t.status !== "approved" && t.status !== "completed" && (
                          <button
                            type="button"
                            onClick={() => handleApprove(t.id)}
                            title="Approve topic"
                            className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 p-1.5 text-emerald-300 hover:bg-emerald-500/20"
                          >
                            <Check className="h-3.5 w-3.5" />
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => handleSendToStudio(t)}
                          className="inline-flex items-center gap-1.5 rounded-lg bg-sky-500 px-3 py-1.5 text-xs font-semibold text-slate-950 hover:bg-sky-400"
                        >
                          <Clapperboard className="h-3.5 w-3.5" />
                          Produce Reel
                        </button>
                        <button
                          type="button"
                          onClick={() => handleDelete(t.id)}
                          title="Delete topic"
                          className="rounded-lg border border-slate-800 p-1.5 text-slate-500 hover:text-rose-400"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </div>

                    <p className="mt-2 text-xs font-medium text-amber-300/90">
                      Hook: &quot;{t.hook}&quot;
                    </p>
                    <p className="mt-1 text-xs leading-relaxed text-slate-400">
                      {t.description}
                    </p>
                    <div className="mt-2 text-[11px] text-slate-500">
                      Audience: {t.target_audience} • Status: {t.status}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </AppShell>
  );
}
