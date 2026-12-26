import React, { useEffect, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import {
  Check,
  CheckCircle2,
  Copy,
  Eye,
  GitMerge,
  Handshake,
  Link2,
  Lock,
  Pause,
  Play,
  Plus,
  ShieldAlert,
  Sparkles,
  Users,
  X,
} from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { ChatWorkspace } from "../components/chat/ChatWorkspace";
import { useAuth } from "../context/AuthContext";
import { useToast } from "../context/ToastContext";
import { useWS } from "../context/WebSocketContext";
import { api } from "../lib/api";
import { BridgeInvitation, BridgeSession, PrivatePerspective } from "../lib/types";

const MODE_LABELS: Record<string, { title: string; hint: string }> = {
  connect: { title: "Connect", hint: "Keep conversation flowing & spark shared interests" },
  understand: { title: "Understand", hint: "Listen deeply & clear up misunderstandings" },
  resolve: { title: "Resolve", hint: "Separate facts from assumptions & agree on next steps" },
};

export const BridgePage: React.FC = () => {
  const { user } = useAuth();
  const { showToast } = useToast();
  const { subscribe } = useWS();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();

  const initialSessionParam = searchParams.get("session") || "";
  const [sessions, setSessions] = useState<BridgeSession[]>([]);
  const [invitations, setInvitations] = useState<BridgeInvitation[]>([]);
  const [activeBridge, setActiveBridge] = useState<BridgeSession | null>(null);
  const [workspaceTab, setWorkspaceTab] = useState<"private" | "shared">("shared");
  const [mobileShowDetail, setMobileShowDetail] = useState(!!initialSessionParam);
  const activeBridgeRef = useRef<BridgeSession | null>(null);
  activeBridgeRef.current = activeBridge;
  const sessionParamRef = useRef<string>(initialSessionParam);
  sessionParamRef.current = searchParams.get("session") || "";

  // Create Modal
  const [showCreate, setShowCreate] = useState(searchParams.get("new") === "1");
  const [cTitle, setCTitle] = useState("");
  const [cTopic, setCTopic] = useState("");
  const [cMode, setCMode] = useState<"connect" | "understand" | "resolve">("understand");
  const [cInvitee, setCInvitee] = useState("");
  const [cMsg, setCMsg] = useState("");
  const [createErr, setCreateErr] = useState<string | null>(null);

  // Invite / Share Link Modal
  const [showInviteModal, setShowInviteModal] = useState(false);

  // Private perspective
  const [privatePersp, setPrivatePersp] = useState<PrivatePerspective | null>(null);
  const [rawNarrative, setRawNarrative] = useState("");
  const [feelings, setFeelings] = useState("");
  const [needs, setNeeds] = useState("");
  const [approvedSummary, setApprovedSummary] = useState("");
  const [sharedNeedsText, setSharedNeedsText] = useState("");
  const [sharedBoundariesText, setSharedBoundariesText] = useState("");
  const [savingPriv, setSavingPriv] = useState(false);
  const [sharingConsent, setSharingConsent] = useState(false);

  // Agreements & Safety
  const [newAgreement, setNewAgreement] = useState("");
  const [showSafetyModal, setShowSafetyModal] = useState(false);
  const [safetyCat, setSafetyCat] = useState("human_escalation");
  const [safetyDesc, setSafetyDesc] = useState("");

  const loadAll = async (selectId?: string) => {
    try {
      const [brs, invs] = await Promise.all([
        api.get<BridgeSession[]>("/api/bridge/sessions"),
        api.get<BridgeInvitation[]>("/api/bridge/invitations"),
      ]);
      setSessions(brs);
      setInvitations(invs);

      const prevBridge = activeBridgeRef.current;
      const targetId = selectId || sessionParamRef.current || prevBridge?.id;
      const found = (targetId && brs.find((b) => b.id === targetId)) || brs[0] || null;
      setActiveBridge(found);
      if (found) {
        const switchedBridge = !prevBridge || prevBridge.id !== found.id;
        if (switchedBridge) {
          setWorkspaceTab("shared");
          loadPrivatePerspective(found.id);
        } else if (prevBridge?.status !== found.status) {
          loadPrivatePerspective(found.id);
        }
      }
    } catch {
      // ignore transient error
    }
  };

  const loadPrivatePerspective = async (bridgeId: string) => {
    try {
      const p = await api.get<PrivatePerspective>(`/api/bridge/sessions/${bridgeId}/private`);
      setPrivatePersp(p);
      setRawNarrative(p.raw_narrative || "");
      setFeelings(p.feelings_stated || "");
      setNeeds(p.core_needs || "");
      setApprovedSummary(p.ai_neutral_reframe || p.raw_narrative || "");
    } catch {
      setPrivatePersp(null);
    }
  };

  useEffect(() => {
    const joinToken = searchParams.get("join");
    if (joinToken) {
      api
        .post<BridgeSession>(`/api/bridge/join/${encodeURIComponent(joinToken)}`)
        .then((joined) => {
          showToast("Joined shared conversation!");
          setSearchParams({ session: joined.id }, { replace: true });
          setMobileShowDetail(true);
          loadAll(joined.id);
        })
        .catch((err) => showToast(err.message || "Could not join link", "error"));
    } else {
      loadAll();
    }

    const unsub = subscribe((ev) => {
      if (
        ev.type === "bridge_update" ||
        ev.type === "safety_freeze" ||
        ev.type === "session_terminated" ||
        ev.type === "notification" ||
        ev.type === "ws_reconnected"
      ) {
        loadAll();
      }
    });
    return unsub;
  }, []);

  const handleCreateBridge = async (e: React.FormEvent) => {
    e.preventDefault();
    setCreateErr(null);
    if (cTitle.trim().length < 2) {
      setCreateErr("Title must be at least 2 characters.");
      return;
    }
    try {
      const created = await api.post<BridgeSession>("/api/bridge/sessions", {
        title: cTitle.trim(),
        topic: cTopic,
        mode: cMode,
        invitee_identifier: cInvitee.trim() || null,
        invitation_message: cMsg,
      });
      setShowCreate(false);
      setCTitle("");
      setCTopic("");
      setCInvitee("");
      setCMsg("");
      setSearchParams({ session: created.id });
      await loadAll(created.id);
      setWorkspaceTab("shared");
      setMobileShowDetail(true);
      showToast(cInvitee.trim() ? "Invitation sent!" : "Conversation created—share your invite link!");
      if (!cInvitee.trim()) setShowInviteModal(true);
    } catch (err: any) {
      setCreateErr(err.message || "Could not start conversation.");
    }
  };

  const respondInvitation = async (invId: string, action: "accept" | "decline") => {
    try {
      const updated = await api.post<BridgeSession>(`/api/bridge/invitations/${invId}/respond`, { action });
      await loadAll(updated.id);
      if (action === "accept") {
        setWorkspaceTab("private");
        setMobileShowDetail(true);
        showToast("Invitation accepted");
      } else {
        showToast("Invitation declined", "info");
      }
    } catch (err: any) {
      showToast(err.message || "Could not respond to invitation.", "error");
    }
  };

  const copyInviteLink = async (token?: string) => {
    if (!token) return;
    const link = `${window.location.origin}/?join=${token}`;
    try {
      await navigator.clipboard.writeText(link);
      showToast("Invite link copied to clipboard");
    } catch {
      showToast(`Invite code: ${token}`, "info");
    }
  };

  const savePrivateAndCoach = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeBridge) return;
    if (rawNarrative.trim().length < 5) {
      showToast("Please share a bit more about your perspective (at least 5 characters).", "error");
      return;
    }
    setSavingPriv(true);
    try {
      const p = await api.put<PrivatePerspective>(`/api/bridge/sessions/${activeBridge.id}/private`, {
        raw_narrative: rawNarrative.trim(),
        feelings_stated: feelings,
        core_needs: needs,
        ask_ai_coach: true,
      });
      setPrivatePersp(p);
      setApprovedSummary(p.ai_neutral_reframe || rawNarrative);
      showToast("Private perspective saved & neutral draft prepared");
    } catch (err: any) {
      showToast(err.message || "Could not save your private perspective.", "error");
    } finally {
      setSavingPriv(false);
    }
  };

  const approveAndShare = async () => {
    if (!activeBridge) return;
    if (approvedSummary.trim().length < 5) {
      showToast("Please write at least 5 characters for the summary you want to share.", "error");
      return;
    }
    setSharingConsent(true);
    try {
      const updated = await api.post<BridgeSession>(`/api/bridge/sessions/${activeBridge.id}/share`, {
        approved_summary: approvedSummary.trim(),
        shared_needs: sharedNeedsText.split(",").map((s) => s.trim()).filter(Boolean),
        shared_boundaries: sharedBoundariesText.split(",").map((s) => s.trim()).filter(Boolean),
        ready_for_shared_room: true,
      });
      setActiveBridge(updated);
      await loadAll(updated.id);
      if (updated.status === "active_shared") {
        setWorkspaceTab("shared");
        showToast("Shared space is now live!");
      } else {
        showToast("Shared! Waiting for the other person to share theirs.");
      }
    } catch (err: any) {
      showToast(err.message || "Could not share your summary.", "error");
    } finally {
      setSharingConsent(false);
    }
  };

  const proposeAgreement = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeBridge || !newAgreement.trim()) return;
    if (newAgreement.trim().length < 3) {
      showToast("Please enter at least 3 characters for a next step.", "error");
      return;
    }
    try {
      await api.post(`/api/bridge/sessions/${activeBridge.id}/agreements`, { text: newAgreement.trim() });
      setNewAgreement("");
      showToast("Next step added");
      loadAll(activeBridge.id);
    } catch (err: any) {
      showToast(err.message || "Could not add next step.", "error");
    }
  };

  const confirmAgreement = async (agId: string, status: "agreed" | "unresolved") => {
    if (!activeBridge) return;
    try {
      await api.post(`/api/bridge/sessions/${activeBridge.id}/agreements/${agId}/confirm`, { status });
      loadAll(activeBridge.id);
    } catch (err: any) {
      showToast(err.message || "Could not update agreement.", "error");
    }
  };

  const handleLifecycle = async (action: "pause" | "resume" | "conclude" | "terminate" | "mark_unresolved" | "leave") => {
    if (!activeBridge) return;
    try {
      await api.post(`/api/bridge/sessions/${activeBridge.id}/status`, { action });
      showToast(
        action === "terminate" || action === "conclude" ? "Conversation ended" : `Conversation ${action}d`,
        "info"
      );
      loadAll(activeBridge.id);
    } catch (err: any) {
      showToast(err.message || "Could not update conversation status.", "error");
    }
  };

  const submitSafety = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeBridge) return;
    if (safetyDesc.trim().length < 5) {
      showToast("Please provide a brief description (at least 5 characters).", "error");
      return;
    }
    try {
      await api.post("/api/safety/reports", {
        room_id: activeBridge.room_id,
        bridge_session_id: activeBridge.id,
        category: safetyCat,
        severity: "high",
        description: safetyDesc.trim(),
        freeze_session: true,
      });
      setShowSafetyModal(false);
      setSafetyDesc("");
      loadAll(activeBridge.id);
      navigate("/safety");
    } catch (err: any) {
      showToast(err.message || "Could not submit safety report.", "error");
    }
  };

  const rightPanel = activeBridge ? (
    <div className="space-y-4">
      <div className="rounded-2xl glass-subtle p-4 space-y-2.5">
        <div className="flex items-center justify-between">
          <span className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
            Participants
          </span>
          <button
            onClick={() => setShowInviteModal(true)}
            className="text-[11px] font-semibold text-brand-400 hover:underline flex items-center gap-1"
          >
            <Link2 className="h-3 w-3" /> Invite link
          </button>
        </div>
        <div className="space-y-2 text-xs">
          <div className="flex items-center justify-between">
            <span className="font-medium">{activeBridge.creator_name}</span>
            <span className={activeBridge.creator_ready ? "text-emerald-400" : "text-amber-400"}>
              {activeBridge.creator_ready ? "Ready" : "Preparing"}
            </span>
          </div>
          <div className="flex items-center justify-between">
            <span className="font-medium">{activeBridge.partner_name || "Awaiting partner"}</span>
            <span className={activeBridge.partner_ready ? "text-emerald-400" : "text-amber-400"}>
              {activeBridge.partner_ready ? "Ready" : "Pending"}
            </span>
          </div>
        </div>
      </div>

      {activeBridge.common_ground_points.length > 0 && (
        <div className="rounded-2xl border border-harmony-400/30 bg-harmony-500/10 p-4 space-y-2">
          <div className="flex items-center gap-1.5 text-xs font-semibold text-harmony-400">
            <Handshake className="h-4 w-4" /> Common Ground
          </div>
          <ul className="list-disc pl-4 space-y-1 text-xs text-[var(--text-secondary)]">
            {activeBridge.common_ground_points.map((pt, idx) => (
              <li key={idx}>{pt}</li>
            ))}
          </ul>
        </div>
      )}

      <div className="rounded-2xl glass-subtle p-4 space-y-2.5">
        <div className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
          <Eye className="h-3.5 w-3.5 text-brand-400" /> Shared Summaries
        </div>
        {activeBridge.shared_items.length === 0 ? (
          <p className="text-xs text-[var(--text-secondary)]">
            Shared summaries appear here once each person chooses what to share.
          </p>
        ) : (
          activeBridge.shared_items.map((item) => (
            <div key={item.id} className="rounded-xl bg-[var(--bg-surface)] p-2.5 text-xs space-y-1">
              <div className="font-semibold text-brand-400">{item.owner_name}</div>
              <p className="text-[var(--text-secondary)] leading-relaxed">{item.approved_summary}</p>
            </div>
          ))
        )}
      </div>

      <div className="rounded-2xl glass-subtle p-4 space-y-3">
        <div className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
          Agreements & Next Steps
        </div>
        <div className="space-y-2">
          {activeBridge.agreements.map((ag) => (
            <div key={ag.id} className="rounded-xl bg-[var(--bg-surface)] p-2.5 text-xs space-y-1.5">
              <div className="flex items-start justify-between gap-2">
                <span>{ag.text}</span>
                <span
                  className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] font-semibold capitalize ${
                    ag.status === "agreed"
                      ? "bg-emerald-500/20 text-emerald-400"
                      : ag.status === "unresolved"
                      ? "bg-amber-500/20 text-amber-400"
                      : "bg-brand-500/20 text-brand-400"
                  }`}
                >
                  {ag.status}
                </span>
              </div>
              {ag.status === "proposed" && (
                <div className="flex gap-1.5">
                  <button
                    onClick={() => confirmAgreement(ag.id, "agreed")}
                    className="rounded-lg bg-emerald-600/80 px-2.5 py-0.5 text-[11px] text-white"
                  >
                    Agree
                  </button>
                  <button
                    onClick={() => confirmAgreement(ag.id, "unresolved")}
                    className="rounded-lg glass-subtle px-2.5 py-0.5 text-[11px] text-[var(--text-secondary)]"
                  >
                    Keep Open
                  </button>
                </div>
              )}
            </div>
          ))}
        </div>
        <form onSubmit={proposeAgreement} className="flex gap-1.5">
          <input
            value={newAgreement}
            onChange={(e) => setNewAgreement(e.target.value)}
            placeholder="Suggest a next step..."
            className="w-full rounded-xl glass-subtle px-2.5 py-1.5 text-xs outline-none"
          />
          <button type="submit" className="harmony-cta-gradient rounded-full px-3 text-xs font-semibold">
            Add
          </button>
        </form>
      </div>

      <div className="flex flex-wrap gap-1.5">
        {activeBridge.status === "paused" ? (
          <button onClick={() => handleLifecycle("resume")} className="inline-flex items-center gap-1 rounded-xl bg-emerald-600 px-3 py-1.5 text-xs text-white">
            <Play className="h-3 w-3" /> Resume
          </button>
        ) : (
          <button onClick={() => handleLifecycle("pause")} className="inline-flex items-center gap-1 rounded-xl glass-subtle px-3 py-1.5 text-xs">
            <Pause className="h-3 w-3" /> Pause
          </button>
        )}
        <button onClick={() => handleLifecycle("conclude")} className="inline-flex items-center gap-1 rounded-xl border border-emerald-500/30 px-3 py-1.5 text-xs text-emerald-400">
          <CheckCircle2 className="h-3 w-3" /> Conclude
        </button>
        <button onClick={() => setShowSafetyModal(true)} className="inline-flex items-center gap-1 rounded-xl border border-rose-500/30 px-3 py-1.5 text-xs text-rose-400">
          <ShieldAlert className="h-3 w-3" /> Safety
        </button>
      </div>
    </div>
  ) : null;

  const pendingForMe = invitations.filter((i) => i.status === "pending" && i.invitee_id === user?.id);

  return (
    <AppShell
      rightPanel={rightPanel}
      rightPanelTitle="Conversation Info"
      mobileFullScreenChat={mobileShowDetail && !!activeBridge}
      noScroll={true}
    >
      <div className="flex h-full flex-col bridge-gradient">
        {/* Top Bar (hidden on mobile when inside an active full-screen chat; reserves room for floating Conversation Info toggle on desktop!) */}
        <div
          className={`flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border-subtle)] px-5 py-3 md:pr-44 ${
            mobileShowDetail && activeBridge ? "hidden md:flex" : "flex"
          }`}
        >
          <div className="flex items-center gap-2.5">
            <GitMerge className="h-5 w-5 text-brand-400" />
            <div>
              <h1 className="text-base font-bold">Shared Conversations</h1>
              <p className="text-[11px] text-[var(--text-secondary)]">
                Talk together with Harmony helping both sides feel heard
              </p>
            </div>
          </div>
          <button
            onClick={() => setShowCreate(true)}
            className="harmony-cta-gradient inline-flex items-center gap-1.5 rounded-full px-4 py-2 text-xs font-semibold"
          >
            <Plus className="h-4 w-4" /> New Conversation
          </button>
        </div>

        <div className="flex flex-1 min-h-0">
          {/* Conversation List Column */}
          <div
            className={`w-full md:w-72 shrink-0 flex-col border-r border-[var(--border-subtle)] p-3 space-y-3 scroll-y-touch ${
              mobileShowDetail && activeBridge ? "hidden md:flex" : "flex"
            }`}
          >
            {pendingForMe.length > 0 && (
              <div className="space-y-2">
                <div className="text-[11px] font-semibold uppercase tracking-wider text-brand-400">
                  Invitations ({pendingForMe.length})
                </div>
                {pendingForMe.map((inv) => (
                  <div key={inv.id} className="rounded-2xl glass-card border-[#e15a56]/30 p-3 text-xs space-y-2">
                    <div className="font-semibold">{inv.bridge_title}</div>
                    <div className="text-[11px] text-[var(--text-secondary)]">From {inv.inviter_name}</div>
                    <div className="flex gap-1.5">
                      <button
                        onClick={() => respondInvitation(inv.id, "accept")}
                        className="harmony-cta-gradient flex-1 rounded-full py-1.5 text-[11px] font-semibold"
                      >
                        Accept
                      </button>
                      <button
                        onClick={() => respondInvitation(inv.id, "decline")}
                        className="rounded-xl glass-subtle px-2.5 py-1.5 text-[11px]"
                      >
                        Decline
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}

            <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
              Conversations
            </div>
            {sessions.length === 0 ? (
              <div className="rounded-2xl glass-subtle p-5 text-center text-xs text-[var(--text-secondary)]">
                No conversations yet. Tap <strong>New Conversation</strong> to invite someone.
              </div>
            ) : (
              <div className="space-y-1.5">
                {sessions.map((b) => (
                  <button
                    key={b.id}
                    onClick={() => {
                      setActiveBridge(b);
                      setSearchParams({ session: b.id });
                      setMobileShowDetail(true);
                      loadPrivatePerspective(b.id);
                    }}
                    className={`w-full rounded-2xl p-3 text-left transition ${
                      activeBridge?.id === b.id
                        ? "glass-card border-[#e15a56]/40"
                        : "hover:bg-black/[0.04] dark:hover:bg-white/[0.06]"
                    }`}
                  >
                    <div className="truncate text-xs font-semibold">{b.title}</div>
                    <div className="flex items-center justify-between text-[11px] text-[var(--text-secondary)] mt-1">
                      <span>{b.creator_id === user?.id ? b.partner_name || "Invite pending" : b.creator_name}</span>
                      <span className="capitalize text-brand-400">
                        {b.status === "active_shared" ? "Live" : b.status.replace("_", " ")}
                      </span>
                    </div>
                  </button>
                ))}
              </div>
            )}
          </div>

          {/* Center Workspace */}
          <div
            className={`flex-1 flex flex-col min-w-0 ${
              mobileShowDetail && activeBridge ? "flex" : "hidden md:flex"
            }`}
          >
            {!activeBridge ? (
              <div className="flex flex-1 flex-col items-center justify-center p-8 text-center">
                <Users className="h-10 w-10 text-brand-400 mb-3" />
                <h2 className="font-serif text-2xl font-medium">Start a shared conversation</h2>
                <p className="mt-1 max-w-md text-xs text-[var(--text-secondary)] leading-relaxed">
                  Create a space for two people to share perspectives privately first, approve what to share, and talk together with Harmony's quiet support.
                </p>
                <button
                  onClick={() => setShowCreate(true)}
                  className="harmony-cta-gradient mt-5 rounded-full px-5 py-2.5 text-sm font-semibold"
                >
                  Create Conversation
                </button>
              </div>
            ) : (
              <>
                {/* Step Toggle Bar */}
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border-subtle)] glass-panel rounded-none border-x-0 border-t-0 px-4 py-2.5">
                  <div className="flex items-center gap-2">
                    <button
                      onClick={() => setMobileShowDetail(false)}
                      className="rounded-full glass-pill px-2.5 py-1 text-xs font-medium md:hidden"
                    >
                      ← List
                    </button>
                    <button
                      onClick={() => setWorkspaceTab("shared")}
                      className={`inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-xs font-semibold transition ${
                        workspaceTab === "shared"
                          ? "harmony-cta-gradient"
                          : "glass-pill text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                      }`}
                    >
                      <Users className="h-3.5 w-3.5" /> Shared Chat
                    </button>
                    <button
                      onClick={() => setWorkspaceTab("private")}
                      className={`inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-xs font-semibold transition ${
                        workspaceTab === "private"
                          ? "harmony-cta-gradient"
                          : "glass-pill text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                      }`}
                    >
                      <Lock className="h-3.5 w-3.5" /> Prepare Privately
                    </button>
                  </div>

                  <button
                    onClick={() => setShowInviteModal(true)}
                    className="inline-flex items-center gap-1.5 rounded-full glass-pill px-3 py-1 text-[11px] font-semibold"
                  >
                    <Link2 className="h-3 w-3 text-accent-brand" /> Share Invite
                  </button>
                </div>

                {workspaceTab === "private" ? (
                  <div className="flex-1 min-h-0 scroll-y-touch p-4 sm:p-6">
                    <div className="mx-auto max-w-3xl space-y-5">
                      <div className="rounded-2xl glass-card border-[#db4c8a]/30 p-4 text-xs">
                        <div className="font-bold text-accent-brand flex items-center gap-1.5">
                          <Lock className="h-3.5 w-3.5" /> Your private space — only you can see this
                        </div>
                        <p className="mt-1 text-[var(--text-secondary)] leading-relaxed">
                          Express what&apos;s on your mind freely. Harmony can help turn it into a calm summary, and nothing enters the shared chat until you approve it in step B.
                        </p>
                      </div>

                      <form onSubmit={savePrivateAndCoach} className="rounded-3xl glass-card p-5 sm:p-6 space-y-4">
                        <div className="text-sm font-bold text-[var(--text-primary)]">A. Share your perspective privately</div>
                        <textarea
                          required
                          rows={4}
                          value={rawNarrative}
                          onChange={(e) => setRawNarrative(e.target.value)}
                          placeholder="What happened from your side? Write honestly without worrying about wording..."
                          className="w-full rounded-2xl glass-subtle p-3.5 text-sm outline-none focus:ring-2 focus:ring-[#db4c8a]/35 transition"
                        />
                        <div className="grid sm:grid-cols-2 gap-3">
                          <input
                            value={feelings}
                            onChange={(e) => setFeelings(e.target.value)}
                            placeholder="How did it leave you feeling?"
                            className="w-full rounded-xl glass-subtle px-3.5 py-2.5 text-sm outline-none focus:ring-2 focus:ring-[#db4c8a]/35"
                          />
                          <input
                            value={needs}
                            onChange={(e) => setNeeds(e.target.value)}
                            placeholder="What matters most to you here?"
                            className="w-full rounded-xl glass-subtle px-3.5 py-2.5 text-sm outline-none focus:ring-2 focus:ring-[#db4c8a]/35"
                          />
                        </div>
                        <button
                          type="submit"
                          disabled={savingPriv}
                          className="harmony-cta-gradient inline-flex items-center gap-2 rounded-full px-5 py-2.5 text-xs font-semibold disabled:opacity-50"
                        >
                          <Sparkles className="h-3.5 w-3.5" />
                          {savingPriv ? "Preparing draft..." : "Save & Let Harmony Draft a Calm Summary"}
                        </button>
                      </form>

                      <div className="rounded-3xl glass-card p-5 sm:p-6 space-y-4 border border-[#8f5cf6]/30">
                        <div className="text-sm font-bold text-[var(--text-primary)] flex items-center gap-2">
                          <Check className="h-4 w-4 text-accent-harmony" /> B. Choose what you want to share
                        </div>

                        {privatePersp?.ai_identified_concerns?.length ? (
                          <div className="rounded-2xl glass-subtle p-3.5 text-xs space-y-1">
                            <div className="font-semibold text-accent-harmony">Key themes Harmony noticed:</div>
                            <ul className="list-disc pl-4 text-[var(--text-secondary)]">
                              {privatePersp.ai_identified_concerns.map((c, i) => (
                                <li key={i}>{c}</li>
                              ))}
                            </ul>
                          </div>
                        ) : null}

                        <textarea
                          rows={3}
                          value={approvedSummary}
                          onChange={(e) => setApprovedSummary(e.target.value)}
                          placeholder="Review or edit the exact summary you feel comfortable sharing..."
                          className="w-full rounded-2xl glass-subtle p-3.5 text-sm outline-none focus:ring-2 focus:ring-[#8f5cf6]/35 transition"
                        />
                        <div className="grid sm:grid-cols-2 gap-3">
                          <input
                            value={sharedNeedsText}
                            onChange={(e) => setSharedNeedsText(e.target.value)}
                            placeholder="Needs you want understood (comma separated)"
                            className="rounded-xl glass-subtle px-3.5 py-2 text-xs outline-none focus:ring-2 focus:ring-[#8f5cf6]/35"
                          />
                          <input
                            value={sharedBoundariesText}
                            onChange={(e) => setSharedBoundariesText(e.target.value)}
                            placeholder="Boundaries (comma separated)"
                            className="rounded-xl glass-subtle px-3.5 py-2 text-xs outline-none focus:ring-2 focus:ring-[#8f5cf6]/35"
                          />
                        </div>
                        <div className="flex flex-wrap gap-2.5">
                          <button
                            type="button"
                            onClick={approveAndShare}
                            disabled={sharingConsent || !approvedSummary.trim()}
                            className="harmony-cta-gradient inline-flex items-center gap-2 rounded-full px-5 py-2.5 text-xs font-semibold disabled:opacity-40"
                          >
                            <CheckCircle2 className="h-4 w-4" />
                            {sharingConsent ? "Sharing..." : "Share & Enter Conversation"}
                          </button>
                          <button
                            type="button"
                            onClick={() => setWorkspaceTab("shared")}
                            className="rounded-full glass-pill px-4 py-2.5 text-xs font-semibold"
                          >
                            Go straight to Shared Chat
                          </button>
                        </div>
                      </div>
                    </div>
                  </div>
                ) : (
                  <div className="flex-1 min-h-0">
                    <ChatWorkspace
                      roomId={activeBridge.room_id}
                      title={activeBridge.title}
                      subtitle={`${MODE_LABELS[activeBridge.mode]?.title || activeBridge.mode} · ${
                        activeBridge.creator_id === user?.id
                          ? activeBridge.partner_name || "Invite pending"
                          : activeBridge.creator_name
                      }`}
                      frozen={activeBridge.safety_frozen || activeBridge.status === "paused"}
                      terminated={activeBridge.status === "terminated" || activeBridge.status === "concluded"}
                      participants={[
                        { user_id: activeBridge.creator_id, display_name: activeBridge.creator_name || "Creator", online: true },
                        ...(activeBridge.partner_id
                          ? [{ user_id: activeBridge.partner_id, display_name: activeBridge.partner_name || "Partner", online: true }]
                          : []),
                      ]}
                      onBackMobile={() => setMobileShowDetail(false)}
                      onInviteClick={() => setShowInviteModal(true)}
                      onTerminate={() => handleLifecycle("terminate")}
                      placeholder="Write thoughtfully in the shared space..."
                    />
                  </div>
                )}
              </>
            )}
          </div>
        </div>
      </div>

      {/* Create Bridge Modal */}
      {showCreate && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 backdrop-blur-sm">
          <form onSubmit={handleCreateBridge} className="w-full max-w-md max-h-[calc(100dvh-2rem)] scroll-y-touch rounded-3xl glass-modal p-5 sm:p-6 space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="text-lg font-bold">Start a Shared Conversation</h2>
              <button type="button" onClick={() => setShowCreate(false)}>
                <X className="h-5 w-5" />
              </button>
            </div>
            {createErr && <div className="rounded-xl bg-rose-500/15 p-2.5 text-xs text-rose-400">{createErr}</div>}

            <div>
              <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">Conversation Title</label>
              <input
                required
                minLength={2}
                maxLength={200}
                value={cTitle}
                onChange={(e) => setCTitle(e.target.value)}
                placeholder="e.g., Weekend Plans or Clearing the Air"
                className="w-full rounded-xl glass-subtle px-3.5 py-2.5 text-sm outline-none"
              />
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
                Who are you inviting? (optional — or leave blank for a shareable link)
              </label>
              <input
                value={cInvitee}
                onChange={(e) => setCInvitee(e.target.value)}
                placeholder="Username or email (optional)"
                className="w-full rounded-xl glass-subtle px-3.5 py-2.5 text-sm outline-none"
              />
            </div>

            <div>
              <label className="mb-1.5 block text-xs font-medium text-[var(--text-secondary)]">Goal</label>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 items-stretch">
                {(["connect", "understand", "resolve"] as const).map((m) => (
                  <button
                    type="button"
                    key={m}
                    onClick={() => setCMode(m)}
                    className={`flex h-full flex-col justify-start rounded-xl p-2.5 text-left border transition ${
                      cMode === m ? "border-brand-400 bg-brand-500/18" : "border-[var(--border-subtle)] glass-subtle"
                    }`}
                  >
                    <div className="text-xs font-semibold capitalize">{MODE_LABELS[m].title}</div>
                    <div className="text-[10.5px] text-[var(--text-secondary)] leading-snug mt-0.5">
                      {MODE_LABELS[m].hint}
                    </div>
                  </button>
                ))}
              </div>
            </div>

            <textarea
              rows={2}
              value={cTopic}
              onChange={(e) => setCTopic(e.target.value)}
              placeholder="What would you both like to talk through? (optional)"
              className="w-full rounded-xl glass-subtle p-3 text-sm outline-none"
            />
            <input
              value={cMsg}
              onChange={(e) => setCMsg(e.target.value)}
              placeholder="Personal invitation note (optional)"
              className="w-full rounded-xl glass-subtle px-3.5 py-2 text-sm outline-none"
            />
            <button type="submit" className="harmony-cta-gradient w-full rounded-full py-2.5 text-sm font-semibold">
              Create & Get Invite Link
            </button>
          </form>
        </div>
      )}

      {/* Shareable Invite Link Modal */}
      {showInviteModal && activeBridge && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 backdrop-blur-sm">
          <div className="w-full max-w-md max-h-[calc(100dvh-2rem)] scroll-y-touch rounded-3xl glass-modal p-5 sm:p-6 space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="text-lg font-bold">Invite Someone to "{activeBridge.title}"</h2>
              <button onClick={() => setShowInviteModal(false)}>
                <X className="h-5 w-5" />
              </button>
            </div>
            <p className="text-xs text-[var(--text-secondary)]">
              Send them this invite link or code. When they sign in or register, they'll be placed straight into their own private prep space for this conversation.
            </p>
            <div className="rounded-2xl glass-subtle p-3 space-y-2">
              <div className="text-[11px] font-semibold text-[var(--text-secondary)]">Shareable Invite Link</div>
              <div className="break-all font-mono text-xs text-brand-400">
                {`${window.location.origin}/?join=${activeBridge.invite_token}`}
              </div>
            </div>
            <div className="rounded-2xl glass-subtle p-3 flex items-center justify-between">
              <div>
                <div className="text-[11px] text-[var(--text-secondary)]">Invite Code</div>
                <div className="font-mono text-sm font-bold">{activeBridge.invite_token}</div>
              </div>
              <button
                onClick={() => copyInviteLink(activeBridge.invite_token)}
                className="harmony-cta-gradient inline-flex items-center gap-1.5 rounded-full px-4 py-2 text-xs font-semibold"
              >
                <Copy className="h-3.5 w-3.5" /> Copy Link
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Safety Modal */}
      {showSafetyModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 backdrop-blur-sm">
          <form onSubmit={submitSafety} className="w-full max-w-md max-h-[calc(100dvh-2rem)] scroll-y-touch rounded-3xl glass-modal p-5 sm:p-6 space-y-4">
            <div className="flex items-center justify-between text-rose-400">
              <h2 className="text-lg font-bold flex items-center gap-2">
                <ShieldAlert className="h-5 w-5" /> Safety & Human Support
              </h2>
              <button type="button" onClick={() => setShowSafetyModal(false)}>
                <X className="h-5 w-5" />
              </button>
            </div>
            <p className="text-xs text-[var(--text-secondary)]">
              This pauses the conversation immediately, keeps your private notes protected, and opens crisis & human support options.
            </p>
            <select
              value={safetyCat}
              onChange={(e) => setSafetyCat(e.target.value)}
              className="w-full rounded-xl glass-subtle px-3 py-2 text-sm"
            >
              <option value="human_escalation">Request Human Assistance</option>
              <option value="abuse">Abusive or Threatening Behavior</option>
              <option value="coercion">Coercion or Pressure</option>
              <option value="harassment">Harassment</option>
              <option value="privacy_concern">Privacy Concern</option>
            </select>
            <textarea
              required
              minLength={5}
              maxLength={4000}
              rows={3}
              value={safetyDesc}
              onChange={(e) => setSafetyDesc(e.target.value)}
              placeholder="Briefly describe what happened..."
              className="w-full rounded-xl glass-subtle p-3 text-sm outline-none"
            />
            <button type="submit" className="w-full rounded-xl bg-rose-600 py-2.5 text-sm font-semibold text-white">
              Pause Conversation & Get Support
            </button>
          </form>
        </div>
      )}
    </AppShell>
  );
};
