import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AnimatePresence } from "framer-motion";
import {
  ArrowLeft,
  ArrowUp,
  Check,
  CheckCheck,
  Edit3,
  Lock,
  Mic,
  MicOff,
  Pause,
  Pencil,
  PhoneCall,
  Play,
  PowerOff,
  Reply,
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
import { formatChatTime, parseUtcDate } from "../../lib/dateUtils";
import { HarmonyWorkingAnimation, VoiceHarmonyOverlay } from "./VoiceHarmonyOverlay";
import { InlineTitleEditor } from "./InlineTitleEditor";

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
  onTitleChanged?: (newTitle: string) => void;
  allowRename?: boolean;
  placeholder?: string;
  hideAiToggle?: boolean;
  autoOpenVoice?: boolean;
  onVoiceClosed?: () => void;
}

const QUICK_REACTIONS = ["👍", "🙏", "💡", "🤝"];
const COMPOSER_EMOJIS = ["😊", "🙏", "🧡", "💡", "🤝", "✨", "💬", "👍"];
const NIA_VOICE_WELCOME =
  "Welcome to NIA, your Namastey Intelligence Assistant. Take your time — whenever you're ready, tell me what's on your mind.";

interface MessageRowProps {
  m: Message;
  isMine: boolean;
  replyParent?: Message;
  isEditing: boolean;
  editDraft: string;
  whyOpen: boolean;
  feedbackLabel?: string;
  isTerminated: boolean;
  onToggleWhy: (id: string) => void;
  onFeedback: (ivId: string, helpful: boolean) => void;
  onReaction: (id: string, emoji: string) => void;
  onReply: (m: Message) => void;
  onStartEdit: (m: Message) => void;
  onEditDraftChange: (v: string) => void;
  onSaveEdit: (id: string) => void;
  onCancelEdit: () => void;
  onDelete: (id: string) => void;
}

