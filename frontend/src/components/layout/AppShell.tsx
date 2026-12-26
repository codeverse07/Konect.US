import React, { useEffect, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import {
  Activity,
  Bell,
  GitMerge,
  Home,
  LogOut,
  MessageCircle,
  Moon,
  PanelRightClose,
  PanelRightOpen,
  Settings,
  ShieldAlert,
  Sparkles,
  Sun,
  Volume2,
  VolumeX,
  X,
} from "lucide-react";
import { KonectLogo } from "../common/KonectLogo";
import { useAuth } from "../../context/AuthContext";
import { useTheme } from "../../context/ThemeContext";
import { useToast } from "../../context/ToastContext";
import { useWS } from "../../context/WebSocketContext";
import { isSoundEnabled, playNotificationSound, setSoundEnabled } from "../../lib/soundEffects";
import { api } from "../../lib/api";
import { AppNotification, BridgeInvitation } from "../../lib/types";

interface AppShellProps {
  children: React.ReactNode;
  rightPanel?: React.ReactNode;
  rightPanelTitle?: string;
  mobileFullScreenChat?: boolean;
  /** When true, children own the full light coral/lavender ambient stage with no boxed outer card */
  transparentStage?: boolean;
  /** Hide mobile top chrome for pure mobile 3-screen hero/chat interfaces */
  hideMobileHeader?: boolean;
  /** Disable default inner vertical scroll (used by split chat/hero pages that manage their own scroll) */
  noScroll?: boolean;
}

export const AppShell: React.FC<AppShellProps> = ({
  children,
  rightPanel,
  rightPanelTitle = "Details",
  mobileFullScreenChat = false,
  transparentStage = false,
  hideMobileHeader = false,
  noScroll = false,
}) => {
  const { user, logout } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const { showToast } = useToast();
  const { connected, subscribe } = useWS();
  const location = useLocation();
  const navigate = useNavigate();

  const [soundOn, setSoundOn] = useState<boolean>(() => isSoundEnabled());
  const toggleSound = () => {
    const next = !soundOn;
    setSoundOn(next);
    setSoundEnabled(next);
    if (next) {
      playNotificationSound("invite", true);
      showToast("Notification sounds enabled");
    } else {
      showToast("Notification sounds muted", "info");
    }
  };

  const [rightOpen, setRightOpen] = useState(false);
  const [mobileRightOpen, setMobileRightOpen] = useState(false);
  const [notifOpen, setNotifOpen] = useState(false);
  const [notifications, setNotifications] = useState<AppNotification[]>([]);
  const [pendingInvites, setPendingInvites] = useState(0);

  const loadBadges = async () => {
    try {
      if (user?.is_admin) {
        const notifs = await api.get<AppNotification[]>("/api/notifications");
        setNotifications(notifs);
        setPendingInvites(0);
        return;
      }
      const [notifs, invs] = await Promise.all([
        api.get<AppNotification[]>("/api/notifications"),
        api.get<BridgeInvitation[]>("/api/bridge/invitations"),
      ]);
      setNotifications(notifs);
      setPendingInvites(invs.filter((i) => i.status === "pending" && i.invitee_id === user?.id).length);
    } catch {
      // ignore transient errors
    }
  };

  useEffect(() => {
    if (!user) return;
    loadBadges();
    const unsub = subscribe((ev) => {
      if (ev.type === "notification" || ev.type === "bridge_update" || ev.type === "ws_reconnected") {
        loadBadges();
      }
    });
    return unsub;
  }, [user?.id]);

  const unreadNotifs = notifications.filter((n) => !n.is_read).length;

  const markAllRead = async () => {
    try {
      await api.post("/api/notifications/read-all");
      setNotifications((prev) => prev.map((n) => ({ ...n, is_read: true })));
    } catch (err: any) {
      showToast(err.message || "Could not mark notifications read.", "error");
    }
  };

  const primaryNav = user?.is_admin
    ? [
        { to: "/admin", label: "Admin", icon: ShieldAlert },
        { to: "/harmony", label: "Harmony", icon: Activity },
      ]
    : [
        { to: "/", label: "Home", icon: Home },
        { to: "/sanctuary", label: "Private", icon: Sparkles },
        { to: "/bridge", label: "Shared", icon: GitMerge, badge: pendingInvites },
        { to: "/messages", label: "Direct", icon: MessageCircle },
      ];

  const secondaryNav = user?.is_admin
    ? []
    : [
        { to: "/safety", label: "Safety", icon: ShieldAlert },
        { to: "/settings", label: "Settings", icon: Settings },
      ];

  const isActive = (to: string) => (to === "/" ? location.pathname === "/" : location.pathname.startsWith(to));

  return (
    <div className="konect-ambient-bg flex h-[100dvh] w-full overflow-hidden text-[var(--text-primary)] md:p-3 md:gap-3">
      {/* Concise Vertically-Centered Left Sidebar (Desktop & Tablet) */}
      <aside className="relative z-20 hidden w-[200px] shrink-0 flex-col md:flex self-center max-h-[calc(100dvh-24px)] overflow-y-auto no-scrollbar rounded-[24px] glass-panel px-2.5 py-3 gap-3">
        <div className="space-y-3">
          <div className="flex items-center justify-between px-1.5 pt-0.5">
            <Link to="/" className="flex items-center gap-2 min-w-0">
              <KonectLogo size="sm" />
              <div className="min-w-0">
                <div className="text-[13px] font-bold tracking-tight leading-none">Konect.US</div>
                <div className="mt-1 flex items-center gap-1 text-[10px] text-[var(--text-muted)]">
                  <span className={`h-1.5 w-1.5 rounded-full ${connected ? "bg-emerald-500" : "bg-amber-400"}`} />
                  {connected ? "Connected" : "Syncing"}
                </div>
              </div>
            </Link>
            <div className="flex items-center gap-0.5">
              <button
                onClick={toggleSound}
                className="rounded-lg p-1.5 text-[var(--text-muted)] hover:bg-black/5 dark:hover:bg-white/10 hover:text-[var(--text-primary)] transition"
                title={soundOn ? "Mute sounds" : "Enable sounds"}
              >
                {soundOn ? <Volume2 className="h-3.5 w-3.5" /> : <VolumeX className="h-3.5 w-3.5" />}
              </button>
              <button
                onClick={toggleTheme}
                className="rounded-lg p-1.5 text-[var(--text-muted)] hover:bg-black/5 dark:hover:bg-white/10 hover:text-[var(--text-primary)] transition"
                title="Switch light / dark theme"
              >
                {theme === "dark" ? <Sun className="h-3.5 w-3.5" /> : <Moon className="h-3.5 w-3.5" />}
              </button>
            </div>
          </div>

          <nav className="space-y-0.5">
            {primaryNav.map((item) => {
              const Icon = item.icon;
              const active = isActive(item.to);
              return (
                <Link
                  key={item.to}
                  to={item.to}
                  className={`flex items-center justify-between rounded-xl px-2.5 py-2 text-[12.5px] font-medium transition ${
                    active
                      ? "bg-[#141418] text-white shadow-sm dark:bg-white dark:text-[#141418]"
                      : "text-[var(--text-secondary)] hover:bg-black/[0.04] dark:hover:bg-white/10 hover:text-[var(--text-primary)]"
                  }`}
                >
                  <span className="flex items-center gap-2.5">
                    <Icon className="h-4 w-4" strokeWidth={active ? 2.2 : 1.8} />
                    {item.label}
                  </span>
                  {item.badge ? (
                    <span
                      className={`rounded-full px-1.5 py-0.5 text-[10px] font-bold ${
                        active ? "bg-white text-[#141418]" : "bg-[#e15a56] text-white"
                      }`}
                    >
                      {item.badge}
                    </span>
                  ) : null}
                </Link>
              );
            })}
          </nav>

          <div className="border-t border-[var(--border-subtle)] pt-3 space-y-0.5">
            {secondaryNav.map((item) => {
              const Icon = item.icon;
              const active = isActive(item.to);
              return (
                <Link
                  key={item.to}
                  to={item.to}
                  className={`flex items-center gap-2.5 rounded-xl px-2.5 py-1.5 text-[12px] font-medium transition ${
                    active
                      ? "bg-black/[0.06] dark:bg-white/10 text-[var(--text-primary)] font-semibold"
                      : "text-[var(--text-secondary)] hover:bg-black/[0.04] dark:hover:bg-white/10 hover:text-[var(--text-primary)]"
                  }`}
                >
                  <Icon className="h-3.5 w-3.5" strokeWidth={1.8} />
                  {item.label}
                </Link>
              );
            })}

            <div className="relative">
              <button
                type="button"
                title="Alerts"
                onClick={() => setNotifOpen((v) => !v)}
                className={`flex w-full items-center justify-between rounded-xl px-2.5 py-1.5 text-[12px] font-medium transition ${
                  notifOpen
                    ? "bg-black/[0.08] dark:bg-white/15 text-[var(--text-primary)] font-semibold"
                    : "text-[var(--text-secondary)] hover:bg-black/[0.04] dark:hover:bg-white/10 hover:text-[var(--text-primary)]"
                }`}
              >
                <span className="flex items-center gap-2.5">
                  <Bell className="h-3.5 w-3.5" strokeWidth={1.8} /> Alerts
                </span>
                {unreadNotifs > 0 && (
                  <span className="rounded-full bg-[#e15a56] px-1.5 py-0.5 text-[10px] font-bold text-white">
                    {unreadNotifs}
                  </span>
                )}
              </button>
            </div>
          </div>
        </div>

        {/* User Footer */}
        {user && (
          <div className="space-y-1.5 border-t border-[var(--border-subtle)] pt-3">
            <div className="flex items-center gap-2 rounded-xl px-1.5 py-1">
              <div
                className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-[10px] font-bold text-white"
                style={{ backgroundColor: user.profile.avatar_color || "#e15a56" }}
              >
                {user.profile.display_name.slice(0, 2).toUpperCase()}
              </div>
              <div className="min-w-0">
                <div className="truncate text-[12px] font-semibold leading-tight">{user.profile.display_name}</div>
                <div className="truncate text-[10px] text-[var(--text-muted)]">@{user.username}</div>
              </div>
            </div>
            <button
              onClick={logout}
              className="flex w-full items-center gap-2.5 rounded-xl px-2.5 py-1.5 text-[12px] font-medium text-[var(--text-secondary)] hover:bg-rose-500/10 hover:text-accent-rose transition"
            >
              <LogOut className="h-3.5 w-3.5" /> Log out
            </button>
          </div>
        )}
      </aside>

      {/* Main Content Stage */}
      <div className="relative z-10 flex flex-1 flex-col min-w-0 min-h-0 overflow-hidden">
        {/* Minimal iOS-style Mobile Top Bar */}
        {!mobileFullScreenChat && !hideMobileHeader && (
          <header className="safe-top-header flex min-h-[3rem] shrink-0 items-center justify-between border-b border-[var(--border-subtle)] bg-white/65 dark:bg-[#14121a]/75 backdrop-blur-md px-4 py-1.5 md:hidden">
            <Link to="/" className="flex items-center gap-2">
              <KonectLogo size="sm" />
              <span className="text-[14px] font-semibold tracking-tight">Konect.US</span>
            </Link>

            <div className="flex items-center gap-1.5">
              <button
                onClick={toggleTheme}
                className="rounded-full bg-black/[0.05] dark:bg-white/10 p-1.5 text-[var(--text-secondary)]"
                title="Theme"
              >
                {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
              </button>
              {rightPanel && (
                <button
                  onClick={() => setMobileRightOpen(true)}
                  className="inline-flex items-center gap-1 rounded-full bg-black/[0.05] dark:bg-white/10 px-2.5 py-1 text-[11px] font-semibold"
                >
                  <PanelRightOpen className="h-3.5 w-3.5" /> {rightPanelTitle}
                </button>
              )}
            </div>
          </header>
        )}

        <div className="flex flex-1 min-h-0 gap-3 overflow-hidden">
          <main
            className={`relative flex-1 min-w-0 min-h-0 flex flex-col overflow-hidden ${
              transparentStage ? "" : "md:rounded-[22px] md:glass-panel"
            } ${mobileFullScreenChat || hideMobileHeader ? "" : "pb-[calc(64px+env(safe-area-inset-bottom))] md:pb-0"}`}
          >
            {rightPanel && (
              <div className="hidden md:flex absolute top-3.5 right-4 z-20">
                <button
                  onClick={() => {
                    if (window.innerWidth >= 1280) setRightOpen((v) => !v);
                    else setMobileRightOpen(true);
                  }}
                  className="inline-flex items-center gap-1.5 rounded-full glass-pill px-3 py-1.5 text-[11.5px] font-semibold text-[var(--text-primary)] transition"
                >
                  {rightOpen ? <PanelRightClose className="h-3.5 w-3.5" /> : <PanelRightOpen className="h-3.5 w-3.5" />}
                  {rightPanelTitle}
                </button>
              </div>
            )}
            <div className={`flex-1 min-h-0 flex flex-col ${noScroll ? "overflow-hidden" : "scroll-y-touch"}`}>
              {children}
            </div>
          </main>

          {rightPanel && rightOpen && (
            <aside className="hidden w-76 xl:w-80 shrink-0 scroll-y-touch rounded-[22px] glass-panel p-4 xl:block">
              {rightPanel}
            </aside>
          )}
        </div>
      </div>

      {/* Fixed Alerts Popup (outside sidebar so overflow-y-auto NEVER clips it!) */}
      {notifOpen && (
        <div
          className="fixed inset-0 z-50 bg-black/20 backdrop-blur-[1px]"
          onClick={() => setNotifOpen(false)}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="fixed left-4 right-4 bottom-20 md:left-[224px] md:right-auto md:bottom-auto md:top-1/2 md:-translate-y-1/2 z-50 md:w-80 max-h-[70vh] rounded-3xl glass-modal p-4 flex flex-col gap-2.5"
          >
            <div className="flex items-center justify-between border-b border-[var(--border-subtle)] pb-2.5">
              <span className="text-xs font-bold uppercase tracking-wider text-[var(--text-primary)]">
                Notifications {unreadNotifs > 0 ? `(${unreadNotifs})` : ""}
              </span>
              <div className="flex items-center gap-2">
                {unreadNotifs > 0 && (
                  <button
                    type="button"
                    onClick={markAllRead}
                    className="text-[11px] font-semibold text-accent-brand hover:underline"
                  >
                    Mark all read
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => setNotifOpen(false)}
                  className="rounded-full p-1 glass-pill"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>

            <div className="flex-1 scroll-y-touch space-y-2 pr-0.5">
              {notifications.length === 0 ? (
                <p className="py-8 text-center text-xs text-[var(--text-muted)]">All caught up</p>
              ) : (
                notifications.slice(0, 15).map((n) => (
                  <button
                    key={n.id}
                    type="button"
                    onClick={() => {
                      setNotifOpen(false);
                      if (n.link_url) navigate(n.link_url);
                    }}
                    className={`w-full rounded-2xl p-3 text-left text-xs transition ${
                      n.is_read
                        ? "glass-subtle opacity-75 hover:opacity-100"
                        : "glass-card border-[#e15a56]/35"
                    }`}
                  >
                    <div className="font-semibold text-[var(--text-primary)]">{n.title}</div>
                    <div className="mt-0.5 line-clamp-2 text-[11px] text-[var(--text-secondary)]">{n.body}</div>
                  </button>
                ))
              )}
            </div>
          </div>
        </div>
      )}

      {/* Tablet / Mobile Right Drawer */}
      {rightPanel && mobileRightOpen && (
        <div
          className="fixed inset-0 z-50 flex justify-end bg-black/45 backdrop-blur-sm xl:hidden"
          onClick={() => setMobileRightOpen(false)}
        >
          <aside
            onClick={(e) => e.stopPropagation()}
            className="h-full w-80 max-w-[90vw] scroll-y-touch safe-top safe-bottom glass-modal p-4"
          >
            <div className="mb-3 flex items-center justify-between">
              <span className="text-sm font-semibold">{rightPanelTitle}</span>
              <button onClick={() => setMobileRightOpen(false)} className="rounded-lg p-1 hover:bg-black/5">
                <X className="h-4 w-4" />
              </button>
            </div>
            {rightPanel}
          </aside>
        </div>
      )}

      {/* Pure iOS-style Translucent Bottom Tab Bar (Mobile only) */}
      {!mobileFullScreenChat && !hideMobileHeader && (
        <nav className="fixed bottom-0 left-0 right-0 z-30 flex items-center justify-around border-t border-[var(--border-subtle)] bg-white/78 dark:bg-[#14101d]/82 backdrop-blur-xl px-1.5 sm:px-2 pt-1.5 safe-bottom md:hidden">
          {primaryNav.map((item) => {
            const Icon = item.icon;
            const active = isActive(item.to);
            return (
              <Link
                key={item.to}
                to={item.to}
                className={`relative flex flex-col items-center gap-0.5 rounded-xl px-2 sm:px-3 py-1 text-[10px] font-medium transition ${
                  active ? "text-[#141418] dark:text-white font-semibold" : "text-[#71717a] dark:text-[#a1a1aa]"
                }`}
              >
                <Icon className="h-[21px] w-[21px]" strokeWidth={active ? 2.2 : 1.7} />
                <span>{item.label}</span>
                {item.badge ? (
                  <span className="absolute top-0 right-1 flex h-4 min-w-[16px] items-center justify-center rounded-full bg-[#e15a56] px-1 text-[9px] font-bold text-white">
                    {item.badge}
                  </span>
                ) : null}
              </Link>
            );
          })}
          <Link
            to="/settings"
            className={`flex flex-col items-center gap-0.5 rounded-xl px-2 sm:px-3 py-1 text-[10px] font-medium ${
              isActive("/settings") ? "text-[#141418] dark:text-white font-semibold" : "text-[#71717a] dark:text-[#a1a1aa]"
            }`}
          >
            <Settings className="h-[21px] w-[21px]" strokeWidth={isActive("/settings") ? 2.2 : 1.7} />
            <span>Settings</span>
          </Link>
        </nav>
      )}
    </div>
  );
};
