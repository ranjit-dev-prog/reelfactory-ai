import Link from "next/link";
import {
  ArrowRight,
  CheckCircle2,
  Cpu,
  Film,
  Layers,
  Mic,
  ShieldCheck,
  Sparkles,
  Subtitles,
} from "lucide-react";

export default function LandingPage() {
  const features = [
    {
      icon: Sparkles,
      title: "1. Topic & Script Pipeline",
      desc: "Discover non-duplicate topics across 8 niches and structure 30–45s scripts (3s hook, 5s intro, body, ending, CTA) with Gemini Free Tier, local Ollama, or Wikipedia fact grounding.",
    },
    {
      icon: Layers,
      title: "2. 6-Scene Visual Director",
      desc: "Break scripts into 5–8 cohesive scenes. Import your own 6 images or pull public-domain NASA/Wikimedia imagery and local Pillow editorial slides.",
    },
    {
      icon: Mic,
      title: "3. Neural Voiceover & Audio",
      desc: "Generate crisp English narration using free Edge TTS neural voices (plus offline Windows SAPI fallback), adjustable speed, ambient underscore, and transition SFX.",
    },
    {
      icon: Subtitles,
      title: "4. Whisper Word-Highlighted Subtitles",
      desc: "Transcribe and align captions with CPU-optimized faster-whisper (tiny.en int8) and export safe-zoned ASS & SRT files for Reels and Shorts.",
    },
    {
      icon: Film,
      title: "5. Automated 1080×1920 FFmpeg Engine",
      desc: "Render zoom/pan Ken Burns motion, crossfades, ducked audio, and clean watermark-free visuals into a ready-to-upload 9:16 H.264 30fps MP4.",
    },
    {
      icon: Cpu,
      title: "6. Built for 8 GB RAM Laptops",
      desc: "No GPU required. Scene-by-scene sequential rendering, automatic temporary cleanup, and duplicate job protection keep memory usage low.",
    },
  ];

  return (
    <div className="min-h-screen bg-obsidian text-slate-100">
      <header className="border-b border-panelBorder bg-obsidian/90 backdrop-blur">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-6 py-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-sky-400/30 bg-sky-500/15 text-sky-400">
              <Sparkles className="h-5 w-5" />
            </div>
            <div>
              <div className="text-sm font-semibold text-white">ReelFactory AI</div>
              <div className="text-xs text-slate-400">Curiosity.exe Production Platform</div>
            </div>
          </div>
          <nav className="flex items-center gap-3">
            <Link
              href="/dashboard"
              className="rounded-lg border border-slate-700 px-3.5 py-2 text-sm font-medium text-slate-200 hover:bg-slate-800"
            >
              Dashboard
            </Link>
            <Link
              href="/studio"
              className="inline-flex items-center gap-2 rounded-lg bg-sky-500 px-4 py-2 text-sm font-semibold text-slate-950 hover:bg-sky-400"
            >
              Open Video Studio
              <ArrowRight className="h-4 w-4" />
            </Link>
          </nav>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-6 py-14">
        <div className="max-w-3xl">
          <div className="inline-flex items-center gap-2 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-3 py-1 text-xs font-medium text-emerald-300">
            <ShieldCheck className="h-3.5 w-3.5" />
            Zero Initial Investment • Free & Open-Source Stack • No GPU Needed
          </div>
          <h1 className="mt-5 text-3xl font-bold tracking-tight text-white sm:text-5xl">
            Produce finished 9:16 vertical Reels & Shorts without manual video editing.
          </h1>
          <p className="mt-4 text-base leading-relaxed text-slate-300 sm:text-lg">
            Built for <span className="font-semibold text-sky-300">Curiosity.exe</span> and
            automated creators. Enter any topic, generate or refine a 30–45 second script,
            attach 6 visuals, synthesize voiceover and subtitles, and export a 1080×1920 MP4
            ready for Instagram Reels, YouTube Shorts, and Facebook Reels.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Link
              href="/dashboard"
              className="inline-flex items-center gap-2 rounded-lg bg-sky-500 px-5 py-3 text-sm font-semibold text-slate-950 hover:bg-sky-400"
            >
              Launch Dashboard
              <ArrowRight className="h-4 w-4" />
            </Link>
            <Link
              href="/topics"
              className="inline-flex items-center gap-2 rounded-lg border border-slate-700 bg-panel px-5 py-3 text-sm font-medium text-slate-200 hover:bg-slate-800"
            >
              Discover Topics
            </Link>
            <Link
              href="/settings"
              className="inline-flex items-center gap-2 rounded-lg border border-slate-800 px-5 py-3 text-sm font-medium text-slate-400 hover:text-slate-200"
            >
              Check Engine & Free-Tier Limits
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
          <h3 className="text-sm font-semibold uppercase tracking-wider text-sky-400">
            Transparent Free-Tier Architecture
          </h3>
          <div className="mt-4 grid gap-4 text-sm text-slate-300 md:grid-cols-3">
            <div className="flex items-start gap-2.5">
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
              <div>
                <div className="font-medium text-white">No Mandatory Paid APIs</div>
                <p className="mt-1 text-xs text-slate-400">
                  Optional Gemini Free Tier & Hugging Face tokens work when configured; local
                  Ollama, Wikipedia API, NASA/Wikimedia, Edge TTS, and Pillow Studio run with
                  zero billing.
                </p>
              </div>
            </div>
            <div className="flex items-start gap-2.5">
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
              <div>
                <div className="font-medium text-white">Honest Rate-Limit Handling</div>
                <p className="mt-1 text-xs text-slate-400">
                  Free quotas (Gemini RPM/RPD, Edge TTS network dependency) are surfaced clearly
                  in Engine Settings with automatic local fallbacks.
                </p>
              </div>
            </div>
            <div className="flex items-start gap-2.5">
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
              <div>
                <div className="font-medium text-white">Milestone 1 Focused</div>
                <p className="mt-1 text-xs text-slate-400">
                  Topic → Script → 6 Images → Voiceover → Subtitles → 1080×1920 MP4 Download,
                  verified end-to-end before batch scaling.
                </p>
              </div>
            </div>
          </div>
        </section>
      </main>
    </div>
  );
}
