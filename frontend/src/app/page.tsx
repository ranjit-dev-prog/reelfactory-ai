import Link from "next/link";
import {
  ArrowRight,
  CheckCircle2,
  Cpu,
  Film,
  Layers,
  Mic,
  Scissors,
  ShieldCheck,
  Sparkles,
  Subtitles,
} from "lucide-react";

export default function LandingPage() {
  const features = [
    {
      icon: Sparkles,
      title: "1. AI Topic & Script Pipeline",
      desc: "Discover non-duplicate topics and generate 30–45s structured scripts (hook, intro, body, CTA) via configured Gemini or internal Ollama gateway.",
    },
    {
      icon: Layers,
      title: "2. 6-Scene Visual Director",
      desc: "Break scripts into cohesive scenes, upload custom images in batch, or pull Wikimedia/NASA imagery synced to cloud object storage.",
    },
    {
      icon: Mic,
      title: "3. Neural Voiceover & Underscore",
      desc: "Generate English neural narration (Edge TTS) with speed calibration, ambient tracks, and scene transition audio mixing.",
    },
    {
      icon: Subtitles,
      title: "4. Word-Highlighted Subtitles",
      desc: "Transcribe and align captions into safe-zoned ASS and SRT formats burned cleanly during FFmpeg export.",
    },
    {
      icon: Scissors,
      title: "5. Clip Library & Multi-Aspect Editor",
      desc: "Upload video clips, auto-arrange sequences, trim speeds, apply LUT color presets, and export 9:16, 16:9, and 1:1 MP4 files.",
    },
    {
      icon: Cpu,
      title: "6. Cloud-Native ₹0/mo Architecture",
      desc: "Netlify Next.js frontend, FastAPI + FFmpeg backend on Render, Supabase PostgreSQL persistence, and private Supabase Storage.",
    },
  ];

  return (
    <div className="min-h-screen bg-obsidian text-slate-100">
      <header className="border-b border-panelBorder bg-obsidian/90 backdrop-blur">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-4 sm:px-6">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-sky-400/30 bg-sky-500/15 text-sky-400">
              <Sparkles className="h-5 w-5" />
            </div>
            <div>
              <div className="text-sm font-semibold text-white">ReelFactory AI</div>
              <div className="text-xs text-slate-400">Cloud Short-Video SaaS Studio</div>
            </div>
          </div>
          <nav className="flex flex-wrap items-center gap-2.5">
            <Link
              href="/login"
              className="inline-flex min-h-[40px] items-center rounded-lg border border-panelBorder bg-panel px-3.5 py-2 text-xs font-medium text-slate-200 hover:border-sky-500/40"
            >
              Sign In
            </Link>
            <Link
              href="/dashboard"
              className="inline-flex min-h-[40px] items-center rounded-lg border border-panelBorder bg-panel px-3.5 py-2 text-xs font-medium text-slate-200 hover:border-sky-500/40"
            >
              Dashboard
            </Link>
            <Link
              href="/studio"
              className="inline-flex min-h-[40px] items-center gap-2 rounded-lg bg-sky-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-sky-400"
            >
              Open Studio
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </nav>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-4 py-14 sm:px-6">
        <div className="max-w-3xl">
          <div className="inline-flex items-center gap-2 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-3 py-1 text-xs font-medium text-emerald-400">
            <ShieldCheck className="h-3.5 w-3.5" />
            Production SaaS Platform • AI Reels + Multi-Clip Video Editor
          </div>
          <h1 className="mt-5 text-3xl font-bold tracking-tight text-white sm:text-5xl">
            Produce finished Reels, Shorts &amp; edited video cuts from any browser.
          </h1>
          <p className="mt-4 text-base leading-relaxed text-slate-300 sm:text-lg">
            Built for creator teams and solo studios. Generate scripts, voiceovers, captions,
            and watermark-free 9:16 videos automatically—or trim and assemble uploaded clips in
            the multi-aspect <span className="font-semibold text-sky-400">FFmpeg Video Editor</span>.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Link
              href="/login"
              className="inline-flex min-h-[44px] items-center gap-2 rounded-lg bg-sky-500 px-5 py-3 text-sm font-semibold text-slate-950 hover:bg-sky-400"
            >
              Sign In / Get Started
              <ArrowRight className="h-4 w-4" />
            </Link>
            <Link
              href="/dashboard"
              className="inline-flex min-h-[44px] items-center gap-2 rounded-lg border border-panelBorder bg-panel px-5 py-3 text-sm font-medium text-slate-200 hover:border-sky-500/40"
            >
              Production Dashboard
            </Link>
            <Link
              href="/editor"
              className="inline-flex min-h-[44px] items-center gap-2 rounded-lg border border-panelBorder bg-panel px-5 py-3 text-sm font-medium text-slate-300 hover:border-sky-500/40"
            >
              <Film className="h-4 w-4 text-sky-400" />
              Clip Video Editor
            </Link>
          </div>
        </div>

        <section className="mt-14 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {features.map((f) => {
            const Icon = f.icon;
            return (
              <div
                key={f.title}
                className="rounded-xl border border-panelBorder bg-panel p-5"
              >
                <div className="flex h-10 w-10 items-center justify-center rounded-lg border border-sky-500/20 bg-sky-500/10 text-sky-400">
                  <Icon className="h-5 w-5" />
                </div>
                <h2 className="mt-4 text-base font-semibold text-white">{f.title}</h2>
                <p className="mt-2 text-sm leading-relaxed text-slate-400">{f.desc}</p>
              </div>
            );
          })}
        </section>

        <section className="mt-12 rounded-xl border border-panelBorder bg-panel p-6">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-sky-400">
            Platform Engineering &amp; Transparency
          </h3>
          <div className="mt-4 grid gap-4 text-sm text-slate-300 md:grid-cols-3">
            <div className="flex items-start gap-2.5">
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
              <div>
                <div className="font-medium text-white">Real Provider Verification</div>
                <p className="mt-1 text-xs text-slate-400">
                  Models display Ready only when active API keys, runtime libraries, or pulled weights are verified. No simulated AI responses.
                </p>
              </div>
            </div>
            <div className="flex items-start gap-2.5">
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
              <div>
                <div className="font-medium text-white">Clean Watermark-Free Exports</div>
                <p className="mt-1 text-xs text-slate-400">
                  Renders high-bitrate H.264 MP4s watermark-free by default across 9:16, 16:9, and 1:1 presets.
                </p>
              </div>
            </div>
            <div className="flex items-start gap-2.5">
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
              <div>
                <div className="font-medium text-white">Role-Based Workspace Security</div>
                <p className="mt-1 text-xs text-slate-400">
                  PBKDF2 password hashing, expiring signed media URLs, rate limits, and admin audit trails.
                </p>
              </div>
            </div>
          </div>
        </section>
      </main>
    </div>
  );
}
