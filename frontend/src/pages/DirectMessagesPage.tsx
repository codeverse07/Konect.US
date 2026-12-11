import React, { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { MessageCircle, Search, UserPlus } from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { ChatWorkspace } from "../components/chat/ChatWorkspace";
import { useWS } from "../context/WebSocketContext";
import { api } from "../lib/api";
import { RoomSummary, UserSummary } from "../lib/types";

export const DirectMessagesPage: React.FC = () => {
  const [searchParams, setSearchParams] = useSearchParams();
  const { onlineUsers, subscribe } = useWS();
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
        const res = await api.get<UserSummary[]>(`/api/users/search?q=${encodeURIComponent(query.trim())}`);
        setSearchResults(res);
      } else {
        setSearchResults([]);
      }
    }, 250);
    return () => window.clearTimeout(t);
  }, [query]);

  const startDirect = async (peerId: string) => {
    const room = await api.post<RoomSummary>("/api/messaging/direct", { peer_user_id: peerId });
    setQuery("");
    setSearchResults([]);
    await loadRooms();
    setActiveRoomId(room.id);
    setSearchParams({ room: room.id });
    setMobileShowChat(true);
  };

  const activeRoom = rooms.find((r) => r.id === activeRoomId);

  return (
    <AppShell mobileFullScreenChat={mobileShowChat && !!activeRoom}>
      <div className="flex h-full">
        <div
          className={`w-full md:w-72 shrink-0 border-r border-[var(--border-subtle)] p-3 flex-col gap-3 ${
            mobileShowChat && activeRoom ? "hidden md:flex" : "flex"
          }`}
        >
          <div className="relative">
            <Search className="absolute left-3 top-2.5 h-4 w-4 text-[var(--text-secondary)]" />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search people by name or username..."
              className="w-full rounded-xl glass-subtle py-2 pl-9 pr-3 text-xs outline-none"
            />
          </div>

          {searchResults.length > 0 && (
            <div className="rounded-2xl glass-panel border-brand-400/30 p-2 space-y-1">
              {searchResults.map((u) => (
                <button
                  key={u.id}
                  onClick={() => startDirect(u.id)}
                  className="flex w-full items-center justify-between rounded-xl p-2 text-left text-xs hover:bg-[var(--bg-elevated)]"
                >
                  <div>
                    <div className="font-semibold">{u.display_name}</div>
                    <div className="text-[var(--text-secondary)]">@{u.username}</div>
                  </div>
                  <UserPlus className="h-4 w-4 text-brand-400" />
                </button>
              ))}
            </div>
          )}

          <div className="flex-1 overflow-y-auto space-y-1.5">
            {rooms.length === 0 ? (
              <p className="py-8 text-center text-xs text-[var(--text-secondary)]">
                Search for someone above to start a direct conversation.
              </p>
            ) : (
              rooms.map((r) => (
                <button
                  key={r.id}
                  onClick={() => {
                    setActiveRoomId(r.id);
                    setSearchParams({ room: r.id });
                    setMobileShowChat(true);
                  }}
                  className={`w-full rounded-2xl p-3 text-left transition ${
                    activeRoomId === r.id ? "glass-panel border-brand-400/40" : "hover:bg-[var(--bg-elevated)]"
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <span className="truncate text-xs font-semibold">{r.title}</span>
                    {r.unread_count > 0 && (
                      <span className="rounded-full bg-brand-500 px-1.5 py-0.5 text-[10px] text-white">
                        {r.unread_count}
                      </span>
                    )}
                  </div>
                  <div className="flex items-center gap-1.5 text-[11px] text-[var(--text-secondary)] mt-0.5">
                    {r.participants.some((p) => onlineUsers[p.user_id] ?? p.online) && (
                      <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
                    )}
                    <span className="truncate">{r.last_message_preview || "Say hello"}</span>
                  </div>
                </button>
              ))
            )}
          </div>
        </div>

        <div className={`flex-1 min-w-0 ${mobileShowChat && activeRoom ? "block" : "hidden md:block"}`}>
          {activeRoom ? (
            <ChatWorkspace
              roomId={activeRoom.id}
              title={activeRoom.title}
              subtitle="Direct conversation · Tap Ask Harmony anytime if helpful"
              initialAiEnabled={activeRoom.ai_enabled}
              terminated={!!activeRoom.is_terminated}
              participants={activeRoom.participants}
              onBackMobile={() => setMobileShowChat(false)}
              onTerminate={async () => {
                await api.post(`/api/messaging/rooms/${activeRoom.id}/terminate`);
                await loadRooms();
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
    </AppShell>
  );
};
