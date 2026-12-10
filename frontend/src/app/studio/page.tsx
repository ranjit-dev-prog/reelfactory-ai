"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Clapperboard,
  Copy,
  ImagePlus,
  Loader2,
  Mic,
  Music,
  Play,
  RefreshCw,
  Sparkles,
  Subtitles,
  Upload,
  Wand2,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { ProgressStepper } from "@/components/ProgressStepper";
import { VideoPreviewPlayer } from "@/components/VideoPreviewPlayer";
import {
  api,
  AudioOptions,
  mediaUrl,
  Project,
  TOPIC_CATEGORIES,
} from "@/lib/api";

function StudioWorkspace() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const initialProjectId = searchParams.get("project");

  const [projects, setProjects] = useState<Project[]>([]);
  const [project, setProject] = useState<Project | null>(null);
  const [audioOpts, setAudioOpts] = useState<AudioOptions | null>(null);
  const [loading, setLoading] = useState(true);
  const [busyStep, setBusyStep] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Quick topic start inside Studio
  const [newTopic, setNewTopic] = useState("");
  const [newCategory, setNewCategory] = useState(TOPIC_CATEGORIES[0]);

  // Script controls & editor
  const [scriptProvider, setScriptProvider] = useState<"auto" | "gemini" | "ollama" | "wikipedia">("auto");
  const [targetSec, setTargetSec] = useState(38);
  const [hook3s, setHook3s] = useState("");
  const [intro5s, setIntro5s] = useState("");
  const [mainBody, setMainBody] = useState("");
  const [ending, setEnding] = useState("");
  const [cta, setCta] = useState("");

  // Visuals
  const [sceneCount, setSceneCount] = useState(6);
  const [visualStyle, setVisualStyle] = useState(
    "cinematic dark futuristic editorial, moody neon cyan & slate lighting"
  );
  const [visualSource, setVisualSource] = useState<
    "auto_free" | "pillow_studio" | "nasa" | "wikimedia" | "huggingface"
  >("auto_free");

  // Voice & Audio & Subtitles
  const [voiceName, setVoiceName] = useState("en-US-AndrewNeural");
  const [voiceRate, setVoiceRate] = useState("+0%");
  const [ttsEngine, setTtsEngine] = useState<"auto" | "edge_tts" | "offline_sapi">("auto");
  const [subtitleEngine, setSubtitleEngine] = useState<"auto" | "faster_whisper" | "word_timing">("auto");
  const [musicTrack, setMusicTrack] = useState("ambient_deep_space");
  const [musicVolume, setMusicVolume] = useState(0.14);
  const [sfxEnabled, setSfxEnabled] = useState(true);
  const [burnSubtitles, setBurnSubtitles] = useState(true);
  const [includeWatermark, setIncludeWatermark] = useState(false);
  const [aspectRatio, setAspectRatio] = useState<"9:16" | "16:9" | "1:1">("9:16");
  const [colorPreset, setColorPreset] = useState<"none" | "cinematic_cool" | "warm_contrast" | "vibrant_pop" | "mono_noir">("none");
  const [exportPreset, setExportPreset] = useState<"high" | "balanced" | "compact">("high");

  const hydrateProject = useCallback((p: Project | null) => {
    setProject(p);
    if (!p) return;
    setVoiceName(p.voice_name || "en-US-AndrewNeural");
    setVoiceRate(p.voice_rate || "+0%");
    setMusicTrack(p.music_track || "ambient_deep_space");
    setMusicVolume(typeof p.music_volume === "number" ? p.music_volume : 0.14);
    setSfxEnabled(p.sfx_enabled);
    if (p.script) {
      setHook3s(p.script.hook_3s);
      setIntro5s(p.script.intro_5s);
      setMainBody(p.script.main_body);
      setEnding(p.script.ending);
      setCta(p.script.cta);
    } else {
      setHook3s("");
      setIntro5s("");
      setMainBody("");
      setEnding("");
      setCta("Follow Curiosity.exe for daily discoveries in AI, science, and the future.");
    }
  }, []);

  useEffect(() => {
    Promise.all([api.listProjects(), api.getAudioOptions()])
      .then(async ([list, opts]) => {
        setProjects(list);
        setAudioOpts(opts);
        const chosenId = initialProjectId || list[0]?.id;
        if (chosenId) {
          const full = await api.getProject(chosenId);
          hydrateProject(full);
        }
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to initialize Studio."))
      .finally(() => setLoading(false));
  }, [initialProjectId, hydrateProject]);

  // Poll render progress while job is queued/running
  useEffect(() => {
    if (!project) return;
    const jobStatus = project.latest_job?.status;
    if (jobStatus !== "queued" && jobStatus !== "running") return;

    const timer = setInterval(async () => {
      try {
        const updated = await api.getProject(project.id);
        hydrateProject(updated);
        setProjects((prev) => prev.map((x) => (x.id === updated.id ? updated : x)));
      } catch {
        // ignore transient poll error
      }
    }, 1500);
    return () => clearInterval(timer);
  }, [project?.id, project?.latest_job?.status, hydrateProject]);

  function applyUpdatedProject(updated: Project, msg?: string) {
    hydrateProject(updated);
    setProjects((prev) => {
      const exists = prev.some((p) => p.id === updated.id);
      return exists ? prev.map((p) => (p.id === updated.id ? updated : p)) : [updated, ...prev];
    });
    if (msg) setNotice(msg);
  }

  async function handleStartTopic(e: React.FormEvent) {
    e.preventDefault();
    if (!newTopic.trim()) return;
    setBusyStep("create");
    setError(null);
    setNotice(null);
    try {
      const created = await api.createProject({ title: newTopic.trim(), category: newCategory });
      applyUpdatedProject(created, `Project created: "${created.title}"`);
      setNewTopic("");
      router.replace(`/studio?project=${created.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create project.");
    } finally {
      setBusyStep(null);
    }
  }

  async function handleGenerateScript() {
    if (!project) return;
    setBusyStep("script");
    setError(null);
    setNotice(null);
    try {
      const updated = await api.generateScript(project.id, {
        target_duration_sec: targetSec,
        provider: scriptProvider,
      });
      applyUpdatedProject(updated, `Script generated (${updated.script?.engine_used}).`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Script generation failed.");
    } finally {
      setBusyStep(null);
    }
  }

  async function handleSaveScript(approved: boolean) {
    if (!project) return;
    setBusyStep("save_script");
    setError(null);
    setNotice(null);
    try {
      const updated = await api.saveScript(project.id, {
        hook_3s: hook3s,
        intro_5s: intro5s,
        main_body: mainBody,
        ending,
        cta,
        approved,
      });
      applyUpdatedProject(updated, approved ? "Script approved!" : "Script draft saved.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save script.");
    } finally {
      setBusyStep(null);
    }
  }

  async function handleBreakIntoScenes() {
    if (!project) return;
    setBusyStep("scenes_plan");
    setError(null);
    setNotice(null);
    try {
      const updated = await api.generateScenes(project.id, {
        scene_count: sceneCount,
        visual_style: visualStyle,
        provider: "auto",
      });
      applyUpdatedProject(updated, `Storyboard created with ${updated.scenes.length} scenes.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to break script into scenes.");
    } finally {
      setBusyStep(null);
    }
  }

  async function handleGenerateAllVisuals() {
    if (!project) return;
    setBusyStep("visuals_gen");
    setError(null);
    setNotice(null);
    try {
      const updated = await api.generateSceneVisuals(project.id, { source: visualSource });
      applyUpdatedProject(updated, `All ${updated.scenes.length} scene visuals are ready.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Visual generation failed.");
    } finally {
      setBusyStep(null);
    }
  }

  async function handleBatchUpload(files: FileList | null) {
    if (!project || !files || files.length === 0) return;
    setBusyStep("visuals_upload");
    setError(null);
    setNotice(null);
    try {
      const updated = await api.uploadBatchSceneImages(project.id, Array.from(files));
      applyUpdatedProject(updated, `Imported ${files.length} image(s) into scenes.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Batch upload failed.");
    } finally {
      setBusyStep(null);
    }
  }

  async function handleSingleSceneUpload(sceneIndex: number, file: File | undefined) {
    if (!project || !file) return;
    setBusyStep(`upload_${sceneIndex}`);
    setError(null);
    try {
      const updated = await api.uploadSceneImage(project.id, sceneIndex, file);
      applyUpdatedProject(updated, `Updated image for Scene ${sceneIndex + 1}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Scene upload failed.");
    } finally {
      setBusyStep(null);
    }
  }

  async function handleCameraChange(sceneIndex: number, camera_movement: string) {
    if (!project) return;
    try {
      const updated = await api.updateScene(project.id, sceneIndex, { camera_movement });
      applyUpdatedProject(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update camera movement.");
    }
  }

  async function handleGenerateVoiceover() {
    if (!project) return;
    setBusyStep("voiceover");
    setError(null);
    setNotice(null);
    try {
      const updated = await api.generateVoiceover(project.id, {
        voice_name: voiceName,
        rate: voiceRate,
        engine: ttsEngine,
      });
      applyUpdatedProject(
        updated,
        `Voiceover generated (${updated.voiceover_duration_sec?.toFixed(1)}s).`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Voiceover generation failed.");
    } finally {
      setBusyStep(null);
    }
  }

  async function handleGenerateSubtitles() {
    if (!project) return;
    setBusyStep("subtitles");
    setError(null);
    setNotice(null);
    try {
      const updated = await api.generateSubtitles(project.id, {
        engine: subtitleEngine,
        max_words_per_line: 4,
      });
      applyUpdatedProject(
        updated,
        `Subtitles aligned (${updated.subtitle_engine}, ${updated.subtitle_segments.length} lines).`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Subtitle generation failed.");
    } finally {
      setBusyStep(null);
    }
  }

  async function handleUploadMusic(file: File | undefined) {
    if (!file) return;
    setBusyStep("music_upload");
    setError(null);
    try {
      const res = await api.uploadCustomMusic(file);
      const opts = await api.getAudioOptions();
      setAudioOpts(opts);
      setMusicTrack(res.id);
      setNotice(`Uploaded custom music track: ${res.label}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Music upload failed.");
    } finally {
      setBusyStep(null);
    }
  }

  async function handleAssembleVideo() {
    if (!project) return;
    setBusyStep("render");
    setError(null);
    setNotice(null);
    try {
      const job = await api.startRender(project.id, {
        music_track: musicTrack,
        music_volume: musicVolume,
        sfx_enabled: sfxEnabled,
        burn_subtitles: burnSubtitles,
        include_watermark: includeWatermark,
        aspect_ratio: aspectRatio,
        color_preset: colorPreset,
        export_preset: exportPreset,
      });
      const refreshed = await api.getProject(project.id);
      applyUpdatedProject(refreshed, `Render started (${job.current_step}).`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not start FFmpeg assembly.");
    } finally {
      setBusyStep(null);
    }
  }

  const allImagesReady =
    (project?.scenes.length ?? 0) > 0 &&
    project!.scenes.every((s) => Boolean(s.image_url));
  const isRendering =
    project?.latest_job?.status === "queued" || project?.latest_job?.status === "running";

  const steps = [
    { key: "topic", label: "Topic", done: Boolean(project) },
    { key: "script", label: "Script", done: Boolean(project?.script) },
    { key: "visuals", label: "6 Visuals", done: allImagesReady },
    { key: "voice", label: "Voiceover", done: Boolean(project?.voiceover_url) },
    { key: "subs", label: "Subtitles", done: Boolean(project?.subtitle_ass_url) },
    {
      key: "mp4",
      label: "Vertical MP4",
      done: project?.status === "completed" && Boolean(project?.video_url),
      active: isRendering,
    },
  ];

  return (
    <AppShell
      title="Video Generator Studio"
      subtitle="End-to-end automated 1080×1920 vertical reel pipeline — no manual timeline editing."
    >
      {error && (
        <div className="mb-4 flex items-center gap-2 rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
          <AlertTriangle className="h-4 w-4 shrink-0 text-rose-400" />
          <span>{error}</span>
        </div>
      )}
      {notice && (
        <div className="mb-4 flex items-center gap-2 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-sm text-emerald-200">
          <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />
          <span>{notice}</span>
        </div>
      )}

      {/* Project Selector / Quick Topic Input */}
      <section className="mb-6 rounded-xl border border-panelBorder bg-panel p-4">
        <div className="grid gap-4 lg:grid-cols-12">
          <div className="lg:col-span-5">
            <label className="mb-1 block text-xs font-medium text-slate-400">
              Active Reel Project
            </label>
            <select
              value={project?.id || ""}
              onChange={async (e) => {
                if (!e.target.value) return;
                setError(null);
                try {
                  const full = await api.getProject(e.target.value);
                  hydrateProject(full);
                  router.replace(`/studio?project=${full.id}`);
                } catch (err) {
                  setError(err instanceof Error ? err.message : "Failed to load selected project.");
                }
              }}
              className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-sm text-white"
            >
              <option value="">-- Select a project --</option>
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.title} ({p.status})
                </option>
              ))}
            </select>
          </div>

          <form onSubmit={handleStartTopic} className="grid gap-2 sm:grid-cols-12 lg:col-span-7">
            <div className="sm:col-span-6">
              <label className="mb-1 block text-xs font-medium text-slate-400">
                Or Start New Topic
              </label>
              <input
                type="text"
                value={newTopic}
                onChange={(e) => setNewTopic(e.target.value)}
                placeholder="Enter video topic..."
                className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-sm text-white placeholder-slate-500"
              />
            </div>
            <div className="sm:col-span-3">
              <label className="mb-1 block text-xs font-medium text-slate-400">
                Category
              </label>
              <select
                value={newCategory}
                onChange={(e) => setNewCategory(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-sm text-white"
              >
                {TOPIC_CATEGORIES.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </div>
            <div className="flex items-end sm:col-span-3">
              <button
                type="submit"
                disabled={busyStep === "create"}
                className="w-full rounded-lg bg-sky-500 px-3 py-2 text-sm font-semibold text-slate-950 hover:bg-sky-400"
              >
                Create
              </button>
            </div>
          </form>
        </div>

        <div className="mt-4">
          <ProgressStepper steps={steps} />
        </div>
      </section>

      {loading ? (
        <div className="flex items-center gap-2 py-12 text-sm text-slate-400">
          <Loader2 className="h-4 w-4 animate-spin" />
          Loading Studio workspace...
        </div>
      ) : !project ? (
        <div className="rounded-xl border border-panelBorder bg-panel p-10 text-center text-sm text-slate-400">
          Enter a new topic above to start building your first vertical MP4 reel.
        </div>
      ) : (
        <div className="grid gap-6 xl:grid-cols-12">
          {/* Left 8 Columns: Steps 1-5 */}
          <div className="space-y-6 xl:col-span-8">
            {/* STEP 1: SCRIPT */}
            <section className="rounded-xl border border-panelBorder bg-panel p-5">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h2 className="flex items-center gap-2 text-base font-semibold text-white">
                    <Sparkles className="h-4 w-4 text-sky-400" />
                    Step 1 — Script (30–45s Structured Narration)
                  </h2>
                  <p className="mt-0.5 text-xs text-slate-400">
                    {project.script
                      ? `${project.script.word_count} words • ~${project.script.estimated_duration_sec}s • Engine: ${project.script.engine_used}`
                      : "Generate with Gemini / Ollama / Wikipedia or write your own script below."}
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <select
                    value={targetSec}
                    onChange={(e) => setTargetSec(Number(e.target.value))}
                    className="rounded-lg border border-slate-700 bg-obsidian px-2.5 py-1.5 text-xs text-white"
                  >
                    <option value={34}>~34s</option>
                    <option value={38}>~38s</option>
                    <option value={42}>~42s</option>
                  </select>
                  <select
                    value={scriptProvider}
                    onChange={(e) =>
                      setScriptProvider(
                        e.target.value as "auto" | "gemini" | "ollama" | "wikipedia"
                      )
                    }
                    className="rounded-lg border border-slate-700 bg-obsidian px-2.5 py-1.5 text-xs text-white"
                  >
                    <option value="auto">Auto AI</option>
                    <option value="gemini">Gemini Free Tier</option>
                    <option value="ollama">Local Ollama</option>
                    <option value="wikipedia">Wikipedia Facts</option>
                  </select>
                  <button
                    type="button"
                    onClick={handleGenerateScript}
                    disabled={busyStep === "script"}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-sky-500 px-3 py-1.5 text-xs font-semibold text-slate-950 hover:bg-sky-400 disabled:opacity-60"
                  >
                    {busyStep === "script" ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <RefreshCw className="h-3.5 w-3.5" />
                    )}
                    {project.script ? "Regenerate" : "Generate Script"}
                  </button>
                </div>
              </div>

              <div className="mt-4 grid gap-3 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block text-[11px] font-medium text-slate-400">
                    Hook (First 3s)
                  </label>
                  <textarea
                    rows={2}
                    value={hook3s}
                    onChange={(e) => setHook3s(e.target.value)}
                    placeholder="Opening curiosity hook..."
                    className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-xs text-white"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] font-medium text-slate-400">
                    Subject Intro (Next 5s)
                  </label>
                  <textarea
                    rows={2}
                    value={intro5s}
                    onChange={(e) => setIntro5s(e.target.value)}
                    placeholder="Clear introduction..."
                    className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-xs text-white"
                  />
                </div>
                <div className="sm:col-span-2">
                  <label className="mb-1 block text-[11px] font-medium text-slate-400">
                    Main Section (Interesting Explanation)
                  </label>
                  <textarea
                    rows={3}
                    value={mainBody}
                    onChange={(e) => setMainBody(e.target.value)}
                    placeholder="Simple English factual explanation..."
                    className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-xs text-white"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] font-medium text-slate-400">
                    Memorable Ending
                  </label>
                  <textarea
                    rows={2}
                    value={ending}
                    onChange={(e) => setEnding(e.target.value)}
                    placeholder="Memorable final insight..."
                    className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-xs text-white"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] font-medium text-slate-400">
                    Follow CTA
                  </label>
                  <textarea
                    rows={2}
                    value={cta}
                    onChange={(e) => setCta(e.target.value)}
                    className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-xs text-white"
                  />
                </div>
              </div>

              <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
                <div className="text-[11px] text-slate-400">
                  {project.script?.factual_notes}
                </div>
                <div className="flex gap-2">
                  <button
                    type="button"
                    onClick={() => handleSaveScript(false)}
                    disabled={busyStep === "save_script"}
                    className="rounded-lg border border-slate-700 bg-obsidian px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800"
                  >
                    Save Script
                  </button>
                  <button
                    type="button"
                    onClick={() => handleSaveScript(true)}
                    disabled={busyStep === "save_script"}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-500 px-3 py-1.5 text-xs font-semibold text-slate-950 hover:bg-emerald-400"
                  >
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    Approve Script
                  </button>
                </div>
              </div>
            </section>

            {/* STEP 2: 6 SCENES & VISUALS */}
            <section className="rounded-xl border border-panelBorder bg-panel p-5">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h2 className="flex items-center gap-2 text-base font-semibold text-white">
                    <ImagePlus className="h-4 w-4 text-sky-400" />
                    Step 2 — Visual Storyboard (6 Scenes: Generate or Import Images)
                  </h2>
                  <p className="mt-0.5 text-xs text-slate-400">
                    All images are automatically formatted to 1080×1920 vertical framing.
                  </p>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <select
                    value={sceneCount}
                    onChange={(e) => setSceneCount(Number(e.target.value))}
                    className="rounded-lg border border-slate-700 bg-obsidian px-2.5 py-1.5 text-xs text-white"
                  >
                    {[5, 6, 7, 8].map((n) => (
                      <option key={n} value={n}>
                        {n} Scenes
                      </option>
                    ))}
                  </select>
                  <button
                    type="button"
                    onClick={handleBreakIntoScenes}
                    disabled={busyStep === "scenes_plan" || !project.script}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-sky-500 px-3 py-1.5 text-xs font-semibold text-slate-950 hover:bg-sky-400 disabled:opacity-50"
                  >
                    {busyStep === "scenes_plan" ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <Wand2 className="h-3.5 w-3.5" />
                    )}
                    {project.scenes.length > 0 ? "Re-Plan Scenes" : "Create 6 Scenes"}
                  </button>
                </div>
              </div>

              <div className="mt-3 flex flex-wrap items-center gap-2 border-b border-slate-800 pb-4">
                <input
                  type="text"
                  value={visualStyle}
                  onChange={(e) => setVisualStyle(e.target.value)}
                  className="min-w-[240px] flex-1 rounded-lg border border-slate-700 bg-obsidian px-3 py-1.5 text-xs text-slate-200"
                  placeholder="Consistent visual style..."
                />
                <select
                  value={visualSource}
                  onChange={(e) =>
                    setVisualSource(
                      e.target.value as
                        | "auto_free"
                        | "pillow_studio"
                        | "nasa"
                        | "wikimedia"
                        | "huggingface"
                    )
                  }
                  className="rounded-lg border border-slate-700 bg-obsidian px-2.5 py-1.5 text-xs text-white"
                >
                  <option value="auto_free">Auto Free (NASA / Wikimedia → Pillow Studio)</option>
                  <option value="pillow_studio">Local Pillow Studio Cards (Instant Offline)</option>
                  <option value="nasa">NASA Public Domain API</option>
                  <option value="wikimedia">Wikimedia Commons API</option>
                  <option value="huggingface">Hugging Face (Requires HF_API_TOKEN)</option>
                </select>
                <button
                  type="button"
                  onClick={handleGenerateAllVisuals}
                  disabled={busyStep === "visuals_gen" || project.scenes.length === 0}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-sky-500/40 bg-sky-500/15 px-3 py-1.5 text-xs font-semibold text-sky-300 hover:bg-sky-500/25 disabled:opacity-50"
                >
                  {busyStep === "visuals_gen" ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <Sparkles className="h-3.5 w-3.5" />
                  )}
                  Generate Visuals
                </button>
                <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-slate-700 bg-obsidian px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800">
                  <Upload className="h-3.5 w-3.5" />
                  Import 6 Images
                  <input
                    type="file"
                    multiple
                    accept="image/png,image/jpeg,image/webp"
                    className="hidden"
                    onChange={(e) => handleBatchUpload(e.target.files)}
                  />
                </label>
              </div>

              {project.scenes.length === 0 ? (
                <div className="py-8 text-center text-xs text-slate-500">
                  Save/generate a script first, then click &quot;Create 6 Scenes&quot;.
                </div>
              ) : (
                <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                  {project.scenes.map((sc) => {
                    const imgSrc = mediaUrl(sc.image_url);
                    return (
                      <div
                        key={sc.id}
                        className="flex flex-col rounded-lg border border-slate-800 bg-obsidian p-3"
                      >
                        <div className="mb-2 flex items-center justify-between text-xs">
                          <span className="font-semibold text-white">
                            Scene {sc.scene_index + 1}
                          </span>
                          <select
                            value={sc.camera_movement}
                            onChange={(e) =>
                              handleCameraChange(sc.scene_index, e.target.value)
                            }
                            className="rounded border border-slate-700 bg-panel px-1.5 py-0.5 text-[11px] text-sky-300"
                          >
                            {(audioOpts?.camera_movements || [
                              "zoom_in",
                              "zoom_out",
                              "pan_left",
                              "pan_right",
                              "pan_up",
                              "pan_down",
                            ]).map((m) => (
                              <option key={m} value={m}>
                                {m}
                              </option>
                            ))}
                          </select>
                        </div>

                        <div className="relative aspect-[9/16] w-full overflow-hidden rounded-md border border-slate-800 bg-slate-950">
                          {imgSrc ? (
                            <img
                              src={`${imgSrc}?t=${encodeURIComponent(project.updated_at)}`}
                              alt={`Scene ${sc.scene_index + 1}`}
                              className="h-full w-full object-cover"
                            />
                          ) : (
                            <div className="flex h-full items-center justify-center p-3 text-center text-[11px] text-slate-500">
                              No image yet
                            </div>
                          )}
                        </div>

                        <p className="mt-2 line-clamp-2 text-[11px] text-slate-300">
                          {sc.narration_segment}
                        </p>
                        <p className="mt-1 line-clamp-1 text-[10px] text-slate-500">
                          {sc.attribution || sc.visual_description}
                        </p>

                        <label className="mt-2 inline-flex cursor-pointer items-center justify-center gap-1 rounded border border-slate-700 bg-panel px-2 py-1 text-[11px] font-medium text-slate-200 hover:bg-slate-800">
                          <Upload className="h-3 w-3" />
                          Replace Image
                          <input
                            type="file"
                            accept="image/png,image/jpeg,image/webp"
                            className="hidden"
                            onChange={(e) =>
                              handleSingleSceneUpload(sc.scene_index, e.target.files?.[0])
                            }
                          />
                        </label>
                      </div>
                    );
                  })}
                </div>
              )}
            </section>

            {/* STEP 3 & 4: VOICEOVER + SUBTITLES */}
            <div className="grid gap-6 md:grid-cols-2">
              <section className="rounded-xl border border-panelBorder bg-panel p-5 space-y-3">
                <h2 className="flex items-center gap-2 text-base font-semibold text-white">
                  <Mic className="h-4 w-4 text-sky-400" />
                  Step 3 — Voiceover
                </h2>
                <div>
                  <label className="mb-1 block text-xs text-slate-400">English Voice</label>
                  <select
                    value={voiceName}
                    onChange={(e) => setVoiceName(e.target.value)}
                    className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-xs text-white"
                  >
                    {(audioOpts?.voices || []).map((v) => (
                      <option key={v.id} value={v.id}>
                        {v.label}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <div>
                    <label className="mb-1 block text-xs text-slate-400">Speed</label>
                    <select
                      value={voiceRate}
                      onChange={(e) => setVoiceRate(e.target.value)}
                      className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-xs text-white"
                    >
                      <option value="-10%">-10% (Slower)</option>
                      <option value="+0%">Normal (0%)</option>
                      <option value="+5%">+5% (Brisk)</option>
                      <option value="+10%">+10% (Fast)</option>
                    </select>
                  </div>
                  <div>
                    <label className="mb-1 block text-xs text-slate-400">TTS Engine</label>
                    <select
                      value={ttsEngine}
                      onChange={(e) =>
                        setTtsEngine(e.target.value as "auto" | "edge_tts" | "offline_sapi")
                      }
                      className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-xs text-white"
                    >
                      <option value="auto">Auto (Edge TTS → Offline SAPI)</option>
                      <option value="edge_tts">Edge TTS (Online Neural)</option>
                      <option value="offline_sapi">Offline Windows SAPI</option>
                    </select>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={handleGenerateVoiceover}
                  disabled={busyStep === "voiceover" || !project.script}
                  className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-sky-500 px-3 py-2 text-xs font-semibold text-slate-950 hover:bg-sky-400 disabled:opacity-50"
                >
                  {busyStep === "voiceover" ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <Mic className="h-3.5 w-3.5" />
                  )}
                  Generate Voiceover MP3
                </button>
                {project.voiceover_url && (
                  <div className="space-y-1.5 pt-1">
                    <div className="text-xs text-emerald-300">
                      Duration: {project.voiceover_duration_sec?.toFixed(2)}s
                    </div>
                    <audio
                      key={`${project.voiceover_url}-${project.updated_at}`}
                      controls
                      src={`${mediaUrl(project.voiceover_url)}?t=${encodeURIComponent(
                        project.updated_at
                      )}`}
                      className="w-full h-9"
                    />
                  </div>
                )}
              </section>

              <section className="rounded-xl border border-panelBorder bg-panel p-5 space-y-3">
                <h2 className="flex items-center gap-2 text-base font-semibold text-white">
                  <Subtitles className="h-4 w-4 text-sky-400" />
                  Step 4 — Subtitles (Whisper / Timing)
                </h2>
                <div>
                  <label className="mb-1 block text-xs text-slate-400">
                    Speech Recognition Engine
                  </label>
                  <select
                    value={subtitleEngine}
                    onChange={(e) =>
                      setSubtitleEngine(
                        e.target.value as "auto" | "faster_whisper" | "word_timing"
                      )
                    }
                    className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-xs text-white"
                  >
                    <option value="auto">Auto (faster-whisper → Edge Word Timing)</option>
                    <option value="faster_whisper">faster-whisper (CPU int8)</option>
                    <option value="word_timing">Fast Word-Timing Alignment</option>
                  </select>
                </div>

                <button
                  type="button"
                  onClick={handleGenerateSubtitles}
                  disabled={busyStep === "subtitles" || !project.voiceover_url}
                  className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-sky-500 px-3 py-2 text-xs font-semibold text-slate-950 hover:bg-sky-400 disabled:opacity-50"
                >
                  {busyStep === "subtitles" ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <Subtitles className="h-3.5 w-3.5" />
                  )}
                  Generate Synchronized Subtitles
                </button>

                {project.subtitle_segments.length > 0 && (
                  <div className="space-y-2">
                    <div className="flex items-center justify-between text-[11px] text-slate-400">
                      <span>Engine: {project.subtitle_engine}</span>
                      {project.subtitle_srt_url && (
                        <a
                          href={mediaUrl(project.subtitle_srt_url) || "#"}
                          download={`${project.title}.srt`}
                          className="text-sky-400 hover:underline"
                        >
                          Export .SRT
                        </a>
                      )}
                    </div>
                    <div className="max-h-36 overflow-y-auto rounded-lg border border-slate-800 bg-obsidian p-2.5 text-xs space-y-1">
                      {project.subtitle_segments.map((seg, i) => (
                        <div key={i} className="flex gap-2">
                          <span className="font-mono text-[11px] text-sky-400">
                            {seg.start.toFixed(1)}s
                          </span>
                          <span className="text-slate-200">{seg.text}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </section>
            </div>

            {/* STEP 5: MUSIC & FFMPEG ASSEMBLY */}
            <section className="rounded-xl border border-panelBorder bg-panel p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="flex items-center gap-2 text-base font-semibold text-white">
                  <Clapperboard className="h-4 w-4 text-sky-400" />
                  Step 5 — Automated FFmpeg Video Assembly (1080×1920 MP4)
                </h2>
                <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-slate-700 bg-obsidian px-2.5 py-1.5 text-xs text-slate-300 hover:bg-slate-800">
                  <Music className="h-3.5 w-3.5" />
                  Upload Music (MP3/WAV)
                  <input
                    type="file"
                    accept="audio/mpeg,audio/wav,audio/mp4"
                    className="hidden"
                    onChange={(e) => handleUploadMusic(e.target.files?.[0])}
                  />
                </label>
              </div>

              <div className="grid gap-4 sm:grid-cols-3">
                <div>
                  <label className="mb-1 block text-xs text-slate-400">Background Music</label>
                  <select
                    value={musicTrack}
                    onChange={(e) => setMusicTrack(e.target.value)}
                    className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-xs text-white"
                  >
                    {(audioOpts?.music_tracks || []).map((t) => (
                      <option key={t.id} value={t.id}>
                        {t.label}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="mb-1 block text-xs text-slate-400">
                    Music Volume ({Math.round(musicVolume * 100)}%)
                  </label>
                  <input
                    type="range"
                    min={0}
                    max={0.35}
                    step={0.02}
                    value={musicVolume}
                    onChange={(e) => setMusicVolume(Number(e.target.value))}
                    className="mt-2 w-full accent-sky-400"
                  />
                </div>
                <div className="flex flex-col justify-center gap-1.5 text-xs text-slate-300">
                  <label className="flex items-center gap-2">
                    <input
                      type="checkbox"
                      checked={burnSubtitles}
                      onChange={(e) => setBurnSubtitles(e.target.checked)}
                      className="accent-sky-400"
                    />
                    Burn word-highlighted subtitles
                  </label>
                  <label className="flex items-center gap-2">
                    <input
                      type="checkbox"
                      checked={sfxEnabled}
                      onChange={(e) => setSfxEnabled(e.target.checked)}
                      className="accent-sky-400"
                    />
                    Transition sound effects
                  </label>
                  <label className="flex items-center gap-2">
                    <input
                      type="checkbox"
                      checked={includeWatermark}
                      onChange={(e) => setIncludeWatermark(e.target.checked)}
                      className="accent-sky-400"
                    />
                    Brand watermark (off by default)
                  </label>
                </div>
              </div>

              <div className="grid gap-4 sm:grid-cols-3">
                <div>
                  <label className="mb-1 block text-xs text-slate-400">Aspect Ratio</label>
                  <select
                    value={aspectRatio}
                    onChange={(e) => setAspectRatio(e.target.value as "9:16" | "16:9" | "1:1")}
                    className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-xs text-white"
                  >
                    <option value="9:16">9:16 Vertical (1080×1920)</option>
                    <option value="16:9">16:9 Widescreen (1920×1080)</option>
                    <option value="1:1">1:1 Square (1080×1080)</option>
                  </select>
                </div>
                <div>
                  <label className="mb-1 block text-xs text-slate-400">Color Correction</label>
                  <select
                    value={colorPreset}
                    onChange={(e) => setColorPreset(e.target.value as typeof colorPreset)}
                    className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-xs text-white"
                  >
                    <option value="none">Natural / Original</option>
                    <option value="cinematic_cool">Cinematic Cool Slate</option>
                    <option value="warm_contrast">Warm Contrast</option>
                    <option value="vibrant_pop">Vibrant Pop</option>
                    <option value="mono_noir">Monochrome Noir</option>
                  </select>
                </div>
                <div>
                  <label className="mb-1 block text-xs text-slate-400">Export Preset</label>
                  <select
                    value={exportPreset}
                    onChange={(e) => setExportPreset(e.target.value as typeof exportPreset)}
                    className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-xs text-white"
                  >
                    <option value="high">High Quality (CRF 18)</option>
                    <option value="balanced">Balanced Fast (CRF 20)</option>
                    <option value="compact">Compact Web (CRF 24)</option>
                  </select>
                </div>
              </div>

              {project.latest_job && (
                <div className="rounded-lg border border-slate-800 bg-obsidian p-3">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-medium text-slate-200">
                      {project.latest_job.current_step}
                    </span>
                    <span className="font-mono text-sky-400">
                      {project.latest_job.progress}%
                    </span>
                  </div>
                  <div className="mt-2 h-2 w-full overflow-hidden rounded-full bg-slate-800">
                    <div
                      className={`h-full transition-all duration-300 ${
                        project.latest_job.status === "failed"
                          ? "bg-rose-500"
                          : project.latest_job.status === "completed"
                          ? "bg-emerald-500"
                          : "bg-sky-500"
                      }`}
                      style={{ width: `${project.latest_job.progress}%` }}
                    />
                  </div>
                  {project.latest_job.error_message && (
                    <p className="mt-2 text-xs text-rose-400">
                      {project.latest_job.error_message}
                    </p>
                  )}
                </div>
              )}

              <button
                type="button"
                onClick={handleAssembleVideo}
                disabled={
                  busyStep === "render" ||
                  isRendering ||
                  !allImagesReady ||
                  !project.voiceover_url
                }
                className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-emerald-500 px-5 py-3 text-sm font-semibold text-slate-950 hover:bg-emerald-400 disabled:opacity-50"
              >
                {isRendering || busyStep === "render" ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <Play className="h-4 w-4" />
                )}
                {isRendering
                  ? "Assembling Vertical MP4..."
                  : project.video_url
                  ? "Re-Assemble Vertical 1080×1920 MP4"
                  : "Assemble Vertical 1080×1920 MP4"}
              </button>
            </section>
          </div>

          {/* Right 4 Columns: Preview, Download, Caption & Hashtags */}
          <div className="space-y-6 xl:col-span-4">
            <VideoPreviewPlayer
              projectId={project.id}
              videoUrl={project.video_url}
              thumbnailUrl={project.thumbnail_url}
              durationSec={project.video_duration_sec}
              title={project.title}
            />

            <div className="rounded-xl border border-panelBorder bg-panel p-4 space-y-3">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-semibold text-white">
                  Social Caption & Hashtags
                </h3>
                {project.caption_text && (
                  <button
                    type="button"
                    onClick={() => {
                      navigator.clipboard?.writeText(
                        `${project.caption_text}\n\n${project.hashtags.join(" ")}`
                      );
                      setNotice("Caption & hashtags copied to clipboard.");
                    }}
                    className="inline-flex items-center gap-1 rounded border border-slate-700 px-2 py-1 text-[11px] text-slate-300 hover:bg-slate-800"
                  >
                    <Copy className="h-3 w-3" />
                    Copy
                  </button>
                )}
              </div>
              <p className="text-xs leading-relaxed text-slate-300">
                {project.caption_text || "Generated automatically alongside your script."}
              </p>
              <div className="flex flex-wrap gap-1.5">
                {project.hashtags.map((tag) => (
                  <span
                    key={tag}
                    className="rounded bg-sky-500/10 px-2 py-0.5 text-[11px] text-sky-300"
                  >
                    {tag}
                  </span>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}
    </AppShell>
  );
}

export default function StudioPage() {
  return (
    <Suspense
      fallback={
        <AppShell title="Video Generator Studio">
          <div className="py-12 text-sm text-slate-400">Loading studio...</div>
        </AppShell>
      }
    >
      <StudioWorkspace />
    </Suspense>
  );
}
