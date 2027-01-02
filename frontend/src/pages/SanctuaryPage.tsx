import React, { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { ArrowUp, BookOpen, Heart, Lock, Mic, Pencil, Plus, Smile, Sparkles, Trash2 } from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { ChatWorkspace } from "../components/chat/ChatWorkspace";
import { InlineTitleEditor } from "../components/chat/InlineTitleEditor";
import { useToast } from "../context/ToastContext";
import { useWS } from "../context/WebSocketContext";
import { parseUtcDate } from "../lib/dateUtils";
import { api } from "../lib/api";
import { CheckIn, JournalEntry, PersonalInsight, RoomSummary } from "../lib/types";

const MOODS = ["Calm", "Reflective", "Hopeful", "Anxious", "Frustrated", "Hurt", "Overwhelmed", "Grateful"];

export const SanctuaryPage: React.FC = () => {
  const { showToast } = useToast();
  const { subscribe } = useWS();
  const [searchParams, setSearchParams] = useSearchParams();
  const initialParamRoom = searchParams.get("room") || "";
  const [tab, setTab] = useState<"chat" | "checkin" | "journal">("chat");
  const [sessions, setSessions] = useState<RoomSummary[]>([]);
  const [activeRoomId, setActiveRoomId] = useState<string>(initialParamRoom);
  const [mobileShowChat, setMobileShowChat] = useState(!!initialParamRoom);
  const activeRoomIdRef = useRef<string>(initialParamRoom);
  activeRoomIdRef.current = activeRoomId;
  const paramRoomRef = useRef<string>(initialParamRoom);
  paramRoomRef.current = searchParams.get("room") || "";

  const [prompts, setPrompts] = useState<string[]>([]);
  const [checkins, setCheckins] = useState<CheckIn[]>([]);
  const [journals, setJournals] = useState<JournalEntry[]>([]);
  const [insights, setInsights] = useState<PersonalInsight[]>([]);
  const [quickDraft, setQuickDraft] = useState("");
  const [creating, setCreating] = useState(false);
  const [editingRoomId, setEditingRoomId] = useState<string | null>(null);

  const [mood, setMood] = useState("Reflective");
  const [intensity, setIntensity] = useState(5);
  const [energy, setEnergy] = useState(5);
  const [ciNote, setCiNote] = useState("");

  const [jTitle, setJTitle] = useState("");
  const [jPrompt, setJPrompt] = useState("");
  const [jContent, setJContent] = useState("");
  const [jBusy, setJBusy] = useState(false);

  const sessionRefreshTimerRef = useRef<number | undefined>(undefined);

  // Lightweight refresh for ONLY sessions list (eliminates 5-call refetch storm on every message!)
  const refreshSessionsOnly = useCallback(async () => {
    try {
      const sess = await api.get<RoomSummary[]>("/api/sanctuary/sessions");
      setSessions(sess);
      const target = paramRoomRef.current || activeRoomIdRef.current;
      if (target && sess.some((s) => s.id === target)) {
        setActiveRoomId(target);
      } else if (sess.length > 0 && !activeRoomIdRef.current) {
        setActiveRoomId(sess[0].id);
      }
    } catch {
      // ignore transient error
    }
  }, []);

  const loadAll = useCallback(async () => {
    try {
      const [sess, pr, cis, jrs, ins] = await Promise.all([
        api.get<RoomSummary[]>("/api/sanctuary/sessions"),
        api.get<string[]>("/api/sanctuary/prompts"),
        api.get<CheckIn[]>("/api/sanctuary/checkins"),
        api.get<JournalEntry[]>("/api/sanctuary/journals"),
        api.get<PersonalInsight[]>("/api/sanctuary/insights"),
      ]);
      setSessions(sess);
      setPrompts(pr);
      setCheckins(cis);
      setJournals(jrs);
      setInsights(ins);
      const target = paramRoomRef.current || activeRoomIdRef.current;
      if (target && sess.some((s) => s.id === target)) {
        setActiveRoomId(target);
      } else if (sess.length > 0) {
        setActiveRoomId(sess[0].id);
      } else {
        setActiveRoomId("");
      }
    } catch {
      // ignore transient error
    }
  }, []);

  useEffect(() => {
    const paramRoom = searchParams.get("room") || "";
    if (paramRoom && paramRoom !== activeRoomIdRef.current) {
      setActiveRoomId(paramRoom);
      setMobileShowChat(true);
    }
  }, [searchParams]);

  useEffect(() => {
    loadAll();
    const unsub = subscribe((ev) => {
      if (ev.type === "ws_reconnected") {
        refreshSessionsOnly();
      } else if (ev.type === "room_title_updated" && ev.room_id && typeof ev.title === "string") {
        setSessions((prev) =>
          prev.map((s) => (s.id === ev.room_id ? { ...s, title: ev.title } : s))
        );
      } else if (ev.type === "message" || ev.type === "session_terminated") {
        // Debounce session preview refresh so bursts never hammer the API
        window.clearTimeout(sessionRefreshTimerRef.current);
        sessionRefreshTimerRef.current = window.setTimeout(() => {
          refreshSessionsOnly();
        }, 450);
      }
    });
    return () => {
      unsub();
      window.clearTimeout(sessionRefreshTimerRef.current);
    };
  }, [loadAll, refreshSessionsOnly, subscribe]);

  const createSession = async (options?: {
    starterPrompt?: string;
    initialMessage?: string;
    withVoice?: boolean;
  }) => {
    if (creating) return;
    const starterPrompt = options?.starterPrompt;
    const initialMessage = options?.initialMessage?.trim() || "";
    const withVoice = !!options?.withVoice;
    setCreating(true);
    try {
      const created = await api.post<RoomSummary>("/api/sanctuary/sessions", {
        mode: "reflect",
        ...(starterPrompt ? { starter_prompt: starterPrompt } : {}),
        ...(initialMessage ? { initial_message: initialMessage } : {}),
        async_ai: true,
      });
      setQuickDraft("");
      setSessions((p) => [created, ...p]);
      setActiveRoomId(created.id);
      setSearchParams(withVoice ? { room: created.id, voice: "1" } : { room: created.id });
      setTab("chat");
      setMobileShowChat(true);
    } catch (e: any) {
      showToast(e.message || "Could not create session", "error");
    } finally {
      setCreating(false);
    }
  };

  const renameSession = async (roomId: string, nextTitle: string) => {
    try {
      const res = await api.patch<{ room_id: string; title: string }>(
        `/api/messaging/rooms/${roomId}/title`,
        { title: nextTitle }
      );
      const updated = res.title || nextTitle;
      setSessions((prev) => prev.map((s) => (s.id === roomId ? { ...s, title: updated } : s)));
      setEditingRoomId(null);
      showToast("Chat renamed");
    } catch (err: any) {
      showToast(err.message || "Could not rename conversation.", "error");
      throw err;
    }
  };

  const generateInsight = async () => {
    if (!activeRoomId) return;
    try {
      const ins = await api.post<PersonalInsight>(`/api/sanctuary/sessions/${activeRoomId}/insights`);
      setInsights((p) => [ins, ...p]);
      showToast("Saved personal reflection summary");
    } catch (e: any) {
      showToast(e.message || "Send a message first to summarize", "info");
    }
  };

  const submitCheckin = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const res = await api.post<CheckIn>("/api/sanctuary/checkins", {
        mood_label: mood,
        intensity,
        energy_level: energy,
        note: ciNote,
        tags: [],
      });
      setCheckins((p) => [res, ...p]);
      setCiNote("");
      showToast("Check-in saved");
    } catch (err: any) {
      showToast(err.message || "Could not save check-in.", "error");
    }
  };

  const submitJournal = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!jTitle.trim() || !jContent.trim()) {
      showToast("Please add both a title and entry text.", "error");
      return;
    }
    setJBusy(true);
    try {
      const res = await api.post<JournalEntry>("/api/sanctuary/journals", {
        title: jTitle.trim(),
        prompt_used: jPrompt,
        content: jContent.trim(),
        mood_tag: mood.toLowerCase(),
        request_ai_reflection: true,
      });
      setJournals((p) => [res, ...p]);
      setJTitle("");
      setJContent("");
      setJPrompt("");
      showToast("Private journal entry saved");
    } catch (err: any) {
      showToast(err.message || "Could not save journal entry.", "error");
    } finally {
      setJBusy(false);
    }
  };

  const deleteJournal = async (id: string) => {
    try {
      await api.delete(`/api/sanctuary/journals/${id}`);
      setJournals((p) => p.filter((j) => j.id !== id));
      showToast("Entry removed", "info");
    } catch (err: any) {
      showToast(err.message || "Could not remove entry.", "error");
    }
  };

  const activeSession = sessions.find((s) => s.id === activeRoomId);

  const rightPanel = (
    <div className="space-y-4">
      <div className="rounded-2xl bg-emerald-500/[0.08] border border-emerald-600/15 p-3.5 text-xs">
        <div className="flex items-center gap-1.5 font-semibold text-emerald-700 dark:text-emerald-400">
          <Lock className="h-3.5 w-3.5" /> Strictly Private
        </div>
        <p className="mt-1 text-[var(--text-secondary)] leading-relaxed">
          Everything here belongs solely to you and never enters shared conversations.
        </p>
      </div>

      <div className="space-y-2">
        <div className="px-1 text-[11px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
          Prompts
        </div>
        <div className="space-y-1.5">
          {prompts.map((p, i) => (
            <button
              key={i}
              onClick={() => createSession({ starterPrompt: p })}
              className="w-full rounded-xl glass-subtle p-2.5 text-left text-xs text-[var(--text-secondary)] hover:bg-white/90 dark:hover:bg-white/10 hover:text-[var(--text-primary)] transition"
            >
              {p}
            </button>
          ))}
        </div>
      </div>

      <div className="space-y-2 pt-2 border-t border-[var(--border-subtle)]">
        <div className="flex items-center justify-between px-1">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">Insights</span>
          {activeRoomId && (
            <button onClick={generateInsight} className="text-[11px] font-semibold text-accent-brand hover:underline">
              + Summarize
            </button>
          )}
        </div>
        {insights.length === 0 ? (
          <p className="px-1 text-xs text-[var(--text-muted)]">Tap + Summarize to capture takeaways.</p>
        ) : (
          insights.slice(0, 4).map((ins) => (
            <div key={ins.id} className="rounded-xl glass-subtle p-2.5 space-y-1">
              <div className="text-xs font-semibold">{ins.title}</div>
              <p className="text-[11px] text-[var(--text-secondary)] leading-relaxed">{ins.summary}</p>
            </div>
          ))
        )}
      </div>
    </div>
  );

  return (
    <AppShell
      rightPanel={rightPanel}
      rightPanelTitle="Insights"
      mobileFullScreenChat={tab === "chat" && mobileShowChat && !!activeRoomId}
      noScroll={true}
    >
      <div className="flex h-full min-h-0 flex-col">
        {/* Clean Minimal Sub-Header */}
        <div
          className={`shrink-0 flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border-subtle)] px-4 sm:px-5 py-2.5 ${
            tab === "chat" && mobileShowChat && activeRoomId ? "hidden md:flex" : "flex"
          }`}
        >
          <div>
            <h1 className="text-[15px] font-semibold tracking-tight">Private Sanctuary</h1>
            <p className="text-[11px] text-[var(--text-muted)]">Your quiet space with NIA · Namastey Intelligence Assistant</p>
          </div>

          <div className="flex items-center gap-0.5 rounded-full bg-black/[0.05] dark:bg-white/10 p-0.5 text-[11.5px] font-medium md:mr-24">
            {[
              { id: "chat", label: "Chat", icon: Sparkles },
              { id: "checkin", label: "Check-In", icon: Smile },
              { id: "journal", label: "Journal", icon: BookOpen },
            ].map((t) => {
              const Icon = t.icon;
              return (
                <button
                  key={t.id}
                  onClick={() => setTab(t.id as any)}
                  className={`flex items-center gap-1.5 rounded-full px-3 py-1 transition ${
                    tab === t.id
                      ? "bg-white dark:bg-white/20 text-[#111114] dark:text-white shadow-sm font-semibold"
                      : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                  }`}
                >
                  <Icon className="h-3.5 w-3.5" /> {t.label}
                </button>
              );
            })}
          </div>
        </div>

        {/* CHAT TAB */}
        {tab === "chat" && (
          <div className="flex flex-1 min-h-0 overflow-hidden">
            {/* Clean Session Rail (visible on mobile only when user has chats; zero confusing title input box!) */}
            <div
              className={`w-full md:w-72 shrink-0 flex-col border-r border-[var(--border-subtle)] p-3 gap-2.5 min-h-0 ${
                sessions.length === 0 || (mobileShowChat && activeRoomId) ? "hidden md:flex" : "flex"
              }`}
            >
              <div className="flex gap-1.5 shrink-0">
                <button
                  type="button"
                  onClick={() => createSession()}
                  disabled={creating}
                  className="harmony-cta-gradient flex flex-1 h-9 items-center justify-center gap-1.5 rounded-xl text-xs font-semibold disabled:opacity-50"
                  title="Start a new private chat"
                >
                  <Plus className="h-4 w-4" /> New Chat
                </button>
                <button
                  type="button"
                  onClick={() => createSession({ withVoice: true })}
                  disabled={creating}
                  className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl glass-pill text-[var(--text-primary)] hover:text-accent-brand disabled:opacity-50 transition"
                  title="Start a voice chat"
                  aria-label="Start a voice chat"
                >
                  <Mic className="h-4 w-4" />
                </button>
              </div>

              <div className="flex-1 min-h-0 scroll-y-touch space-y-1 pr-0.5">
                {sessions.length === 0 ? (
                  <p className="px-2 py-8 text-center text-xs text-[var(--text-muted)]">
                    No reflections yet. Start chatting on the right.
                  </p>
                ) : (
                  sessions.map((s) => {
                    const selected = activeRoomId === s.id;
                    const isEditing = editingRoomId === s.id;
                    return (
                      <div
                        key={s.id}
                        role="button"
                        tabIndex={0}
                        onClick={() => {
                          if (isEditing) return;
                          setActiveRoomId(s.id);
                          setSearchParams({ room: s.id }, { replace: true });
                          setMobileShowChat(true);
                        }}
                        onKeyDown={(e) => {
                          if (!isEditing && (e.key === "Enter" || e.key === " ")) {
                            e.preventDefault();
                            setActiveRoomId(s.id);
                            setSearchParams({ room: s.id }, { replace: true });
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
                              value={s.title}
                              onSave={(next) => renameSession(s.id, next)}
                              onCancel={() => setEditingRoomId(null)}
                            />
                          ) : (
                            <>
                              <div className="truncate text-[12.5px] font-semibold text-[var(--text-primary)]">
                                {s.title}
                              </div>
                              <button
                                type="button"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  setEditingRoomId(s.id);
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
                            </>
                          )}
                        </div>
                        <div className="truncate text-[11px] text-[var(--text-muted)] mt-0.5">
                          {s.last_message_preview || "Start reflecting"}
                        </div>
                      </div>
                    );
                  })
                )}
              </div>
            </div>

            {/* Active Chat Area (shows direct live composer when no session exists yet on BOTH mobile and desktop!) */}
            <div
              className={`flex-1 min-w-0 min-h-0 flex-col ${
                sessions.length === 0 || (mobileShowChat && activeRoomId) ? "flex" : "hidden md:flex"
              }`}
            >
              {activeRoomId ? (
                <ChatWorkspace
                  roomId={activeRoomId}
                  title={activeSession?.title || "Private Reflection"}
                  subtitle="Private · Only visible to you"
                  frozen={!!activeSession?.is_frozen_for_safety}
                  terminated={!!activeSession?.is_terminated}
                  allowRename={true}
                  onBackMobile={() => setMobileShowChat(false)}
                  onTerminate={async () => {
                    await api.post(`/api/messaging/rooms/${activeRoomId}/terminate`);
                    await refreshSessionsOnly();
                  }}
                  onTitleChanged={(newTitle) => {
                    setSessions((prev) =>
                      prev.map((s) => (s.id === activeRoomId ? { ...s, title: newTitle } : s))
                    );
                  }}
                  hideAiToggle={true}
                  autoOpenVoice={searchParams.get("voice") === "1"}
                  onVoiceClosed={() => {
                    if (searchParams.get("voice") === "1") {
                      setSearchParams({ room: activeRoomId }, { replace: true });
                    }
                  }}
                  placeholder="Write whatever is on your mind..."
                />
              ) : (
                <div className="flex h-full min-h-0 flex-col justify-between p-4 sm:p-6">
                  <div className="my-auto flex flex-col items-center justify-center text-center space-y-3 px-2">
                    <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-white/80 dark:bg-white/10 shadow-sm border border-[var(--border-subtle)]">
                      <Sparkles className="h-5 w-5 text-accent-brand" />
                    </div>
                    <h2 className="text-lg font-semibold tracking-tight">A quiet space just for you</h2>
                    <p className="max-w-xs text-xs text-[var(--text-secondary)] leading-relaxed">
                      Type anything below or tap the mic — NIA answers right away and saves your chat privately.
                    </p>
                  </div>

                  <form
                    onSubmit={(e) => {
                      e.preventDefault();
                      if (!quickDraft.trim() || creating) return;
                      void createSession({ initialMessage: quickDraft.trim() });
                    }}
                    className="mx-auto flex w-full max-w-2xl items-center gap-2 rounded-full glass-surface-strong px-4 py-2 min-h-[54px]"
                  >
                    <textarea
                      rows={1}
                      maxLength={6000}
                      value={quickDraft}
                      disabled={creating}
                      onChange={(e) => setQuickDraft(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" && !e.shiftKey) {
                          e.preventDefault();
                          if (quickDraft.trim() && !creating) {
                            void createSession({ initialMessage: quickDraft.trim() });
                          }
                        }
                      }}
                      enterKeyHint="send"
                      placeholder="Ask NIA anything privately..."
                      className="flex-1 resize-none bg-transparent px-1 py-1.5 text-[15px] text-[var(--text-primary)] placeholder:text-[var(--text-muted)] outline-none max-h-32"
                    />
                    <button
                      type="button"
                      onClick={() => createSession({ initialMessage: quickDraft.trim() || undefined, withVoice: true })}
                      disabled={creating}
                      className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full text-[var(--text-secondary)] hover:bg-black/5 dark:hover:bg-white/10 disabled:opacity-40 transition"
                      title="Open voice mode"
                      aria-label="Open voice mode"
                    >
                      <Mic className="h-4 w-4" />
                    </button>
                    <button
                      type="submit"
                      disabled={creating || !quickDraft.trim()}
                      className="harmony-cta-gradient flex h-9 w-9 shrink-0 items-center justify-center rounded-full disabled:opacity-35 disabled:shadow-none"
                      title="Send"
                      aria-label="Send"
                    >
                      <ArrowUp className="h-4 w-4" strokeWidth={2.4} />
                    </button>
                  </form>
                </div>
              )}
            </div>
          </div>
        )}

        {/* CHECK-IN TAB */}
        {tab === "checkin" && (
          <div className="flex-1 min-h-0 scroll-y-touch p-4 sm:p-6">
            <div className="mx-auto max-w-3xl grid gap-5 md:grid-cols-2">
              <form onSubmit={submitCheckin} className="rounded-2xl glass-card p-5 space-y-4">
                <h2 className="text-sm font-semibold flex items-center gap-2">
                  <Heart className="h-4 w-4 text-rose-500" /> How are you arriving today?
                </h2>
                <div className="flex flex-wrap gap-1.5">
                  {MOODS.map((m) => (
                    <button
                      type="button"
                      key={m}
                      onClick={() => setMood(m)}
                      className={`rounded-full px-3 py-1 text-xs font-medium border transition ${
                        mood === m
                          ? "border-[#141418] bg-[#141418] text-white dark:border-white dark:bg-white dark:text-[#141418]"
                          : "border-[var(--border-subtle)] bg-white/60 dark:bg-white/5 text-[var(--text-secondary)]"
                      }`}
                    >
                      {m}
                    </button>
                  ))}
                </div>
                <div>
                  <label className="flex justify-between text-xs text-[var(--text-secondary)] mb-1">
                    <span>Intensity</span>
                    <span className="font-semibold text-[var(--text-primary)]">{intensity}/10</span>
                  </label>
                  <input type="range" min={1} max={10} value={intensity} onChange={(e) => setIntensity(+e.target.value)} className="w-full accent-[#e15a56]" />
                </div>
                <div>
                  <label className="flex justify-between text-xs text-[var(--text-secondary)] mb-1">
                    <span>Energy</span>
                    <span className="font-semibold text-[var(--text-primary)]">{energy}/10</span>
                  </label>
                  <input type="range" min={1} max={10} value={energy} onChange={(e) => setEnergy(+e.target.value)} className="w-full accent-[#7c3aed]" />
                </div>
                <textarea
                  rows={3}
                  value={ciNote}
                  onChange={(e) => setCiNote(e.target.value)}
                  placeholder="Optional note to yourself..."
                  className="w-full rounded-xl bg-black/[0.04] dark:bg-white/[0.06] p-3 text-sm outline-none"
                />
                <button type="submit" className="w-full rounded-full bg-[#141418] dark:bg-white py-2.5 text-xs font-semibold text-white dark:text-[#141418]">
                  Save Check-In
                </button>
              </form>

              <div className="space-y-2.5">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-muted)]">Recent Check-Ins</h3>
                {checkins.map((c) => (
                  <div key={c.id} className="rounded-2xl glass-card p-3.5 space-y-1">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-sm text-accent-brand">{c.mood_label}</span>
                      <span className="text-[11px] text-[var(--text-muted)]">
                        {(parseUtcDate(c.created_at) || new Date(c.created_at)).toLocaleDateString()}
                      </span>
                    </div>
                    <div className="text-xs text-[var(--text-secondary)]">
                      Intensity {c.intensity}/10 · Energy {c.energy_level}/10
                    </div>
                    {c.note && <p className="text-xs pt-1">{c.note}</p>}
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}

        {/* JOURNAL TAB */}
        {tab === "journal" && (
          <div className="flex-1 min-h-0 scroll-y-touch p-4 sm:p-6">
            <div className="mx-auto max-w-4xl grid gap-5 md:grid-cols-2">
              <form onSubmit={submitJournal} className="rounded-2xl glass-card p-5 space-y-3">
                <h2 className="text-sm font-semibold flex items-center gap-2">
                  <BookOpen className="h-4 w-4 text-accent-brand" /> Private Journal
                </h2>
                <input
                  required
                  value={jTitle}
                  onChange={(e) => setJTitle(e.target.value)}
                  placeholder="Entry title..."
                  className="w-full rounded-xl bg-black/[0.04] dark:bg-white/[0.06] px-3.5 py-2 text-sm outline-none"
                />
                <select
                  value={jPrompt}
                  onChange={(e) => setJPrompt(e.target.value)}
                  className="w-full rounded-xl bg-black/[0.04] dark:bg-white/[0.06] px-3 py-2 text-xs outline-none"
                >
                  <option value="">Optional prompt...</option>
                  {prompts.map((p, i) => (
                    <option key={i} value={p}>{p}</option>
                  ))}
                </select>
                <textarea
                  required
                  rows={6}
                  value={jContent}
                  onChange={(e) => setJContent(e.target.value)}
                  placeholder="Write freely..."
                  className="w-full rounded-xl bg-black/[0.04] dark:bg-white/[0.06] p-3.5 text-sm outline-none"
                />
                <button
                  type="submit"
                  disabled={jBusy}
                  className="w-full rounded-full bg-[#141418] dark:bg-white py-2.5 text-xs font-semibold text-white dark:text-[#141418] disabled:opacity-50"
                >
                  {jBusy ? "Reflecting..." : "Save Private Entry"}
                </button>
              </form>

              <div className="space-y-2.5">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-muted)]">Saved Entries</h3>
                {journals.map((j) => (
                  <div key={j.id} className="rounded-2xl glass-card p-4 space-y-2">
                    <div className="flex items-start justify-between">
                      <div>
                        <div className="font-semibold text-sm">{j.title}</div>
                        <div className="text-[11px] text-[var(--text-muted)]">
                          {(parseUtcDate(j.created_at) || new Date(j.created_at)).toLocaleString()}
                        </div>
                      </div>
                      <button onClick={() => deleteJournal(j.id)} className="text-[var(--text-muted)] hover:text-rose-500">
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>
                    <p className="text-xs leading-relaxed whitespace-pre-line">{j.content}</p>
                    {j.ai_reflection && (
                      <div className="rounded-xl bg-[#e15a56]/[0.07] border border-[#e15a56]/20 p-3 text-xs text-[var(--text-primary)]">
                        <strong className="text-accent-brand">NIA:</strong> {j.ai_reflection}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}
      </div>
    </AppShell>
  );
};
