import React, { useEffect, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import {
  Activity,
  Bell,
  GitMerge,
  HeartHandshake,
  LogOut,
  MessageCircle,
  MessageSquare,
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
import { AnimatePresence, motion } from "framer-motion";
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
  /** When true, children render their own floating glass cards (e.g. 2-pane Chats / Shared / Direct) */
  transparentStage?: boolean;
}

export const AppShell: React.FC<AppShellProps> = ({
  children,
  rightPanel,
  rightPanelTitle = "Details",
  mobileFullScreenChat = false,
  transparentStage = false,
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

  const [rightOpen, setRightOpen] = useState(true);
  const [mobileRightOpen, setMobileRightOpen] = useState(false);
  const [notifOpen, setNotifOpen] = useState(false);
  const [notifications, setNotifications] = useState<AppNotification[]>([]);
  const [pendingInvites, setPendingInvites] = useState(0);

  const loadBadges = async () => {
    try {
      const [notifs, invs] = await Promise.all([
        api.get<AppNotification[]>("/api/notifications"),
        api.get<BridgeInvitation[]>("/api/bridge/invitations"),
      ]);
      setNotifications(notifs);
      setPendingInvites(invs.filter((i) => i.status === "pending" && i.invitee_id === user?.id).length);
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    if (!user) return;
    loadBadges();
    const unsub = subscribe((ev) => {
      if (
        ev.type === "notification" ||
        ev.type === "bridge_update" ||
        ev.type === "room_created" ||
        ev.type === "ws_reconnected"
      ) {
        loadBadges();
      }
    });
    return unsub;
  }, [user?.id]);

  const unreadNotifs = notifications.filter((n) => !n.is_read).length;

  const markAllRead = async () => {
    await api.post("/api/notifications/read-all");
    setNotifications((prev) => prev.map((n) => ({ ...n, is_read: true })));
  };

  const primaryNav = [
    { to: "/", label: "Chats", icon: MessageSquare },
    { to: "/bridge", label: "Shared", icon: GitMerge, badge: pendingInvites },
    { to: "/sanctuary", label: "Private", icon: Sparkles },
    { to: "/messages", label: "Direct", icon: MessageCircle },
  ];

  const secondaryNav = [
    ...(user?.is_admin ? [{ to: "/admin", label: "Admin", icon: Activity }] : []),
    { to: "/safety", label: "Safety", icon: ShieldAlert },
    { to: "/settings", label: "Settings", icon: Settings },
  ];

  const isActive = (to: string) => (to === "/" ? location.pathname === "/" : location.pathname.startsWith(to));

  return (
    <div className="konect-ambient-bg flex h-[100dvh] w-full overflow-hidden text-[var(--text-primary)] md:p-3.5 lg:p-5 md:gap-4">
      {/* Floating Detached Left Nav Capsule (Desktop & Tablet) */}
      <aside className="relative z-20 hidden w-48 lg:w-52 shrink-0 flex-col justify-between self-center md:flex max-h-[92dvh] rounded-[28px] glass-panel p-3">
        <div className="space-y-4">
          {/* Brand Pill */}
          <div className="flex items-center justify-between px-1.5 pt-1">
            <Link to="/" className="flex items-center gap-2">
              <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-gradient-to-br from-orange-500 to-brand-700 text-white shadow-md shadow-orange-600/30">
                <HeartHandshake className="h-4 w-4" />
              </div>
              <div>
                <div className="text-sm font-bold tracking-tight">Konect.US</div>
                <div className="flex items-center gap-1 text-[10px] font-medium text-[var(--text-secondary)]">
                  <span className={`h-1.5 w-1.5 rounded-full ${connected ? "bg-emerald-400" : "bg-amber-400"}`} />
                  {connected ? "Live" : "Syncing"}
                </div>
              </div>
            </Link>
            <div className="flex items-center gap-1">
              <button
                onClick={toggleSound}
                className="rounded-full glass-pill p-1.5 text-[var(--text-secondary)] hover:text-[var(--text-primary)] transition"
                title={soundOn ? "Mute notification sounds" : "Enable notification sounds"}
              >
                {soundOn ? <Volume2 className="h-3.5 w-3.5 text-accent-brand" /> : <VolumeX className="h-3.5 w-3.5" />}
              </button>
              <button
                onClick={toggleTheme}
                className="rounded-full glass-pill p-1.5 text-[var(--text-secondary)] hover:text-[var(--text-primary)] transition"
                title="Switch dark / light theme"
              >
                {theme === "dark" ? <Sun className="h-3.5 w-3.5" /> : <Moon className="h-3.5 w-3.5" />}
              </button>
            </div>
          </div>

          {/* Primary Nav Pills */}
          <nav className="space-y-1">
            {primaryNav.map((item) => {
              const Icon = item.icon;
              const active = isActive(item.to);
              return (
                <Link
                  key={item.to}
                  to={item.to}
                  className={`flex items-center justify-between rounded-2xl px-3 py-2 text-xs font-semibold transition ${
                    active
                      ? "bg-gradient-to-r from-brand-600 to-orange-500 text-white shadow-md shadow-orange-600/30"
                      : "text-[var(--text-secondary)] hover:bg-[var(--bg-elevated)] hover:text-[var(--text-primary)]"
                  }`}
                >
                  <span className="flex items-center gap-2.5">
                    <Icon className="h-4 w-4" />
                    {item.label}
                  </span>
                  {item.badge ? (
                    <span
                      className={`rounded-full px-1.5 py-0.5 text-[10px] font-bold ${
                        active ? "bg-white text-brand-700" : "bg-brand-600 text-white"
                      }`}
                    >
                      {item.badge}
                    </span>
                  ) : null}
                </Link>
              );
            })}
          </nav>

          {/* Secondary Nav */}
          <div className="border-t border-[var(--border-subtle)] pt-2.5 space-y-1">
            {secondaryNav.map((item) => {
              const Icon = item.icon;
              const active = isActive(item.to);
              return (
                <Link
                  key={item.to}
                  to={item.to}
                  className={`flex items-center gap-2.5 rounded-2xl px-3 py-2 text-xs font-semibold transition ${
                    active
                      ? "glass-pill text-accent-brand"
                      : "text-[var(--text-secondary)] hover:bg-[var(--bg-elevated)] hover:text-[var(--text-primary)]"
                  }`}
                >
                  <Icon className="h-4 w-4" />
                  {item.label}
                </Link>
              );
            })}

            {/* Notifications trigger */}
            <div className="relative">
              <button
                onClick={() => setNotifOpen((v) => !v)}
                className="flex w-full items-center justify-between rounded-2xl px-3 py-2 text-xs font-semibold text-[var(--text-secondary)] hover:bg-[var(--bg-elevated)] hover:text-[var(--text-primary)] transition"
              >
                <span className="flex items-center gap-2.5">
                  <Bell className="h-4 w-4" /> Alerts
                </span>
                {unreadNotifs > 0 && (
                  <span className="rounded-full bg-rose-600 px-1.5 py-0.5 text-[10px] font-bold text-white">
                    {unreadNotifs}
                  </span>
                )}
              </button>

              <AnimatePresence>
                {notifOpen && (
                  <motion.div
                    initial={{ opacity: 0, x: -8 }}
                    animate={{ opacity: 1, x: 0 }}
                    exit={{ opacity: 0, x: -8 }}
                    className="absolute bottom-0 left-full ml-3 z-50 w-72 rounded-3xl glass-surface-strong p-3.5 shadow-2xl"
                  >
                    <div className="mb-2 flex items-center justify-between">
                      <span className="text-[11px] font-bold uppercase tracking-wider text-[var(--text-secondary)]">
                        Notifications
                      </span>
                      <button onClick={markAllRead} className="text-[11px] font-semibold text-accent-brand hover:underline">
                        Mark all read
                      </button>
                    </div>
                    <div className="max-h-56 space-y-1.5 overflow-y-auto">
                      {notifications.length === 0 ? (
                        <p className="py-4 text-center text-xs text-[var(--text-secondary)]">All caught up</p>
                      ) : (
                        notifications.slice(0, 8).map((n) => (
                          <button
                            key={n.id}
                            onClick={() => {
                              setNotifOpen(false);
                              if (n.link_url) navigate(n.link_url);
                            }}
                            className={`w-full rounded-2xl p-2.5 text-left text-xs transition hover:bg-[var(--bg-elevated)] ${
                              n.is_read ? "opacity-75" : "bg-orange-500/15 border border-orange-500/25"
                            }`}
                          >
                            <div className="font-semibold text-[var(--text-primary)]">{n.title}</div>
                            <div className="mt-0.5 line-clamp-2 text-[11px] text-[var(--text-secondary)]">{n.body}</div>
                          </button>
                        ))
                      )}
                    </div>
                  </motion.div>
                )}
              </AnimatePresence>
            </div>
          </div>
        </div>

        {/* User + Logout */}
        {user && (
          <div className="mt-4 space-y-2 border-t border-[var(--border-subtle)] pt-3">
            <div className="flex items-center gap-2 rounded-2xl glass-subtle p-2">
              <div
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-[11px] font-bold text-white"
                style={{ backgroundColor: user.profile.avatar_color || "#ea580c" }}
              >
                {user.profile.display_name.slice(0, 2).toUpperCase()}
              </div>
              <div className="min-w-0">
                <div className="truncate text-xs font-bold">{user.profile.display_name}</div>
                <div className="truncate text-[10px] text-[var(--text-secondary)]">@{user.username}</div>
              </div>
            </div>
            <button
              onClick={logout}
              className="flex w-full items-center gap-2.5 rounded-2xl px-3 py-2 text-xs font-semibold text-[var(--text-secondary)] hover:bg-rose-500/15 hover:text-accent-rose transition"
            >
              <LogOut className="h-4 w-4" /> Logout
            </button>
          </div>
        )}
      </aside>

      {/* Main Content Stage */}
      <div className="relative z-10 flex flex-1 flex-col min-w-0 overflow-hidden">
        {/* Mobile Top Bar */}
        <header
          className={`flex h-12 shrink-0 items-center justify-between border-b border-[var(--border-subtle)] glass-panel px-4 md:hidden ${
            mobileFullScreenChat ? "hidden" : "flex"
          }`}
        >
          <Link to="/" className="flex items-center gap-2">
            <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-gradient-to-br from-orange-500 to-brand-700 text-white">
              <HeartHandshake className="h-4 w-4" />
            </div>
            <span className="text-sm font-bold">Konect.US</span>
          </Link>

          <div className="flex items-center gap-2">
            {user?.is_admin && (
              <Link to="/admin" className="rounded-full glass-pill px-2.5 py-1 text-[11px] font-bold text-accent-brand">
                Admin
              </Link>
            )}
            <button onClick={toggleSound} className="rounded-full glass-pill p-1.5 text-[var(--text-secondary)]" title="Sound">
              {soundOn ? <Volume2 className="h-4 w-4 text-accent-brand" /> : <VolumeX className="h-4 w-4" />}
            </button>
            <button onClick={toggleTheme} className="rounded-full glass-pill p-1.5 text-[var(--text-secondary)]">
              {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>
            {rightPanel && (
              <button
                onClick={() => setMobileRightOpen(true)}
                className="inline-flex items-center gap-1 rounded-full glass-pill px-2.5 py-1 text-xs font-semibold"
              >
                <PanelRightOpen className="h-3.5 w-3.5" /> {rightPanelTitle}
              </button>
            )}
          </div>
        </header>

        {/* Desktop Context Drawer Trigger (when rightPanel exists) */}
        {rightPanel && (
          <div className="hidden md:flex pb-2 items-center justify-end">
            <button
              onClick={() => {
                if (window.innerWidth >= 1280) setRightOpen((v) => !v);
                else setMobileRightOpen(true);
              }}
              className="inline-flex items-center gap-1.5 rounded-full glass-pill px-3.5 py-1 text-xs font-semibold text-[var(--text-secondary)] hover:text-[var(--text-primary)] transition"
            >
              {rightOpen ? <PanelRightClose className="h-3.5 w-3.5" /> : <PanelRightOpen className="h-3.5 w-3.5" />}
              {rightPanelTitle}
            </button>
          </div>
        )}

        <div className="flex flex-1 min-h-0 gap-4 overflow-hidden">
          <main
            className={`flex-1 min-w-0 overflow-y-auto ${
              transparentStage ? "" : "md:rounded-[30px] md:glass-panel"
            } ${mobileFullScreenChat ? "pb-0" : "pb-20 md:pb-0"}`}
          >
            {children}
          </main>

          {rightPanel && rightOpen && (
            <aside className="hidden w-80 shrink-0 overflow-y-auto rounded-[28px] glass-panel p-4 xl:block">
              {rightPanel}
            </aside>
          )}
        </div>
      </div>

      {/* Tablet / Mobile Right Context Drawer */}
      <AnimatePresence>
        {rightPanel && mobileRightOpen && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 z-50 flex justify-end bg-black/60 backdrop-blur-sm xl:hidden"
            onClick={() => setMobileRightOpen(false)}
          >
            <motion.aside
              initial={{ x: 320 }}
              animate={{ x: 0 }}
              exit={{ x: 320 }}
              onClick={(e) => e.stopPropagation()}
              className="h-full w-80 max-w-[90vw] overflow-y-auto glass-surface-strong p-4 shadow-2xl"
            >
              <div className="mb-3 flex items-center justify-between">
                <span className="text-sm font-bold">{rightPanelTitle}</span>
                <button onClick={() => setMobileRightOpen(false)} className="rounded-lg p-1 hover:bg-[var(--bg-elevated)]">
                  <X className="h-4 w-4" />
                </button>
              </div>
              {rightPanel}
            </motion.aside>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Mobile Floating Glass Pill Bottom Nav */}
      {!mobileFullScreenChat && (
        <nav className="fixed bottom-2.5 left-3 right-3 z-30 flex items-center justify-around rounded-3xl glass-surface-strong px-2 py-2 md:hidden">
          {primaryNav.map((item) => {
            const Icon = item.icon;
            const active = isActive(item.to);
            return (
              <Link
                key={item.to}
                to={item.to}
                className={`relative flex flex-col items-center gap-0.5 rounded-2xl px-3 py-1 text-[10px] font-semibold transition ${
                  active ? "text-accent-brand" : "text-[var(--text-secondary)]"
                }`}
              >
                <Icon className="h-5 w-5" />
                <span>{item.label}</span>
                {item.badge ? (
                  <span className="absolute -top-0.5 right-1 flex h-4 w-4 items-center justify-center rounded-full bg-brand-600 text-[9px] font-bold text-white">
                    {item.badge}
                  </span>
                ) : null}
              </Link>
            );
          })}
          <Link
            to="/settings"
            className={`flex flex-col items-center gap-0.5 rounded-2xl px-3 py-1 text-[10px] font-semibold ${
              isActive("/settings") ? "text-accent-brand" : "text-[var(--text-secondary)]"
            }`}
          >
            <Settings className="h-5 w-5" />
            <span>Settings</span>
          </Link>
        </nav>
      )}
    </div>
  );
};
