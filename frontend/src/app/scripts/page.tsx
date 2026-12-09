"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  FileText,
  Loader2,
  RefreshCw,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { api, Project, TOPIC_CATEGORIES } from "@/lib/api";

export default function ScriptsPage() {
  const [projects, setProjects] = useState<Project[]>([]);
  const [selectedId, setSelectedId] = useState<string>("");
  const [current, setCurrent] = useState<Project | null>(null);
  const [provider, setProvider] = useState<"auto" | "gemini" | "ollama" | "wikipedia">("auto");
  const [targetDuration, setTargetDuration] = useState(38);
  const [toneNotes, setToneNotes] = useState("");
  const [newTitle, setNewTitle] = useState("");
  const [newCat, setNewCat] = useState(TOPIC_CATEGORIES[0]);

  const [hook3s, setHook3s] = useState("");
  const [intro5s, setIntro5s] = useState("");
  const [mainBody, setMainBody] = useState("");
  const [ending, setEnding] = useState("");
  const [cta, setCta] = useState("");
  const [factualNotes, setFactualNotes] = useState("");

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [savedMsg, setSavedMsg] = useState<string | null>(null);

  function syncForm(proj: Project | null) {
    setCurrent(proj);
    if (proj?.script) {
      setHook3s(proj.script.hook_3s);
      setIntro5s(proj.script.intro_5s);
      setMainBody(proj.script.main_body);
      setEnding(proj.script.ending);
      setCta(proj.script.cta);
      setFactualNotes(proj.script.factual_notes);
    } else {
      setHook3s("");
      setIntro5s("");
      setMainBody("");
      setEnding("");
      setCta("Follow Curiosity.exe for daily discoveries in AI, science, and the future.");
      setFactualNotes("");
    }
  }

  useEffect(() => {
    api
      .listProjects()
      .then((list) => {
        setProjects(list);
        if (list.length > 0) {
          setSelectedId(list[0].id);
          syncForm(list[0]);
        }
      })
      .catch((e) => setError(e.message));
  }, []);

  async function handleCreateProject(e: React.FormEvent) {
    e.preventDefault();
    if (!newTitle.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const created = await api.createProject({ title: newTitle.trim(), category: newCat });
      setProjects((prev) => [created, ...prev]);
      setSelectedId(created.id);
      syncForm(created);
      setNewTitle("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create project.");
    } finally {
      setBusy(false);
    }
  }

  async function handleGenerateScript() {
    if (!current) return;
    setBusy(true);
    setError(null);
    setSavedMsg(null);
    try {
      const updated = await api.generateScript(current.id, {
        target_duration_sec: targetDuration,
        provider,
        tone_notes: toneNotes.trim() || undefined,
      });
      setProjects((prev) => prev.map((p) => (p.id === updated.id ? updated : p)));
      syncForm(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Script generation failed.");
    } finally {
      setBusy(false);
    }
  }

  async function handleSave(approved: boolean) {
    if (!current) return;
    setBusy(true);
    setError(null);
    setSavedMsg(null);
    try {
      const updated = await api.saveScript(current.id, {
        hook_3s: hook3s,
        intro_5s: intro5s,
        main_body: mainBody,
        ending,
        cta,
        factual_notes: factualNotes,
        approved,
      });
      setProjects((prev) => prev.map((p) => (p.id === updated.id ? updated : p)));
      syncForm(updated);
      setSavedMsg(approved ? "Script approved and saved!" : "Draft script saved.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save script.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <AppShell
      title="Script Generator"
      subtitle="Craft natural 30–45s scripts in simple English with clear fact vs. speculation separation."
      actions={
        current ? (
          <Link
            href={`/studio?project=${current.id}`}
            className="inline-flex items-center gap-2 rounded-lg bg-sky-500 px-3.5 py-2 text-xs font-semibold text-slate-950 hover:bg-sky-400"
          >
            Continue to Video Studio
            <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        ) : null
      }
    >
      {error && (
        <div className="mb-4 flex items-center gap-2 rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
          <AlertTriangle className="h-4 w-4 shrink-0 text-rose-400" />
          <span>{error}</span>
        </div>
      )}
      {savedMsg && (
        <div className="mb-4 flex items-center gap-2 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-sm text-emerald-200">
          <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />
          <span>{savedMsg}</span>
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-12">
        <div className="space-y-4 lg:col-span-4">
          <div className="rounded-xl border border-panelBorder bg-panel p-4 space-y-3">
            <label className="block text-xs font-medium text-slate-400">
              Select Existing Project
            </label>
            <select
              value={selectedId}
              onChange={(e) => {
                const id = e.target.value;
                setSelectedId(id);
                syncForm(projects.find((p) => p.id === id) || null);
              }}
              className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-sm text-white"
            >
              <option value="">-- Choose Project --</option>
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.title} ({p.status})
                </option>
              ))}
            </select>

            <form onSubmit={handleCreateProject} className="border-t border-slate-800 pt-3 space-y-2">
              <div className="text-xs font-medium text-slate-300">Or New Topic Project</div>
              <input
                type="text"
                value={newTitle}
                onChange={(e) => setNewTitle(e.target.value)}
                placeholder="Enter topic title..."
                className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-sm text-white"
              />
              <select
                value={newCat}
                onChange={(e) => setNewCat(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-sm text-white"
              >
                {TOPIC_CATEGORIES.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
              <button
                type="submit"
                disabled={busy}
                className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-xs font-medium text-slate-200 hover:bg-slate-800"
              >
                Create Project
              </button>
            </form>
          </div>

          {current && (
            <div className="rounded-xl border border-panelBorder bg-panel p-4 space-y-3">
              <div className="text-sm font-semibold text-white">AI Script Generation</div>
              <div>
                <label className="mb-1 block text-xs text-slate-400">
                  Target Duration: {targetDuration}s
                </label>
                <input
                  type="range"
                  min={30}
                  max={45}
                  value={targetDuration}
                  onChange={(e) => setTargetDuration(Number(e.target.value))}
                  className="w-full accent-sky-400"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs text-slate-400">AI Provider</label>
                <select
                  value={provider}
                  onChange={(e) =>
                    setProvider(e.target.value as "auto" | "gemini" | "ollama" | "wikipedia")
                  }
                  className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-sm text-white"
                >
                  <option value="auto">Auto (Gemini → Ollama → Wikipedia)</option>
                  <option value="gemini">Google Gemini Free Tier</option>
                  <option value="ollama">Local Ollama</option>
                  <option value="wikipedia">Wikipedia Fact Synthesizer</option>
                </select>
              </div>
              <textarea
                rows={2}
                value={toneNotes}
                onChange={(e) => setToneNotes(e.target.value)}
                placeholder="Optional angle or focus notes..."
                className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-xs text-white placeholder-slate-500"
              />
              <button
                type="button"
                onClick={handleGenerateScript}
                disabled={busy}
                className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-sky-500 px-4 py-2.5 text-sm font-semibold text-slate-950 hover:bg-sky-400 disabled:opacity-60"
              >
                {busy ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <RefreshCw className="h-4 w-4" />
                )}
                {current.script ? "Regenerate Script" : "Generate Script"}
              </button>
            </div>
          )}
        </div>

        <div className="lg:col-span-8">
          {!current ? (
            <div className="rounded-xl border border-panelBorder bg-panel p-10 text-center text-sm text-slate-400">
              <FileText className="mx-auto mb-2 h-8 w-8 text-slate-600" />
              Select or create a project to generate and edit its 5-part script.
            </div>
          ) : (
            <div className="rounded-xl border border-panelBorder bg-panel p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-3">
                <div>
                  <h2 className="text-base font-semibold text-white">{current.title}</h2>
                  <div className="mt-1 flex flex-wrap gap-2 text-xs text-slate-400">
                    <span>Engine: {current.script?.engine_used || "manual"}</span>
                    <span>•</span>
                    <span>Words: {current.script?.word_count || 0}</span>
                    <span>•</span>
                    <span>Est: {current.script?.estimated_duration_sec || 0}s</span>
                  </div>
                </div>
                {current.script_approved && (
                  <span className="rounded-full border border-emerald-500/30 bg-emerald-500/10 px-3 py-1 text-xs font-medium text-emerald-300">
                    Approved
                  </span>
                )}
              </div>

              <div className="space-y-3">
                <div>
                  <label className="mb-1 block text-xs font-medium text-sky-300">
                    First 3 Seconds — Powerful Hook
                  </label>
                  <textarea
                    rows={2}
                    value={hook3s}
                    onChange={(e) => setHook3s(e.target.value)}
                    className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-sm text-white"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-sky-300">
                    Next 5 Seconds — Subject Introduction
                  </label>
                  <textarea
                    rows={2}
                    value={intro5s}
                    onChange={(e) => setIntro5s(e.target.value)}
                    className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-sm text-white"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-sky-300">
                    Main Section — Interesting Explanation
                  </label>
                  <textarea
                    rows={4}
                    value={mainBody}
                    onChange={(e) => setMainBody(e.target.value)}
                    className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-sm text-white"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-sky-300">
                    Ending — Memorable Conclusion
                  </label>
                  <textarea
                    rows={2}
                    value={ending}
                    onChange={(e) => setEnding(e.target.value)}
                    className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-sm text-white"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-sky-300">
                    CTA — Follow Prompt
                  </label>
                  <input
                    type="text"
                    value={cta}
                    onChange={(e) => setCta(e.target.value)}
                    className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-sm text-white"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-400">
                    Factual Grounding & Speculation Notes
                  </label>
                  <input
                    type="text"
                    value={factualNotes}
                    onChange={(e) => setFactualNotes(e.target.value)}
                    className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-xs text-slate-300"
                  />
                </div>
              </div>

              <div className="flex flex-wrap gap-3 pt-2">
                <button
                  type="button"
                  onClick={() => handleSave(false)}
                  disabled={busy}
                  className="rounded-lg border border-slate-700 bg-obsidian px-4 py-2 text-sm font-medium text-slate-200 hover:bg-slate-800"
                >
                  Save Draft
                </button>
                <button
                  type="button"
                  onClick={() => handleSave(true)}
                  disabled={busy}
                  className="inline-flex items-center gap-2 rounded-lg bg-emerald-500 px-4 py-2 text-sm font-semibold text-slate-950 hover:bg-emerald-400"
                >
                  <CheckCircle2 className="h-4 w-4" />
                  Approve Script
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </AppShell>
  );
}
