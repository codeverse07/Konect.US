import React, { useEffect, useState } from "react";
import { Activity, Cpu, GitBranch, Layers, Lock, ShieldCheck, VolumeX } from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { useAuth } from "../context/AuthContext";
import { api } from "../lib/api";
import { AIInterventionTrace, RoomSummary } from "../lib/types";

export const HarmonyTelemetryPage: React.FC = () => {
  const { user } = useAuth();
  const [providerStatus, setProviderStatus] = useState<any>(null);
  const [telemetry, setTelemetry] = useState<any>(null);
  const [rooms, setRooms] = useState<RoomSummary[]>([]);
  const [selectedRoomId, setSelectedRoomId] = useState("");
  const [traces, setTraces] = useState<AIInterventionTrace[]>([]);

  useEffect(() => {
    const load = async () => {
      const [psRes, telRes] = await Promise.allSettled([
        api.get("/api/harmony/provider-status"),
        user?.is_admin
          ? api.get<any>("/api/admin/overview")
          : api.get("/api/harmony/telemetry/summary"),
      ]);

      if (psRes.status === "fulfilled") setProviderStatus(psRes.value);
      if (telRes.status === "fulfilled") {
        if (user?.is_admin) {
          const ah = (telRes.value as any)?.ai_harmony || {};
          setTelemetry({
            total_evaluated_turns: ah.total_evaluations ?? 0,
            spoken_interventions: ah.spoken_interventions ?? 0,
            deliberate_silence_count: ah.deliberate_silences ?? 0,
            avg_latency_ms: ah.avg_latency_ms ?? 0,
          });
        } else {
          setTelemetry(telRes.value);
        }
      }

      if (!user?.is_admin) {
        try {
          const rms = await api.get<RoomSummary[]>("/api/messaging/rooms");
          setRooms(rms);
          if (rms.length > 0) setSelectedRoomId(rms[0].id);
        } catch {
          setRooms([]);
        }
      }
    };
    load();
  }, [user?.is_admin]);

  useEffect(() => {
    if (!selectedRoomId || user?.is_admin) return;
    api.get<AIInterventionTrace[]>(`/api/harmony/rooms/${selectedRoomId}/interventions`).then(setTraces).catch(() => {});
  }, [selectedRoomId, user?.is_admin]);

  return (
    <AppShell>
      <div className="mx-auto max-w-5xl p-6 space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl font-bold flex items-center gap-2">
              <Cpu className="h-6 w-6 text-harmony-400" /> AI Harmony — Multi-Agent Orchestrator
            </h1>
            <p className="text-xs text-[var(--text-secondary)] mt-1">
              Transparent inspection of Stages 0–9: Deterministic Gate, Selective Routing, Agent Handoffs, Validation & Deliberate Silence.
            </p>
          </div>
          {providerStatus && (
            <div className="rounded-2xl glass-panel px-4 py-2.5 text-xs">
              <div className="text-[var(--text-secondary)]">Active Inference Engine</div>
              <div className="font-semibold text-harmony-400">
                {providerStatus.active_provider} · {providerStatus.active_model}
              </div>
            </div>
          )}
        </div>

        {/* Summary KPIs */}
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          {[
            { label: "Evaluated Turns", value: telemetry?.total_evaluated_turns ?? 0, icon: Activity },
            { label: "Spoken Interventions", value: telemetry?.spoken_interventions ?? 0, icon: Layers },
            { label: "Deliberate Silences", value: telemetry?.deliberate_silence_count ?? 0, icon: VolumeX },
            { label: "Avg Latency (ms)", value: telemetry?.avg_latency_ms ?? 0, icon: ShieldCheck },
          ].map((k) => {
            const Icon = k.icon;
            return (
              <div key={k.label} className="rounded-2xl glass-panel p-4">
                <div className="flex items-center justify-between text-xs text-[var(--text-secondary)]">
                  <span>{k.label}</span>
                  <Icon className="h-4 w-4 text-harmony-400" />
                </div>
                <div className="mt-2 text-2xl font-bold">{k.value}</div>
              </div>
            );
          })}
        </div>

        {user?.is_admin ? (
          <div className="rounded-2xl glass-panel p-6 flex items-start gap-3 text-xs text-[var(--text-secondary)]">
            <Lock className="h-4 w-4 shrink-0 text-accent-harmony mt-0.5" />
            <div className="space-y-1">
              <div className="font-semibold text-[var(--text-primary)]">
                Privacy Isolation Enforced
              </div>
              <p className="leading-relaxed">
                System-wide AI Harmony aggregates are shown above. Individual user room transcripts and private trace payloads are strictly isolated from admin accounts.
              </p>
            </div>
          </div>
        ) : (
          <>
            {/* Room selector */}
            <div className="flex items-center gap-3">
              <label className="text-xs font-semibold text-[var(--text-secondary)]">Inspect Room Trace:</label>
              <select
                value={selectedRoomId}
                onChange={(e) => setSelectedRoomId(e.target.value)}
                className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-2 text-xs"
              >
                {rooms.map((r) => (
                  <option key={r.id} value={r.id}>
                    [{r.room_type}] {r.title}
                  </option>
                ))}
              </select>
            </div>

            {/* Trace List */}
            <div className="space-y-3">
              {traces.length === 0 ? (
                <div className="rounded-2xl glass-panel p-8 text-center text-xs text-[var(--text-secondary)]">
                  Send a message in this room to observe AI Harmony Stages 0–9 executing in real time.
                </div>
              ) : (
                traces.map((t) => (
                  <div key={t.id} className="rounded-2xl glass-panel p-4 space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span className="rounded-full bg-brand-500/15 px-2.5 py-0.5 text-xs font-semibold text-brand-400">
                          Gate: {t.gate_route}
                        </span>
                        <span
                          className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                            t.decision_type === "ESCALATE"
                              ? "bg-rose-500/20 text-rose-400"
                              : t.decision_type === "SILENCE" || t.decision_type === "WAIT"
                              ? "bg-amber-500/20 text-amber-300"
                              : "bg-harmony-500/20 text-harmony-400"
                          }`}
                        >
                          Decision: {t.decision_type}
                        </span>
                        {t.possible_emotion && (
                          <span className="text-xs text-[var(--text-secondary)]">
                            Emotion: {t.possible_emotion} ({Math.round(t.confidence * 100)}%)
                          </span>
                        )}
                        {t.trace_json?.personality?.mode && (
                          <span className="rounded-full bg-indigo-500/20 px-2 py-0.5 text-[10px] font-semibold text-indigo-300">
                            V2: {t.trace_json.personality.mode}
                            {t.trace_json.personality.inactive_reason
                              ? ` (${t.trace_json.personality.inactive_reason})`
                              : t.trace_json.personality.strategy_passed_to_llm
                              ? " · strategy→LLM"
                              : ""}
                          </span>
                        )}
                      </div>
                      <span className="text-[11px] text-[var(--text-secondary)]">
                        {t.latency_ms}ms · {t.token_count} tokens · retries: {t.retry_count}
                      </span>
                    </div>

                    <p className="text-xs text-[var(--text-secondary)]">{t.reason}</p>

                    {t.selected_agents.length > 0 && (
                      <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                        <GitBranch className="h-3.5 w-3.5 text-harmony-400" />
                        <span className="text-[var(--text-secondary)]">Selected Agents:</span>
                        {t.selected_agents.map((a) => (
                          <span key={a} className="rounded-md bg-[var(--bg-elevated)] px-2 py-0.5 font-medium">
                            {a}
                          </span>
                        ))}
                      </div>
                    )}

                    {t.agent_messages.length > 0 && (
                      <div className="rounded-xl bg-[var(--bg-elevated)]/70 p-2.5 text-[11px] space-y-1">
                        <div className="font-semibold text-[var(--text-secondary)]">Stage 5 Agent-to-Agent Handoffs:</div>
                        {t.agent_messages.map((am, i) => (
                          <div key={i} className="text-[var(--text-secondary)]">
                            <span className="text-brand-400">{am.from_agent}</span> →{" "}
                            <span className="text-harmony-400">{am.to_agent}</span> ({am.message_type})
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                ))
              )}
            </div>
          </>
        )}
      </div>
    </AppShell>
  );
};
