import React, { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { MessageCircle, Pencil, Search, UserPlus } from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { ChatWorkspace } from "../components/chat/ChatWorkspace";
import { InlineTitleEditor } from "../components/chat/InlineTitleEditor";
import { useToast } from "../context/ToastContext";
import { useWS } from "../context/WebSocketContext";
import { api } from "../lib/api";
import { RoomSummary, UserSummary } from "../lib/types";

function cleanPreview(text?: string | null): string {
  if (!text) return "Say hello";
  return text.replace(/[*_`#>]+/g, "").replace(/\s+/g, " ").trim() || "Say hello";
}

export const DirectMessagesPage: React.FC = () => {
  const [searchParams, setSearchParams] = useSearchParams();
  const { onlineUsers, subscribe } = useWS();
  const { showToast } = useToast();
  const initialParamRoom = searchParams.get("room") || "";
  const [rooms, setRooms] = useState<RoomSummary[]>([]);
  const [activeRoomId, setActiveRoomId] = useState(initialParamRoom);
  const [mobileShowChat, setMobileShowChat] = useState(!!initialParamRoom);
  const activeRoomIdRef = useRef(initialParamRoom);
  activeRoomIdRef.current = activeRoomId;
  const paramRoomRef = useRef(initialParamRoom);
  paramRoomRef.current = searchParams.get("room") || "";
  const [query, setQuery] = useState("");
  const [searchResults, setSearchResults] = useState<UserSummary[]>([]);
  const [editingRoomId, setEditingRoomId] = useState<string | null>(null);

  const loadRooms = async (preferredId?: string) => {
    try {
      const data = await api.get<RoomSummary[]>("/api/messaging/rooms?room_type=direct");
      setRooms(data);
      const target = preferredId || paramRoomRef.current || activeRoomIdRef.current;
      if (target && data.some((r) => r.id === target)) {
        setActiveRoomId(target);
      } else if (data.length > 0) {
        setActiveRoomId(data[0].id);
      } else {
        setActiveRoomId("");
      }
    } catch {
      // ignore transient error
    }
  };

  useEffect(() => {
    loadRooms();
    const unsub = subscribe((ev) => {
      if (ev.type === "room_title_updated" && ev.room_id && typeof ev.title === "string") {
        setRooms((prev) =>
          prev.map((r) => (r.id === ev.room_id ? { ...r, title: ev.title } : r))
        );
        return;
      }
      if (
        ev.type === "message" ||
        ev.type === "room_created" ||
        ev.type === "session_terminated" ||
        ev.type === "room_ai_updated" ||
        ev.type === "safety_freeze" ||
        ev.type === "ws_reconnected"
      ) {
        loadRooms();
      }
    });
    return unsub;
  }, []);

  useEffect(() => {
    const t = window.setTimeout(async () => {
      if (query.trim().length >= 1) {
        try {
          const res = await api.get<UserSummary[]>(`/api/users/search?q=${encodeURIComponent(query.trim())}`);
          setSearchResults(res);
        } catch {
          setSearchResults([]);
        }
      } else {
        setSearchResults([]);
      }
    }, 250);
    return () => window.clearTimeout(t);
  }, [query]);

  const startDirect = async (peerId: string) => {
    try {
      const room = await api.post<RoomSummary>("/api/messaging/direct", { peer_user_id: peerId });
      setQuery("");
      setSearchResults([]);
      await loadRooms();
      setActiveRoomId(room.id);
      setSearchParams({ room: room.id });
      setMobileShowChat(true);
    } catch (err: any) {
      showToast(err.message || "Could not start direct conversation.", "error");
    }
  };

  const renameRoom = async (roomId: string, nextTitle: string) => {
    try {
      const res = await api.patch<{ room_id: string; title: string }>(
        `/api/messaging/rooms/${roomId}/title`,
        { title: nextTitle }
      );
      const updated = res.title || nextTitle;
      setRooms((prev) => prev.map((r) => (r.id === roomId ? { ...r, title: updated } : r)));
      setEditingRoomId(null);
      showToast("Chat renamed");
    } catch (err: any) {
      showToast(err.message || "Could not rename conversation.", "error");
      throw err;
    }
  };

  const activeRoom = rooms.find((r) => r.id === activeRoomId);

  return (
    <AppShell mobileFullScreenChat={mobileShowChat && !!activeRoom} noScroll={true}>
      <div className="flex h-full min-h-0 flex-col">
        {/* Consistent Top Header (matching Private Sanctuary & Shared Conversations!) */}
        <div
          className={`shrink-0 flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border-subtle)] px-4 sm:px-5 py-3 ${
            mobileShowChat && activeRoom ? "hidden md:flex" : "flex"
          }`}
        >
          <div className="flex items-center gap-2.5">
            <MessageCircle className="h-5 w-5 text-accent-rose" />
            <div>
              <h1 className="text-base font-bold leading-tight">Direct Messages</h1>
              <p className="text-[11px] text-[var(--text-secondary)]">
                Real-time conversations · Other people appear in blue, NIA in violet
              </p>
            </div>
          </div>
        </div>

        {/* Full-Height Split Layout (Conversation History Rail + Full Chat Area!) */}
        <div className="flex flex-1 min-h-0 overflow-hidden">
          <div
            className={`w-full md:w-72 shrink-0 border-r border-[var(--border-subtle)] p-3 flex-col gap-3 min-h-0 ${
              mobileShowChat && activeRoom ? "hidden md:flex" : "flex"
            }`}
          >
            <div className="relative shrink-0">
              <Search className="absolute left-3 top-2.5 h-4 w-4 text-[var(--text-muted)]" />
              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search people by name or username..."
                className="w-full rounded-xl glass-subtle py-2 pl-9 pr-3 text-xs outline-none"
              />
            </div>

            {searchResults.length > 0 && (
              <div className="shrink-0 rounded-2xl glass-modal p-2 space-y-1">
                {searchResults.map((u) => (
                  <button
                    key={u.id}
                    onClick={() => startDirect(u.id)}
                    className="flex w-full items-center justify-between rounded-xl p-2 text-left text-xs hover:bg-black/[0.04] dark:hover:bg-white/[0.08] transition"
                  >
                    <div className="min-w-0">
                      <div className="truncate font-semibold text-[var(--text-primary)]">{u.display_name}</div>
                      <div className="truncate text-[var(--text-secondary)]">@{u.username}</div>
                    </div>
                    <UserPlus className="h-4 w-4 shrink-0 text-accent-brand" />
                  </button>
                ))}
              </div>
            )}

            <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--text-muted)] px-1 shrink-0">
              Conversations
            </div>

            <div className="flex-1 min-h-0 scroll-y-touch space-y-1.5 pr-0.5">
              {rooms.length === 0 ? (
                <div className="rounded-2xl glass-subtle p-5 text-center text-xs text-[var(--text-secondary)]">
                  Search for someone above to start a direct conversation.
                </div>
              ) : (
                rooms.map((r) => {
                  const selected = activeRoomId === r.id;
                  const isEditing = editingRoomId === r.id;
                  return (
                    <div
                      key={r.id}
                      role="button"
                      tabIndex={0}
                      onClick={() => {
                        if (isEditing) return;
                        setActiveRoomId(r.id);
                        setSearchParams({ room: r.id });
                        setMobileShowChat(true);
                      }}
                      onKeyDown={(e) => {
                        if (!isEditing && (e.key === "Enter" || e.key === " ")) {
                          e.preventDefault();
                          setActiveRoomId(r.id);
                          setSearchParams({ room: r.id });
                          setMobileShowChat(true);
                        }
                      }}
                      className={`group w-full rounded-2xl p-3 text-left transition cursor-pointer ${
                        selected
                          ? "glass-card border-[#e15a56]/40"
                          : "hover:bg-black/[0.04] dark:hover:bg-white/[0.06]"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-1.5 min-w-0">
                        {isEditing ? (
                          <InlineTitleEditor
                            value={r.title}
                            onSave={(next) => renameRoom(r.id, next)}
                            onCancel={() => setEditingRoomId(null)}
                          />
                        ) : (
                          <>
                            <span className="truncate text-xs font-semibold text-[var(--text-primary)]">{r.title}</span>
                            <div className="flex shrink-0 items-center gap-1">
                              {r.unread_count > 0 && (
                                <span className="rounded-full bg-[#e15a56] px-1.5 py-0.5 text-[10px] font-bold text-white">
                                  {r.unread_count}
                                </span>
                              )}
                              <button
                                type="button"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  setEditingRoomId(r.id);
                                }}
                                className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-md text-[var(--text-muted)] hover:bg-black/10 dark:hover:bg-white/10 hover:text-[var(--text-primary)] transition ${
                                  selected
                                    ? "opacity-75 hover:opacity-100"
                                    : "opacity-60 md:opacity-0 md:group-hover:opacity-100 focus:opacity-100"
                                }`}
                                title="Rename chat"
                                aria-label="Rename chat"
                              >
                                <Pencil className="h-3 w-3" />
                              </button>
                            </div>
                          </>
                        )}
                      </div>
                      <div className="flex items-center gap-1.5 text-[11px] text-[var(--text-secondary)] mt-1">
                        {r.participants.some((p) => onlineUsers[p.user_id] ?? p.online) && (
                          <span className="h-2 w-2 shrink-0 rounded-full bg-emerald-500" />
                        )}
                        <span className="truncate">{cleanPreview(r.last_message_preview)}</span>
                      </div>
                    </div>
                  );
                })
              )}
            </div>
          </div>

          <div className={`flex-1 min-w-0 min-h-0 flex-col ${mobileShowChat && activeRoom ? "flex" : "hidden md:flex"}`}>
            {activeRoom ? (
              <ChatWorkspace
                roomId={activeRoom.id}
                title={activeRoom.title}
                subtitle="Direct conversation · Tap Ask AI anytime if helpful"
                initialAiEnabled={activeRoom.ai_enabled}
                terminated={!!activeRoom.is_terminated}
                allowRename={true}
                participants={activeRoom.participants}
                onBackMobile={() => setMobileShowChat(false)}
                onTerminate={async () => {
                  await api.post(`/api/messaging/rooms/${activeRoom.id}/terminate`);
                  await loadRooms();
                }}
                onTitleChanged={(newTitle) => {
                  setRooms((prev) =>
                    prev.map((r) => (r.id === activeRoom.id ? { ...r, title: newTitle } : r))
                  );
                }}
                placeholder="Write a message..."
              />
            ) : (
              <div className="flex h-full flex-col items-center justify-center p-8 text-center">
                <MessageCircle className="h-10 w-10 text-sky-400 mb-3" />
                <h2 className="font-serif text-2xl font-medium">Direct Conversations</h2>
                <p className="mt-1 max-w-sm text-xs text-[var(--text-secondary)]">
                  Pick a conversation or search for someone to message in real time.
                </p>
              </div>
            )}
          </div>
        </div>
      </div>
    </AppShell>
  );
};
