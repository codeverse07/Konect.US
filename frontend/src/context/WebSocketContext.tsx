import React, { createContext, useContext, useEffect, useRef, useState } from "react";
import { getStoredToken } from "../lib/api";
import { installAudioUnlock, playNotificationSound } from "../lib/soundEffects";
import { useAuth } from "./AuthContext";
import { useToast } from "./ToastContext";

export interface WSEvent {
  type: string;
  [key: string]: any;
}

type Listener = (ev: WSEvent) => void;

interface WebSocketContextValue {
  connected: boolean;
  onlineUsers: Record<string, boolean>;
  sendEvent: (payload: Record<string, any>) => void;
  subscribe: (fn: Listener) => () => void;
}

const WebSocketContext = createContext<WebSocketContextValue | null>(null);

export const WebSocketProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { user } = useAuth();
  const { showToast } = useToast();
  const [connected, setConnected] = useState(false);
  const [onlineUsers, setOnlineUsers] = useState<Record<string, boolean>>({});
  const wsRef = useRef<WebSocket | null>(null);
  const listenersRef = useRef<Set<Listener>>(new Set());
  const joinedRoomsRef = useRef<Set<string>>(new Set());

  useEffect(() => {
    return installAudioUnlock();
  }, []);

  useEffect(() => {
    if (!user) {
      wsRef.current?.close();
      wsRef.current = null;
      joinedRoomsRef.current.clear();
      setConnected(false);
      return;
    }
    const token = getStoredToken();
    if (!token) return;

    const envWs = (import.meta.env.VITE_WS_URL || "").replace(/\/$/, "");
    const envApi = (import.meta.env.VITE_API_URL || "").replace(/\/$/, "");
    let wsBase = "";
    if (envWs) {
      wsBase = envWs;
    } else if (envApi) {
      wsBase = envApi.replace(/^http:/, "ws:").replace(/^https:/, "wss:");
    } else {
      const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
      wsBase = `${proto}//${window.location.host}`;
    }
    const url = `${wsBase}/ws?token=${encodeURIComponent(token)}`;
    let closedByCleanup = false;
    let reconnectTimer: number | undefined;
    let pingTimer: number | undefined;
    let hasConnectedOnce = false;

    const connect = () => {
      const ws = new WebSocket(url);
      wsRef.current = ws;
      ws.onopen = () => {
        setConnected(true);
        joinedRoomsRef.current.forEach((rid) => {
          ws.send(JSON.stringify({ type: "join_room", room_id: rid }));
        });
        window.clearInterval(pingTimer);
        pingTimer = window.setInterval(() => {
          if (ws.readyState === WebSocket.OPEN) {
            ws.send(JSON.stringify({ type: "ping" }));
          }
        }, 25000);
        if (hasConnectedOnce) {
          listenersRef.current.forEach((fn) => fn({ type: "ws_reconnected" }));
        }
        hasConnectedOnce = true;
      };
      ws.onclose = () => {
        setConnected(false);
        window.clearInterval(pingTimer);
        if (!closedByCleanup) {
          reconnectTimer = window.setTimeout(connect, 1800);
        }
      };
      ws.onmessage = (msg) => {
        try {
          const parsed: WSEvent = JSON.parse(msg.data);
          if (parsed.type === "pong") return;
          if (parsed.type === "presence" && parsed.user_id) {
            setOnlineUsers((prev) => ({ ...prev, [parsed.user_id]: !!parsed.online }));
          }

          // Sound + Toast notifications for all incoming real-time events
          if (parsed.type === "notification") {
            if (parsed.kind === "invitation") {
              playNotificationSound("invite");
              showToast(parsed.title || "New conversation invitation", "info");
            } else {
              playNotificationSound("message");
              if (parsed.title) showToast(parsed.title, "info");
            }
          } else if (parsed.type === "room_created") {
            if (parsed.actor_user_id && parsed.actor_user_id !== user.id) {
              playNotificationSound("invite");
              showToast(parsed.title ? `New conversation: ${parsed.title}` : "New direct conversation started", "info");
            }
          } else if (parsed.type === "message" && parsed.message) {
            if (parsed.message.sender_type === "ai") {
              playNotificationSound("ai");
            } else if (parsed.message.sender_user_id !== user.id) {
              playNotificationSound("message");
            }
          } else if (parsed.type === "message_updated") {
            if (parsed.actor_user_id && parsed.actor_user_id !== user.id) {
              if (parsed.change_kind === "reaction") {
                playNotificationSound("reaction");
                showToast(
                  `${parsed.message?.sender_name ? "Reaction" : "New reaction"} ${parsed.emoji || ""}`.trim(),
                  "info"
                );
              } else {
                playNotificationSound("change");
              }
            }
          } else if (
            parsed.type === "bridge_update" ||
            parsed.type === "session_terminated" ||
            parsed.type === "room_ai_updated" ||
            parsed.type === "safety_freeze"
          ) {
            if (!parsed.actor_user_id || parsed.actor_user_id !== user.id) {
              playNotificationSound("change");
              if (parsed.type === "bridge_update" && parsed.title) {
                showToast(parsed.title, "info");
              }
            }
          }

          listenersRef.current.forEach((fn) => fn(parsed));
        } catch {
          // ignore malformed event
        }
      };
    };

    connect();
    return () => {
      closedByCleanup = true;
      if (reconnectTimer) window.clearTimeout(reconnectTimer);
      window.clearInterval(pingTimer);
      wsRef.current?.close();
    };
  }, [user?.id]);

  const sendEvent = (payload: Record<string, any>) => {
    if (payload.type === "join_room" && payload.room_id) {
      joinedRoomsRef.current.add(payload.room_id);
    } else if (payload.type === "leave_room" && payload.room_id) {
      joinedRoomsRef.current.delete(payload.room_id);
    }
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify(payload));
    }
  };

  const subscribe = (fn: Listener) => {
    listenersRef.current.add(fn);
    return () => {
      listenersRef.current.delete(fn);
    };
  };

  return (
    <WebSocketContext.Provider value={{ connected, onlineUsers, sendEvent, subscribe }}>
      {children}
    </WebSocketContext.Provider>
  );
};

export function useWS() {
  const ctx = useContext(WebSocketContext);
  if (!ctx) throw new Error("useWS must be used inside WebSocketProvider");
  return ctx;
}
