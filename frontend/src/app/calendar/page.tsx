"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { AlertTriangle, Calendar, Loader2, Plus, Trash2 } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { api, Project, ScheduledPost } from "@/lib/api";
import { useSaaS } from "@/components/SaaSProvider";

const PLATFORMS = ["Instagram Reels", "YouTube Shorts", "TikTok", "Facebook Reels"];
const SLOTS = ["10:00 AM", "02:00 PM", "07:00 PM"];

export default function CalendarPage() {
  const { notify, confirm } = useSaaS();
  const [schedules, setSchedules] = useState<ScheduledPost[]>([]);
  const [projects, setProjects] = useState<Project[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [selectedProjectId, setSelectedProjectId] = useState("");
  const [title, setTitle] = useState("");
  const [scheduledDate, setScheduledDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [slotLabel, setSlotLabel] = useState(SLOTS[0]);
  const [platform, setPlatform] = useState(PLATFORMS[0]);
  const [notes, setNotes] = useState("");

  async function loadAll() {
    setLoading(true);
    setError(null);
    try {
      const [scheds, projs] = await Promise.all([api.listCalendar(), api.listProjects()]);
      setSchedules(scheds);
      setProjects(projs);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load editorial calendar.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadAll();
  }, []);

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    const chosenProj = projects.find((p) => p.id === selectedProjectId);
    const resolvedTitle = (title.trim() || chosenProj?.title || "").trim();
    if (!resolvedTitle) {
      setError("Enter a post title or pick an existing project.");
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const created = await api.createSchedule({
        project_id: selectedProjectId || null,
        title: resolvedTitle,
        scheduled_date: scheduledDate,
        slot_label: slotLabel,
        platform,
        notes: notes.trim(),
      });
      setSchedules((prev) => [...prev, created].sort((a, b) => a.scheduled_date.localeCompare(b.scheduled_date)));
      setTitle("");
      setNotes("");
      setSelectedProjectId("");
      notify({ type: "success", title: "Release scheduled", description: `${created.title} on ${created.scheduled_date}` });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to schedule item.");
    } finally {
      setSaving(false);
    }
  }

  async function handleDelete(item: ScheduledPost) {
    const ok = await confirm({
      title: "Remove Scheduled Release?",
      description: `Remove "${item.title}" (${item.scheduled_date} • ${item.slot_label}) from the calendar? The underlying video project is kept.`,
      confirmLabel: "Remove Slot",
      destructive: true,
    });
    if (!ok) return;
    try {
      await api.deleteSchedule(item.id);
      setSchedules((prev) => prev.filter((s) => s.id !== item.id));
      notify({ type: "info", title: "Schedule removed" });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to remove schedule.");
    }
  }

  return (
    <AppShell
      title="Content Calendar"
      subtitle="Database-persisted editorial publishing schedule for completed Reels & Shorts."
    >
      {error && (
        <div className="mb-4 flex items-center gap-2 rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
          <AlertTriangle className="h-4 w-4 shrink-0 text-rose-400" />
          <span>{error}</span>
        </div>
      )}

      <section className="mb-6 rounded-xl border border-panelBorder bg-panel p-5">
        <h2 className="text-sm font-semibold text-white">Schedule New Release</h2>
        <form onSubmit={handleCreate} className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-12">
          <div className="lg:col-span-3">
            <label className="mb-1 block text-xs text-slate-400">Link Project (Optional)</label>
            <select
              value={selectedProjectId}
              onChange={(e) => {
                setSelectedProjectId(e.target.value);
                const p = projects.find((x) => x.id === e.target.value);
                if (p && !title.trim()) setTitle(p.title);
              }}
              className="min-h-[44px] w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-xs text-white"
            >
              <option value="">Custom standalone entry</option>
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.title} ({p.status})
                </option>
              ))}
            </select>
          </div>
          <div className="lg:col-span-3">
            <label className="mb-1 block text-xs text-slate-400">Title</label>
            <input
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Video title"
              className="min-h-[44px] w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-xs text-white"
            />
          </div>
          <div className="lg:col-span-2">
            <label className="mb-1 block text-xs text-slate-400">Date</label>
            <input
              type="date"
              value={scheduledDate}
              onChange={(e) => setScheduledDate(e.target.value)}
              required
              className="min-h-[44px] w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-xs text-white"
            />
          </div>
          <div className="lg:col-span-2">
            <label className="mb-1 block text-xs text-slate-400">Slot &amp; Platform</label>
            <div className="flex gap-1.5">
              <select
                value={slotLabel}
                onChange={(e) => setSlotLabel(e.target.value)}
                className="min-h-[44px] flex-1 rounded-lg border border-slate-700 bg-obsidian px-2 py-2 text-xs text-white"
              >
                {SLOTS.map((s) => (
                  <option key={s} value={s}>{s}</option>
                ))}
              </select>
              <select
                value={platform}
                onChange={(e) => setPlatform(e.target.value)}
                className="min-h-[44px] flex-1 rounded-lg border border-slate-700 bg-obsidian px-2 py-2 text-xs text-white"
              >
                {PLATFORMS.map((p) => (
                  <option key={p} value={p}>{p}</option>
                ))}
              </select>
            </div>
          </div>
          <div className="flex items-end lg:col-span-2">
            <button
              type="submit"
              disabled={saving}
              className="inline-flex min-h-[44px] w-full items-center justify-center gap-1.5 rounded-lg bg-sky-500 px-3 py-2 text-xs font-semibold text-slate-950 hover:bg-sky-400 disabled:opacity-60"
            >
              {saving ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Plus className="h-3.5 w-3.5" />}
              Schedule
            </button>
          </div>
        </form>
      </section>

      {loading ? (
        <div className="py-12 text-sm text-slate-400">Loading schedule...</div>
      ) : schedules.length === 0 ? (
        <div className="rounded-xl border border-panelBorder bg-panel p-12 text-center">
          <Calendar className="mx-auto h-8 w-8 text-slate-500" />
          <p className="mt-3 text-sm font-medium text-white">No scheduled releases yet</p>
          <p className="mt-1 text-xs text-slate-400">
            Schedule any project or campaign topic above to track upcoming publishing dates.
          </p>
        </div>
      ) : (
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {schedules.map((item) => (
            <div
              key={item.id}
              className="flex flex-col justify-between rounded-xl border border-panelBorder bg-panel p-4"
            >
              <div>
                <div className="flex items-center justify-between gap-2 text-xs">
                  <span className="rounded bg-sky-500/15 px-2 py-0.5 font-medium text-sky-400">
                    {item.scheduled_date} • {item.slot_label}
                  </span>
                  <span className="text-[11px] text-slate-400">{item.platform}</span>
                </div>
                <h3 className="mt-2.5 text-sm font-semibold text-white">{item.title}</h3>
                {item.notes && <p className="mt-1 text-xs text-slate-400">{item.notes}</p>}
              </div>

              <div className="mt-4 flex items-center justify-between border-t border-panelBorder pt-3 text-xs">
                {item.project_id ? (
                  <Link href={`/studio?project=${item.project_id}`} className="text-sky-400 hover:underline">
                    Open Studio Project
                  </Link>
                ) : (
                  <span className="text-slate-500">Standalone slot</span>
                )}
                <button
                  type="button"
                  onClick={() => handleDelete(item)}
                  className="inline-flex min-h-[36px] items-center gap-1 rounded-lg border border-panelBorder px-2.5 py-1 text-xs text-rose-400 hover:bg-rose-500/10"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  Remove
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </AppShell>
  );
}