const MessageRow = React.memo<MessageRowProps>(
  ({
    m,
    isMine,
    replyParent,
    isEditing,
    editDraft,
    whyOpen,
    feedbackLabel,
    isTerminated,
    onToggleWhy,
    onFeedback,
    onReaction,
    onReply,
    onStartEdit,
    onEditDraftChange,
    onSaveEdit,
    onCancelEdit,
    onDelete,
  }) => {
    const isAI = m.sender_type === "ai";
    const isSystem = m.sender_type === "system";
    const meta = m.metadata_json || {};

    if (isSystem) {
      return (
        <div className="mx-auto max-w-md rounded-full bg-black/[0.04] dark:bg-white/[0.08] px-4 py-1.5 text-center text-[11px] font-medium text-[var(--text-muted)]">
          {m.content}
        </div>
      );
    }

    if (isAI) {
      const ivId = meta.intervention_id;
      return (
        <div className="group flex items-start gap-2.5 mr-auto max-w-[92%] sm:max-w-[76%]">
          {/* Tiny luminous 3D Coral-Pink-Lavender Orb Avatar (matches Screen 3!) */}
          <div
            aria-hidden="true"
            className="harmony-orb-mini mt-1 h-7 w-7 shrink-0 rounded-full"
          />

          <div className="min-w-0 space-y-1">
            <div className="rounded-[20px] rounded-tl-[6px] bubble-ai px-4 py-2.5 text-[14px] leading-[1.55] text-[var(--text-primary)]">
              <p className="whitespace-pre-line">{m.content.replace(/^@(nia|harmony)\s*/i, "")}</p>

              {meta.common_ground_candidates?.length > 0 && (
                <div className="mt-2.5 rounded-xl bg-black/[0.04] dark:bg-white/[0.06] px-3 py-2 text-xs space-y-1">
                  <div className="font-semibold text-accent-brand">Common Ground</div>
                  <ul className="list-disc pl-4 space-y-0.5 text-[var(--text-secondary)]">
                    {meta.common_ground_candidates.map((c: string, i: number) => (
                      <li key={i}>{c}</li>
                    ))}
                  </ul>
                </div>
              )}
            </div>

            {/* Subtle understated chat metadata row (no bulky divider card footer!) */}
            <div className="flex flex-wrap items-center gap-2 px-1.5 text-[10.5px] text-[var(--text-muted)]">
              <span
                className="inline-flex items-center gap-1 rounded-full bg-violet-500/15 px-1.5 py-0.5 text-[9.5px] font-bold uppercase tracking-wide text-accent-harmony"
                title="Namastey Intelligence Assistant"
              >
                NIA
              </span>
              <span>·</span>
              <span>{formatChatTime(m.created_at)}</span>
              <span>·</span>
              <button
                type="button"
                onClick={() => onToggleWhy(m.id)}
                className="hover:text-[var(--text-primary)] underline-offset-2 hover:underline transition"
              >
                {whyOpen ? "Hide note" : "Why?"}
              </button>

              {ivId && (
                <div className="flex items-center gap-1 ml-1 opacity-75 group-hover:opacity-100 transition">
                  {feedbackLabel ? (
                    <span className="text-accent-brand font-semibold">{feedbackLabel}</span>
                  ) : (
                    <>
                      <button
                        type="button"
                        onClick={() => onFeedback(ivId, true)}
                        className="inline-flex items-center gap-0.5 rounded-full px-1.5 py-0.5 hover:bg-emerald-500/15 hover:text-emerald-400 transition"
                        title="Helpful"
                      >
                        <ThumbsUp className="h-2.5 w-2.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => onFeedback(ivId, false)}
                        className="inline-flex items-center gap-0.5 rounded-full px-1.5 py-0.5 hover:bg-amber-500/15 hover:text-amber-400 transition"
                        title="Off-base"
                      >
                        <ThumbsDown className="h-2.5 w-2.5" />
                      </button>
                    </>
                  )}
                </div>
              )}
            </div>

            {whyOpen && (
              <div className="rounded-xl glass-subtle px-3 py-2 text-[11px] text-[var(--text-secondary)] space-y-1 max-w-md">
                <div>
                  {meta.possible_emotion
                    ? `Noticed signs of ${meta.possible_emotion} (or possibly ${meta.alternative_interpretation || "neutral sharing"}).`
                    : "Stepped in to keep the conversation clear and balanced."}
                </div>
                {meta.personality_note && meta.personality_mode && meta.personality_mode !== "disabled" && (
                  <div className="text-[10.5px] font-medium text-accent-harmony">{meta.personality_note}</div>
                )}
              </div>
            )}
          </div>
        </div>
      );
    }

    const reactionCounts = m.reactions.reduce<Record<string, number>>((acc, r) => {
      acc[r.emoji] = (acc[r.emoji] || 0) + 1;
      return acc;
    }, {});

    return (
      <div className={`flex flex-col ${isMine ? "items-end" : "items-start"}`}>
        <div className={`flex max-w-[88%] sm:max-w-[70%] gap-2 ${isMine ? "flex-row-reverse" : "flex-row"}`}>
          {!isMine && (
            <div
              className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-[10px] font-bold text-white mt-5 ring-2 ring-sky-400/50"
              style={{ backgroundColor: "#2563eb" }}
            >
              {m.sender_name.slice(0, 2).toUpperCase()}
            </div>
          )}

          <div className="group space-y-1 min-w-0">
            {!isMine && (
              <div className="text-[11px] font-semibold text-sky-600 dark:text-sky-300 px-1">{m.sender_name}</div>
            )}

            {replyParent && (
              <div className="rounded-lg border-l-2 border-[#e15a56] bg-black/[0.03] dark:bg-white/[0.06] px-2.5 py-1 text-[11px] text-[var(--text-muted)] truncate">
                Replying to {replyParent.sender_name}: {replyParent.content}
              </div>
            )}

            <div
              className={`rounded-[18px] px-4 py-2.5 text-[14px] leading-[1.55] ${
                isMine ? "bubble-outgoing rounded-br-[6px]" : "bubble-incoming rounded-bl-[6px]"
              } ${m.is_deleted ? "italic opacity-65" : ""}`}
            >
              {isEditing ? (
                <div className="flex items-center gap-2">
                  <input
                    value={editDraft}
                    onChange={(e) => onEditDraftChange(e.target.value)}
                    className="rounded-lg bg-white/15 px-2.5 py-1 text-sm text-white outline-none"
                    autoFocus
                  />
                  <button type="button" onClick={() => onSaveEdit(m.id)} className="text-xs underline">
                    Save
                  </button>
                  <button type="button" onClick={onCancelEdit} className="text-xs opacity-75">
                    Cancel
                  </button>
                </div>
              ) : (
                <p className="whitespace-pre-line break-words">{m.content}</p>
              )}
            </div>

            <div className={`flex flex-wrap items-center gap-1.5 px-1 text-[10px] text-[var(--text-muted)] ${isMine ? "justify-end" : ""}`}>
              <span>
                {formatChatTime(m.created_at)}
                {m.is_edited ? " · edited" : ""}
              </span>

              {isMine && (
                <span>
                  {m.delivery_status === "read" ? (
                    <CheckCheck className="inline h-3.5 w-3.5 text-emerald-500" />
                  ) : (
                    <Check className="inline h-3.5 w-3.5" />
                  )}
                </span>
              )}

              {Object.entries(reactionCounts).map(([emoji, count]) => (
                <button
                  key={emoji}
                  type="button"
                  onClick={() => onReaction(m.id, emoji)}
                  className="rounded-full bg-white/80 dark:bg-white/10 border border-[var(--border-subtle)] px-2 py-0.5 text-[10.5px]"
                >
                  {emoji} {count}
                </button>
              ))}

              {!m.is_deleted && !isTerminated && (
                <div className="hidden sm:group-hover:flex items-center gap-1 rounded-full bg-white/90 dark:bg-[#1e1b24] border border-[var(--border-subtle)] px-2 py-0.5 text-[10.5px] shadow-sm">
                  {QUICK_REACTIONS.map((em) => (
                    <button key={em} type="button" onClick={() => onReaction(m.id, em)} className="hover:scale-110 transition">
                      {em}
                    </button>
                  ))}
                  <button type="button" onClick={() => onReply(m)} className="p-0.5 hover:text-accent-brand" title="Reply">
                    <Reply className="h-3 w-3" />
                  </button>
                  {isMine && (
                    <>
                      <button type="button" onClick={() => onStartEdit(m)} className="p-0.5 hover:text-accent-brand" title="Edit">
                        <Edit3 className="h-3 w-3" />
                      </button>
                      <button type="button" onClick={() => onDelete(m.id)} className="p-0.5 hover:text-accent-rose" title="Delete">
                        <Trash2 className="h-3 w-3" />
                      </button>
                    </>
                  )}
                </div>
              )}
            </div>
          </div>
        </div>
      </div>
    );
  }
);

