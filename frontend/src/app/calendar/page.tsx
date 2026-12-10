"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { AlertTriangle, Calendar, Lock, Sparkles } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { api, Topic } from "@/lib/api";

export default function CalendarPage() {
  const [topics, setTopics] = useState<Topic[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .listTopics()
      .then(setTopics)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load topic backlog."));
  }, []);

  const days = ["Day 1", "Day 2", "Day 3", "Day 4", "Day 5", "Day 6", "Day 7"];

  return (
    <AppShell
      title="Content Calendar"
      subtitle="Two-videos-per-day editorial planning board (Curiosity.exe)."
    >
      {error && (
        <div className="mb-4 flex items-center gap-2 rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
          <AlertTriangle className="h-4 w-4 shrink-0 text-rose-400" />
          <span>{error}</span>
        </div>
      )}
      <div className="mb-6 flex items-start gap-3 rounded-xl border border-amber-500/30 bg-amber-500/10 p-4 text-xs text-amber-200">
        <Lock className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
        <div>
          <div className="font-semibold">
            Milestone 1 Guardrail — Automated Batch & Auto-Publishing Deferred to Phase 9
          </div>
          <p className="mt-1 text-amber-200/80">
            Per your phased roadmap, batch 5-video queuing and social publishing remain locked
            until the core single-video pipeline is verified end-to-end. No content is ever
            auto-published without explicit platform credentials and approval.
          </p>
        </div>
      </div>

      <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
        {days.map((day, dIdx) => {
          const morningTopic = topics[dIdx * 2];
          const eveningTopic = topics[dIdx * 2 + 1];
          return (
            <div
              key={day}
              className="rounded-xl border border-panelBorder bg-panel p-4 space-y-3"
            >
              <div className="flex items-center justify-between border-b border-slate-800 pb-2">
                <span className="flex items-center gap-1.5 text-sm font-semibold text-white">
                  <Calendar className="h-4 w-4 text-sky-400" />
                  {day}
                </span>
                <span className="text-[11px] text-slate-400">2 Reels / day</span>
              </div>

              {[
                { slot: "Slot A • 10:00 AM", topic: morningTopic },
                { slot: "Slot B • 07:00 PM", topic: eveningTopic },
              ].map((entry) => (
                <div
                  key={entry.slot}
                  className="rounded-lg border border-slate-800 bg-obsidian p-3 text-xs"
                >
                  <div className="text-[10px] font-medium uppercase tracking-wider text-slate-500">
                    {entry.slot}
                  </div>
                  {entry.topic ? (
                    <>
                      <div className="mt-1 font-medium text-slate-200 line-clamp-2">
                        {entry.topic.title}
                      </div>
                      <div className="mt-1.5 flex items-center justify-between text-[11px] text-slate-400">
                        <span>{entry.topic.category}</span>
                        <span>{entry.topic.status}</span>
                      </div>
                    </>
                  ) : (
                    <Link
                      href="/topics"
                      className="mt-1.5 inline-flex items-center gap-1 text-[11px] text-sky-400 hover:underline"
                    >
                      <Sparkles className="h-3 w-3" />
                      Assign from Topic Discovery
                    </Link>
                  )}
                </div>
              ))}
            </div>
          );
        })}
      </div>
    </AppShell>
  );
}
