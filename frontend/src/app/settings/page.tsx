"use client";

import { useEffect, useState } from "react";
import {
  AlertTriangle,
  Bot,
  CheckCircle2,
  Database,
  Globe,
  KeyRound,
  Loader2,
  LogOut,
  Send,
  Shield,
  Trash2,
  UserCheck,
  XCircle,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import {
  api,
  AuditLogEntry,
  AuthUser,
  getApiBase,
  getApiToken,
  OllamaHealth,
  setApiBase,
  setApiToken,
  SystemStatus,
} from "@/lib/api";
import { useSaaS } from "@/components/SaaSProvider";

export default function SettingsPage() {
  const { notify } = useSaaS();
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [ollamaHealth, setOllamaHealth] = useState<OllamaHealth | null>(null);
  const [authUser, setAuthUser] = useState<AuthUser | null>(null);
  const [adminUsers, setAdminUsers] = useState<AuthUser[]>([]);
  const [auditLogs, setAuditLogs] = useState<AuditLogEntry[]>([]);
  const [authMode, setAuthMode] = useState<"login" | "register">("login");
  const [authName, setAuthName] = useState("");
  const [authEmail, setAuthEmail] = useState("");
  const [authPassword, setAuthPassword] = useState("");
  const [curPassword, setCurPassword] = useState("");
  const [nextPassword, setNextPassword] = useState("");
  const [pwBusy, setPwBusy] = useState(false);
  const [authBusy, setAuthBusy] = useState(false);
  const [cleanupMsg, setCleanupMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [backendUrlInput, setBackendUrlInput] = useState("");
  const [apiTokenInput, setApiTokenInput] = useState("");
  const [savedUrlMsg, setSavedUrlMsg] = useState<string | null>(null);
  const [aiPrompt, setAiPrompt] = useState("Explain in two crisp sentences why cybersecurity telemetry matters.");
  const [aiResponse, setAiResponse] = useState("");
  const [aiTesting, setAiTesting] = useState(false);

  function loadStatus() {
    setError(null);
    setStatus(null);
    api
      .getAuthStatus()
      .then((a) => {
        const u = a.user || null;
        setAuthUser(u);
        if (u?.role === "admin") {
          Promise.all([api.listUsersAdmin(), api.listAuditLogsAdmin()])
            .then(([uList, logs]) => {
              setAdminUsers(uList);
              setAuditLogs(logs);
            })
            .catch(() => {
              setAdminUsers([]);
              setAuditLogs([]);
            });
        } else {
          setAdminUsers([]);
          setAuditLogs([]);
        }
      })
      .catch(() => setAuthUser(null));
    api
      .getSystemStatus()
      .then(setStatus)
      .catch((err) =>
        setError(err instanceof Error ? err.message : "Failed to connect to backend API.")
      );
    api
      .getOllamaHealth()
      .then(setOllamaHealth)
      .catch(() => setOllamaHealth(null));
  }

  useEffect(() => {
    setBackendUrlInput(getApiBase());
    setApiTokenInput(getApiToken());
    loadStatus();
  }, []);

  function handleSaveBackendUrl(e: React.FormEvent) {
    e.preventDefault();
    setApiBase(backendUrlInput);
    setApiToken(apiTokenInput);
    setSavedUrlMsg(`Connection settings updated (${getApiBase()}).`);
    loadStatus();
  }

  async function handleCleanup() {
    setError(null);
    try {
      const res = await api.runCleanup();
      setCleanupMsg(`Removed ${res.removed_temp_items} expired temporary item(s).`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Temp cleanup failed.");
    }
  }

  async function handleBackupDb() {
    setError(null);
    try {
      const res = await api.backupDatabase();
      setCleanupMsg(`Database backup created: ${res.backup_path}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Database backup failed.");
    }
  }

  async function handleTestOllamaStream(e: React.FormEvent) {
    e.preventDefault();
    if (!aiPrompt.trim()) return;
    setAiTesting(true);
    setError(null);
    setAiResponse("");
    try {
      await api.streamAiGateway({ prompt: aiPrompt.trim() }, (token) => {
        setAiResponse((prev) => prev + token);
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Ollama AI Gateway request failed.");
    } finally {
      setAiTesting(false);
    }
  }

  async function handleAuthSubmit(e: React.FormEvent) {
    e.preventDefault();
    setAuthBusy(true);
    setError(null);
    setSavedUrlMsg(null);
    try {
      const res =
        authMode === "register"
          ? await api.register({ name: authName, email: authEmail, password: authPassword })
          : await api.login({ email: authEmail, password: authPassword });
      setApiToken(res.access_token);
      setApiTokenInput(res.access_token);
      setAuthUser(res.user);
      setAuthPassword("");
      setSavedUrlMsg(`Signed in as ${res.user.email}.`);
      loadStatus();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed.");
    } finally {
      setAuthBusy(false);
    }
  }

  async function handleChangePassword(e: React.FormEvent) {
    e.preventDefault();
    setPwBusy(true);
    setError(null);
    try {
      const res = await api.changePassword({
        current_password: curPassword,
        new_password: nextPassword,
      });
      setApiToken(res.access_token);
      setCurPassword("");
      setNextPassword("");
      notify({ type: "success", title: "Password updated", description: "Active sessions have been rotated." });
      loadStatus();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Password change failed.");
    } finally {
      setPwBusy(false);
    }
  }

  async function handleToggleRole(targetUser: AuthUser) {
    const newRole = targetUser.role === "admin" ? "creator" : "admin";
    try {
      await api.updateUserRole(targetUser.id, newRole);
      notify({ type: "success", title: "Role updated", description: `${targetUser.email} -> ${newRole}` });
      loadStatus();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Role update failed.");
    }
  }

  async function handleLogout() {
    setError(null);
    try {
      await api.logout();
    } catch {
      // ignore if offline
    }
    setApiToken("");
    setApiTokenInput("");
    setAuthUser(null);
    setSavedUrlMsg("Signed out.");
    loadStatus();
  }

  return (
    <AppShell
      title="Account & Engine Settings"
      subtitle="Backend API connection, runtime diagnostics, and free-tier limitations."
    >
      <section className="mb-6 max-w-4xl rounded-xl border border-panelBorder bg-panel p-5">
        <h2 className="flex items-center gap-2 text-base font-semibold text-white">
          <Globe className="h-4 w-4 text-sky-400" />
          Backend API Endpoint &amp; Authentication
        </h2>
        <p className="mt-1 text-xs text-slate-400">
          Configured via <code>NEXT_PUBLIC_API_BASE_URL</code> or optional browser endpoint override for testing Cloud Run / reverse-proxied APIs.
        </p>
        <form onSubmit={handleSaveBackendUrl} className="mt-3 grid gap-2 sm:grid-cols-12">
          <input
            type="url"
            value={backendUrlInput}
            onChange={(e) => setBackendUrlInput(e.target.value)}
            placeholder="https://your-backend-host.example.com"
            className="sm:col-span-6 rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-xs text-white"
          />
          <div className="relative sm:col-span-4">
            <KeyRound className="pointer-events-none absolute left-2.5 top-2.5 h-3.5 w-3.5 text-slate-500" />
            <input
              type="password"
              value={apiTokenInput}
              onChange={(e) => setApiTokenInput(e.target.value)}
              placeholder="Optional workspace Bearer token"
              className="w-full rounded-lg border border-slate-700 bg-obsidian pl-8 pr-3 py-2 text-xs text-white placeholder-slate-500"
            />
          </div>
          <button
            type="submit"
            className="sm:col-span-2 min-h-[44px] rounded-lg bg-sky-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-sky-400"
          >
            Save &amp; Test
          </button>
        </form>
        {savedUrlMsg && <div className="mt-2 text-xs text-emerald-300">{savedUrlMsg}</div>}
      </section>

      <section className="mb-6 max-w-4xl rounded-xl border border-panelBorder bg-panel p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="flex items-center gap-2 text-base font-semibold text-white">
            <UserCheck className="h-4 w-4 text-sky-400" />
            Creator Account &amp; Session Authentication
          </h2>
          <div className="flex flex-wrap gap-1.5">
            {status?.database_backend && (
              <span className="rounded bg-slate-800 px-2.5 py-0.5 text-[11px] text-slate-300">
                DB: {status.database_backend}
              </span>
            )}
            {status?.storage_backend && (
              <span className="rounded bg-slate-800 px-2.5 py-0.5 text-[11px] text-slate-300">
                Storage: {status.storage_backend}
              </span>
            )}
            {status?.queue_backend && (
              <span className="rounded bg-slate-800 px-2.5 py-0.5 text-[11px] text-slate-300">
                Queue: {status.queue_backend}
              </span>
            )}
          </div>
        </div>
        {authUser ? (
          <div className="mt-3 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-xs text-emerald-200">
              <div>
                Signed in as <strong>{authUser.name}</strong> ({authUser.email}) • Role: <span className="uppercase font-semibold">{authUser.role}</span>
              </div>
              <button
                type="button"
                onClick={handleLogout}
                className="inline-flex min-h-[38px] items-center gap-1.5 rounded-lg border border-slate-700 bg-obsidian px-3 py-1.5 text-xs text-slate-200 hover:bg-slate-800"
              >
                <LogOut className="h-3.5 w-3.5" />
                Sign Out
              </button>
            </div>
            <form onSubmit={handleChangePassword} className="grid gap-2 sm:grid-cols-12">
              <input
                type="password"
                required
                value={curPassword}
                onChange={(e) => setCurPassword(e.target.value)}
                placeholder="Current password"
                className="min-h-[42px] sm:col-span-5 rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-xs text-white"
              />
              <input
                type="password"
                required
                minLength={6}
                value={nextPassword}
                onChange={(e) => setNextPassword(e.target.value)}
                placeholder="New password (min 6 chars)"
                className="min-h-[42px] sm:col-span-5 rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-xs text-white"
              />
              <button
                type="submit"
                disabled={pwBusy}
                className="min-h-[42px] sm:col-span-2 rounded-lg border border-sky-500/40 bg-sky-500/15 px-3 py-2 text-xs font-semibold text-sky-300 hover:bg-sky-500/25 disabled:opacity-50"
              >
                {pwBusy ? "Saving..." : "Rotate PW"}
              </button>
            </form>
          </div>
        ) : (
          <form onSubmit={handleAuthSubmit} className="mt-3 space-y-3">
            <div className="flex gap-2 text-xs">
              <button
                type="button"
                onClick={() => setAuthMode("login")}
                className={`rounded-lg px-3 py-1.5 font-medium ${
                  authMode === "login" ? "bg-sky-500 text-slate-950" : "border border-slate-700 bg-obsidian text-slate-300"
                }`}
              >
                Sign In
              </button>
              <button
                type="button"
                onClick={() => setAuthMode("register")}
                className={`rounded-lg px-3 py-1.5 font-medium ${
                  authMode === "register" ? "bg-sky-500 text-slate-950" : "border border-slate-700 bg-obsidian text-slate-300"
                }`}
              >
                Create Account
              </button>
            </div>
            <div className="grid gap-2 sm:grid-cols-12">
              {authMode === "register" && (
                <input
                  type="text"
                  required
                  value={authName}
                  onChange={(e) => setAuthName(e.target.value)}
                  placeholder="Full Name"
                  className="sm:col-span-3 rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-xs text-white"
                />
              )}
              <input
                type="email"
                required
                value={authEmail}
                onChange={(e) => setAuthEmail(e.target.value)}
                placeholder="Email address"
                className={`${authMode === "register" ? "sm:col-span-4" : "sm:col-span-5"} rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-xs text-white`}
              />
              <input
                type="password"
                required
                minLength={6}
                value={authPassword}
                onChange={(e) => setAuthPassword(e.target.value)}
                placeholder="Password (min 6 chars)"
                className={`${authMode === "register" ? "sm:col-span-3" : "sm:col-span-5"} rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-xs text-white`}
              />
              <button
                type="submit"
                disabled={authBusy}
                className="sm:col-span-2 rounded-lg bg-sky-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-sky-400"
              >
                {authMode === "register" ? "Register" : "Sign In"}
              </button>
            </div>
          </form>
        )}
      </section>

      {error && (
        <div className="mb-6 flex max-w-4xl items-center gap-2 rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
          <AlertTriangle className="h-4 w-4 shrink-0 text-rose-400" />
          <span>{error}</span>
        </div>
      )}

      {authUser?.role === "admin" && (
        <section className="mb-6 max-w-4xl rounded-xl border border-panelBorder bg-panel p-5 space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="flex items-center gap-2 text-base font-semibold text-white">
              <Shield className="h-4 w-4 text-sky-400" />
              Admin Workspace Console (RBAC &amp; Audit Logs)
            </h2>
            <span className="rounded bg-sky-500/15 px-2.5 py-0.5 text-[11px] font-medium text-sky-300">
              {adminUsers.length} user(s)
            </span>
          </div>

          <div className="overflow-x-auto rounded-lg border border-panelBorder">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-panelBorder bg-obsidian text-slate-400">
                <tr>
                  <th className="px-3 py-2">Name</th>
                  <th className="px-3 py-2">Email</th>
                  <th className="px-3 py-2">Role</th>
                  <th className="px-3 py-2 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-panelBorder">
                {adminUsers.map((u) => (
                  <tr key={u.id}>
                    <td className="px-3 py-2 font-medium text-white">{u.name}</td>
                    <td className="px-3 py-2 text-slate-400">{u.email}</td>
                    <td className="px-3 py-2">
                      <span className="rounded bg-slate-800 px-2 py-0.5 uppercase text-[10px] text-sky-400">
                        {u.role}
                      </span>
                    </td>
                    <td className="px-3 py-2 text-right">
                      <button
                        type="button"
                        onClick={() => handleToggleRole(u)}
                        className="rounded border border-panelBorder px-2.5 py-1 text-[11px] text-slate-300 hover:border-sky-500/40"
                      >
                        Make {u.role === "admin" ? "Creator" : "Admin"}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {auditLogs.length > 0 && (
            <div>
              <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
                Recent Security Audit Events
              </h3>
              <div className="max-h-56 overflow-y-auto rounded-lg border border-panelBorder bg-obsidian divide-y divide-panelBorder text-[11px]">
                {auditLogs.slice(0, 20).map((log) => (
                  <div key={log.id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
                    <div className="min-w-0">
                      <span className="font-mono text-sky-400">{log.action}</span>{" "}
                      <span className="text-slate-300">{log.resource}</span>
                      {log.detail && <span className="text-slate-500"> • {log.detail}</span>}
                    </div>
                    <span className="text-slate-500">
                      {log.user_email || "system"} • {log.created_at.slice(0, 19).replace("T", " ")}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </section>
      )}

      {!status && !error ? (
        <div className="py-12 text-sm text-slate-400">Checking backend diagnostics...</div>
      ) : !status ? null : (
        <div className="space-y-6 max-w-4xl">
          {status.env_warnings && status.env_warnings.length > 0 && (
            <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 p-4 text-xs text-amber-200 space-y-1">
              <div className="font-semibold">Environment Configuration Warnings</div>
              {status.env_warnings.map((w) => (
                <div key={w}>• {w}</div>
              ))}
            </div>
          )}
          <section className="rounded-xl border border-panelBorder bg-panel p-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-base font-semibold text-white">Local Runtime Health</h2>
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={handleBackupDb}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-obsidian px-3 py-1.5 text-xs text-slate-200 hover:bg-slate-800"
                >
                  <Database className="h-3.5 w-3.5" />
                  Backup DB
                </button>
                <button
                  type="button"
                  onClick={handleCleanup}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-obsidian px-3 py-1.5 text-xs text-slate-200 hover:bg-slate-800"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  Clean Temp Files
                </button>
              </div>
            </div>
            {cleanupMsg && (
              <div className="mt-2 text-xs text-emerald-300">{cleanupMsg}</div>
            )}

            <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-3 text-xs">
              {[
                {
                  name: "Database Engine",
                  ok: status.database_healthy !== false,
                  detail: `${status.database_backend || "sqlite_wal"} • ${status.database_healthy === false ? "Degraded" : "Healthy"}`,
                },
                {
                  name: "Media Storage & Queue",
                  ok: true,
                  detail: `${status.storage_backend || "local_persistent"} • ${status.queue_backend || "local_threadpool"}`,
                },
                {
                  name: "FFmpeg Video Engine",
                  ok: status.ffmpeg_available,
                  detail: status.ffmpeg_path || "Not found",
                },
                {
                  name: "Edge TTS (Free Neural)",
                  ok: status.edge_tts_installed,
                  detail: status.edge_tts_installed ? "Installed" : "Missing",
                },
                {
                  name: "Offline SAPI Fallback",
                  ok: status.offline_tts_available,
                  detail: status.offline_tts_available ? "Ready" : "Unavailable",
                },
                {
                  name: "faster-whisper (CPU int8)",
                  ok: status.faster_whisper_installed,
                  detail: `Model: ${status.whisper_model}`,
                },
                {
                  name: "Gemini API Key (Optional)",
                  ok: status.gemini_configured,
                  detail: status.gemini_configured
                    ? `Configured (${status.gemini_model})`
                    : "Not set in backend/.env",
                },
                {
                  name: "Local Ollama (Gateway)",
                  ok: Boolean(status.ollama_reachable && status.ollama_model_ready),
                  detail: status.ollama_reachable
                    ? `${status.ollama_configured_model || "qwen2.5:3b"} (${status.ollama_model_ready ? "Ready" : "Not Pulled"} • ${ollamaHealth?.version ? "v" + ollamaHealth.version : "Online"})`
                    : "Not running on internal Ollama endpoint",
                },
              ].map((item) => (
                <div
                  key={item.name}
                  className="rounded-lg border border-slate-800 bg-obsidian p-3"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-medium text-white">{item.name}</span>
                    {item.ok ? (
                      <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                    ) : (
                      <XCircle className="h-4 w-4 text-slate-500" />
                    )}
                  </div>
                  <div className="mt-1 truncate text-[11px] text-slate-400">
                    {item.detail}
                  </div>
                </div>
              ))}
            </div>
          </section>

          <section className="rounded-xl border border-panelBorder bg-panel p-5">
            <h2 className="flex items-center gap-2 text-base font-semibold text-white">
              <Bot className="h-4 w-4 text-sky-400" />
              Ollama AI Gateway Test (SSE Streaming)
            </h2>
            <p className="mt-1 text-xs text-slate-400">
              Prompts go securely through <code>/api/ai/generate</code> on the backend gateway; Ollama stays internal.
            </p>
            <form onSubmit={handleTestOllamaStream} className="mt-3 flex flex-wrap gap-2">
              <input
                type="text"
                value={aiPrompt}
                onChange={(e) => setAiPrompt(e.target.value)}
                placeholder="Enter test prompt for local Ollama..."
                className="min-w-[260px] flex-1 rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-xs text-white"
              />
              <button
                type="submit"
                disabled={aiTesting || !status.ollama_model_ready}
                className="inline-flex items-center gap-1.5 rounded-lg bg-sky-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-sky-400 disabled:opacity-50"
              >
                {aiTesting ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Send className="h-3.5 w-3.5" />}
                Stream Response
              </button>
            </form>
            {aiResponse && (
              <div className="mt-3 rounded-lg border border-slate-800 bg-obsidian p-3 text-xs leading-relaxed text-slate-200 whitespace-pre-wrap">
                {aiResponse}
              </div>
            )}
          </section>

          <section className="rounded-xl border border-panelBorder bg-panel p-5">
            <h2 className="flex items-center gap-2 text-base font-semibold text-white">
              <Shield className="h-4 w-4 text-sky-400" />
              Free-Tier Limitations & Key Security
            </h2>
            <p className="mt-1 text-xs text-slate-400">
              API keys are stored only in server-side environment variables (`backend/.env`) and
              never exposed to the browser.
            </p>
            <div className="mt-4 space-y-3">
              {status.free_tier_limitations.map((item) => (
                <div
                  key={item.service}
                  className="rounded-lg border border-slate-800 bg-obsidian p-3.5 text-xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold text-white">{item.service}</span>
                    <span className="rounded bg-slate-800 px-2 py-0.5 text-[11px] text-sky-300">
                      {item.status}
                    </span>
                  </div>
                  <p className="mt-1.5 text-slate-300">
                    <span className="text-slate-500">Free-tier limit: </span>
                    {item.free_tier_limit}
                  </p>
                  <p className="mt-1 text-slate-400">{item.notes}</p>
                </div>
              ))}
            </div>
          </section>
        </div>
      )}
    </AppShell>
  );
}
