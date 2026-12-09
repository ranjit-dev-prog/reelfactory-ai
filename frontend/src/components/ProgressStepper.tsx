"use client";

import { CheckCircle2, Circle, Loader2 } from "lucide-react";

export interface StepItem {
  key: string;
  label: string;
  done: boolean;
  active?: boolean;
}

export function ProgressStepper({ steps }: { steps: StepItem[] }) {
  return (
    <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
      {steps.map((step, idx) => (
        <div
          key={step.key}
          className={`flex items-center gap-2 rounded-lg border px-3 py-2 text-xs font-medium ${
            step.done
              ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
              : step.active
              ? "border-sky-500/40 bg-sky-500/10 text-sky-300"
              : "border-slate-800 bg-panel text-slate-400"
          }`}
        >
          {step.done ? (
            <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />
          ) : step.active ? (
            <Loader2 className="h-4 w-4 shrink-0 animate-spin text-sky-400" />
          ) : (
            <Circle className="h-4 w-4 shrink-0 text-slate-600" />
          )}
          <span className="truncate">
            {idx + 1}. {step.label}
          </span>
        </div>
      ))}
    </div>
  );
}
