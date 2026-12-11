"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import {
  AlertTriangle,
  Bot,
  CheckCircle2,
  Copy,
  Database,
  KeyRound,
  Loader2,
  RefreshCw,
  Send,
  Shield,
  Trash2,
  Users,
  XCircle,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { api, AuditLogEntry, AuthUser, OllamaHealth, SystemStatus } from "@/lib/api";
import { useSaaS } from "@/components/SaaSProvider";

export default function AdminDashboardPage() {
  const { notify } = useSaaS();
  const [me, setMe] = useState<AuthUser | null>(null);
  const [users, setUsers] = useState<AuthUser[]>([]);
  const [logs, setLogs] = useState<AuditLogEntry[]>([]);
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [ollamaHealth, setOllamaHealth] = useState<OllamaHealth | null>(null);
  const [issuedCode, setIssuedCode] = useState<{ email: string; reset_token: string; expires_at: string } | null>(null);
  const [aiPrompt, setAiPrompt] = useState("Summarize why cloud object storage helps mobile uploads.");
  const [aiResponse, setAiResponse] = useState("");
  const [aiTesting, setAiTesting] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function loadAll() {
    setLoading(true);
    setError(null);
    try {
      const auth = await api.getAuthStatus();
      setMe(auth.user || null);
      if (!auth.user || auth.user.role !== "admin") {
        setLoading(false);
        return;
      }
      const [uList, auditList, sys, oHealth] = await Promise.all([
        api.listUsersAdmin(),
        api.listAuditLogsAdmin(),
        api.getSystemStatus(),
        api.getOllamaHealth().catch(() => null),
      ]);
      setUsers(uList);
      setLogs(auditList);
      setStatus(sys);
      setOllamaHealth(oHealth);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load admin console.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadAll();
  }, []);

  async function handleToggleRole(u: AuthUser) {
    const nextRole = u.role === "admin" ? "creator" : "admin";
    try {
      await api.updateUserRole(u.id, nextRole);
      notify({ type: "success", title: "Role updated", description: `${u.email} is now ${nextRole}.` });
      loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Role update failed.");
    }
  }

  async function handleIssueReset(u: AuthUser) {
    try {
      const issued = await api.adminIssueResetToken(u.id);
      setIssuedCode(issued);
      notify({ type: "success", title: "Recovery token generated", description: `Valid 15m for ${u.email}.` });
      loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not generate recovery token.");
    }
  }

  async function handleBackup() {
    try {
      const res = await api.backupDatabase();
      notify({ type: "success", title: "Database snapshot saved", description: res.backup_path });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Backup failed.");
    }
  }

  async function handleCleanup() {
    try {
      const res = await api.runCleanup();
      notify({ type: "info", title: "Temp workspace cleaned", description: `Removed ${res.removed_temp_items} item(s).` });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Cleanup failed.");
    }
  }

  async function handleTestOllama(e: React.FormEvent) {
    e.preventDefault();
    if (!aiPrompt.trim()) return;
    setAiTesting(true);
    setAiResponse("");
    setError(null);
    try {
      await api.streamAiGateway({ prompt: aiPrompt.trim() }, (token) => {
        setAiResponse((prev) => prev + token);
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Ollama AI gateway request failed.");
    } finally {
      setAiTesting(false);
    }
  }

  return (
    <AppShell
      title="Admin Dashboard"
      subtitle="Manage workspace RBAC accounts, recovery codes, cloud health, and security audit logs."
      actions={
        <button
          type="button"
          onClick={loadAll}
          className="inline-flex min-h-[40px] items-center gap-1.5 rounded-lg border border-panelBorder bg-panel px-3 py-1.5 text-xs text-slate-200 hover:border-sky-500/40"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh
        </button>
      }
    >
      {error && (
        <div className="mb-5 flex items-center gap-2 rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
          <AlertTriangle className="h-4 w-4 shrink-0 text-rose-400" />
          <span>{error}</span>
        </div>
      )}

      {loading ? (
        <div className="py-12 text-sm text-slate-400">Verifying administrator permissions...</div>
      ) : !me ? (
        <div className="max-w-lg rounded-xl border border-panelBorder bg-panel p-6">
          <h2 className="text-base font-semibold text-white">Administrator Sign-In Required</h2>
          <p className="mt-1 text-xs text-slate-400">
            Sign in with an administrator account to inspect users, audit trails, and system telemetry.
          </p>
          <Link
            href="/login"
            className="mt-4 inline-flex min-h-[44px] items-center rounded-lg bg-sky-500 px-4 py-2 text-xs font-semibold text-slate-950"
          >
            Sign In
          </Link>
        </div>
      ) : me.role !== "admin" ? (
        <div className="max-w-lg rounded-xl border border-rose-500/30 bg-rose-500/10 p-6 text-sm text-rose-200">
          Administrator privileges are required to view this console. Your current role is{" "}
          <span className="font-semibold uppercase">{me.role}</span>.
        </div>
      ) : (
        <div className="space-y-6">
          {status?.env_warnings && status.env_warnings.length > 0 && (
            <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 p-4 text-xs text-amber-200 space-y-1">
              <div className="font-semibold">Server Environment Warnings</div>
              {status.env_warnings.map((w) => (
                <div key={w}>• {w}</div>
              ))}
            </div>
          )}

          <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-xl border border-panelBorder bg-panel p-4">
              <div className="flex items-center justify-between text-xs text-slate-400">
                <span>Registered Users</span>
                <Users className="h-4 w-4 text-sky-400" />
              </div>
              <div className="mt-1 text-2xl font-bold text-white">{users.length}</div>
            </div>
            <div className="rounded-xl border border-panelBorder bg-panel p-4">
              <div className="text-xs text-slate-400">Database Backend</div>
              <div className="mt-1 text-sm font-semibold text-emerald-300">
                {status?.database_backend || "unknown"}
              </div>
              <div className="mt-1 text-[11px] text-slate-400">
                {status?.database_healthy === false ? "Degraded" : "Healthy"}
              </div>
            </div>
            <div className="rounded-xl border border-panelBorder bg-panel p-4">
              <div className="text-xs text-slate-400">Storage &amp; Queue</div>
              <div className="mt-1 text-sm font-semibold text-sky-300">
                {status?.storage_backend || "local"}
              </div>
              <div className="mt-1 text-[11px] text-slate-400">{status?.queue_backend || "threadpool"}</div>
            </div>
            <div className="rounded-xl border border-panelBorder bg-panel p-4 flex flex-col justify-between gap-2">
              <div className="text-xs text-slate-400">Maintenance</div>
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={handleBackup}
                  className="inline-flex items-center gap-1 rounded-md border border-slate-700 bg-obsidian px-2.5 py-1.5 text-xs text-slate-200 hover:bg-slate-800"
                >
                  <Database className="h-3.5 w-3.5" />
                  Backup
                </button>
                <button
                  type="button"
                  onClick={handleCleanup}
                  className="inline-flex items-center gap-1 rounded-md border border-slate-700 bg-obsidian px-2.5 py-1.5 text-xs text-slate-200 hover:bg-slate-800"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  Cleanup
                </button>
              </div>
            </div>
          </section>

          {issuedCode && (
            <div className="rounded-xl border border-emerald-500/40 bg-emerald-500/10 p-4 text-xs text-emerald-200">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2 font-semibold">
                  <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                  One-time password reset code for {issuedCode.email} (expires in 15m)
                </div>
                <button
                  type="button"
                  onClick={() => navigator.clipboard?.writeText(issuedCode.reset_token)}
                  className="inline-flex items-center gap-1 rounded border border-emerald-500/40 px-2.5 py-1 text-[11px] hover:bg-emerald-500/20"
                >
                  <Copy className="h-3 w-3" />
                  Copy Code
                </button>
              </div>
              <div className="mt-2 font-mono text-sm text-white">{issuedCode.reset_token}</div>
            </div>
          )}

          <section className="rounded-xl border border-panelBorder bg-panel p-5">
            <h2 className="flex items-center gap-2 text-base font-semibold text-white">
              <Shield className="h-4 w-4 text-sky-400" />
              Workspace Accounts &amp; Role Access
            </h2>
            <div className="mt-4 overflow-x-auto rounded-lg border border-panelBorder">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-panelBorder bg-obsidian text-slate-400">
                  <tr>
                    <th className="px-3 py-2.5">Name</th>
                    <th className="px-3 py-2.5">Email</th>
                    <th className="px-3 py-2.5">Role</th>
                    <th className="px-3 py-2.5 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-panelBorder">
                  {users.map((u) => (
                    <tr key={u.id}>
                      <td className="px-3 py-2.5 font-medium text-white">{u.name}</td>
                      <td className="px-3 py-2.5 text-slate-400">{u.email}</td>
                      <td className="px-3 py-2.5">
                        <span className="rounded bg-slate-800 px-2 py-0.5 text-[10px] uppercase text-sky-400">
                          {u.role}
                        </span>
                      </td>
                      <td className="px-3 py-2.5 text-right">
                        <div className="inline-flex flex-wrap justify-end gap-2">
                          <button
                            type="button"
                            onClick={() => handleIssueReset(u)}
                            className="inline-flex items-center gap-1 rounded border border-panelBorder px-2.5 py-1 text-[11px] text-slate-300 hover:border-sky-500/40"
                          >
                            <KeyRound className="h-3 w-3" />
                            Reset Code
                          </button>
                          <button
                            type="button"
                            onClick={() => handleToggleRole(u)}
                            className="rounded border border-panelBorder px-2.5 py-1 text-[11px] text-slate-300 hover:border-sky-500/40"
                          >
                            Make {u.role === "admin" ? "Creator" : "Admin"}
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          {status && (
            <section className="rounded-xl border border-panelBorder bg-panel p-5">
              <h2 className="text-base font-semibold text-white">Runtime Services &amp; Free-Tier Quotas</h2>
              <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-3 text-xs">
                {[
                  { name: "FFmpeg", ok: status.ffmpeg_available, detail: status.ffmpeg_path || "Missing" },
                  { name: "Edge TTS", ok: status.edge_tts_installed, detail: status.edge_tts_installed ? "Installed" : "Missing" },
                  { name: "Gemini API", ok: status.gemini_configured, detail: status.gemini_configured ? status.gemini_model : "Not configured" },
                  {
                    name: "Ollama Gateway",
                    ok: Boolean(status.ollama_reachable && status.ollama_model_ready),
                    detail: status.ollama_reachable ? `${ollamaHealth?.configured_model || "ollama"}` : "Not reachable",
                  },
                ].map((item) => (
                  <div key={item.name} className="rounded-lg border border-panelBorder bg-obsidian p-3">
                    <div className="flex items-center justify-between">
                      <span className="font-medium text-white">{item.name}</span>
                      {item.ok ? <CheckCircle2 className="h-4 w-4 text-emerald-400" /> : <XCircle className="h-4 w-4 text-slate-500" />}
                    </div>
                    <div className="mt-1 truncate text-[11px] text-slate-400">{item.detail}</div>
                  </div>
                ))}
              </div>
              {status.free_tier_limitations.length > 0 && (
                <div className="mt-4 space-y-2">
                  {status.free_tier_limitations.map((item) => (
                    <div key={item.service} className="rounded-lg border border-panelBorder bg-obsidian p-3 text-xs">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-semibold text-white">{item.service}</span>
                        <span className="rounded bg-slate-800 px-2 py-0.5 text-[11px] text-sky-300">{item.status}</span>
                      </div>
                      <p className="mt-1 text-slate-400">{item.free_tier_limit}</p>
                    </div>
                  ))}
                </div>
              )}
            </section>
          )}

          <section className="rounded-xl border border-panelBorder bg-panel p-5">
            <h2 className="flex items-center gap-2 text-base font-semibold text-white">
              <Bot className="h-4 w-4 text-sky-400" />
              Ollama Gateway Streaming Diagnostics
            </h2>
            <form onSubmit={handleTestOllama} className="mt-3 flex flex-wrap gap-2">
              <input
                type="text"
                value={aiPrompt}
                onChange={(e) => setAiPrompt(e.target.value)}
                placeholder="Test prompt..."
                className="min-w-[220px] flex-1 rounded-lg border border-slate-700 bg-obsidian px-3 py-2 text-xs text-white"
              />
              <button
                type="submit"
                disabled={aiTesting || !status?.ollama_model_ready}
                className="inline-flex items-center gap-1.5 rounded-lg bg-sky-500 px-4 py-2 text-xs font-semibold text-slate-950 disabled:opacity-50"
              >
                {aiTesting ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Send className="h-3.5 w-3.5" />}
                Stream Response
              </button>
            </form>
            {aiResponse && (
              <div className="mt-3 rounded-lg border border-panelBorder bg-obsidian p-3 text-xs text-slate-200 whitespace-pre-wrap">
                {aiResponse}
              </div>
            )}
          </section>

          <section className="rounded-xl border border-panelBorder bg-panel p-5">
            <h2 className="text-base font-semibold text-white">Security &amp; Action Audit Trail</h2>
            {logs.length === 0 ? (
              <p className="mt-2 text-xs text-slate-400">No audit events recorded yet.</p>
            ) : (
              <div className="mt-3 max-h-72 overflow-y-auto rounded-lg border border-panelBorder bg-obsidian divide-y divide-panelBorder text-xs">
                {logs.map((log) => (
                  <div key={log.id} className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5">
                    <div className="min-w-0">
                      <span className="font-mono text-sky-400">{log.action}</span>{" "}
                      <span className="text-slate-300">{log.resource}</span>
                      {log.detail && <span className="text-slate-500"> • {log.detail}</span>}
                    </div>
                    <span className="text-[11px] text-slate-500">
                      {log.user_email || "system"} • {log.created_at.slice(0, 19).replace("T", " ")}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>
      )}
    </AppShell>
  );
}
