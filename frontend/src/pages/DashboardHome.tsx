import React, { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  ArrowRight,
  ArrowUp,
  Bell,
  Check,
  GitMerge,
  HeartHandshake,
  Home,
  KeyRound,
  LogOut,
  Menu,
  MessageCircle,
  MessageSquareHeart,
  Mic,
  Moon,
  Paperclip,
  PenLine,
  Settings,
  ShieldAlert,
  Sparkles,
  Sun,
  Users,
  X,
} from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { KonectLogo } from "../components/common/KonectLogo";
import { useAuth } from "../context/AuthContext";
import { useTheme } from "../context/ThemeContext";
import { useToast } from "../context/ToastContext";
import { useWS } from "../context/WebSocketContext";
import { api } from "../lib/api";
import { AppNotification, BridgeInvitation, BridgeSession, RoomSummary } from "../lib/types";

const QUICK_PROMPTS = [
  {
    label: "Talk through a disagreement",
    cardTitle: "Talk through a disagreement",
    text: "I had a disagreement with someone close and want to think through it clearly.",
    icon: Users,
  },
  {
    label: "Sort out my feelings",
    cardTitle: "Sort out my feelings clearly",
    text: "I have a lot on my mind right now and want a quiet space to sort it out.",
    icon: HeartHandshake,
  },
  {
    label: "Draft what I want to say",
    cardTitle: "Draft an honest message",
    text: "Help me phrase something honestly without sounding harsh.",
    icon: PenLine,
  },
  {
    label: "Just chat casually",
    cardTitle: "Just chat casually with AI",
    text: "I'm in a relaxed mood — let's talk about something interesting.",
    icon: MessageSquareHeart,
  },
];

