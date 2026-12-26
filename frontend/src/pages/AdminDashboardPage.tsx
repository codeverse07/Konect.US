import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  Activity,
  CheckCircle2,
  Cpu,
  KeyRound,
  Lock,
  LogOut,
  Moon,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Sun,
  Unlock,
  UserPlus,
  Users,
} from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { useTheme } from "../context/ThemeContext";
import { useToast } from "../context/ToastContext";
import { useWS } from "../context/WebSocketContext";
import { api } from "../lib/api";
import { KonectLogo } from "../components/common/KonectLogo";

export const AdminDashboardPage: React.FC = () => {
  const { user, logout } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const { showToast } = useToast();
  const { subscribe } = useWS();

  const [tab, setTab] = useState<"overview" | "admins" | "users" | "sessions" | "safety" | "audit" | "security">("overview");
  const [overview, setOverview] = useState<any>(null);
  const [users, setUsers] = useState<any[]>([]);
  const [invites, setInvites] = useState<any[]>([]);
  const [sessions, setSessions] = useState<any[]>([]);
  const [reports, setReports] = useState<any[]>([]);
  const [audits, setAudits] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);

  // Admin invite form (NO username — only Name + Email)
  const [inviteName, setInviteName] = useState("");
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviting, setInviting] = useState(false);

  // Token-only password reset form
  const [resetRequested, setResetRequested] = useState(false);
  const [resetToken, setResetToken] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [resetBusy, setResetBusy] = useState(false);

  const loadAll = async () => {
    setLoading(true);
    try {
      const [ov, us, invs, ses, rep, aud] = await Promise.all([
        api.get("/api/admin/overview"),
        api.get("/api/admin/users"),
        api.get("/api/admin/admin-invites"),
        api.get("/api/admin/sessions"),
        api.get("/api/admin/safety-reports"),
        api.get("/api/admin/audit-logs"),
      ]);
      setOverview(ov);
      setUsers(us);
      setInvites(invs);
      setSessions(ses);
      setReports(rep);
      setAudits(aud);
    } catch (err: any) {
      showToast(err.message || "Admin data unavailable", "error");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (!user?.is_admin) return;
    loadAll();
    const unsub = subscribe((ev) => {
      if (ev.type === "notification" || ev.type === "ws_reconnected") {
        loadAll();
      }
    });
    return unsub;
  }, [user?.is_admin]);

  const sendAdminInvite = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!inviteEmail.trim()) return;
    setInviting(true);
    try {
      await api.post("/api/admin/admin-invites", { email: inviteEmail.trim(), name: inviteName.trim() });
      showToast("Admin onboarding invitation sent.");
      setInviteEmail("");
      setInviteName("");
      loadAll();
    } catch (err: any) {
      showToast(err.message || "Could not send invite", "error");
    } finally {
      setInviting(false);
    }
  };

  const approveInvite = async (id: string) => {
    try {
      await api.post(`/api/admin/admin-invites/${id}/approve`);
      showToast("Onboarding approved — new Administrator added");
      loadAll();
    } catch (err: any) {
      showToast(err.message || "Approval failed", "error");
    }
  };

  const cancelInvite = async (id: string) => {
    try {
      const res = await api.post<any>(`/api/admin/admin-invites/${id}/cancel`);
      showToast(res.message || "Onboarding cancelled (10-day email cooldown applied)", "info");
      loadAll();
    } catch (err: any) {
      showToast(err.message || "Could not cancel onboarding", "error");
    }
  };

  const toggleUserActive = async (u: any) => {
    try {
      await api.patch(`/api/admin/users/${u.id}`, { is_active: !u.is_active });
      showToast(`${u.display_name || u.email} ${u.is_active ? "suspended" : "activated"}`);
      loadAll();
    } catch (err: any) {
      showToast(err.message || "Action blocked", "error");
    }
  };

  const revokeAdmin = async (u: any) => {
    try {
      await api.patch(`/api/admin/users/${u.id}`, { revoke_admin: true });
      showToast(`Admin access revoked for ${u.display_name || u.email}`);
      loadAll();
    } catch (err: any) {
      showToast(err.message || "Action blocked", "error");
    }
  };

  const toggleFreezeRoom = async (s: any) => {
    try {
      await api.patch(`/api/admin/rooms/${s.room_id}/freeze`, { is_frozen_for_safety: !s.is_frozen_for_safety });
      showToast(`Room ${s.is_frozen_for_safety ? "unfrozen" : "frozen for safety"}`);
      loadAll();
    } catch (err: any) {
      showToast(err.message || "Could not update room status.", "error");
    }
  };

  const resolveReport = async (repId: string, status: string) => {
    try {
      await api.patch(`/api/admin/safety-reports/${repId}`, { status, resolution_notes: "Reviewed by admin" });
      showToast(`Report marked ${status}`);
      loadAll();
    } catch (err: any) {
      showToast(err.message || "Could not update report status.", "error");
    }
  };

  const requestResetToken = async () => {
    if (!user?.email) return;
    setResetBusy(true);
    try {
      const res = await api.post<any>("/api/auth/forgot-password", { email: user.email });
      setResetRequested(true);
      if (res.reset_token_preview) {
        setResetToken(res.reset_token_preview);
      }
      showToast("Verification token issued to your admin email");
    } catch (err: any) {
      showToast(err.message || "Could not issue token", "error");
    } finally {
      setResetBusy(false);
    }
  };

  const submitTokenPasswordReset = async (e: React.FormEvent) => {
    e.preventDefault();
    setResetBusy(true);
    try {
      await api.post("/api/auth/reset-password", {
        token: resetToken.trim(),
        new_password: newPassword,
      });
      showToast("Password updated via token verification. Please sign in again.");
      await logout();
    } catch (err: any) {
      showToast(err.message || "Invalid or expired token", "error");
    } finally {
      setResetBusy(false);
    }
  };

  const pendingApprovalCount = invites.filter((i) => i.status === "pending_approval").length;

  return (
    <div className="konect-ambient-bg h-full w-full scroll-y-touch text-[var(--text-primary)] px-3 sm:px-5 pt-[max(0.75rem,env(safe-area-inset-top))] pb-[max(1.5rem,env(safe-area-inset-bottom))]">
      <div className="relative z-10 mx-auto max-w-6xl space-y-5">
        {/* Isolated Admin Header Bar */}
        <header className="flex flex-wrap items-center justify-between gap-3 rounded-[28px] glass-panel px-5 py-4">
          <div className="flex items-center gap-3">
            <KonectLogo size="md" />
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-base sm:text-lg font-bold">Konect.US Admin Console</h1>
                {user?.is_root_admin && (
                  <span className="rounded-full bg-orange-500/20 border border-orange-500/40 px-2.5 py-0.5 text-[10px] font-bold text-accent-brand">
                    Root Admin
                  </span>
                )}
              </div>
              <p className="text-[11px] text-[var(--text-secondary)]">
                Isolated administrative workspace · {user?.email}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <Link
              to="/harmony"
              className="inline-flex items-center gap-1.5 rounded-full glass-pill px-3.5 py-2 text-xs font-semibold hover:border-harmony-400 transition"
            >
              <Cpu className="h-3.5 w-3.5 text-accent-harmony" /> AI Harmony
            </Link>
            <button
              onClick={loadAll}
              className="inline-flex items-center gap-1.5 rounded-full glass-pill px-3.5 py-2 text-xs font-semibold hover:border-brand-400 transition"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} /> Refresh
            </button>
            <button
              onClick={toggleTheme}
              className="rounded-full glass-pill p-2 text-[var(--text-secondary)] hover:text-[var(--text-primary)] transition"
              title="Toggle theme"
            >
              {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>
            <button
              onClick={logout}
              className="inline-flex items-center gap-1.5 rounded-full border border-rose-500/35 bg-rose-500/15 px-3.5 py-2 text-xs font-semibold text-accent-rose hover:bg-rose-500/25 transition"
            >
              <LogOut className="h-3.5 w-3.5" /> Logout
            </button>
          </div>
        </header>

        {/* Admin Tabs */}
        <div className="flex flex-wrap gap-1.5 rounded-2xl glass-panel p-1.5 text-xs font-bold">
          {[
            { id: "overview", label: "Overview" },
            { id: "admins", label: `Admin Approvals (${pendingApprovalCount})` },
            { id: "users", label: `Users (${users.length})` },
            { id: "sessions", label: `Sessions (${sessions.length})` },
            { id: "safety", label: `Safety (${reports.length})` },
            { id: "audit", label: "Audit Trail" },
            { id: "security", label: "Password Security" },
          ].map((t) => (
            <button
              key={t.id}
              onClick={() => setTab(t.id as any)}
              className={`rounded-xl px-3.5 py-2 transition ${
                tab === t.id
                  ? "bg-gradient-to-r from-brand-600 to-orange-500 text-white shadow"
                  : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>

        {/* Overview */}
        {tab === "overview" && overview && (
          <div className="space-y-4">
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
              {[
                { label: "Standard Users", value: overview.users.total, sub: `${overview.users.online_now} online now`, icon: Users },
                { label: "Admin Accounts", value: overview.users.total_admins, sub: `${overview.users.pending_admin_approvals} awaiting approval`, icon: ShieldCheck },
                { label: "Shared Conversations", value: overview.conversations.total_bridges, sub: `${overview.conversations.active_bridges} live · ${overview.conversations.terminated_bridges} ended`, icon: Activity },
                { label: "AI Evaluations", value: overview.ai_harmony.total_evaluations, sub: `${overview.ai_harmony.spoken_interventions} spoken · ${overview.ai_harmony.deliberate_silences} silent`, icon: Cpu },
              ].map((card) => {
                const Icon = card.icon;
                return (
                  <div key={card.label} className="rounded-2xl glass-panel p-4">
                    <div className="flex items-center justify-between text-xs font-semibold text-[var(--text-secondary)]">
                      <span>{card.label}</span>
                      <Icon className="h-4 w-4 text-accent-brand" />
                    </div>
                    <div className="mt-2 text-2xl font-bold">{card.value}</div>
                    <div className="mt-1 text-[11px] text-[var(--text-secondary)]">{card.sub}</div>
                  </div>
                );
              })}
            </div>

            <div className="grid gap-4 md:grid-cols-2">
              <div className="rounded-2xl glass-panel p-5 space-y-2">
                <div className="text-sm font-bold flex items-center gap-2">
                  <Cpu className="h-4 w-4 text-accent-brand" /> AI Engine Status
                </div>
                <div className="text-xs text-[var(--text-secondary)] space-y-1">
                  <div>Provider: <strong className="text-[var(--text-primary)]">{overview.ai_harmony.provider.active_provider}</strong> ({overview.ai_harmony.provider.active_model})</div>
                  <div>Avg Latency: <strong className="text-[var(--text-primary)]">{overview.ai_harmony.avg_latency_ms} ms</strong></div>
                  <div>Total Tokens: <strong className="text-[var(--text-primary)]">{overview.ai_harmony.total_tokens}</strong></div>
                  <div>Total Messages: <strong className="text-[var(--text-primary)]">{overview.conversations.total_messages}</strong></div>
                </div>
              </div>

              <div className="rounded-2xl glass-panel p-5 space-y-2">
                <div className="text-sm font-bold flex items-center gap-2">
                  <ShieldAlert className="h-4 w-4 text-accent-rose" /> Safety & Privacy Isolation
                </div>
                <div className="text-xs text-[var(--text-secondary)] space-y-1">
                  <div>Open Safety Reports: <strong className="text-[var(--text-primary)]">{overview.safety.open_reports}</strong></div>
                  <div>Frozen Rooms: <strong className="text-[var(--text-primary)]">{overview.conversations.frozen_rooms}</strong></div>
                  <div>Admin accounts cannot access user chat rooms or private reflections.</div>
                </div>
              </div>
            </div>
          </div>
        )}

        {/* Admin Invitations & Verified Approvals */}
        {tab === "admins" && (
          <div className="space-y-4">
            <form onSubmit={sendAdminInvite} className="rounded-2xl glass-panel p-5 space-y-3">
              <h2 className="text-sm font-bold flex items-center gap-2">
                <UserPlus className="h-4 w-4 text-accent-brand" /> Invite or Assign New Administrator
              </h2>
              <p className="text-xs text-[var(--text-secondary)]">
                Admin accounts use only Name, Email, and Password (no username). Once a candidate verifies their email token, you are notified here to Approve or Cancel their onboarding (cancelling blocks that email for 10 days).
              </p>
              <div className="grid sm:grid-cols-3 gap-2">
                <input
                  value={inviteName}
                  onChange={(e) => setInviteName(e.target.value)}
                  placeholder="Candidate Name (optional)"
                  className="rounded-xl glass-subtle px-3.5 py-2.5 text-sm outline-none focus:border-brand-400"
                />
                <input
                  required
                  type="email"
                  value={inviteEmail}
                  onChange={(e) => setInviteEmail(e.target.value)}
                  placeholder="candidate@example.com"
                  className="rounded-xl glass-subtle px-3.5 py-2.5 text-sm outline-none focus:border-brand-400"
                />
                <button
                  type="submit"
                  disabled={inviting}
                  className="rounded-xl bg-gradient-to-r from-brand-600 to-orange-500 px-5 py-2.5 text-xs font-bold text-white disabled:opacity-50"
                >
                  {inviting ? "Sending..." : "Invite Candidate"}
                </button>
              </div>
            </form>

            <div className="rounded-2xl glass-panel divide-y divide-[var(--border-subtle)]">
              {invites.length === 0 ? (
                <div className="p-8 text-center text-xs text-[var(--text-secondary)]">
                  No admin onboarding requests yet.
                </div>
              ) : (
                invites.map((inv) => (
                  <div key={inv.id} className="p-4 flex flex-wrap items-center justify-between gap-3">
                    <div>
                      <div className="text-sm font-bold">
                        {inv.candidate_name ? `${inv.candidate_name} · ` : ""}
                        {inv.email}
                      </div>
                      <div className="text-xs text-[var(--text-secondary)] mt-0.5">
                        {inv.status === "pending_registration" && "Invited — waiting for candidate to register with Name, Email & Password"}
                        {inv.status === "pending_verification" && "Registered — waiting for email token verification"}
                        {inv.status === "pending_approval" && "Email verified — ready for Admin Approval"}
                        {inv.status === "approved" && "Approved Administrator"}
                        {inv.status === "cancelled" &&
                          `Cancelled — blocked for 10 days${inv.cooldown_until ? ` (until ${new Date(inv.cooldown_until).toLocaleDateString()})` : ""}`}
                      </div>
                    </div>

                    <div className="flex items-center gap-2">
                      <span
                        className={`rounded-full px-2.5 py-1 text-[10px] font-bold uppercase ${
                          inv.status === "pending_approval"
                            ? "bg-orange-500/20 text-accent-brand border border-orange-500/40"
                            : inv.status === "approved"
                            ? "bg-emerald-500/20 text-emerald-400"
                            : inv.status === "cancelled"
                            ? "bg-rose-500/20 text-accent-rose"
                            : "glass-pill text-[var(--text-secondary)]"
                        }`}
                      >
                        {inv.status.replace(/_/g, " ")}
                      </span>
                      {(inv.status === "pending_approval" || inv.status === "pending_registration" || inv.status === "pending_verification") && (
                        <>
                          {inv.status === "pending_approval" && (
                            <button
                              onClick={() => approveInvite(inv.id)}
                              className="rounded-xl bg-emerald-600 px-3 py-1.5 text-xs font-bold text-white hover:bg-emerald-700"
                            >
                              Approve Onboard
                            </button>
                          )}
                          <button
                            onClick={() => cancelInvite(inv.id)}
                            className="rounded-xl glass-pill px-3 py-1.5 text-xs font-semibold text-accent-rose hover:border-rose-500"
                          >
                            Cancel Onboard
                          </button>
                        </>
                      )}
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>
        )}

        {/* Users Table */}
        {tab === "users" && (
          <div className="overflow-x-auto rounded-2xl glass-panel">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-[var(--border-subtle)] bg-[var(--bg-elevated)] text-[var(--text-secondary)]">
                <tr>
                  <th className="p-3 font-bold">Account</th>
                  <th className="p-3 font-bold">Role & Status</th>
                  <th className="p-3 font-bold">Messages</th>
                  <th className="p-3 font-bold">Rooms</th>
                  <th className="p-3 font-bold">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-subtle)]">
                {users.map((u) => (
                  <tr key={u.id}>
                    <td className="p-3">
                      <div className="font-bold">
                        {u.display_name} {!u.is_admin && u.username ? `(@${u.username})` : ""}
                      </div>
                      <div className="text-[11px] text-[var(--text-secondary)]">{u.email}</div>
                    </td>
                    <td className="p-3 space-x-1.5">
                      <span className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${u.online ? "bg-emerald-500/20 text-emerald-400" : "glass-pill text-[var(--text-secondary)]"}`}>
                        {u.online ? "Online" : "Offline"}
                      </span>
                      {u.is_verified && <span className="text-[10px] font-bold text-accent-brand">Verified</span>}
                      {u.is_root_admin && (
                        <span className="rounded-full bg-orange-500/20 px-2 py-0.5 text-[10px] font-bold text-accent-brand">
                          Root Admin · Protected
                        </span>
                      )}
                      {u.is_admin && !u.is_root_admin && (
                        <span className="rounded-full bg-amber-500/20 px-2 py-0.5 text-[10px] font-bold text-accent-amber">
                          Admin
                        </span>
                      )}
                    </td>
                    <td className="p-3 font-semibold">{u.message_count}</td>
                    <td className="p-3 font-semibold">{u.room_count}</td>
                    <td className="p-3 space-x-2">
                      {!u.is_root_admin && (
                        <>
                          <button
                            onClick={() => toggleUserActive(u)}
                            className="rounded-lg glass-pill px-2.5 py-1 text-[11px] font-semibold hover:border-rose-500"
                          >
                            {u.is_active ? "Suspend" : "Activate"}
                          </button>
                          {u.is_admin && (
                            <button
                              onClick={() => revokeAdmin(u)}
                              className="rounded-lg glass-pill px-2.5 py-1 text-[11px] font-semibold text-accent-rose"
                            >
                              Revoke Admin
                            </button>
                          )}
                        </>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {/* Sessions Table */}
        {tab === "sessions" && (
          <div className="overflow-x-auto rounded-2xl glass-panel">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-[var(--border-subtle)] bg-[var(--bg-elevated)] text-[var(--text-secondary)]">
                <tr>
                  <th className="p-3 font-bold">Conversation</th>
                  <th className="p-3 font-bold">Type</th>
                  <th className="p-3 font-bold">Participants</th>
                  <th className="p-3 font-bold">Status</th>
                  <th className="p-3 font-bold">Msgs</th>
                  <th className="p-3 font-bold">Safety</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-subtle)]">
                {sessions.map((s) => (
                  <tr key={s.room_id}>
                    <td className="p-3 font-bold">{s.title}</td>
                    <td className="p-3 capitalize">{s.room_type}</td>
                    <td className="p-3 text-[var(--text-secondary)]">{s.participant_names.join(", ")}</td>
                    <td className="p-3 capitalize font-semibold">{s.status.replace("_", " ")}</td>
                    <td className="p-3">{s.message_count}</td>
                    <td className="p-3">
                      <button
                        onClick={() => toggleFreezeRoom(s)}
                        className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-[11px] font-bold ${
                          s.is_frozen_for_safety
                            ? "bg-rose-500/20 text-accent-rose"
                            : "glass-pill text-[var(--text-secondary)]"
                        }`}
                      >
                        {s.is_frozen_for_safety ? <Lock className="h-3 w-3" /> : <Unlock className="h-3 w-3" />}
                        {s.is_frozen_for_safety ? "Frozen" : "Freeze"}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {/* Safety Reports */}
        {tab === "safety" && (
          <div className="space-y-3">
            {reports.length === 0 ? (
              <div className="rounded-2xl glass-panel p-8 text-center text-xs text-[var(--text-secondary)]">
                No safety reports submitted.
              </div>
            ) : (
              reports.map((r) => (
                <div key={r.id} className="rounded-2xl glass-panel p-4 flex flex-wrap justify-between gap-3 items-center">
                  <div className="space-y-1">
                    <div className="text-sm font-bold capitalize">
                      {r.category.replace("_", " ")} · <span className="text-accent-rose">{r.severity}</span>
                    </div>
                    <p className="text-xs text-[var(--text-secondary)]">{r.description}</p>
                    <div className="text-[11px] text-[var(--text-muted)]">Status: {r.status}</div>
                  </div>
                  <div className="flex gap-2">
                    <button onClick={() => resolveReport(r.id, "reviewing")} className="rounded-xl glass-pill px-3 py-1.5 text-xs font-bold">
                      Mark Reviewing
                    </button>
                    <button onClick={() => resolveReport(r.id, "resolved")} className="rounded-xl bg-emerald-600 px-3 py-1.5 text-xs font-bold text-white">
                      Resolve
                    </button>
                  </div>
                </div>
              ))
            )}
          </div>
        )}

        {/* Audit Trail */}
        {tab === "audit" && (
          <div className="rounded-2xl glass-panel divide-y divide-[var(--border-subtle)]">
            {audits.map((a) => (
              <div key={a.id} className="p-3.5 text-xs flex flex-wrap justify-between gap-2">
                <div>
                  <span className="font-bold text-accent-brand">{a.action}</span>{" "}
                  <span className="text-[var(--text-secondary)]">({a.target_type})</span>
                </div>
                <div className="flex items-center gap-3 text-[11px] text-[var(--text-secondary)]">
                  <span className={a.outcome === "denied" ? "text-accent-rose font-bold" : ""}>{a.outcome}</span>
                  <span>{new Date(a.created_at.endsWith("Z") || a.created_at.includes("+") ? a.created_at : `${a.created_at}Z`).toLocaleString()}</span>
                </div>
              </div>
            ))}
          </div>
        )}

        {/* Password Security (Token Verification Only; Root Admin Immutability) */}
        {tab === "security" && (
          <div className="max-w-lg rounded-2xl glass-panel p-6 space-y-4">
            <div className="flex items-center gap-2 text-base font-bold">
              <KeyRound className="h-5 w-5 text-accent-brand" /> Token-Verified Password Change
            </div>
            <p className="text-xs leading-relaxed text-[var(--text-secondary)]">
              Administrator accounts are protected against deletion and profile edits. To change your password, request an email verification token to <strong>{user?.email}</strong> and confirm below.
            </p>

            {!resetRequested ? (
              <button
                onClick={requestResetToken}
                disabled={resetBusy}
                className="rounded-xl bg-gradient-to-r from-brand-600 to-orange-500 px-4 py-2.5 text-xs font-bold text-white"
              >
                {resetBusy ? "Sending..." : "Send Password Verification Token to Email"}
              </button>
            ) : (
              <form onSubmit={submitTokenPasswordReset} className="space-y-3">
                <input
                  required
                  value={resetToken}
                  onChange={(e) => setResetToken(e.target.value)}
                  placeholder="Paste verification token from your email"
                  className="w-full rounded-xl glass-subtle px-3.5 py-2.5 text-sm outline-none"
                />
                <input
                  required
                  type="password"
                  minLength={8}
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  placeholder="New password (min 8 chars)"
                  className="w-full rounded-xl glass-subtle px-3.5 py-2.5 text-sm outline-none"
                />
                <button
                  type="submit"
                  disabled={resetBusy}
                  className="rounded-xl bg-emerald-600 px-5 py-2.5 text-xs font-bold text-white"
                >
                  {resetBusy ? "Updating..." : "Verify Token & Update Password"}
                </button>
              </form>
            )}
          </div>
        )}
      </div>
    </div>
  );
};