MessageRow.displayName = "MessageRow";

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
  onTitleChanged,
  allowRename = false,
  placeholder = "Message...",
  hideAiToggle = false,
  autoOpenVoice = false,
  onVoiceClosed,
}) => {
  const { user } = useAuth();
  const { showToast } = useToast();
  const { sendEvent, subscribe, onlineUsers } = useWS();
  const {
    supported: voiceSupported,
    listening: voiceListening,
    waitingToSubmit: voiceWaitingToSubmit,
    speaking: voiceSpeaking,
    autoSpeak: voiceAutoSpeak,
    setAutoSpeak: setVoiceAutoSpeak,
    transcript: voiceTranscript,
    voiceError,
    fatalError: voiceFatalError,
    lang: voiceLang,
    setLang: setVoiceLang,
    clearVoiceError,
    resetTranscript,
    primeAudio,
    startListening,
    stopListening,
    speakText,
    stopSpeaking,
    stopAll: stopAllVoice,
  } = useVoiceHarmony();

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
  const [voicePaused, setVoicePaused] = useState(false);

  const [loading, setLoading] = useState(true);
  const [replyTo, setReplyTo] = useState<Message | null>(null);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editDraft, setEditDraft] = useState("");
  const [typingUser, setTypingUser] = useState<string | null>(null);
  const [whyOpen, setWhyOpen] = useState<Record<string, boolean>>({});
  const [feedbackSent, setFeedbackSent] = useState<Record<string, string>>({});
  const [emojiOpen, setEmojiOpen] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [displayTitle, setDisplayTitle] = useState(title);
  const [editingTitle, setEditingTitle] = useState(false);

  const onTitleChangedRef = useRef(onTitleChanged);
  onTitleChangedRef.current = onTitleChanged;

  const scrollRef = useRef<HTMLDivElement | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);
  const isInitialLoadRef = useRef(true);
  const typingTimeoutRef = useRef<number | undefined>(undefined);
  const loadSeqRef = useRef(0);
  const lastTypingSentRef = useRef(0);
  const aiFallbackTimersRef = useRef<number[]>([]);
  const aiResolvedRef = useRef(true);
  const aiEnabledRef = useRef(initialAiEnabled);
  const loadMessagesRef = useRef<(silent?: boolean) => Promise<void>>(async () => {});
  const voiceOverlayOpenRef = useRef(voiceOverlayOpen);
  const autoSpeakRef = useRef(voiceAutoSpeak);
  const pausedByUserRef = useRef(false);
  const fatalVoiceErrorRef = useRef(false);
  const lastSpokenAiMsgIdRef = useRef<string>("");
  const pendingOptimisticIdsRef = useRef<Set<string>>(new Set());
  const autoVoiceHandledRef = useRef<string>("");
  const voiceWelcomedRoomRef = useRef<string>("");
  const startVoiceTurnRef = useRef<() => void>(() => {});
  const autoResumeVoiceRef = useRef<number | undefined>(undefined);

  const scheduleVoiceResume = useCallback(() => {
    window.clearTimeout(autoResumeVoiceRef.current);
    autoResumeVoiceRef.current = window.setTimeout(() => {
      if (
        voiceOverlayOpenRef.current &&
        !pausedByUserRef.current &&
        !fatalVoiceErrorRef.current &&
        !isTerminated &&
        !frozen
      ) {
        startVoiceTurnRef.current();
      }
    }, 350);
  }, [frozen, isTerminated]);

  useEffect(() => {
    voiceOverlayOpenRef.current = voiceOverlayOpen;
  }, [voiceOverlayOpen]);

  useEffect(() => {
    autoSpeakRef.current = voiceAutoSpeak;
  }, [voiceAutoSpeak]);

  useEffect(() => {
    fatalVoiceErrorRef.current = voiceFatalError;
  }, [voiceFatalError]);

  useEffect(() => {
    aiEnabledRef.current = aiEnabled;
  }, [aiEnabled]);

  useEffect(() => {
    setAiEnabled(initialAiEnabled);
    aiEnabledRef.current = initialAiEnabled;
    setAiStateLabel(initialAiEnabled ? "active" : "paused");
  }, [initialAiEnabled, roomId]);

  useEffect(() => {
    setIsTerminated(terminated);
  }, [terminated, roomId]);

  useEffect(() => {
    setDisplayTitle(title);
    setEditingTitle(false);
  }, [title, roomId]);

  const clearAiFallbackTimers = useCallback(() => {
    aiFallbackTimersRef.current.forEach((t) => window.clearTimeout(t));
    aiFallbackTimersRef.current = [];
  }, []);

  const scheduleAiFallbackPolls = useCallback(() => {
    clearAiFallbackTimers();
    // Resilient polling guarantees AI replies always appear even if a WebSocket frame drops or connects late.
    const delays = [800, 2000, 4000, 7000, 12000, 20000];
    delays.forEach((ms, idx) => {
      const timer = window.setTimeout(() => {
        if (aiResolvedRef.current) return;
        const p = loadMessagesRef.current(true);
        if (idx === delays.length - 1) {
          void p.finally(() => {
            if (!aiResolvedRef.current) {
              aiResolvedRef.current = true;
              setAiThinking(false);
              if (voiceOverlayOpenRef.current) {
                scheduleVoiceResume();
              }
            }
          });
        }
      }, ms);
      aiFallbackTimersRef.current.push(timer);
    });
  }, [clearAiFallbackTimers, scheduleVoiceResume]);

  const speakAiReply = useCallback(
    (msgId: string, content: string) => {
      if (lastSpokenAiMsgIdRef.current === msgId) return;
      lastSpokenAiMsgIdRef.current = msgId;
      // Stop microphone before speaking aloud so Harmony never hears and re-sends its own voice.
      stopListening(true);
      if (autoSpeakRef.current) {
        speakText(content, scheduleVoiceResume);
      } else {
        scheduleVoiceResume();
      }
    },
    [scheduleVoiceResume, speakText, stopListening]
  );

  const loadMessages = useCallback(async (silent = false) => {
    const seq = ++loadSeqRef.current;
    if (!silent) {
      setLoading(true);
      setErrorMsg(null);
    }
    try {
      const data = await api.get<Message[]>(`/api/messaging/rooms/${roomId}/messages`);
      if (seq !== loadSeqRef.current) return;
      setMessages(data);

      const lastNonSystem = [...data].reverse().find((m) => m.sender_type !== "system");
      if (silent && !aiResolvedRef.current) {
        if (lastNonSystem && lastNonSystem.sender_type === "ai") {
          aiResolvedRef.current = true;
          clearAiFallbackTimers();
          setAiThinking(false);
          setAiStateLabel("active");
          if (voiceOverlayOpenRef.current) {
            speakAiReply(lastNonSystem.id, lastNonSystem.content);
          }
        }
      } else if (
        !silent &&
        hideAiToggle &&
        aiEnabledRef.current &&
        !frozen &&
        !terminated &&
        lastNonSystem &&
        lastNonSystem.sender_type === "user"
      ) {
        const ts = parseUtcDate(lastNonSystem.created_at)?.getTime() ?? 0;
        if (ts > 0 && Date.now() - ts < 90000) {
          aiResolvedRef.current = false;
          setAiThinking(true);
          scheduleAiFallbackPolls();
        }
      }
      api.post(`/api/messaging/rooms/${roomId}/read`).catch(() => {});
    } catch (e: any) {
      if (seq !== loadSeqRef.current) return;
      if (!silent) setErrorMsg(e.message || "Could not load conversation.");
    } finally {
      if (seq === loadSeqRef.current && !silent) setLoading(false);
    }
  }, [clearAiFallbackTimers, frozen, hideAiToggle, roomId, scheduleAiFallbackPolls, speakAiReply, terminated]);

  useEffect(() => {
    loadMessagesRef.current = loadMessages;
  }, [loadMessages]);

  // O(1) reply parent lookup map (eliminates O(N^2) messages.find inside render!)
  const messagesById = useMemo(() => {
    const map = new Map<string, Message>();
    for (const m of messages) map.set(m.id, m);
    return map;
  }, [messages]);

  useEffect(() => {
    if (!roomId) return;
    isInitialLoadRef.current = true;
    setMessages([]);
    setReplyTo(null);
    setEditingId(null);
    setTypingUser(null);
    setAiThinking(false);
    aiResolvedRef.current = true;
    clearAiFallbackTimers();
    pendingOptimisticIdsRef.current.clear();
    lastSpokenAiMsgIdRef.current = "";
    pausedByUserRef.current = false;
    setVoicePaused(false);
    stopAllVoice();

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
        const detail = ev.detail || "NIA could not respond right now.";
        setErrorMsg(detail);
        if (voiceOverlayOpenRef.current && autoSpeakRef.current) {
          stopListening(true);
          speakText(detail, scheduleVoiceResume);
        }
        return;
      }
      if (ev.type === "message" && ev.message) {
        const incoming: Message = ev.message;
        setMessages((prev) => {
          if (prev.some((m) => m.id === incoming.id)) return prev;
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
          if (voiceOverlayOpenRef.current) {
            speakAiReply(incoming.id, incoming.content);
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
      } else if (ev.type === "room_title_updated" && typeof ev.title === "string" && ev.title.trim()) {
        setDisplayTitle(ev.title);
        onTitleChangedRef.current?.(ev.title);
      } else if (ev.type === "harmony_decision") {
        aiResolvedRef.current = true;
        clearAiFallbackTimers();
        setAiThinking(false);
        if (ev.decision_type === "SILENCE" || ev.decision_type === "WAIT") {
          setAiStateLabel("silent");
          if (voiceOverlayOpenRef.current) {
            scheduleVoiceResume();
          }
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
      window.clearTimeout(autoResumeVoiceRef.current);
    };
  }, [roomId]);

  // Smart scroll: instant on initial room load, smooth only when near bottom on new messages
  useEffect(() => {
    const el = scrollRef.current;
    if (!el || messages.length === 0) return;
    if (isInitialLoadRef.current) {
      el.scrollTop = el.scrollHeight;
      isInitialLoadRef.current = false;
      return;
    }
    const distanceFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight;
    if (distanceFromBottom < 220 || aiThinking) {
      bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
    }
  }, [messages.length, typingUser, aiThinking]);

  const inputLocked = frozen || isTerminated;

  const sendMessageText = useCallback(
    async (rawText: string, speakReplyIfVoice = false) => {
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
        sender_avatar_color: user?.profile?.avatar_color || "#e15a56",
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

      // Ensure sender sees their own newly sent message immediately
      requestAnimationFrame(() => {
        if (scrollRef.current) scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
      });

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
            if (alreadyHasReal) return prev.filter((m) => m.id !== tempId);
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
          if (speakReplyIfVoice || voiceOverlayOpenRef.current) {
            speakAiReply(res.ai_message.id, res.ai_message.content);
          }
        } else if (res.ai_pending) {
          aiResolvedRef.current = false;
          scheduleAiFallbackPolls();
        } else if (aiEnabled) {
          setAiThinking(false);
          if (speakReplyIfVoice && voiceOverlayOpenRef.current) {
            scheduleVoiceResume();
          }
        } else if (speakReplyIfVoice && voiceOverlayOpenRef.current) {
          showToast("NIA is paused in this room — resume NIA to talk by voice.", "info");
          scheduleVoiceResume();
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
    },
    [aiEnabled, clearAiFallbackTimers, inputLocked, replyTo?.id, roomId, scheduleAiFallbackPolls, scheduleVoiceResume, sendEvent, showToast, speakAiReply, user]
  );

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const t = input;
    if (!t.trim()) return;
    setInput("");
    await sendMessageText(t);
  };

  const startVoiceTurn = useCallback(() => {
    if (inputLocked || sending) return;
    pausedByUserRef.current = false;
    setVoicePaused(false);
    clearVoiceError();
    const ok = startListening((spoken) => {
      if (!spoken.trim()) return;
      const payload = hideAiToggle ? spoken : `@nia ${spoken}`;
      resetTranscript();
      sendMessageText(payload, true);
    });
    if (!ok) {
      fatalVoiceErrorRef.current = true;
    }
  }, [clearVoiceError, hideAiToggle, inputLocked, resetTranscript, sendMessageText, sending, startListening]);

  useEffect(() => {
    startVoiceTurnRef.current = startVoiceTurn;
  }, [startVoiceTurn]);

  const beginVoiceSession = useCallback(() => {
    if (inputLocked) return;
    if (!aiResolvedRef.current) return;
    if (voiceWelcomedRoomRef.current !== roomId && autoSpeakRef.current) {
      voiceWelcomedRoomRef.current = roomId;
      stopListening(true);
      speakText(NIA_VOICE_WELCOME, () => {
        if (voiceOverlayOpenRef.current && !pausedByUserRef.current && !fatalVoiceErrorRef.current && voiceSupported) {
          startVoiceTurnRef.current();
        }
      });
      return;
    }
    voiceWelcomedRoomRef.current = roomId;
    if (voiceSupported) {
      startVoiceTurnRef.current();
    }
  }, [inputLocked, roomId, speakText, stopListening, voiceSupported]);

  const openVoiceAndListen = useCallback(() => {
    if (inputLocked) return;
    primeAudio();
    pausedByUserRef.current = false;
    fatalVoiceErrorRef.current = false;
    setVoicePaused(false);
    setVoiceOverlayOpen(true);
    voiceOverlayOpenRef.current = true;
    beginVoiceSession();
  }, [beginVoiceSession, inputLocked, primeAudio]);

  // Auto-open full-screen real Voice Conversation mode when launched from Voice button
  useEffect(() => {
    if (!autoOpenVoice || !roomId || loading || autoVoiceHandledRef.current === roomId) return;
    pausedByUserRef.current = false;
    fatalVoiceErrorRef.current = false;
    setVoicePaused(false);
    setVoiceOverlayOpen(true);
    voiceOverlayOpenRef.current = true;
    // Wait for NIA's reply if an initial typed message is already in flight; otherwise greet & listen.
    let fired = false;
    const t = window.setTimeout(() => {
      fired = true;
      autoVoiceHandledRef.current = roomId;
      if (aiResolvedRef.current) {
        beginVoiceSession();
      }
    }, 220);
    return () => {
      window.clearTimeout(t);
      if (!fired && autoVoiceHandledRef.current === roomId) {
        autoVoiceHandledRef.current = "";
      }
    };
  }, [autoOpenVoice, beginVoiceSession, loading, roomId]);

  const handleVoiceOverlayToggleListen = () => {
    if (voiceListening) {
      // Stop recognition cleanly (onend emits final spoken text!)
      stopListening(false);
      return;
    }
    window.clearTimeout(autoResumeVoiceRef.current);
    primeAudio();
    startVoiceTurn();
  };

  const handleVoiceOverlayTogglePause = () => {
    window.clearTimeout(autoResumeVoiceRef.current);
    if (voiceSpeaking || voiceListening) {
      pausedByUserRef.current = true;
      setVoicePaused(true);
      stopSpeaking();
      stopListening(true);
    } else {
      pausedByUserRef.current = false;
      setVoicePaused(false);
      primeAudio();
      startVoiceTurn();
    }
  };

  const toggleAiParticipation = async () => {
    if (isTerminated) return;
    const next = !aiEnabled;
    try {
      await api.patch(`/api/messaging/rooms/${roomId}/ai`, { ai_enabled: next });
      setAiEnabled(next);
      setAiStateLabel(next ? "active" : "paused");
      showToast(next ? "NIA active" : "NIA paused", "info");
    } catch {
      showToast("Could not update AI setting", "error");
    }
  };

  const askHarmonyNow = async () => {
    if (sending || inputLocked) return;
    if (!aiEnabled) await toggleAiParticipation();
    const prompt = input.trim()
      ? `@nia ${input.trim()}`
      : "@nia Please reflect on what we've shared and suggest a concise next step.";
    setInput("");
    await sendMessageText(prompt);
  };

  const confirmTerminate = async () => {
    setEnding(true);
    try {
      if (onTerminate) await onTerminate();
      else await api.post(`/api/messaging/rooms/${roomId}/terminate`);
      setIsTerminated(true);
      setConfirmEndOpen(false);
      showToast("Conversation closed cleanly");
    } catch (err: any) {
      showToast(err.message || "Could not end conversation", "error");
    } finally {
      setEnding(false);
    }
  };

  const handleToggleWhy = useCallback((id: string) => {
    setWhyOpen((p) => ({ ...p, [id]: !p[id] }));
  }, []);

  const handleReaction = useCallback(async (messageId: string, emoji: string) => {
    try {
      const updated = await api.post<Message>(`/api/messaging/messages/${messageId}/reactions`, { emoji });
      setMessages((prev) => prev.map((m) => (m.id === updated.id ? updated : m)));
    } catch (err: any) {
      showToast(err.message || "Could not update reaction.", "error");
    }
  }, [showToast]);

  const handleReply = useCallback((m: Message) => setReplyTo(m), []);

  const handleStartEdit = useCallback((m: Message) => {
    setEditingId(m.id);
    setEditDraft(m.content);
  }, []);

  const handleCancelEdit = useCallback(() => setEditingId(null), []);

  const handleSaveEdit = useCallback(async (messageId: string) => {
    if (!editDraft.trim()) return;
    try {
      const updated = await api.patch<Message>(`/api/messaging/messages/${messageId}`, { content: editDraft.trim() });
      setMessages((prev) => prev.map((m) => (m.id === updated.id ? updated : m)));
      setEditingId(null);
    } catch (err: any) {
      showToast(err.message || "Could not save message edit.", "error");
    }
  }, [editDraft, showToast]);

  const handleDelete = useCallback(async (messageId: string) => {
    try {
      const updated = await api.delete<Message>(`/api/messaging/messages/${messageId}`);
      setMessages((prev) => prev.map((m) => (m.id === updated.id ? updated : m)));
    } catch (err: any) {
      showToast(err.message || "Could not delete message.", "error");
    }
  }, [showToast]);

  const handleRenameTitle = useCallback(
    async (nextTitle: string) => {
      try {
        const res = await api.patch<{ room_id: string; title: string }>(
          `/api/messaging/rooms/${roomId}/title`,
          { title: nextTitle }
        );
        const updated = res.title || nextTitle;
        setDisplayTitle(updated);
        onTitleChangedRef.current?.(updated);
        setEditingTitle(false);
        showToast("Chat renamed");
      } catch (err: any) {
        showToast(err.message || "Could not rename conversation.", "error");
        throw err;
      }
    },
    [roomId, showToast]
  );

  const submitFeedback = useCallback(async (interventionId: string, helpful: boolean) => {
    try {
      await api.post("/api/harmony/feedback", {
        intervention_id: interventionId,
        helpful,
        corrected_emotion: helpful ? "" : "off_base",
      });
      setFeedbackSent((prev) => ({
        ...prev,
        [interventionId]: helpful ? "Helpful" : "Feedback saved",
      }));
    } catch (err: any) {
      showToast(err.message || "Could not save feedback.", "error");
    }
  }, [showToast]);

  const lastAiReply = useMemo(
    () => [...messages].reverse().find((m) => m.sender_type === "ai")?.content || "",
    [messages]
  );
  const peerBadge = participants.find((p) => p.user_id !== user?.id) || participants[0];
  const anyPeerOnline = participants.some(
    (p) => p.user_id !== user?.id && (onlineUsers[p.user_id] ?? p.online)
  );

  return (
    <div className="flex h-full min-h-0 flex-col overflow-hidden mobile-chat-aura md:bg-none md:bg-transparent">
      {/* Mobile Screen 3 Floating Header ("✕ Close chat" centered pill + quick controls) */}
      <div className="safe-top shrink-0 relative flex md:hidden items-center justify-between px-4 pb-2.5">
        {onBackMobile ? (
          <button
            type="button"
            onClick={onBackMobile}
            className="flex h-9 w-9 items-center justify-center rounded-full glass-pill backdrop-blur-md text-[var(--text-primary)]"
            title="Back"
          >
            <ArrowLeft className="h-4 w-4" />
          </button>
        ) : (
          <div className="w-9" />
        )}

        <button
          type="button"
          onClick={onBackMobile || (() => window.history.back())}
          className="inline-flex items-center gap-1.5 rounded-full glass-pill backdrop-blur-md px-4 py-1.5 text-[12.5px] font-medium text-[var(--text-primary)]"
        >
          <X className="h-3.5 w-3.5" /> Close chat
        </button>

        {!isTerminated ? (
          <button
            type="button"
            onClick={openVoiceAndListen}
            className="flex h-9 w-9 items-center justify-center rounded-full glass-pill backdrop-blur-md text-[var(--text-primary)]"
            title="Voice mode"
          >
            <Mic className="h-4 w-4 text-accent-brand" />
          </button>
        ) : (
          <div className="w-9" />
        )}
      </div>

      {/* Mobile Renameable Chat Title Strip */}
      {allowRename && (
        <div className="flex md:hidden shrink-0 items-center justify-center px-4 pb-2">
          {editingTitle ? (
            <div className="flex w-full max-w-xs items-center rounded-full glass-pill px-3 py-1">
              <InlineTitleEditor
                value={displayTitle}
                onSave={handleRenameTitle}
                onCancel={() => setEditingTitle(false)}
                inputClassName="min-w-0 flex-1 bg-transparent px-1 py-0.5 text-[12px] font-semibold text-[var(--text-primary)] outline-none"
              />
            </div>
          ) : (
            <button
              type="button"
              onClick={() => setEditingTitle(true)}
              className="inline-flex max-w-[80vw] items-center gap-1.5 rounded-full px-3 py-0.5 text-[11.5px] font-medium text-[var(--text-secondary)] hover:text-[var(--text-primary)] transition"
              title="Rename chat"
            >
              <span className="truncate">{displayTitle}</span>
              <Pencil className="h-3 w-3 shrink-0 opacity-70" />
            </button>
          )}
        </div>
      )}

      {/* Desktop Frosted Glass Header */}
      <div className="hidden md:flex shrink-0 items-center justify-between gap-2 border-b border-[var(--border-subtle)] glass-panel rounded-none border-x-0 border-t-0 px-5 py-2.5">
        <div className={`flex items-center gap-2.5 min-w-0 ${allowRename && editingTitle ? "flex-1 max-w-md" : ""}`}>
          <div className="min-w-0 flex-1">
            {allowRename && editingTitle ? (
              <InlineTitleEditor
                value={displayTitle}
                onSave={handleRenameTitle}
                onCancel={() => setEditingTitle(false)}
                inputClassName="min-w-0 flex-1 rounded-lg glass-subtle px-2.5 py-1 text-[13.5px] font-semibold text-[var(--text-primary)] outline-none ring-1 ring-[#e15a56]/40"
              />
            ) : allowRename ? (
              <div className="group flex items-center gap-1.5 min-w-0">
                <button
                  type="button"
                  onClick={() => setEditingTitle(true)}
                  className="truncate text-left text-[14px] font-semibold text-[var(--text-primary)] leading-tight hover:text-accent-brand transition"
                  title="Rename chat"
                >
                  {displayTitle}
                </button>
                <button
                  type="button"
                  onClick={() => setEditingTitle(true)}
                  className="flex h-5 w-5 shrink-0 items-center justify-center rounded-md text-[var(--text-muted)] opacity-60 hover:opacity-100 hover:bg-black/5 dark:hover:bg-white/10 transition"
                  title="Rename chat"
                  aria-label="Rename chat"
                >
                  <Pencil className="h-3 w-3" />
                </button>
              </div>
            ) : (
              <h2 className="truncate text-[14px] font-semibold text-[var(--text-primary)] leading-tight">
                {displayTitle}
              </h2>
            )}
            <p className="truncate text-[11px] text-[var(--text-secondary)]">
              {isTerminated
                ? "Read-only"
                : anyPeerOnline
                ? "Active now"
                : subtitle || "Connected"}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          {!isTerminated && (
            <button
              type="button"
              onClick={openVoiceAndListen}
              className="flex h-8 w-8 items-center justify-center rounded-full glass-pill text-[var(--text-primary)]"
              title="Voice mode"
            >
              <PhoneCall className="h-3.5 w-3.5" />
            </button>
          )}

          {!hideAiToggle && !isTerminated && (
            <button
              type="button"
              onClick={toggleAiParticipation}
              className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-semibold border transition ${
                !aiEnabled
                  ? "border-[var(--border-subtle)] glass-pill text-[var(--text-muted)]"
                  : "border-[#db4c8a]/30 bg-[#db4c8a]/12 text-accent-brand"
              }`}
              title={aiEnabled ? "Pause AI" : "Resume AI"}
            >
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  !aiEnabled ? "bg-slate-400" : aiStateLabel === "silent" ? "bg-amber-400" : "bg-[#f25f64]"
                }`}
              />
              <span>{!aiEnabled ? "Paused" : aiStateLabel === "silent" ? "Silent" : "NIA"}</span>
              {aiEnabled ? <Pause className="h-3 w-3" /> : <Play className="h-3 w-3" />}
            </button>
          )}

          {onInviteClick && !isTerminated && (
            <button
              type="button"
              onClick={onInviteClick}
              className="flex h-8 items-center gap-1.5 rounded-full glass-pill px-3 text-[11.5px] font-semibold text-[var(--text-primary)]"
            >
              <UserPlus className="h-3.5 w-3.5" />
              <span>Invite</span>
            </button>
          )}

          {!isTerminated && (
            <button
              type="button"
              onClick={() => setConfirmEndOpen(true)}
              className="flex h-8 items-center gap-1 rounded-full bg-rose-500/12 border border-rose-500/25 px-2.5 text-[11.5px] font-semibold text-accent-rose hover:bg-rose-500/20 transition"
              title="End conversation"
            >
              <PowerOff className="h-3.5 w-3.5" />
              <span>End</span>
            </button>
          )}

          {isTerminated && (
            <span className="inline-flex items-center gap-1 rounded-full glass-pill px-2.5 py-1 text-[11px] font-medium text-[var(--text-muted)]">
              <Lock className="h-3 w-3" /> Ended
            </span>
          )}
        </div>
      </div>

      {/* Fast Scrolling Messages Stream (zero per-bubble blur!) */}
      <div
        ref={scrollRef}
        className="flex-1 min-h-0 scroll-y-touch pl-3.5 pr-4 sm:px-6 py-4 space-y-3.5"
      >
        {loading ? (
          <div className="py-12 text-center text-xs text-[var(--text-muted)]">Loading conversation...</div>
        ) : messages.length === 0 ? (
          <div className="mx-auto my-12 max-w-sm text-center space-y-2">
            <div className="text-sm font-semibold text-[var(--text-primary)]">Start writing whenever you&apos;re ready</div>
            <p className="text-xs text-[var(--text-muted)]">
              NIA responds quickly and concisely — ask for more detail anytime.
            </p>
          </div>
        ) : (
          messages.map((m) => (
            <MessageRow
              key={m.id}
              m={m}
              isMine={m.sender_user_id === user?.id && m.sender_type === "user"}
              replyParent={m.reply_to_id ? messagesById.get(m.reply_to_id) : undefined}
              isEditing={editingId === m.id}
              editDraft={editingId === m.id ? editDraft : ""}
              whyOpen={!!whyOpen[m.id]}
              feedbackLabel={m.metadata_json?.intervention_id ? feedbackSent[m.metadata_json.intervention_id] : undefined}
              isTerminated={isTerminated}
              onToggleWhy={handleToggleWhy}
              onFeedback={submitFeedback}
              onReaction={handleReaction}
              onReply={handleReply}
              onStartEdit={handleStartEdit}
              onEditDraftChange={setEditDraft}
              onSaveEdit={handleSaveEdit}
              onCancelEdit={handleCancelEdit}
              onDelete={handleDelete}
            />
          ))
        )}

        <AnimatePresence>{aiThinking && <HarmonyWorkingAnimation />}</AnimatePresence>

        {typingUser && (
          <div className="flex items-center gap-2 text-xs text-[var(--text-muted)] px-1">
            <span className="flex gap-1">
              <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-[#e15a56]" />
              <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-[#e15a56] [animation-delay:120ms]" />
              <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-[#e15a56] [animation-delay:240ms]" />
            </span>
            {typingUser}...
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      {/* Pinned Frosted Glass Pill Composer (mobile Screen 3 + desktop glass!) */}
      <div className="shrink-0 bg-transparent md:border-t md:border-[var(--border-subtle)] md:glass-panel md:rounded-none md:border-x-0 md:border-b-0 px-3.5 sm:px-5 pt-2 safe-bottom">
        {isTerminated ? (
          <div className="mb-2 flex items-center justify-center gap-2 rounded-full glass-subtle py-2.5 px-4 text-xs text-[var(--text-secondary)]">
            <Lock className="h-3.5 w-3.5" /> This conversation is closed and read-only.
          </div>
        ) : (
          <div className="mx-auto max-w-4xl pb-1.5">
            {errorMsg && (
              <div className="mb-2 flex items-center justify-between gap-2 rounded-xl bg-rose-500/12 px-3 py-1.5 text-xs text-accent-rose border border-rose-500/25">
                <span>{errorMsg}</span>
                <button type="button" onClick={() => loadMessages(false)} className="underline font-semibold">
                  Retry
                </button>
              </div>
            )}
            {replyTo && (
              <div className="mb-2 flex items-center justify-between rounded-xl glass-subtle px-3 py-1.5 text-xs">
                <span className="truncate text-[var(--text-secondary)]">
                  Replying to <strong>{replyTo.sender_name}</strong>: {replyTo.content}
                </span>
                <button type="button" onClick={() => setReplyTo(null)} className="text-accent-rose font-semibold ml-2">
                  Cancel
                </button>
              </div>
            )}
            {emojiOpen && (
              <div className="mb-2 flex flex-wrap gap-1 rounded-2xl glass-modal p-2">
                {COMPOSER_EMOJIS.map((em) => (
                  <button
                    key={em}
                    type="button"
                    onClick={() => {
                      setInput((prev) => prev + em);
                      setEmojiOpen(false);
                    }}
                    className="rounded-lg px-2 py-1 text-base hover:bg-black/10 dark:hover:bg-white/10 transition"
                  >
                    {em}
                  </button>
                ))}
              </div>
            )}

            <form
              onSubmit={handleSubmit}
              className="flex items-center gap-2 rounded-full glass-surface-strong px-3.5 py-2 min-h-[54px]"
            >
              <button
                type="button"
                onClick={() => setEmojiOpen((v) => !v)}
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-[var(--text-secondary)] hover:bg-black/5 dark:hover:bg-white/10 transition"
                title="Emoji"
              >
                <Smile className="h-4 w-4" />
              </button>

              <textarea
                rows={1}
                maxLength={6000}
                value={input}
                disabled={inputLocked}
                onChange={(e) => {
                  setInput(e.target.value);
                  const now = Date.now();
                  if (now - lastTypingSentRef.current > 1400) {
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
                placeholder={voiceListening ? "Listening..." : frozen ? "Paused for safety..." : placeholder}
                className="flex-1 resize-none bg-transparent px-2 py-1.5 text-[15px] text-[var(--text-primary)] placeholder:text-[var(--text-muted)] outline-none max-h-32"
              />

              {!hideAiToggle && !inputLocked && (
                <button
                  type="button"
                  onClick={askHarmonyNow}
                  disabled={sending}
                  className="hidden sm:inline-flex h-8 shrink-0 items-center gap-1 rounded-full bg-[#db4c8a]/12 border border-[#db4c8a]/25 px-2.5 text-[11px] font-semibold text-accent-brand hover:bg-[#db4c8a]/20 disabled:opacity-40 transition"
                >
                  <Sparkles className="h-3 w-3" />
                  <span>Ask AI</span>
                </button>
              )}

              <button
                type="button"
                onClick={openVoiceAndListen}
                disabled={inputLocked}
                className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-full transition ${
                  voiceListening ? "harmony-cta-gradient" : "text-[var(--text-secondary)] hover:bg-black/5 dark:hover:bg-white/10"
                }`}
                title="Open voice mode"
              >
                {voiceListening ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
              </button>

              <button
                type="submit"
                disabled={inputLocked || !input.trim()}
                className="harmony-cta-gradient flex h-9 w-9 shrink-0 items-center justify-center rounded-full disabled:opacity-35 disabled:shadow-none"
                title="Send"
              >
                <ArrowUp className="h-4 w-4" strokeWidth={2.4} />
              </button>
            </form>
          </div>
        )}
      </div>

      <AnimatePresence>
        {voiceOverlayOpen && (
          <VoiceHarmonyOverlay
            open={voiceOverlayOpen}
            listening={voiceListening}
            waitingToSubmit={voiceWaitingToSubmit}
            thinking={aiThinking || sending}
            speaking={voiceSpeaking}
            autoSpeak={voiceAutoSpeak}
            supported={voiceSupported}
            paused={voicePaused}
            transcript={voiceTranscript}
            voiceError={voiceError}
            lang={voiceLang}
            lastAiReply={lastAiReply}
            onChangeLang={(next) => {
              setVoiceLang(next);
              clearVoiceError();
            }}
            onToggleListen={handleVoiceOverlayToggleListen}
            onTogglePause={handleVoiceOverlayTogglePause}
            onToggleAutoSpeak={() => setVoiceAutoSpeak((v) => !v)}
            onSendTranscript={() => {
              const spoken = voiceTranscript.trim();
              stopListening(true);
              resetTranscript();
              if (spoken) {
                const payload = hideAiToggle ? spoken : `@nia ${spoken}`;
                sendMessageText(payload, true);
              }
            }}
            onSendTypedCommand={(text) => {
              window.clearTimeout(autoResumeVoiceRef.current);
              stopListening(true);
              clearVoiceError();
              resetTranscript();
              primeAudio();
              const payload = hideAiToggle ? text : `@nia ${text}`;
              sendMessageText(payload, true);
            }}
            onClose={() => {
              window.clearTimeout(autoResumeVoiceRef.current);
              pausedByUserRef.current = true;
              setVoicePaused(false);
              stopAllVoice();
              setVoiceOverlayOpen(false);
              onVoiceClosed?.();
            }}
          />
        )}
      </AnimatePresence>

      {confirmEndOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4 backdrop-blur-sm">
          <div className="w-full max-w-sm max-h-[calc(100dvh-2rem)] scroll-y-touch rounded-3xl glass-modal p-6 space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-base font-semibold flex items-center gap-2 text-[var(--text-primary)]">
                <PowerOff className="h-4 w-4 text-accent-rose" /> End Conversation?
              </h3>
              <button type="button" onClick={() => setConfirmEndOpen(false)} className="text-[var(--text-secondary)] hover:text-[var(--text-primary)]">
                <X className="h-4 w-4" />
              </button>
            </div>
            <p className="text-xs leading-relaxed text-[var(--text-secondary)]">
              This closes the chat for all participants. History remains read-only.
            </p>
            <div className="flex gap-2 justify-end">
              <button type="button" onClick={() => setConfirmEndOpen(false)} className="rounded-full glass-pill px-4 py-2 text-xs font-semibold">
                Cancel
              </button>
              <button
                type="button"
                onClick={confirmTerminate}
                disabled={ending}
                className="rounded-full bg-rose-600 px-4 py-2 text-xs font-semibold text-white disabled:opacity-50"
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
