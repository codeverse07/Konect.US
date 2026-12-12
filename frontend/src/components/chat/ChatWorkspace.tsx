import React, { useEffect, useRef, useState } from "react";
import { motion, AnimatePresence } from "framer-motion";
import {
  ArrowLeft,
  Check,
  CheckCheck,
  Edit3,
  Lock,
  Mic,
  MicOff,
  Pause,
  PhoneCall,
  Play,
  PowerOff,
  Reply,
  Send,
  ShieldAlert,
  Smile,
  Sparkles,
  ThumbsDown,
  ThumbsUp,
  Trash2,
  UserPlus,
  X,
} from "lucide-react";
import { api } from "../../lib/api";
import { Message } from "../../lib/types";
import { useAuth } from "../../context/AuthContext";
import { useToast } from "../../context/ToastContext";
import { useWS } from "../../context/WebSocketContext";
import { useVoiceHarmony } from "../../lib/useVoiceHarmony";
import { playNotificationSound } from "../../lib/soundEffects";
import { formatChatTime } from "../../lib/dateUtils";
import { HarmonyWorkingAnimation, VoiceHarmonyOverlay } from "./VoiceHarmonyOverlay";

interface ParticipantBadge {
  user_id: string;
  display_name: string;
  avatar_color?: string;
  online?: boolean;
}

interface ChatWorkspaceProps {
  roomId: string;
  title: string;
  subtitle?: string;
  frozen?: boolean;
  terminated?: boolean;
  initialAiEnabled?: boolean;
  participants?: ParticipantBadge[];
  onBackMobile?: () => void;
  onInviteClick?: () => void;
  onTerminate?: () => Promise<void> | void;
  placeholder?: string;
  hideAiToggle?: boolean;
}

const QUICK_REACTIONS = ["🧡", "👍", "🙏", "💡", "🤝"];
const COMPOSER_EMOJIS = ["😊", "🙏", "🧡", "💡", "🤝", "✨", "💬", "🔥"];