export const DashboardHome: React.FC = () => {
  const { user, logout } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const { showToast } = useToast();
  const { subscribe } = useWS();
  const navigate = useNavigate();

  const [prompt, setPrompt] = useState("");
  const [target, setTarget] = useState<"private" | "shared">("private");
  const [submitting, setSubmitting] = useState(false);

  const [invitations, setInvitations] = useState<BridgeInvitation[]>([]);
  const [notifications, setNotifications] = useState<AppNotification[]>([]);
  const [joinOpen, setJoinOpen] = useState(false);
  const [joinCode, setJoinCode] = useState("");
  const [joining, setJoining] = useState(false);

  // User-named Private / Voice conversation modal state
  const [nameModalOpen, setNameModalOpen] = useState(false);
  const [chatName, setChatName] = useState("");
  const [pendingPromptText, setPendingPromptText] = useState("");
  const [pendingVoiceLaunch, setPendingVoiceLaunch] = useState(false);

  // Mobile Screen 1 controls
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [mobileNotifOpen, setMobileNotifOpen] = useState(false);

  const firstName = user?.profile?.display_name?.split(" ")[0] || "Friend";
  const unreadNotifs = notifications.filter((n) => !n.is_read).length;

  const loadData = async () => {
    try {
      const [invs, notifs] = await Promise.all([
        api.get<BridgeInvitation[]>("/api/bridge/invitations"),
        api.get<AppNotification[]>("/api/notifications"),
      ]);
      setInvitations(invs.filter((i) => i.status === "pending" && i.invitee_id === user?.id));
      setNotifications(notifs);
    } catch {
      // ignore transient error
    }
  };

  useEffect(() => {
    const pendingJoin = sessionStorage.getItem("konect_pending_join");
    if (pendingJoin) {
      sessionStorage.removeItem("konect_pending_join");
      api
        .post<BridgeSession>(`/api/bridge/join/${encodeURIComponent(pendingJoin)}`)
        .then((joined) => {
          showToast("Joined conversation!");
          navigate(`/bridge?session=${joined.id}`);
        })
        .catch(() => {});
    }
    loadData();
    const unsub = subscribe((ev) => {
      if (ev.type === "bridge_update" || ev.type === "notification" || ev.type === "ws_reconnected") {
        loadData();
      }
    });
    return unsub;
  }, [user?.id]);

  const requestNewConversation = (overrideText?: string, forceTarget?: "private" | "shared", withVoice = false) => {
    const text = (overrideText ?? prompt).trim();
    const dest = forceTarget || target;
    if (submitting) return;

    if (dest === "shared" && !withVoice) {
      if (text) sessionStorage.setItem("konect_bridge_draft", text);
      navigate("/bridge?new=1");
      return;
    }

    // Always ask the user to name each Private or Voice conversation!
    setPendingPromptText(text);
    setPendingVoiceLaunch(withVoice);
    setChatName("");
    setNameModalOpen(true);
  };

  const confirmCreateNamedSession = async (e: React.FormEvent) => {
    e.preventDefault();
    const cleanName = chatName.trim();
    if (!cleanName || submitting) return;

    setSubmitting(true);
    try {
      const created = await api.post<RoomSummary>("/api/sanctuary/sessions", {
        title: cleanName,
        mode: "reflect",
      });
      if (pendingPromptText && !pendingVoiceLaunch) {
        sessionStorage.setItem(
          "konect_sanctuary_initial_msg",
          JSON.stringify({ roomId: created.id, content: pendingPromptText })
        );
      }
      setPrompt("");
      setChatName("");
      setNameModalOpen(false);
      // Launch chat in background for history capture; open Voice Panel directly when Voice was chosen!
      navigate(pendingVoiceLaunch ? `/sanctuary?room=${created.id}&voice=1` : `/sanctuary?room=${created.id}`);
      setPendingVoiceLaunch(false);
      setPendingPromptText("");
    } catch (err: any) {
      showToast(err.message || "Could not start session", "error");
    } finally {
      setSubmitting(false);
    }
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    requestNewConversation();
  };

  const respondInvite = async (invId: string, action: "accept" | "decline") => {
    try {
      const res = await api.post<BridgeSession>(`/api/bridge/invitations/${invId}/respond`, { action });
      if (action === "accept") {
        showToast("Invitation accepted");
        navigate(`/bridge?session=${res.id}`);
      } else {
        showToast("Invitation declined", "info");
        loadData();
      }
    } catch (err: any) {
      showToast(err.message || "Action failed", "error");
    }
  };

  const handleJoinByCode = async (e: React.FormEvent) => {
    e.preventDefault();
    const raw = joinCode.trim();
    if (!raw) return;
    const token = raw.includes("join=") ? raw.split("join=").pop() || raw : raw;
    setJoining(true);
    try {
      const joined = await api.post<BridgeSession>(`/api/bridge/join/${encodeURIComponent(token.trim())}`);
      showToast("Joined conversation!");
      setJoinOpen(false);
      setJoinCode("");
      navigate(`/bridge?session=${joined.id}`);
    } catch (err: any) {
      showToast(err.message || "Invalid invite link or code", "error");
    } finally {
      setJoining(false);
    }
  };

  return (
    <AppShell transparentStage={true} hideMobileHeader={true} noScroll={true}>
      {/* ================================================================ */}
      {/* DESKTOP HERO LANDING (Clean backdrop, NO K watermark!)           */}
      {/* ================================================================ */}
      <div className="hidden md:flex relative h-full w-full flex-col items-center px-8 py-6 scroll-y-touch">

        {/* Pending Bridge invitations toast cards */}
        {invitations.length > 0 && (
          <div className="absolute top-5 right-5 z-20 flex flex-col gap-2 max-w-xs">
            {invitations.slice(0, 2).map((inv) => (
              <div key={inv.id} className="rounded-2xl glass-modal p-3.5 text-xs space-y-2">
                <div className="font-semibold text-[var(--text-primary)]">{inv.bridge_title}</div>
                <div className="text-[11px] text-[var(--text-secondary)]">Invite from {inv.inviter_name}</div>
                <div className="flex gap-1.5">
                  <button
                    type="button"
                    onClick={() => respondInvite(inv.id, "accept")}
                    className="harmony-cta-gradient inline-flex items-center gap-1 rounded-full px-3 py-1 text-[11px] font-semibold"
                  >
                    <Check className="h-3 w-3" /> Accept
                  </button>
                  <button
                    type="button"
                    onClick={() => respondInvite(inv.id, "decline")}
                    className="glass-pill inline-flex items-center gap-1 rounded-full px-3 py-1 text-[11px] font-semibold"
                  >
                    <X className="h-3 w-3" /> Decline
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}

        {/* Centered Hero Composition (slightly zoomed for premium desktop presence!) */}
        <div className="relative z-10 my-auto w-full max-w-[880px] flex flex-col items-center text-center">
          <h1 className="text-[52px] lg:text-[72px] font-bold tracking-[-0.038em] leading-[1.02] text-[var(--text-primary)]">
            What&apos;s on your
            <br />
            mind today?
          </h1>

          <p className="mt-4 text-[16px] font-medium text-[var(--text-secondary)] max-w-xl">
            Reflect privately, understand each other, or navigate a tough conversation.
          </p>

          {/* Signature Frosted Glass Hero Composer */}
          <form
            onSubmit={handleSubmit}
            className="hero-composer mt-8 w-full rounded-[28px] p-5 text-left flex flex-col justify-between min-h-[154px]"
          >
            <textarea
              rows={2}
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  requestNewConversation();
                }
              }}
              placeholder={
                target === "private"
                  ? "Ask Harmony privately..."
                  : "Describe the shared conversation topic..."
              }
              className="w-full resize-none bg-transparent text-[15px] leading-relaxed text-[var(--text-primary)] placeholder:text-[var(--text-muted)] outline-none"
            />

            <div className="mt-4 flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setTarget("private")}
                  className={`inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-[12px] font-semibold transition ${
                    target === "private"
                      ? "bg-[#141418] text-white dark:bg-white dark:text-[#111118] shadow-sm"
                      : "hero-chip-dark"
                  }`}
                >
                  <Sparkles className="h-3.5 w-3.5 text-[#ff7e88]" /> Private
                </button>
                <button
                  type="button"
                  onClick={() => setTarget("shared")}
                  className={`inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-[12px] font-semibold transition ${
                    target === "shared"
                      ? "bg-[#141418] text-white dark:bg-white dark:text-[#111118] shadow-sm"
                      : "hero-chip-dark"
                  }`}
                >
                  <GitMerge className="h-3.5 w-3.5 text-[#a78bfa]" /> Shared
                </button>
                <button
                  type="button"
                  onClick={() => requestNewConversation(undefined, "private", true)}
                  className="hero-chip-dark inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-[12px] font-semibold"
                  title="Start a named Harmony Voice conversation"
                >
                  <Mic className="h-3.5 w-3.5 text-accent-brand" /> Voice
                </button>
              </div>

              <button
                type="submit"
                disabled={submitting}
                className="harmony-cta-gradient flex h-9 w-9 shrink-0 items-center justify-center rounded-full disabled:opacity-50"
                title={target === "private" ? "Start Private Reflection" : "Start Shared Conversation"}
              >
                <ArrowUp className="h-4 w-4" strokeWidth={2.5} />
              </button>
            </div>
          </form>

          {/* 4 Interactive Prompt Chips */}
          <div className="mt-4 flex flex-wrap items-center justify-center gap-2">
            {QUICK_PROMPTS.map((item) => {
              const Icon = item.icon;
              return (
                <button
                  key={item.label}
                  type="button"
                  onClick={() => requestNewConversation(item.text, target)}
                  className="hero-chip-dark inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-[12px] font-medium"
                >
                  <Icon className="h-3.5 w-3.5 text-accent-brand" strokeWidth={1.9} />
                  {item.label}
                </button>
              );
            })}
          </div>

          {/* Interactive Glass Space Cards (Compact, tactile, ZERO chat clutter!) */}
          <div className="mt-8 grid w-full grid-cols-3 gap-4 items-stretch text-left">
            <Link
              to="/sanctuary"
              className="glass-card group h-full rounded-[22px] p-5 flex flex-col justify-between gap-3.5"
            >
              <div className="flex items-center justify-between">
                <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-[#ff7a85]/22 to-[#c084fc]/22 border border-[#e15a56]/20 text-accent-brand">
                  <Sparkles className="h-4 w-4" />
                </div>
                <ArrowRight className="h-4 w-4 text-[var(--text-muted)] transition-transform group-hover:translate-x-0.5 group-hover:text-[var(--text-primary)]" />
              </div>
              <div>
                <div className="text-[13.5px] font-semibold text-[var(--text-primary)]">Private Sanctuary</div>
                <div className="mt-0.5 text-[11.5px] leading-snug text-[var(--text-secondary)]">
                  Quiet space with Harmony, journals & check-ins
                </div>
              </div>
            </Link>

            <Link
              to="/bridge"
              className="glass-card group h-full rounded-[22px] p-5 flex flex-col justify-between gap-3.5"
            >
              <div className="flex items-center justify-between">
                <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-[#a78bfa]/22 to-[#f472b6]/22 border border-[#8b5cf6]/20 text-accent-harmony">
                  <GitMerge className="h-4 w-4" />
                </div>
                {invitations.length > 0 ? (
                  <span className="rounded-full bg-[#e15a56] px-2 py-0.5 text-[10px] font-bold text-white">
                    {invitations.length} new
                  </span>
                ) : (
                  <ArrowRight className="h-4 w-4 text-[var(--text-muted)] transition-transform group-hover:translate-x-0.5 group-hover:text-[var(--text-primary)]" />
                )}
              </div>
              <div>
                <div className="text-[13.5px] font-semibold text-[var(--text-primary)]">Shared Mediation</div>
                <div className="mt-0.5 text-[11.5px] leading-snug text-[var(--text-secondary)]">
                  Neutral rooms where both people feel heard
                </div>
              </div>
            </Link>

            <Link
              to="/messages"
              className="glass-card group h-full rounded-[22px] p-5 flex flex-col justify-between gap-3.5"
            >
              <div className="flex items-center justify-between">
                <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-[#f472b6]/22 to-[#ff9b7b]/22 border border-[#ec4899]/20 text-accent-rose">
                  <MessageCircle className="h-4 w-4" />
                </div>
                <ArrowRight className="h-4 w-4 text-[var(--text-muted)] transition-transform group-hover:translate-x-0.5 group-hover:text-[var(--text-primary)]" />
              </div>
              <div>
                <div className="text-[13.5px] font-semibold text-[var(--text-primary)]">Direct Messages</div>
                <div className="mt-0.5 text-[11.5px] leading-snug text-[var(--text-secondary)]">
                  Real-time chats with optional AI support
                </div>
              </div>
            </Link>
          </div>

          {/* Join with invite code pill */}
          <div className="mt-4 flex items-center gap-3">
            <button
              type="button"
              onClick={() => setJoinOpen((v) => !v)}
              className="hero-chip-dark inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-[12px] font-medium"
            >
              <KeyRound className="h-3.5 w-3.5 text-accent-harmony" /> Join a room with invite code
            </button>
          </div>

          {joinOpen && (
            <form
              onSubmit={handleJoinByCode}
              className="mt-3 flex w-full max-w-sm items-center gap-2 rounded-full glass-modal px-3.5 py-1.5"
            >
              <input
                value={joinCode}
                onChange={(e) => setJoinCode(e.target.value)}
                placeholder="Paste invite link or code..."
                className="flex-1 bg-transparent text-xs text-[var(--text-primary)] outline-none"
              />
              <button
                type="submit"
                disabled={joining || !joinCode.trim()}
                className="harmony-cta-gradient rounded-full px-3.5 py-1 text-[11px] font-semibold disabled:opacity-50"
              >
                {joining ? "..." : "Join"}
              </button>
            </form>
          )}
        </div>
      </div>

      {/* ==================================================================== */}
      {/* MOBILE SCREEN 1 — Exact 3-Screen Reference Layout (Desktop Palette!) */}
      {/* ==================================================================== */}
      <div className="relative flex md:hidden h-full w-full flex-col justify-between scroll-y-touch safe-top mobile-home-aurora">
        {/* Soft Animated Faded Round Ball (pure transform/opacity GPU animation, dead-centered!) */}
        <div
          aria-hidden="true"
          className="harmony-orb-faded pointer-events-none absolute top-[17%] inset-x-0 mx-auto h-[230px] w-[230px] rounded-full"
        />

        {/* Top Greeting Bar + Circular Glass Action Buttons */}
        <div className="relative z-10 flex shrink-0 items-center justify-between px-5 pt-1">
          <div className="flex items-center gap-2.5 min-w-0">
            <KonectLogo size="md" roundedFull />
            <div className="min-w-0 leading-tight">
              <div className="truncate text-[13px] font-semibold text-[#111118] dark:text-white">
                {firstName},
              </div>
              <div className="text-[12px] font-medium text-[#2c2536]/85 dark:text-white/85">
                Welcome back
              </div>
            </div>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              onClick={() => setMobileNotifOpen(true)}
              className="relative flex h-9 w-9 items-center justify-center rounded-full glass-pill backdrop-blur-md text-[var(--text-primary)]"
              title="Notifications"
            >
              <Bell className="h-4 w-4" />
              {unreadNotifs > 0 && (
                <span className="absolute top-1.5 right-1.5 h-2 w-2 rounded-full bg-[#e11d48]" />
              )}
            </button>
            <button
              type="button"
              onClick={() => setMobileMenuOpen(true)}
              className="flex h-9 w-9 items-center justify-center rounded-full glass-pill backdrop-blur-md text-[var(--text-primary)]"
              title="Menu"
            >
              <Menu className="h-4 w-4" />
            </button>
          </div>
        </div>

        {/* Middle Hero Headline + Swipeable Glass Action Cards */}
        <div className="relative z-10 mt-auto flex flex-col gap-5 pb-4">
          <div className="px-5">
            {invitations.length > 0 && (
              <button
                type="button"
                onClick={() => navigate("/bridge")}
                className="mb-3 inline-flex items-center gap-1.5 rounded-full glass-pill px-3 py-1 text-[11px] font-semibold text-[var(--text-primary)]"
              >
                <span className="h-2 w-2 rounded-full bg-[#e15a56]" />
                {invitations.length} pending invite{invitations.length > 1 ? "s" : ""}
              </button>
            )}
            <h1 className="text-[36px] font-semibold leading-[1.06] tracking-[-0.03em] text-[var(--text-primary)]">
              What&apos;s on your
              <br />
              mind today?
            </h1>
          </div>

          {/* Horizontal Swipeable Glassmorphism Cards (Exact Screen 1 Composition!) */}
          <div className="flex gap-3 scroll-x-touch snap-x snap-mandatory no-scrollbar px-5 pb-1">
            {QUICK_PROMPTS.map((item) => {
              const Icon = item.icon;
              return (
                <button
                  key={item.label}
                  type="button"
                  onClick={() => requestNewConversation(item.text, "private")}
                  className="glass-card snap-start shrink-0 w-[132px] h-[116px] rounded-[20px] p-3.5 text-left flex flex-col justify-between"
                >
                  <div className="flex h-7 w-7 items-center justify-center rounded-full bg-gradient-to-br from-[#ff7a85]/22 to-[#c084fc]/24 text-accent-brand">
                    <Icon className="h-3.5 w-3.5" />
                  </div>
                  <div className="text-[12.5px] font-semibold leading-[1.28] text-[var(--text-primary)] line-clamp-2">
                    {item.cardTitle}
                  </div>
                </button>
              );
            })}
            <button
              type="button"
              onClick={() => navigate("/bridge")}
              className="glass-card snap-start shrink-0 w-[132px] h-[116px] rounded-[20px] p-3.5 text-left flex flex-col justify-between"
            >
              <div className="flex h-7 w-7 items-center justify-center rounded-full bg-gradient-to-br from-[#a78bfa]/24 to-[#f472b6]/22 text-accent-harmony">
                <GitMerge className="h-3.5 w-3.5" />
              </div>
              <div className="text-[12.5px] font-semibold leading-[1.28] text-[var(--text-primary)]">
                Start a shared room
              </div>
            </button>
          </div>
        </div>

        {/* Bottom Docked Glass Composer Tray (Exact Screen 1 Bottom Tray!) */}
        <form
          onSubmit={handleSubmit}
          className="relative z-10 mx-2.5 mb-2.5 shrink-0 rounded-[28px] glass-surface-strong p-4 flex flex-col justify-between min-h-[156px] safe-bottom"
        >
          <textarea
            rows={2}
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            placeholder="Ask Harmony a question or share what's on your mind..."
            className="w-full resize-none bg-transparent text-[15px] leading-snug text-[var(--text-primary)] placeholder:text-[var(--text-muted)] outline-none"
          />

          <div className="mt-4 flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => navigate("/sanctuary")}
                className="flex h-9 w-9 items-center justify-center rounded-full glass-pill text-[var(--text-secondary)]"
                title="Open Sanctuary"
              >
                <Paperclip className="h-4 w-4" />
              </button>
              <button
                type="button"
                onClick={() => setTarget((t) => (t === "private" ? "shared" : "private"))}
                className="inline-flex h-9 items-center gap-1.5 rounded-full glass-pill px-3.5 text-[12px] font-semibold text-[var(--text-primary)]"
              >
                <Sparkles className="h-3.5 w-3.5 text-accent-brand" />
                {target === "private" ? "Private" : "Shared"}
              </button>
            </div>

            {prompt.trim() ? (
              <button
                type="submit"
                disabled={submitting}
                className="harmony-cta-gradient flex h-11 w-11 shrink-0 items-center justify-center rounded-full disabled:opacity-50"
                title="Send"
              >
                <ArrowUp className="h-5 w-5" strokeWidth={2.4} />
              </button>
            ) : (
              <button
                type="button"
                onClick={() => requestNewConversation(undefined, "private", true)}
                className="harmony-cta-gradient flex h-11 w-11 shrink-0 items-center justify-center rounded-full"
                title="Start named voice conversation"
              >
                <Mic className="h-5 w-5" />
              </button>
            )}
          </div>
        </form>
      </div>

      {/* Mobile Navigation Slide-Over Drawer (Glassmorphism) */}
      {mobileMenuOpen && (
        <div
          className="fixed inset-0 z-50 flex justify-end bg-black/45 backdrop-blur-sm md:hidden"
          onClick={() => setMobileMenuOpen(false)}
        >
          <aside
            onClick={(e) => e.stopPropagation()}
            className="h-full w-72 max-w-[82vw] scroll-y-touch glass-modal px-5 pt-[max(1.25rem,env(safe-area-inset-top))] pb-[max(1.25rem,env(safe-area-inset-bottom))] flex flex-col justify-between gap-6"
          >
            <div className="space-y-5">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <KonectLogo size="sm" />
                  <span className="text-[15px] font-bold">Konect.US</span>
                </div>
                <button
                  type="button"
                  onClick={() => setMobileMenuOpen(false)}
                  className="rounded-full p-1.5 glass-pill"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>

              <div className="space-y-1">
                {[
                  { to: "/", label: "Home", icon: Home },
                  { to: "/sanctuary", label: "Private Sanctuary", icon: Sparkles },
                  { to: "/bridge", label: "Shared Mediation", icon: GitMerge },
                  { to: "/messages", label: "Direct Messages", icon: MessageCircle },
                  { to: "/personality", label: "Personality", icon: HeartHandshake },
                  { to: "/safety", label: "Safety & Support", icon: ShieldAlert },
                  { to: "/settings", label: "Settings", icon: Settings },
                ].map((item) => {
                  const Icon = item.icon;
                  return (
                    <Link
                      key={item.to}
                      to={item.to}
                      onClick={() => setMobileMenuOpen(false)}
                      className="flex items-center gap-3 rounded-xl px-3 py-2.5 text-[13.5px] font-medium text-[var(--text-primary)] hover:bg-black/5 dark:hover:bg-white/10 transition"
                    >
                      <Icon className="h-4 w-4 text-accent-brand" />
                      {item.label}
                    </Link>
                  );
                })}
              </div>
            </div>

            <div className="space-y-2 border-t border-[var(--border-subtle)] pt-4">
              <button
                type="button"
                onClick={toggleTheme}
                className="flex w-full items-center justify-between rounded-xl px-3 py-2.5 text-[13px] font-medium glass-pill"
              >
                <span className="flex items-center gap-2">
                  {theme === "dark" ? <Sun className="h-4 w-4 text-amber-400" /> : <Moon className="h-4 w-4" />}
                  {theme === "dark" ? "Light mode" : "Dark mode"}
                </span>
              </button>
              <button
                type="button"
                onClick={logout}
                className="flex w-full items-center gap-2.5 rounded-xl px-3 py-2 text-[13px] font-medium text-accent-rose"
              >
                <LogOut className="h-4 w-4" /> Log out
              </button>
            </div>
          </aside>
        </div>
      )}

      {/* Mobile Notifications Sheet (Glassmorphism) */}
      {mobileNotifOpen && (
        <div
          className="fixed inset-0 z-50 flex items-end bg-black/45 backdrop-blur-sm md:hidden"
          onClick={() => setMobileNotifOpen(false)}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="w-full max-h-[70dvh] scroll-y-touch rounded-t-[28px] glass-modal p-5 space-y-3 safe-bottom"
          >
            <div className="flex items-center justify-between">
              <span className="text-sm font-bold text-[var(--text-primary)]">Notifications</span>
              <button
                type="button"
                onClick={() => setMobileNotifOpen(false)}
                className="rounded-full p-1.5 glass-pill"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            {notifications.length === 0 ? (
              <p className="py-6 text-center text-xs text-[var(--text-muted)]">All caught up</p>
            ) : (
              notifications.slice(0, 10).map((n) => (
                <button
                  key={n.id}
                  type="button"
                  onClick={() => {
                    setMobileNotifOpen(false);
                    if (n.link_url) navigate(n.link_url);
                  }}
                  className="w-full rounded-2xl glass-subtle p-3 text-left text-xs"
                >
                  <div className="font-semibold text-[var(--text-primary)]">{n.title}</div>
                  <div className="mt-0.5 text-[11px] text-[var(--text-secondary)]">{n.body}</div>
                </button>
              ))
            )}
          </div>
        </div>
      )}

      {/* Name New Private / Voice Conversation Modal (Desktop & Mobile) */}
      {nameModalOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 backdrop-blur-sm"
          onClick={() => setNameModalOpen(false)}
        >
          <form
            onClick={(e) => e.stopPropagation()}
            onSubmit={confirmCreateNamedSession}
            className="w-full max-w-sm max-h-[calc(100dvh-2rem)] scroll-y-touch rounded-3xl glass-modal p-6 space-y-4"
          >
            <div className="flex items-center justify-between">
              <h2 className="text-base font-bold text-[var(--text-primary)] flex items-center gap-2">
                {pendingVoiceLaunch ? (
                  <Mic className="h-4 w-4 text-accent-brand" />
                ) : (
                  <Sparkles className="h-4 w-4 text-accent-brand" />
                )}
                {pendingVoiceLaunch ? "Name your voice chat" : "Name this conversation"}
              </h2>
              <button
                type="button"
                onClick={() => setNameModalOpen(false)}
                className="rounded-full p-1 glass-pill"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <p className="text-xs leading-relaxed text-[var(--text-secondary)]">
              {pendingVoiceLaunch
                ? "Harmony will open the voice panel right away while saving your conversation privately in history."
                : "Give this private conversation a name so you can revisit it anytime."}
            </p>
            <input
              autoFocus
              required
              maxLength={200}
              value={chatName}
              onChange={(e) => setChatName(e.target.value)}
              placeholder={pendingVoiceLaunch ? "e.g., Evening wind-down" : "e.g., Talking through Tuesday"}
              className="w-full rounded-2xl glass-subtle px-4 py-2.5 text-sm outline-none"
            />
            <div className="flex justify-end gap-2 pt-1">
              <button
                type="button"
                onClick={() => setNameModalOpen(false)}
                className="rounded-full glass-pill px-4 py-2 text-xs font-semibold"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={submitting || !chatName.trim()}
                className="harmony-cta-gradient rounded-full px-5 py-2 text-xs font-semibold disabled:opacity-45"
              >
                {submitting ? "Starting..." : pendingVoiceLaunch ? "Start Voice Chat" : "Start Chat"}
              </button>
            </div>
          </form>
        </div>
      )}
    </AppShell>
  );
};
