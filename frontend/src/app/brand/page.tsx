"use client";

import { useEffect, useState } from "react";
import { CheckCircle2, Loader2, Save, Upload } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { api, AudioOptions, BrandSettings } from "@/lib/api";

export default function BrandPage() {
  const [form, setForm] = useState<BrandSettings | null>(null);
  const [voices, setVoices] = useState<AudioOptions["voices"]>([]);
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([api.getBrand(), api.getAudioOptions()])
      .then(([brand, opts]) => {
        setForm(brand);
        setVoices(opts.voices || []);
      })
      .catch((e) => setError(e instanceof Error ? e.message : "Failed to load brand settings."));
  }, []);

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    if (!form) return;
    setSaving(true);
    setNotice(null);
    setError(null);
    try {
      const updated = await api.updateBrand(form);
      setForm(updated);
      setNotice("Brand settings saved.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save brand settings.");
    } finally {
      setSaving(false);
    }
  }

  async function handleLogoUpload(file: File | undefined) {
    if (!file) return;
    setError(null);
    try {
      const updated = await api.uploadBrandLogo(file);
      setForm(updated);
      setNotice("Brand logo updated.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Logo upload failed.");
    }
  }

  return (
    <AppShell
      title="Brand Settings"
      subtitle="Default identity, watermark, subtitle styling, voice, and CTA for Curiosity.exe."
    >
      {error && (
        <div className="mb-4 rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
          {error}
        </div>
      )}
      {notice && (
        <div className="mb-4 flex items-center gap-2 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-sm text-emerald-200">
          <CheckCircle2 className="h-4 w-4" />
          {notice}
        </div>
      )}

      {!form ? (
        <div className="py-12 text-sm text-slate-400">Loading brand settings...</div>
      ) : (
        <form
          onSubmit={handleSave}
          className="max-w-3xl rounded-xl border border-panelBorder bg-panel p-6 space-y-5"
        >
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-400">
                Brand Name
              </label>
              <input
                type="text"
                value={form.brand_name}
                onChange={(e) => setForm({ ...form, brand_name: e.target.value })}
                className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-sm text-white"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-400">
                Video Watermark Text
              </label>
              <input
                type="text"
                value={form.watermark_text}
                onChange={(e) => setForm({ ...form, watermark_text: e.target.value })}
                className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-sm text-white"
              />
            </div>
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-400">
              Content Positioning
            </label>
            <input
              type="text"
              value={form.positioning}
              onChange={(e) => setForm({ ...form, positioning: e.target.value })}
              className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-sm text-white"
            />
          </div>

          <div className="grid gap-4 sm:grid-cols-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-400">
                Subtitle Style
              </label>
              <select
                value={form.subtitle_style}
                onChange={(e) =>
                  setForm({
                    ...form,
                    subtitle_style: e.target.value as BrandSettings["subtitle_style"],
                  })
                }
                className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-sm text-white"
              >
                <option value="bold_highlight">Bold Word Highlight</option>
                <option value="clean_boxed">Clean Boxed Caption</option>
                <option value="minimal_caption">Minimal Caption</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-400">
                Primary Subtitle Color
              </label>
              <input
                type="color"
                value={form.subtitle_primary_color}
                onChange={(e) =>
                  setForm({ ...form, subtitle_primary_color: e.target.value })
                }
                className="h-9 w-full rounded-lg border border-slate-700 bg-obsidian px-1"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-400">
                Highlight Word Color
              </label>
              <input
                type="color"
                value={form.subtitle_highlight_color}
                onChange={(e) =>
                  setForm({ ...form, subtitle_highlight_color: e.target.value })
                }
                className="h-9 w-full rounded-lg border border-slate-700 bg-obsidian px-1"
              />
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-400">
                Default Voice ID
              </label>
              {voices.length > 0 ? (
                <select
                  value={form.default_voice}
                  onChange={(e) => setForm({ ...form, default_voice: e.target.value })}
                  className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-sm text-white"
                >
                  {!voices.some((v) => v.id === form.default_voice) && (
                    <option value={form.default_voice}>{form.default_voice}</option>
                  )}
                  {voices.map((v) => (
                    <option key={v.id} value={v.id}>
                      {v.label}
                    </option>
                  ))}
                </select>
              ) : (
                <input
                  type="text"
                  value={form.default_voice}
                  onChange={(e) => setForm({ ...form, default_voice: e.target.value })}
                  className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-sm text-white"
                />
              )}
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-400">
                Default Background Music
              </label>
              <select
                value={form.default_music_track}
                onChange={(e) =>
                  setForm({ ...form, default_music_track: e.target.value })
                }
                className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-sm text-white"
              >
                <option value="ambient_deep_space">Deep Space Synth</option>
                <option value="cyber_pulse">Cyber Pulse</option>
                <option value="minimal_wonder">Minimal Wonder</option>
                <option value="none">No Music</option>
              </select>
            </div>
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-400">
              Default Outro Text
            </label>
            <input
              type="text"
              value={form.outro_text}
              onChange={(e) => setForm({ ...form, outro_text: e.target.value })}
              className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-sm text-white"
            />
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-400">
              Default CTA Narration
            </label>
            <textarea
              rows={2}
              value={form.cta_text}
              onChange={(e) => setForm({ ...form, cta_text: e.target.value })}
              className="w-full rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-sm text-white"
            />
          </div>

          <div className="flex flex-wrap items-center justify-between gap-4 border-t border-slate-800 pt-4">
            <div className="flex items-center gap-4">
              <label className="flex items-center gap-2 text-xs text-slate-300">
                <input
                  type="checkbox"
                  checked={form.watermark_enabled}
                  onChange={(e) =>
                    setForm({ ...form, watermark_enabled: e.target.checked })
                  }
                  className="accent-sky-400"
                />
                Enable Watermark Overlay
              </label>

              <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-slate-700 bg-obsidian px-3 py-1.5 text-xs text-slate-200 hover:bg-slate-800">
                <Upload className="h-3.5 w-3.5" />
                Upload Brand Logo
                <input
                  type="file"
                  accept="image/png,image/jpeg,image/webp"
                  className="hidden"
                  onChange={(e) => handleLogoUpload(e.target.files?.[0])}
                />
              </label>
            </div>

            <button
              type="submit"
              disabled={saving}
              className="inline-flex items-center gap-2 rounded-lg bg-sky-500 px-5 py-2 text-sm font-semibold text-slate-950 hover:bg-sky-400"
            >
              {saving ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Save className="h-4 w-4" />
              )}
              Save Brand Settings
            </button>
          </div>
        </form>
      )}
    </AppShell>
  );
}