export const ChatWorkspace: React.FC<ChatWorkspaceProps> = ({
  roomId,
  title,
  subtitle,
  frozen = false,
  terminated = false,
  initialAiEnabled = true,
  participants = [],
  onBackMobile,
  onInviteClick,
  onTerminate,
  placeholder = "Message",
  hideAiToggle = false,
}) => {
  const { user } = useAuth();
  const { showToast } = useToast();
  const { sendEvent, subscribe, onlineUsers } = useWS();
  const voice = useVoiceHarmony();

  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [aiThinking, setAiThinking] = useState(false);
  const [aiEnabled, setAiEnabled] = useState(initialAiEnabled);
  const [aiStateLabel, setAiStateLabel] = useState<"active" | "silent" | "paused">(
    initialAiEnabled ? "active" : "paused"
  );
  const [isTerminated, setIsTerminated] = useState(terminated);
  const [confirmEndOpen, setConfirmEndOpen] = useState(false);
  const [ending, setEnding] = useState(false);
  const [voiceOverlayOpen, setVoiceOverlayOpen] = useState(false);

  const [loading, setLoading] = useState(true);
  const [replyTo, setReplyTo] = useState<Message | null>(null);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editDraft, setEditDraft] = useState("");
  const [typingUser, setTypingUser] = useState<string | null>(null);
  const [whyOpen, setWhyOpen] = useState<Record<string, boolean>>({});
  const [feedbackSent, setFeedbackSent] = useState<Record<string, string>>({});
  const [emojiOpen, setEmojiOpen] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const bottomRef = useRef<HTMLDivElement | null>(null);
  const typingTimeoutRef = useRef<number | undefined>(undefined);
  const loadSeqRef = useRef(0);
  const lastTypingSentRef = useRef(0);
  const aiFallbackTimersRef = useRef<number[]>([]);
  const aiResolvedRef = useRef(true);
  const voiceOverlayOpenRef = useRef(voiceOverlayOpen);
  const autoSpeakRef = useRef(voice.autoSpeak);
  const pendingOptimisticIdsRef = useRef<Set<string>>(new Set());

  useEffect(() => {
    voiceOverlayOpenRef.current = voiceOverlayOpen;
  }, [voiceOverlayOpen]);

  useEffect(() => {
    autoSpeakRef.current = voice.autoSpeak;
  }, [voice.autoSpeak]);

  useEffect(() => {
    setAiEnabled(initialAiEnabled);
    setAiStateLabel(initialAiEnabled ? "active" : "paused");
  }, [initialAiEnabled, roomId]);

  useEffect(() => {
    setIsTerminated(terminated);
  }, [terminated, roomId]);

  const loadMessages = async (silent = false) => {
    const seq = ++loadSeqRef.current;
    if (!silent) {
      setLoading(true);
      setErrorMsg(null);
    }
    try {
      const data = await api.get<Message[]>(`/api/messaging/rooms/${roomId}/messages`);
      if (seq !== loadSeqRef.current) return;
      setMessages(data);
      await api.post(`/api/messaging/rooms/${roomId}/read`).catch(() => {});
    } catch (e: any) {
      if (seq !== loadSeqRef.current) return;
      if (!silent) setErrorMsg(e.message || "Could not load conversation.");
    } finally {
      if (seq === loadSeqRef.current && !silent) setLoading(false);
    }
  };

  const clearAiFallbackTimers = () => {
    aiFallbackTimersRef.current.forEach((t) => window.clearTimeout(t));
    aiFallbackTimersRef.current = [];
  };

  useEffect(() => {
    if (!roomId) return;
    setMessages([]);
    setReplyTo(null);
    setEditingId(null);
    setTypingUser(null);
    setAiThinking(false);
    aiResolvedRef.current = true;
    clearAiFallbackTimers();
    pendingOptimisticIdsRef.current.clear();

    loadMessages(false);
    sendEvent({ type: "join_room", room_id: roomId });

    const unsub = subscribe((ev) => {
      if (ev.type === "ws_reconnected") {
        sendEvent({ type: "join_room", room_id: roomId });
        loadMessages(true);
        return;
      }
      if (ev.room_id && ev.room_id !== roomId) return;
      if (ev.type === "ai_thinking") {
        setAiThinking(!!ev.thinking);
        if (!ev.thinking) {
          aiResolvedRef.current = true;
          clearAiFallbackTimers();
        }
        return;
      }
      if (ev.type === "ai_error") {
        aiResolvedRef.current = true;
        clearAiFallbackTimers();
        setAiThinking(false);
        setErrorMsg(ev.detail || "Harmony could not respond right now.");
        return;
      }
      if (ev.type === "message" && ev.message) {
        const incoming: Message = ev.message;
        setMessages((prev) => {
          if (prev.some((m) => m.id === incoming.id)) return prev;
          // Reconcile matching optimistic message from this client to avoid flicker or duplicates
          if (incoming.sender_user_id === user?.id && pendingOptimisticIdsRef.current.size > 0) {
            const optIdx = prev.findIndex(
              (m) => pendingOptimisticIdsRef.current.has(m.id) && m.content === incoming.content
            );
            if (optIdx !== -1) {
              pendingOptimisticIdsRef.current.delete(prev[optIdx].id);
              const next = [...prev];
              next[optIdx] = incoming;
              return next;
            }
          }
          return [...prev, incoming];
        });
        if (incoming.sender_type === "user" && incoming.sender_user_id !== user?.id) {
          api.post(`/api/messaging/rooms/${roomId}/read`).catch(() => {});
        }
        if (incoming.sender_type === "ai") {
          aiResolvedRef.current = true;
          clearAiFallbackTimers();
          setAiThinking(false);
          setAiStateLabel("active");
          if (voiceOverlayOpenRef.current && autoSpeakRef.current) {
            voice.speakText(incoming.content);
          }
        }
      } else if (ev.type === "message_updated" && ev.message) {
        setMessages((prev) => prev.map((m) => (m.id === ev.message.id ? ev.message : m)));
      } else if (ev.type === "read_receipt" && ev.user_id !== user?.id) {
        setMessages((prev) =>
          prev.map((m) => (m.sender_user_id === user?.id ? { ...m, delivery_status: "read" } : m))
        );
      } else if (ev.type === "typing") {
        if (ev.user_id !== user?.id && ev.is_typing) {
          const peer = participants.find((p) => p.user_id === ev.user_id);
          setTypingUser(`${peer?.display_name || "Participant"} is typing`);
          window.clearTimeout(typingTimeoutRef.current);
          typingTimeoutRef.current = window.setTimeout(() => setTypingUser(null), 2600);
        } else if (!ev.is_typing) {
          setTypingUser(null);
        }
      } else if (ev.type === "room_ai_updated") {
        setAiEnabled(!!ev.ai_enabled);
        setAiStateLabel(ev.ai_enabled ? "active" : "paused");
      } else if (ev.type === "harmony_decision") {
        aiResolvedRef.current = true;
        clearAiFallbackTimers();
        setAiThinking(false);
        if (ev.decision_type === "SILENCE" || ev.decision_type === "WAIT") {
          setAiStateLabel("silent");
        }
      } else if (ev.type === "session_terminated") {
        aiResolvedRef.current = true;
        clearAiFallbackTimers();
        setIsTerminated(true);
        setAiThinking(false);
        showToast("Conversation ended", "info");
      } else if (ev.type === "safety_freeze") {
        aiResolvedRef.current = true;
        clearAiFallbackTimers();
        setAiThinking(false);
        loadMessages(true);
      }
    });
    return () => {
      unsub();
      clearAiFallbackTimers();
      window.clearTimeout(typingTimeoutRef.current);
    };
  }, [roomId]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages.length, typingUser, aiThinking]);

  const inputLocked = frozen || isTerminated;

  const sendMessageText = async (rawText: string, speakReplyIfVoice = false) => {
    const text = rawText.trim();
    if (!text || inputLocked) return;

    const replyId = replyTo?.id || null;
    const tempId = `optimistic-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
    const optimisticMsg: Message = {
      id: tempId,
      conversation_id: "",
      room_id: roomId,
      sender_user_id: user?.id || null,
      sender_name: user?.profile?.display_name || user?.username || "You",
      sender_avatar_color: user?.profile?.avatar_color || "#ea580c",
      sender_type: "user",
      content: text,
      reply_to_id: replyId,
      delivery_status: "sending",
      metadata_json: {},
      is_edited: false,
      is_deleted: false,
      reactions: [],
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
    };

    pendingOptimisticIdsRef.current.add(tempId);
    setMessages((prev) => [...prev, optimisticMsg]);
    setReplyTo(null);
    setErrorMsg(null);
    setSending(true);
    if (aiEnabled) setAiThinking(true);
    sendEvent({ type: "typing", room_id: roomId, is_typing: false });

    try {
      const res = await api.post<any>(`/api/messaging/rooms/${roomId}/messages`, {
        content: text,
        reply_to_id: replyId,
        async_ai: true,
      });
      playNotificationSound("sent");
      if (res.user_message) {
        pendingOptimisticIdsRef.current.delete(tempId);
        setMessages((prev) => {
          const alreadyHasReal = prev.some((m) => m.id === res.user_message.id);
          if (alreadyHasReal) {
            return prev.filter((m) => m.id !== tempId);
          }
          const idx = prev.findIndex((m) => m.id === tempId);
          if (idx !== -1) {
            const next = [...prev];
            next[idx] = res.user_message;
            return next;
          }
          return [...prev, res.user_message];
        });
      }
      if (res.ai_message) {
        aiResolvedRef.current = true;
        clearAiFallbackTimers();
        setAiThinking(false);
        setMessages((prev) =>
          prev.some((m) => m.id === res.ai_message.id) ? prev : [...prev, res.ai_message]
        );
        setAiStateLabel("active");
        if ((speakReplyIfVoice || voiceOverlayOpenRef.current) && autoSpeakRef.current) {
          voice.speakText(res.ai_message.content);
        }
      } else if (res.ai_pending) {
        // Fallback sync in case a WebSocket frame is delayed or dropped behind proxies
        aiResolvedRef.current = false;
        clearAiFallbackTimers();
        const t1 = window.setTimeout(() => {
          if (!aiResolvedRef.current) loadMessages(true);
        }, 4500);
        const t2 = window.setTimeout(() => {
          if (!aiResolvedRef.current) {
            loadMessages(true);
            setAiThinking(false);
          }
        }, 9500);
        aiFallbackTimersRef.current.push(t1, t2);
      } else if (aiEnabled) {
        setAiThinking(false);
      }
    } catch (err: any) {
      pendingOptimisticIdsRef.current.delete(tempId);
      setMessages((prev) => prev.filter((m) => m.id !== tempId));
      setAiThinking(false);
      setErrorMsg(err.message || "Failed to send message.");
      setInput(text);
    } finally {
      setSending(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const t = input;
    setInput("");
    await sendMessageText(t);
  };

  const handleInlineVoiceMic = () => {
    if (inputLocked) return;
    if (voice.listening) {
      voice.stopListening();
      return;
    }
    const ok = voice.startListening((spoken) => {
      setInput((prev) => (prev ? `${prev} ${spoken}` : spoken));
    });
    if (!ok) {
      showToast("Voice input not supported in this browser (try Chrome/Edge)", "info");
    }
  };

  const handleVoiceOverlayToggleListen = () => {
    if (voice.listening) {
      voice.stopListening();
      return;
    }
    const ok = voice.startListening((spoken) => {
      const payload = hideAiToggle ? spoken : `@harmony ${spoken}`;
      sendMessageText(payload, true);
    });
    if (!ok) {
      showToast("Speech recognition unavailable in this browser", "info");
    }
  };

  const askHarmonyNow = async () => {
    if (sending || inputLocked) return;
    if (!aiEnabled) {
      await toggleAiParticipation();
    }
    const prompt = input.trim()
      ? `@harmony ${input.trim()}`
      : "@harmony Please help reflect what we've shared so far and suggest a constructive next step.";
    setInput("");
    await sendMessageText(prompt);
  };

  const toggleAiParticipation = async () => {
    if (isTerminated) return;
    const next = !aiEnabled;
    try {
      await api.patch(`/api/messaging/rooms/${roomId}/ai`, { ai_enabled: next });
      setAiEnabled(next);
      setAiStateLabel(next ? "active" : "paused");
      showToast(next ? "Harmony active" : "Harmony paused", "info");
    } catch {
      showToast("Could not update AI setting", "error");
    }
  };

  const confirmTerminate = async () => {
    setEnding(true);
    try {
      if (onTerminate) {
        await onTerminate();
      } else {
        await api.post(`/api/messaging/rooms/${roomId}/terminate`);
      }
      setIsTerminated(true);
      setConfirmEndOpen(false);
      showToast("Conversation closed cleanly");
    } catch (err: any) {
      showToast(err.message || "Could not end conversation", "error");
    } finally {
      setEnding(false);
    }
  };

  const handleReaction = async (messageId: string, emoji: string) => {
    const updated = await api.post<Message>(`/api/messaging/messages/${messageId}/reactions`, { emoji });
    setMessages((prev) => prev.map((m) => (m.id === updated.id ? updated : m)));
  };

  const handleSaveEdit = async (messageId: string) => {
    if (!editDraft.trim()) return;
    const updated = await api.patch<Message>(`/api/messaging/messages/${messageId}`, { content: editDraft.trim() });
    setMessages((prev) => prev.map((m) => (m.id === updated.id ? updated : m)));
    setEditingId(null);
  };

  const handleDelete = async (messageId: string) => {
    const updated = await api.delete<Message>(`/api/messaging/messages/${messageId}`);
    setMessages((prev) => prev.map((m) => (m.id === updated.id ? updated : m)));
  };

  const submitFeedback = async (interventionId: string, helpful: boolean) => {
    await api.post("/api/harmony/feedback", {
      intervention_id: interventionId,
      helpful,
      corrected_emotion: helpful ? "" : "off_base",
    });
    setFeedbackSent((prev) => ({
      ...prev,
      [interventionId]: helpful ? "Marked helpful" : "Feedback saved",
    }));
  };

  const lastAiReply = [...messages].reverse().find((m) => m.sender_type === "ai")?.content || "";
  const peerBadge = participants.find((p) => p.user_id !== user?.id) || participants[0];
  const anyPeerOnline = participants.some(
    (p) => p.user_id !== user?.id && (onlineUsers[p.user_id] ?? p.online)
  );

  return (
    <div className="flex h-full flex-col chat-canvas md:rounded-[30px] overflow-hidden">
      {/* Vision-Style Frosted Header */}
      <div className="flex items-center justify-between gap-2 border-b border-[var(--border-subtle)] bg-[var(--bg-surface)] px-4 sm:px-5 py-3 backdrop-blur-xl">
        <div className="flex items-center gap-3 min-w-0">
          {onBackMobile && (
            <button
              onClick={onBackMobile}
              className="rounded-full glass-pill p-1.5 text-[var(--text-primary)] md:hidden"
              title="Back"
            >
              <ArrowLeft className="h-4 w-4" />
            </button>
          )}

          <div className="relative shrink-0">
            <div
              className="flex h-10 w-10 items-center justify-center rounded-full text-xs font-bold text-white shadow-md"
              style={{ backgroundColor: peerBadge?.avatar_color || "#ea580c" }}
            >
              {(peerBadge?.display_name || title).slice(0, 2).toUpperCase()}
            </div>
            {anyPeerOnline && (
              <span className="absolute bottom-0 right-0 h-2.5 w-2.5 rounded-full bg-emerald-400 ring-2 ring-[var(--bg-canvas)]" />
            )}
          </div>

          <div className="min-w-0">
            <h2 className="truncate text-sm sm:text-base font-bold text-[var(--text-primary)]">{title}</h2>
            <p className="truncate text-[11px] font-medium text-[var(--text-secondary)]">
              {isTerminated
                ? "Conversation ended"
                : anyPeerOnline
                ? "Active now"
                : subtitle || "Connected"}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-1.5 sm:gap-2 shrink-0">
          {/* AI Voice Connection Button (like the Call/Voice button in reference!) */}
          {!isTerminated && (
            <button
              onClick={() => setVoiceOverlayOpen(true)}
              className="flex h-9 w-9 items-center justify-center rounded-full glass-pill text-accent-brand hover:scale-105 transition"
              title="Connect AI Harmony Voice"
            >
              <PhoneCall className="h-4 w-4" />
            </button>
          )}

          {!hideAiToggle && !isTerminated && (
            <button
              onClick={toggleAiParticipation}
              className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-[11px] font-semibold border transition ${
                !aiEnabled
                  ? "glass-pill text-[var(--text-secondary)]"
                  : "border-orange-500/40 bg-orange-500/15 text-accent-brand"
              }`}
              title={aiEnabled ? "Pause AI" : "Resume AI"}
            >
              <span
                className={`h-2 w-2 rounded-full ${
                  !aiEnabled ? "bg-slate-400" : aiStateLabel === "silent" ? "bg-amber-400" : "bg-orange-500 animate-pulse"
                }`}
              />
              <span className="hidden sm:inline">
                {!aiEnabled ? "AI Paused" : aiStateLabel === "silent" ? "AI Silent" : "Harmony"}
              </span>
              {aiEnabled ? <Pause className="h-3 w-3" /> : <Play className="h-3 w-3" />}
            </button>
          )}

          {onInviteClick && !isTerminated && (
            <button
              onClick={onInviteClick}
              className="flex h-9 items-center gap-1.5 rounded-full glass-pill px-3 text-xs font-semibold text-[var(--text-primary)] hover:border-brand-400 transition"
              title="Share Invite Link"
            >
              <UserPlus className="h-3.5 w-3.5 text-accent-brand" />
              <span className="hidden sm:inline">Invite</span>
            </button>
          )}

          {!isTerminated && (
            <button
              onClick={() => setConfirmEndOpen(true)}
              className="flex h-9 items-center gap-1.5 rounded-full border border-rose-500/40 bg-rose-500/15 px-3 text-xs font-semibold text-accent-rose hover:bg-rose-500/25 transition"
              title="Terminate conversation completely"
            >
              <PowerOff className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">End Chat</span>
            </button>
          )}

          {isTerminated && (
            <span className="inline-flex items-center gap-1 rounded-full glass-pill px-3 py-1 text-[11px] font-bold text-[var(--text-secondary)]">
              <Lock className="h-3 w-3" /> Ended
            </span>
          )}
        </div>
      </div>

      {/* Messages Stream */}
      <div className="flex-1 overflow-y-auto px-3 sm:px-6 py-4 space-y-4">
        <div className="flex justify-center">
          <span className="rounded-full glass-pill px-3.5 py-1 text-[11px] font-medium text-[var(--text-secondary)]">
            Today
          </span>
        </div>

        {loading ? (
          <div className="py-12 text-center text-xs text-[var(--text-secondary)]">Loading conversation...</div>
        ) : messages.length === 0 ? (
          <div className="mx-auto my-8 max-w-sm rounded-3xl glass-panel p-6 text-center space-y-2">
            <Sparkles className="mx-auto h-7 w-7 text-accent-brand" />
            <div className="text-sm font-bold">Ready to talk</div>
            <p className="text-xs text-[var(--text-secondary)]">
              Send a text or tap the <strong>Voice</strong> icon above to speak with Harmony directly.
            </p>
          </div>
        ) : (
          <AnimatePresence initial={false}>
            {messages.map((m) => {
              const isMine = m.sender_user_id === user?.id && m.sender_type === "user";
              const isAI = m.sender_type === "ai";
              const isSystem = m.sender_type === "system";
              const meta = m.metadata_json || {};
              const replyParent = m.reply_to_id ? messages.find((x) => x.id === m.reply_to_id) : null;

              if (isSystem) {
                return (
                  <div
                    key={m.id}
                    className="mx-auto max-w-md rounded-full glass-pill px-4 py-1.5 text-center text-[11px] font-semibold text-[var(--text-secondary)]"
                  >
                    {m.content}
                  </div>
                );
              }

              if (isAI) {
                const ivId = meta.intervention_id;
                const open = !!whyOpen[m.id];
                return (
                  <motion.div
                    key={m.id}
                    initial={{ opacity: 0, y: 10, scale: 0.98 }}
                    animate={{ opacity: 1, y: 0, scale: 1 }}
                    className="mx-auto max-w-2xl rounded-3xl bubble-ai p-4 sm:p-5 relative overflow-hidden"
                  >
                    <div className="flex items-center justify-between gap-2 mb-2">
                      <div className="flex items-center gap-2">
                        <div className="flex h-7 w-7 items-center justify-center rounded-full bg-gradient-to-br from-orange-500 to-amber-500 text-white shadow-sm">
                          <Sparkles className="h-3.5 w-3.5" />
                        </div>
                        <span className="text-xs font-bold text-accent-brand">Harmony</span>
                        <span className="rounded-full glass-pill px-2 py-0.5 text-[10px] font-semibold text-[var(--text-secondary)]">
                          AI Companion
                        </span>
                      </div>
                      <span className="text-[11px] text-[var(--text-secondary)]">
                        {formatChatTime(m.created_at)}
                      </span>
                    </div>

                    <p className="whitespace-pre-line text-sm leading-relaxed text-[var(--text-primary)]">
                      {m.content.replace(/^@harmony\s*/i, "")}
                    </p>

                    {meta.common_ground_candidates?.length > 0 && (
                      <div className="mt-3 rounded-2xl glass-subtle p-3 text-xs space-y-1">
                        <div className="font-bold text-accent-brand">Common Ground Noticed</div>
                        <ul className="list-disc pl-4 space-y-0.5 text-[var(--text-secondary)]">
                          {meta.common_ground_candidates.map((c: string, i: number) => (
                            <li key={i}>{c}</li>
                          ))}
                        </ul>
                      </div>
                    )}

                    <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-[var(--border-subtle)] pt-2 text-[11px] font-medium text-[var(--text-secondary)]">
                      <button
                        onClick={() => setWhyOpen((p) => ({ ...p, [m.id]: !p[m.id] }))}
                        className="hover:text-[var(--text-primary)] transition"
                      >
                        {open ? "Hide note" : "Why Harmony spoke"}
                      </button>

                      {ivId && (
                        <div className="flex items-center gap-2">
                          {feedbackSent[ivId] ? (
                            <span className="text-accent-brand font-semibold">{feedbackSent[ivId]}</span>
                          ) : (
                            <>
                              <button
                                onClick={() => submitFeedback(ivId, true)}
                                className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 hover:bg-emerald-500/15 hover:text-emerald-400"
                              >
                                <ThumbsUp className="h-3 w-3" /> Helpful
                              </button>
                              <button
                                onClick={() => submitFeedback(ivId, false)}
                                className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 hover:bg-amber-500/15 hover:text-amber-400"
                              >
                                <ThumbsDown className="h-3 w-3" /> Off-base
                              </button>
                            </>
                          )}
                        </div>
                      )}
                    </div>

                    {open && (
                      <div className="mt-2 rounded-2xl glass-subtle p-2.5 text-[11px] text-[var(--text-secondary)]">
                        {meta.possible_emotion
                          ? `Harmony noticed signs of ${meta.possible_emotion} (or possibly ${meta.alternative_interpretation || "neutral reflection"}) and stepped in to support clarity.`
                          : "Harmony stepped in to keep dialogue balanced and clear."}
                      </div>
                    )}
                  </motion.div>
                );
              }

              return (
                <motion.div
                  key={m.id}
                  initial={{ opacity: 0, y: 6 }}
                  animate={{ opacity: 1, y: 0 }}
                  className={`flex flex-col ${isMine ? "items-end" : "items-start"}`}
                >
                  <div className={`flex max-w-[88%] sm:max-w-[70%] gap-2.5 ${isMine ? "flex-row-reverse" : "flex-row"}`}>
                    <div
                      className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-[11px] font-bold text-white mt-4 shadow"
                      style={{ backgroundColor: m.sender_avatar_color || "#ea580c" }}
                    >
                      {m.sender_name.slice(0, 2).toUpperCase()}
                    </div>

                    <div className="group space-y-1 min-w-0">
                      <div className={`text-[11px] font-medium text-[var(--text-secondary)] ${isMine ? "text-right" : ""}`}>
                        {isMine ? "You" : m.sender_name}
                      </div>

                      {replyParent && (
                        <div className="rounded-xl border-l-2 border-orange-500 glass-subtle px-2.5 py-1 text-[11px] text-[var(--text-secondary)] truncate">
                          Replying to {replyParent.sender_name}: {replyParent.content}
                        </div>
                      )}

                      <div
                        className={`rounded-2xl px-4 py-2.5 text-sm leading-relaxed ${
                          isMine ? "bubble-outgoing rounded-tr-sm" : "bubble-incoming rounded-tl-sm"
                        } ${m.is_deleted ? "italic opacity-65" : ""}`}
                      >
                        {editingId === m.id ? (
                          <div className="flex items-center gap-2">
                            <input
                              value={editDraft}
                              onChange={(e) => setEditDraft(e.target.value)}
                              className="rounded-lg bg-black/20 px-2.5 py-1 text-sm text-white outline-none"
                            />
                            <button onClick={() => handleSaveEdit(m.id)} className="text-xs underline">
                              Save
                            </button>
                            <button onClick={() => setEditingId(null)} className="text-xs opacity-80">
                              Cancel
                            </button>
                          </div>
                        ) : (
                          <p className="whitespace-pre-line break-words">{m.content}</p>
                        )}
                      </div>

                      <div className={`flex flex-wrap items-center gap-1.5 text-[10px] text-[var(--text-secondary)] ${isMine ? "justify-end" : ""}`}>
                        <span>
                          {formatChatTime(m.created_at)}
                          {m.is_edited ? " · edited" : ""}
                        </span>

                        {isMine && (
                          <span>
                            {m.delivery_status === "read" ? (
                              <CheckCheck className="inline h-3.5 w-3.5 text-emerald-400" />
                            ) : (
                              <Check className="inline h-3.5 w-3.5" />
                            )}
                          </span>
                        )}

                        {Object.entries(
                          m.reactions.reduce<Record<string, number>>((acc, r) => {
                            acc[r.emoji] = (acc[r.emoji] || 0) + 1;
                            return acc;
                          }, {})
                        ).map(([emoji, count]) => (
                          <button
                            key={emoji}
                            onClick={() => handleReaction(m.id, emoji)}
                            className="rounded-full glass-pill px-2 py-0.5 text-[11px]"
                          >
                            {emoji} {count}
                          </button>
                        ))}

                        {!m.is_deleted && !isTerminated && (
                          <div className="flex sm:hidden sm:group-hover:flex items-center gap-1 rounded-full glass-pill px-2 py-0.5 text-[11px]">
                            {QUICK_REACTIONS.map((em) => (
                              <button key={em} onClick={() => handleReaction(m.id, em)} className="hover:scale-125 transition">
                                {em}
                              </button>
                            ))}
                            <button onClick={() => setReplyTo(m)} className="p-0.5 hover:text-accent-brand" title="Reply">
                              <Reply className="h-3 w-3" />
                            </button>
                            {isMine && (
                              <>
                                <button
                                  onClick={() => {
                                    setEditingId(m.id);
                                    setEditDraft(m.content);
                                  }}
                                  className="p-0.5 hover:text-accent-brand"
                                  title="Edit"
                                >
                                  <Edit3 className="h-3 w-3" />
                                </button>
                                <button onClick={() => handleDelete(m.id)} className="p-0.5 hover:text-accent-rose" title="Delete">
                                  <Trash2 className="h-3 w-3" />
                                </button>
                              </>
                            )}
                          </div>
                        )}
                      </div>
                    </div>
                  </div>
                </motion.div>
              );
            })}
          </AnimatePresence>
        )}

        {/* Animated AI Working Effect */}
        <AnimatePresence>{aiThinking && <HarmonyWorkingAnimation />}</AnimatePresence>

        {typingUser && (
          <div className="flex items-center gap-2 text-xs font-medium text-[var(--text-secondary)] px-2">
            <span className="flex gap-1">
              <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-orange-500" />
              <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-orange-500 [animation-delay:120ms]" />
              <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-orange-500 [animation-delay:240ms]" />
            </span>
            {typingUser}...
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      {/* Floating Bottom Pill Composer */}
      <div className="shrink-0 p-3 sm:p-4">
        {isTerminated ? (
          <div className="flex items-center justify-center gap-2 rounded-full glass-pill py-3 px-4 text-xs font-semibold text-[var(--text-secondary)]">
            <Lock className="h-4 w-4" />
            This conversation has ended and is now read-only.
          </div>
        ) : (
          <>
            {errorMsg && (
              <div className="mb-2 flex items-center justify-between gap-2 rounded-2xl bg-rose-500/15 px-3.5 py-1.5 text-xs font-medium text-accent-rose border border-rose-500/30">
                <span>{errorMsg}</span>
                <button
                  type="button"
                  onClick={() => loadMessages(false)}
                  className="shrink-0 underline font-semibold hover:opacity-80"
                >
                  Retry
                </button>
              </div>
            )}
            {replyTo && (
              <div className="mb-2 flex items-center justify-between rounded-2xl glass-pill px-3.5 py-1.5 text-xs">
                <span className="truncate text-[var(--text-secondary)]">
                  Replying to <strong>{replyTo.sender_name}</strong>: {replyTo.content}
                </span>
                <button onClick={() => setReplyTo(null)} className="text-accent-rose font-semibold ml-2">
                  Cancel
                </button>
              </div>
            )}

            {emojiOpen && (
              <div className="mb-2 flex flex-wrap gap-1.5 rounded-2xl glass-surface-strong p-2">
                {COMPOSER_EMOJIS.map((em) => (
                  <button
                    key={em}
                    type="button"
                    onClick={() => {
                      setInput((prev) => prev + em);
                      setEmojiOpen(false);
                    }}
                    className="rounded-xl px-2.5 py-1 text-base hover:bg-[var(--bg-elevated)] transition"
                  >
                    {em}
                  </button>
                ))}
              </div>
            )}

            <form onSubmit={handleSubmit} className="flex items-center gap-2 rounded-full glass-pill p-1.5 shadow-lg">
              <button
                type="button"
                onClick={() => setEmojiOpen((v) => !v)}
                className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full text-[var(--text-secondary)] hover:bg-[var(--bg-elevated)] transition"
                title="Emoji"
              >
                <Smile className="h-4 w-4" />
              </button>

              <textarea
                rows={1}
                value={input}
                disabled={inputLocked}
                onChange={(e) => {
                  setInput(e.target.value);
                  const now = Date.now();
                  if (now - lastTypingSentRef.current > 1200) {
                    lastTypingSentRef.current = now;
                    sendEvent({ type: "typing", room_id: roomId, is_typing: true });
                  }
                }}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    handleSubmit(e);
                  }
                }}
                placeholder={voice.listening ? "Listening..." : frozen ? "Paused for safety..." : placeholder}
                className="flex-1 resize-none bg-transparent px-2 py-1.5 text-sm text-[var(--text-primary)] placeholder:text-[var(--text-muted)] outline-none"
              />

              {!hideAiToggle && !inputLocked && (
                <button
                  type="button"
                  onClick={askHarmonyNow}
                  disabled={sending}
                  className="inline-flex h-9 shrink-0 items-center gap-1 rounded-full bg-orange-500/15 border border-orange-500/35 px-3 text-[11px] font-bold text-accent-brand hover:bg-orange-500/25 disabled:opacity-40 transition"
                  title="Ask Harmony"
                >
                  <Sparkles className="h-3.5 w-3.5" />
                  <span className="hidden sm:inline">Ask AI</span>
                </button>
              )}

              <button
                type="button"
                onClick={handleInlineVoiceMic}
                disabled={inputLocked}
                className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-full transition ${
                  voice.listening
                    ? "bg-amber-500 text-white animate-pulse"
                    : "text-[var(--text-secondary)] hover:bg-[var(--bg-elevated)]"
                }`}
                title="Voice input"
              >
                {voice.listening ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
              </button>

              <button
                type="submit"
                disabled={inputLocked || !input.trim()}
                className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-gradient-to-r from-brand-600 to-orange-500 text-white shadow-md hover:opacity-95 disabled:opacity-40 transition"
                title="Send"
              >
                <Send className="h-4 w-4" />
              </button>
            </form>
          </>
        )}
      </div>

      {/* Live AI Voice Connection Overlay */}
      <AnimatePresence>
        <VoiceHarmonyOverlay
          open={voiceOverlayOpen}
          listening={voice.listening}
          thinking={aiThinking || sending}
          speaking={voice.speaking}
          autoSpeak={voice.autoSpeak}
          supported={voice.supported}
          transcript={voice.transcript}
          lastAiReply={lastAiReply}
          onToggleListen={handleVoiceOverlayToggleListen}
          onToggleAutoSpeak={() => voice.setAutoSpeak((v) => !v)}
          onStopSpeaking={voice.stopSpeaking}
          onClose={() => {
            voice.stopListening();
            voice.stopSpeaking();
            setVoiceOverlayOpen(false);
          }}
        />
      </AnimatePresence>

      {/* End Chat Confirmation */}
      {confirmEndOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm">
          <div className="w-full max-w-sm rounded-3xl glass-surface-strong p-6 space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-base font-bold flex items-center gap-2">
                <PowerOff className="h-4 w-4 text-accent-rose" /> End Conversation?
              </h3>
              <button onClick={() => setConfirmEndOpen(false)}>
                <X className="h-4 w-4" />
              </button>
            </div>
            <p className="text-xs leading-relaxed text-[var(--text-secondary)]">
              This closes the chat completely for both participants. No new messages can be sent, and the history stays read-only.
            </p>
            <div className="flex gap-2 justify-end">
              <button onClick={() => setConfirmEndOpen(false)} className="rounded-full glass-pill px-4 py-2 text-xs font-semibold">
                Cancel
              </button>
              <button
                onClick={confirmTerminate}
                disabled={ending}
                className="rounded-full bg-rose-600 px-4 py-2 text-xs font-semibold text-white hover:bg-rose-700 disabled:opacity-50"
              >
                {ending ? "Ending..." : "End Session"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
