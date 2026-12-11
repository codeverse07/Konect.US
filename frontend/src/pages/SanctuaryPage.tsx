import React, { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { BookOpen, Heart, Lock, Plus, Smile, Sparkles, Trash2 } from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { ChatWorkspace } from "../components/chat/ChatWorkspace";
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
  const [newTitle, setNewTitle] = useState("");

  const [mood, setMood] = useState("Reflective");
  const [intensity, setIntensity] = useState(5);
  const [energy, setEnergy] = useState(5);
  const [ciNote, setCiNote] = useState("");

  const [jTitle, setJTitle] = useState("");
  const [jPrompt, setJPrompt] = useState("");
  const [jContent, setJContent] = useState("");
  const [jBusy, setJBusy] = useState(false);

  const loadData = async () => {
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
  };

  useEffect(() => {
    loadData();
    const unsub = subscribe((ev) => {
      if (ev.type === "message" || ev.type === "session_terminated" || ev.type === "ws_reconnected") {
        loadData();
      }
    });
    return unsub;
  }, []);

  const createSession = async (starterPrompt?: string) => {
    const title = newTitle.trim() || (starterPrompt ? starterPrompt.slice(0, 42) + "..." : "Private Reflection");
    const created = await api.post<RoomSummary>("/api/sanctuary/sessions", {
      title,
      mode: "reflect",
      starter_prompt: starterPrompt || null,
    });
    setNewTitle("");
    setSessions((p) => [created, ...p]);
    setActiveRoomId(created.id);
    setSearchParams({ room: created.id });
    setTab("chat");
    setMobileShowChat(true);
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
  };

  const submitJournal = async (e: React.FormEvent) => {
    e.preventDefault();
    setJBusy(true);
    try {
      const res = await api.post<JournalEntry>("/api/sanctuary/journals", {
        title: jTitle,
        prompt_used: jPrompt,
        content: jContent,
        mood_tag: mood.toLowerCase(),
        request_ai_reflection: true,
      });
      setJournals((p) => [res, ...p]);
      setJTitle("");
      setJContent("");
      setJPrompt("");
      showToast("Private journal entry saved");
    } finally {
      setJBusy(false);
    }
  };

  const deleteJournal = async (id: string) => {
    await api.delete(`/api/sanctuary/journals/${id}`);
    setJournals((p) => p.filter((j) => j.id !== id));
    showToast("Entry removed", "info");
  };

  const rightPanel = (
    <div className="space-y-4">
      <div className="rounded-2xl border border-emerald-500/25 bg-emerald-500/10 p-3.5 text-xs">
        <div className="flex items-center gap-1.5 font-semibold text-emerald-400">
          <Lock className="h-3.5 w-3.5" /> Strictly Private
        </div>
        <p className="mt-1 text-[var(--text-secondary)]">
          Everything here is solely for you. No other participant can ever see it.
        </p>
      </div>

      <div className="rounded-2xl glass-subtle p-4 space-y-2.5">
        <div className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
          Conversation Starters
        </div>
        <div className="space-y-2">
          {prompts.map((p, i) => (
            <button
              key={i}
              onClick={() => createSession(p)}
              className="w-full rounded-xl bg-[var(--bg-surface)] p-2.5 text-left text-xs text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:ring-1 hover:ring-harmony-400 transition"
            >
              "{p}"
            </button>
          ))}
        </div>
      </div>

      <div className="rounded-2xl glass-subtle p-4 space-y-2.5">
        <div className="flex items-center justify-between">
          <span className="text-xs font-semibold uppercase tracking-wider text-harmony-400">Saved Insights</span>
          {activeRoomId && (
            <button onClick={generateInsight} className="text-xs text-brand-400 hover:underline">
              + Summarize
            </button>
          )}
        </div>
        {insights.length === 0 ? (
          <p className="text-xs text-[var(--text-secondary)]">Tap + Summarize to save key takeaways from a session.</p>
        ) : (
          insights.slice(0, 4).map((ins) => (
            <div key={ins.id} className="rounded-xl bg-[var(--bg-surface)] p-2.5 space-y-1">
              <div className="text-xs font-semibold">{ins.title}</div>
              <p className="text-[11px] text-[var(--text-secondary)]">{ins.summary}</p>
            </div>
          ))
        )}
      </div>
    </div>
  );

  return (
    <AppShell
      rightPanel={rightPanel}
      rightPanelTitle="Prompts & Insights"
      mobileFullScreenChat={tab === "chat" && mobileShowChat && !!activeRoomId}
    >
      <div className="flex h-full flex-col sanctuary-gradient">
        <div
          className={`flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border-subtle)] px-5 py-3 ${
            tab === "chat" && mobileShowChat && activeRoomId ? "hidden md:flex" : "flex"
          }`}
        >
          <div className="flex items-center gap-2.5">
            <Sparkles className="h-5 w-5 text-harmony-400" />
            <div>
              <h1 className="text-base font-bold">Private Reflection</h1>
              <p className="text-[11px] text-[var(--text-secondary)]">
                Explore your thoughts privately with Harmony
              </p>
            </div>
          </div>

          <div className="flex items-center gap-1 rounded-xl glass-subtle p-1 text-xs font-medium">
            {[
              { id: "chat", label: "Private Chat", icon: Sparkles },
              { id: "checkin", label: "Check-In", icon: Smile },
              { id: "journal", label: "Journal", icon: BookOpen },
            ].map((t) => {
              const Icon = t.icon;
              return (
                <button
                  key={t.id}
                  onClick={() => setTab(t.id as any)}
                  className={`flex items-center gap-1.5 rounded-lg px-3 py-1.5 transition ${
                    tab === t.id ? "bg-[var(--bg-surface-solid)] text-harmony-400 shadow-sm" : "text-[var(--text-secondary)]"
                  }`}
                >
                  <Icon className="h-3.5 w-3.5" /> {t.label}
                </button>
              );
            })}
          </div>
        </div>

        {tab === "chat" && (
          <div className="flex flex-1 min-h-0">
            <div
              className={`w-full md:w-64 shrink-0 flex-col border-r border-[var(--border-subtle)] p-3 space-y-3 ${
                mobileShowChat && activeRoomId ? "hidden md:flex" : "flex"
              }`}
            >
              <div className="flex gap-1.5">
                <input
                  value={newTitle}
                  onChange={(e) => setNewTitle(e.target.value)}
                  placeholder="New topic..."
                  className="w-full rounded-xl glass-subtle px-3 py-2 text-xs outline-none"
                />
                <button
                  onClick={() => createSession()}
                  className="rounded-xl bg-harmony-600 p-2 text-white hover:opacity-90"
                  title="New reflection"
                >
                  <Plus className="h-4 w-4" />
                </button>
              </div>
              <div className="flex-1 overflow-y-auto space-y-1.5">
                {sessions.map((s) => (
                  <button
                    key={s.id}
                    onClick={() => {
                      setActiveRoomId(s.id);
                      setSearchParams({ room: s.id });
                      setMobileShowChat(true);
                    }}
                    className={`w-full rounded-2xl p-3 text-left transition ${
                      activeRoomId === s.id ? "glass-panel border-harmony-400/40" : "hover:bg-[var(--bg-elevated)]"
                    }`}
                  >
                    <div className="truncate text-xs font-semibold">{s.title}</div>
                    <div className="truncate text-[11px] text-[var(--text-secondary)] mt-0.5">
                      {s.last_message_preview || "Start reflecting"}
                    </div>
                  </button>
                ))}
              </div>
            </div>

            <div className={`flex-1 min-w-0 ${mobileShowChat && activeRoomId ? "block" : "hidden md:block"}`}>
              {activeRoomId ? (
                <ChatWorkspace
                  roomId={activeRoomId}
                  title={sessions.find((s) => s.id === activeRoomId)?.title || "Private Reflection"}
                  subtitle="100% Private · Harmony reflects gently without judging"
                  frozen={!!sessions.find((s) => s.id === activeRoomId)?.is_frozen_for_safety}
                  terminated={!!sessions.find((s) => s.id === activeRoomId)?.is_terminated}
                  onBackMobile={() => setMobileShowChat(false)}
                  onTerminate={async () => {
                    await api.post(`/api/messaging/rooms/${activeRoomId}/terminate`);
                    await loadData();
                  }}
                  hideAiToggle={true}
                  placeholder="Share whatever is on your mind..."
                />
              ) : (
                <div className="flex h-full flex-col items-center justify-center p-8 text-center">
                  <Sparkles className="h-10 w-10 text-harmony-400 mb-3" />
                  <h2 className="font-serif text-2xl font-medium">A quiet space just for you</h2>
                  <p className="mt-1 max-w-sm text-xs text-[var(--text-secondary)]">
                    Talk through a feeling, rehearse a tough conversation, or ask for a fresh perspective.
                  </p>
                  <button
                    onClick={() => createSession()}
                    className="mt-4 rounded-2xl bg-harmony-600 px-5 py-2.5 text-sm font-semibold text-white"
                  >
                    Start Private Reflection
                  </button>
                </div>
              )}
            </div>
          </div>
        )}

        {tab === "checkin" && (
          <div className="flex-1 overflow-y-auto p-4 sm:p-6">
            <div className="mx-auto max-w-3xl grid gap-6 md:grid-cols-2">
              <form onSubmit={submitCheckin} className="rounded-3xl glass-panel p-5 space-y-4">
                <h2 className="font-semibold flex items-center gap-2">
                  <Heart className="h-4 w-4 text-rose-400" /> How are you arriving today?
                </h2>
                <div className="flex flex-wrap gap-1.5">
                  {MOODS.map((m) => (
                    <button
                      type="button"
                      key={m}
                      onClick={() => setMood(m)}
                      className={`rounded-full px-3 py-1 text-xs font-medium border transition ${
                        mood === m
                          ? "border-harmony-400 bg-harmony-500/20 text-harmony-400"
                          : "border-[var(--border-subtle)] glass-subtle text-[var(--text-secondary)]"
                      }`}
                    >
                      {m}
                    </button>
                  ))}
                </div>
                <div>
                  <label className="flex justify-between text-xs text-[var(--text-secondary)]">
                    <span>Intensity</span>
                    <span>{intensity}/10</span>
                  </label>
                  <input type="range" min={1} max={10} value={intensity} onChange={(e) => setIntensity(+e.target.value)} className="w-full accent-harmony-500" />
                </div>
                <div>
                  <label className="flex justify-between text-xs text-[var(--text-secondary)]">
                    <span>Energy</span>
                    <span>{energy}/10</span>
                  </label>
                  <input type="range" min={1} max={10} value={energy} onChange={(e) => setEnergy(+e.target.value)} className="w-full accent-brand-500" />
                </div>
                <textarea
                  rows={3}
                  value={ciNote}
                  onChange={(e) => setCiNote(e.target.value)}
                  placeholder="Optional note to yourself..."
                  className="w-full rounded-2xl glass-subtle p-3 text-sm outline-none"
                />
                <button type="submit" className="w-full rounded-xl bg-harmony-600 py-2.5 text-sm font-semibold text-white">
                  Save Check-In
                </button>
              </form>

              <div className="space-y-3">
                <h3 className="text-sm font-semibold">Recent Check-Ins</h3>
                {checkins.map((c) => (
                  <div key={c.id} className="rounded-2xl glass-panel p-3.5 space-y-1">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-sm text-harmony-400">{c.mood_label}</span>
                      <span className="text-[11px] text-[var(--text-secondary)]">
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

        {tab === "journal" && (
          <div className="flex-1 overflow-y-auto p-4 sm:p-6">
            <div className="mx-auto max-w-4xl grid gap-6 md:grid-cols-2">
              <form onSubmit={submitJournal} className="rounded-3xl glass-panel p-5 space-y-3">
                <h2 className="font-semibold flex items-center gap-2">
                  <BookOpen className="h-4 w-4 text-brand-400" /> Private Journal
                </h2>
                <input
                  required
                  value={jTitle}
                  onChange={(e) => setJTitle(e.target.value)}
                  placeholder="Entry title..."
                  className="w-full rounded-xl glass-subtle px-3.5 py-2 text-sm outline-none"
                />
                <select
                  value={jPrompt}
                  onChange={(e) => setJPrompt(e.target.value)}
                  className="w-full rounded-xl glass-subtle px-3 py-2 text-xs outline-none"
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
                  className="w-full rounded-2xl glass-subtle p-3.5 text-sm outline-none"
                />
                <button
                  type="submit"
                  disabled={jBusy}
                  className="w-full rounded-xl bg-brand-600 py-2.5 text-sm font-semibold text-white disabled:opacity-50"
                >
                  {jBusy ? "Reflecting..." : "Save Private Entry"}
                </button>
              </form>

              <div className="space-y-3">
                <h3 className="text-sm font-semibold">Saved Entries</h3>
                {journals.map((j) => (
                  <div key={j.id} className="rounded-2xl glass-panel p-4 space-y-2">
                    <div className="flex items-start justify-between">
                      <div>
                        <div className="font-semibold text-sm">{j.title}</div>
                        <div className="text-[11px] text-[var(--text-secondary)]">
                          {(parseUtcDate(j.created_at) || new Date(j.created_at)).toLocaleString()}
                        </div>
                      </div>
                      <button onClick={() => deleteJournal(j.id)} className="text-[var(--text-secondary)] hover:text-rose-400">
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>
                    <p className="text-xs leading-relaxed whitespace-pre-line">{j.content}</p>
                    {j.ai_reflection && (
                      <div className="rounded-xl bg-teal-500/10 border border-teal-500/25 p-3 text-xs text-[var(--text-primary)]">
                        <strong className="text-accent-harmony">Harmony:</strong> {j.ai_reflection}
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
