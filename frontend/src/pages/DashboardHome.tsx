import React, { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import {
  Check,
  CheckCheck,
  Edit,
  GitMerge,
  KeyRound,
  MessageCircle,
  Mic,
  Search,
  Sparkles,
  Users,
  X,
} from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { ChatWorkspace } from "../components/chat/ChatWorkspace";
import { useAuth } from "../context/AuthContext";
import { useToast } from "../context/ToastContext";
import { useWS } from "../context/WebSocketContext";
import { useVoiceHarmony } from "../lib/useVoiceHarmony";
import { formatChatTime } from "../lib/dateUtils";
import { api } from "../lib/api";
import { BridgeInvitation, BridgeSession, RoomSummary } from "../lib/types";

export const DashboardHome: React.FC = () => {
  const { user } = useAuth();
  const { showToast } = useToast();
  const { subscribe } = useWS();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const voiceSearch = useVoiceHarmony();

  const initialParamRoom = searchParams.get("room") || "";
  const [invitations, setInvitations] = useState<BridgeInvitation[]>([]);
  const [bridges, setBridges] = useState<BridgeSession[]>([]);
  const [rooms, setRooms] = useState<RoomSummary[]>([]);
  const [selectedRoomId, setSelectedRoomId] = useState<string>(initialParamRoom);
  const [mobileShowChat, setMobileShowChat] = useState<boolean>(!!initialParamRoom);
  const selectedRoomIdRef = useRef<string>(initialParamRoom);
  selectedRoomIdRef.current = selectedRoomId;

  const [filter, setFilter] = useState<"all" | "bridge" | "sanctuary" | "direct">("all");
  const [search, setSearch] = useState("");
  const [joinOpen, setJoinOpen] = useState(false);
  const [joinCode, setJoinCode] = useState("");
  const [joining, setJoining] = useState(false);

  const loadAll = async (preferredRoomId?: string) => {
    try {
      const [invs, brs, rms] = await Promise.all([
        api.get<BridgeInvitation[]>("/api/bridge/invitations"),
        api.get<BridgeSession[]>("/api/bridge/sessions"),
        api.get<RoomSummary[]>("/api/messaging/rooms"),
      ]);
      setInvitations(invs.filter((i) => i.status === "pending" && i.invitee_id === user?.id));
      setBridges(brs);
      setRooms(rms);

      const currentTarget = preferredRoomId || selectedRoomIdRef.current;
      if (currentTarget && rms.some((r) => r.id === currentTarget)) {
        setSelectedRoomId(currentTarget);
      } else if (rms.length > 0) {
        setSelectedRoomId(rms[0].id);
      } else {
        setSelectedRoomId("");
      }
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
    loadAll();

    const unsub = subscribe((ev) => {
      if (
        ev.type === "message" ||
        ev.type === "message_updated" ||
        ev.type === "notification" ||
        ev.type === "bridge_update" ||
        ev.type === "room_created" ||
        ev.type === "session_terminated" ||
        ev.type === "room_ai_updated" ||
        ev.type === "safety_freeze" ||
        ev.type === "ws_reconnected"
      ) {
        loadAll();
      }
    });
    return unsub;
  }, [user?.id]);

  const respondInvite = async (invId: string, action: "accept" | "decline") => {
    const res = await api.post<BridgeSession>(`/api/bridge/invitations/${invId}/respond`, { action });
    if (action === "accept") {
      showToast("Invitation accepted");
      navigate(`/bridge?session=${res.id}`);
    } else {
      showToast("Invitation declined", "info");
      loadAll();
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
      navigate(`/bridge?session=${joined.id}`);
    } catch (err: any) {
      showToast(err.message || "Invalid invite link or code", "error");
    } finally {
      setJoining(false);
    }
  };

  const filteredRooms = rooms.filter((r) => {
    if (filter !== "all" && r.room_type !== filter) return false;
    if (search.trim() && !r.title.toLowerCase().includes(search.toLowerCase())) return false;
    return true;
  });

  const activeRoom = rooms.find((r) => r.id === selectedRoomId) || null;
  const activeBridge = activeRoom?.room_type === "bridge"
    ? bridges.find((b) => b.room_id === activeRoom.id)
    : undefined;

  return (
    <AppShell transparentStage={true} mobileFullScreenChat={mobileShowChat && !!activeRoom}>
      <div className="flex h-full gap-4 overflow-hidden">
        {/* Floating Middle Chats List Card */}
        <section
          className={`w-full md:w-[340px] lg:w-[370px] shrink-0 flex-col md:rounded-[30px] glass-panel overflow-hidden ${
            mobileShowChat && activeRoom ? "hidden md:flex" : "flex"
          }`}
        >
          {/* Top Search & Quick Actions */}
          <div className="p-4 pb-3 space-y-3">
            <div className="flex items-center gap-2">
              <button
                onClick={() => setJoinOpen((v) => !v)}
                className="rounded-full glass-pill px-3 py-1.5 text-xs font-semibold text-[var(--text-primary)] hover:border-brand-400 transition"
                title="Join with Invite Code"
              >
                Join
              </button>

              <div className="relative flex-1 flex items-center rounded-full glass-pill px-3 py-1.5">
                <Search className="h-3.5 w-3.5 text-[var(--text-secondary)] shrink-0" />
                <input
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search"
                  className="w-full bg-transparent px-2 text-xs text-[var(--text-primary)] placeholder:text-[var(--text-muted)] outline-none"
                />
                <button
                  type="button"
                  onClick={() => {
                    if (voiceSearch.listening) voiceSearch.stopListening();
                    else voiceSearch.startListening((t) => setSearch(t));
                  }}
                  className={`text-[var(--text-secondary)] hover:text-accent-brand ${
                    voiceSearch.listening ? "text-accent-brand animate-pulse" : ""
                  }`}
                  title="Voice search"
                >
                  <Mic className="h-3.5 w-3.5" />
                </button>
              </div>

              <Link
                to="/bridge?new=1"
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full glass-pill text-[var(--text-primary)] hover:border-brand-400 transition"
                title="New Shared Conversation"
              >
                <Edit className="h-3.5 w-3.5" />
              </Link>
            </div>

            {joinOpen && (
              <form onSubmit={handleJoinByCode} className="flex gap-1.5 rounded-2xl glass-subtle p-2">
                <KeyRound className="h-4 w-4 text-accent-brand self-center ml-1 shrink-0" />
                <input
                  value={joinCode}
                  onChange={(e) => setJoinCode(e.target.value)}
                  placeholder="Paste invite link or code..."
                  className="flex-1 bg-transparent text-xs outline-none"
                />
                <button
                  type="submit"
                  disabled={joining || !joinCode.trim()}
                  className="rounded-full bg-brand-600 px-3 py-1 text-[11px] font-bold text-white"
                >
                  {joining ? "..." : "Go"}
                </button>
              </form>
            )}

            <div className="flex items-center justify-between pt-1">
              <h1 className="text-2xl font-bold tracking-tight">Chats</h1>
              <div className="flex gap-1 text-[11px] font-semibold">
                {[
                  { id: "all", label: "All" },
                  { id: "bridge", label: "Shared" },
                  { id: "direct", label: "Direct" },
                  { id: "sanctuary", label: "Private" },
                ].map((t) => (
                  <button
                    key={t.id}
                    onClick={() => setFilter(t.id as any)}
                    className={`rounded-full px-2.5 py-1 transition ${
                      filter === t.id
                        ? "bg-brand-600 text-white"
                        : "text-[var(--text-secondary)] hover:bg-[var(--bg-elevated)]"
                    }`}
                  >
                    {t.label}
                  </button>
                ))}
              </div>
            </div>
          </div>

          {/* Pending Invitations */}
          {invitations.length > 0 && (
            <div className="px-3 pb-2 space-y-2">
              {invitations.map((inv) => (
                <div key={inv.id} className="rounded-2xl border border-orange-500/35 bg-orange-500/10 p-3 space-y-2 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="font-bold">{inv.bridge_title}</span>
                    <span className="text-[10px] font-bold text-accent-brand">Invite</span>
                  </div>
                  <div className="text-[11px] text-[var(--text-secondary)]">From {inv.inviter_name}</div>
                  <div className="flex gap-2">
                    <button
                      onClick={() => respondInvite(inv.id, "accept")}
                      className="inline-flex items-center gap-1 rounded-full bg-brand-600 px-3 py-1 text-[11px] font-bold text-white"
                    >
                      <Check className="h-3 w-3" /> Accept
                    </button>
                    <button
                      onClick={() => respondInvite(inv.id, "decline")}
                      className="inline-flex items-center gap-1 rounded-full glass-pill px-3 py-1 text-[11px]"
                    >
                      <X className="h-3 w-3" /> Decline
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}

          {/* Chat Rows */}
          <div className="flex-1 overflow-y-auto px-2 pb-4 divide-y divide-[var(--border-subtle)]">
            {filteredRooms.length === 0 ? (
              <div className="p-8 text-center space-y-3">
                <Users className="mx-auto h-8 w-8 text-accent-brand" />
                <div className="text-sm font-bold">No conversations yet</div>
                <p className="text-xs text-[var(--text-secondary)]">
                  Start a Shared Chat with someone or open a Private Reflection with Harmony.
                </p>
                <div className="flex justify-center gap-2 pt-1">
                  <Link
                    to="/bridge?new=1"
                    className="rounded-full bg-brand-600 px-4 py-2 text-xs font-bold text-white"
                  >
                    + Shared Chat
                  </Link>
                  <Link
                    to="/sanctuary"
                    className="rounded-full glass-pill px-4 py-2 text-xs font-bold text-accent-brand"
                  >
                    Private Space
                  </Link>
                </div>
              </div>
            ) : (
              filteredRooms.map((r) => {
                const selected = r.id === selectedRoomId;
                const peer = r.participants.find((p) => p.user_id !== user?.id) || r.participants[0];
                const avatarColor =
                  peer?.avatar_color ||
                  (r.room_type === "sanctuary" ? "#d97706" : r.room_type === "direct" ? "#ea580c" : "#c2410c");
                return (
                  <button
                    key={r.id}
                    onClick={() => {
                      setSelectedRoomId(r.id);
                      setSearchParams({ room: r.id }, { replace: true });
                      setMobileShowChat(true);
                    }}
                    className={`flex w-full items-center gap-3 rounded-2xl px-3 py-3 text-left transition ${
                      selected ? "bg-white/12 dark:bg-white/10 shadow-sm" : "hover:bg-[var(--bg-elevated)]"
                    }`}
                  >
                    <div
                      className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full text-xs font-bold text-white shadow"
                      style={{ backgroundColor: avatarColor }}
                    >
                      {r.room_type === "sanctuary" ? (
                        <Sparkles className="h-4 w-4" />
                      ) : r.room_type === "direct" ? (
                        <MessageCircle className="h-4 w-4" />
                      ) : (
                        (peer?.display_name || r.title).slice(0, 2).toUpperCase()
                      )}
                    </div>

                    <div className="flex-1 min-w-0">
                      <div className="flex items-center justify-between gap-2">
                        <span className="truncate text-sm font-bold text-[var(--text-primary)]">{r.title}</span>
                        <span className="shrink-0 text-[10px] font-medium text-[var(--text-secondary)]">
                          {r.last_message_at ? formatChatTime(r.last_message_at) : ""}
                        </span>
                      </div>
                      <div className="flex items-center justify-between gap-2 mt-0.5">
                        <span className="truncate text-xs text-[var(--text-secondary)]">
                          {r.last_message_preview || "Tap to start chatting"}
                        </span>
                        {r.unread_count > 0 ? (
                          <span className="shrink-0 rounded-full bg-brand-600 px-1.5 py-0.5 text-[10px] font-bold text-white">
                            {r.unread_count.toString().padStart(2, "0")}
                          </span>
                        ) : r.is_terminated ? (
                          <span className="shrink-0 text-[10px] font-semibold text-[var(--text-muted)]">Ended</span>
                        ) : (
                          <CheckCheck className="h-3.5 w-3.5 shrink-0 text-emerald-400" />
                        )}
                      </div>
                    </div>
                  </button>
                );
              })
            )}
          </div>
        </section>

        {/* Floating Right Active Conversation Card */}
        <section
          className={`flex-1 min-w-0 md:rounded-[30px] glass-panel overflow-hidden ${
            mobileShowChat && activeRoom ? "flex flex-col" : "hidden md:flex md:flex-col"
          }`}
        >
          {activeRoom ? (
            <ChatWorkspace
              roomId={activeRoom.id}
              title={activeRoom.title}
              subtitle={
                activeRoom.room_type === "sanctuary"
                  ? "Private Reflection"
                  : activeRoom.room_type === "bridge"
                  ? "Shared Conversation"
                  : "Direct Chat"
              }
              frozen={activeRoom.is_frozen_for_safety}
              terminated={!!activeRoom.is_terminated}
              initialAiEnabled={activeRoom.ai_enabled}
              participants={activeRoom.participants}
              hideAiToggle={activeRoom.room_type === "sanctuary"}
              onBackMobile={() => setMobileShowChat(false)}
              onInviteClick={activeBridge ? () => navigate(`/bridge?session=${activeBridge.id}`) : undefined}
              onTerminate={async () => {
                await api.post(`/api/messaging/rooms/${activeRoom.id}/terminate`);
                await loadAll();
              }}
            />
          ) : (
            <div className="flex h-full flex-col items-center justify-center p-8 text-center space-y-4">
              <div className="flex h-16 w-16 items-center justify-center rounded-full bg-gradient-to-br from-orange-500 to-brand-700 text-white shadow-xl shadow-orange-600/30">
                <GitMerge className="h-7 w-7" />
              </div>
              <div className="space-y-1">
                <h2 className="font-serif text-2xl font-medium">Select or start a conversation</h2>
                <p className="max-w-sm text-xs text-[var(--text-secondary)]">
                  Pick any chat on the left, create a Shared Conversation with an invite link, or speak privately with Harmony.
                </p>
              </div>
              <div className="flex flex-wrap justify-center gap-2.5">
                <Link
                  to="/bridge?new=1"
                  className="rounded-full bg-gradient-to-r from-brand-600 to-orange-500 px-5 py-2.5 text-xs font-bold text-white shadow-lg"
                >
                  Start Shared Conversation
                </Link>
                <Link
                  to="/sanctuary"
                  className="rounded-full glass-pill px-5 py-2.5 text-xs font-bold text-accent-brand"
                >
                  Open Private Space
                </Link>
              </div>
            </div>
          )}
        </section>
      </div>
    </AppShell>
  );
};
