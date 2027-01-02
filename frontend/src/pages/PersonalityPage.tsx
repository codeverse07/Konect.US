import React, { useEffect, useState } from "react";
import {
  Brain,
  CheckCircle2,
  ClipboardList,
  History,
  Info,
  Lock,
  RotateCcw,
  Save,
  ShieldCheck,
  Sliders,
  Sparkles,
} from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { api } from "../lib/api";
import {
  PersonalityAssessmentPayload,
  PersonalityObservation,
  PersonalityProfile,
} from "../lib/types";

type Tab = "overview" | "assessment" | "patterns" | "history";

export const PersonalityPage: React.FC = () => {
  const [tab, setTab] = useState<Tab>("overview");
  const [profile, setProfile] = useState<PersonalityProfile | null>(null);
  const [assessment, setAssessment] = useState<PersonalityAssessmentPayload | null>(null);
  const [observations, setObservations] = useState<PersonalityObservation[]>([]);
  const [answers, setAnswers] = useState<Record<string, number>>({});
  const [applySuggested, setApplySuggested] = useState(true);

  const [depth, setDepth] = useState<"concise" | "balanced" | "detailed">("balanced");
  const [tone, setTone] = useState<"warm_empathetic" | "balanced" | "direct_analytical">("balanced");
  const [structure, setStructure] = useState<"flexible" | "balanced" | "structured">("balanced");
  const [reasoning, setReasoning] = useState<"examples" | "balanced" | "conceptual">("balanced");
  const [valuesInput, setValuesInput] = useState("");

  const [overrideDrafts, setOverrideDrafts] = useState<Record<string, number>>({});
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  const loadAll = async () => {
    setLoading(true);
    try {
      const [prof, q, obs] = await Promise.all([
        api.get<PersonalityProfile>("/api/personality/profile"),
        api.get<PersonalityAssessmentPayload>("/api/personality/assessment/questions"),
        api.get<PersonalityObservation[]>("/api/personality/observations?limit=25"),
      ]);
      setProfile(prof);
      setAssessment(q);
      setObservations(obs);
      setDepth(prof.declared_preferences?.depth || "balanced");
      setTone(prof.declared_preferences?.tone || "balanced");
      setStructure(prof.declared_preferences?.structure || "balanced");
      setReasoning(prof.declared_preferences?.reasoning || "balanced");
      setValuesInput((prof.personal_values || []).join(", "));
      const drafts: Record<string, number> = {};
      prof.inferred_behavioral_patterns.forEach((p) => {
        drafts[p.key] = Math.round(p.score);
      });
      setOverrideDrafts(drafts);
    } catch (err: any) {
      setErrorMsg(err.message || "Could not load personality preferences.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const flash = (msg: string) => {
    setErrorMsg(null);
    setStatusMsg(msg);
    window.setTimeout(() => setStatusMsg(null), 4000);
  };

  const toggleConsent = async (scope: "personality_personalization" | "personality_behavioral_learning", granted: boolean) => {
    try {
      await api.post("/api/users/me/consents", { scope, granted });
      await loadAll();
      flash(granted ? "Consent granted." : "Consent withdrawn — future processing updated immediately.");
    } catch (err: any) {
      setErrorMsg(err.message || "Could not update consent.");
    }
  };

  const saveDeclaredPrefs = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      const values = valuesInput
        .split(",")
        .map((v) => v.trim())
        .filter(Boolean);
      const updated = await api.patch<PersonalityProfile>("/api/personality/preferences", {
        depth,
        tone,
        structure,
        reasoning,
        personal_values: values,
      });
      setProfile(updated);
      flash("Explicit communication preferences saved. These always override learned patterns.");
    } catch (err: any) {
      setErrorMsg(err.message || "Failed to save preferences.");
    } finally {
      setSaving(false);
    }
  };

  const submitAssessment = async () => {
    if (Object.keys(answers).length === 0) {
      setErrorMsg("Please answer at least one question first.");
      return;
    }
    setSaving(true);
    try {
      const res = await api.post("/api/personality/assessment/submit", {
        answers,
        apply_suggested_prefs: applySuggested,
      });
      setProfile(res.profile);
      setTab("overview");
      flash("Optional assessment saved as non-clinical communication preferences.");
    } catch (err: any) {
      setErrorMsg(err.message || "Could not submit assessment.");
    } finally {
      setSaving(false);
    }
  };

  const applyOverride = async (key: string) => {
    const val = overrideDrafts[key];
    try {
      const updated = await api.post<PersonalityProfile>("/api/personality/inferred/override", {
        dimension_key: key,
        new_score: val,
        reason: "User corrected inferred preference from UI",
      });
      setProfile(updated);
      flash(`Updated and locked ${key.replace(/_/g, " ")} to ${val}.`);
    } catch (err: any) {
      setErrorMsg(err.message || "Could not override pattern.");
    }
  };

  const resetInferred = async (includeBaseline: boolean) => {
    const ok = window.confirm(
      includeBaseline
        ? "Reset all learned behavioural patterns AND your baseline assessment scores?"
        : "Reset all learned behavioural patterns and observations? Your explicit preferences & assessment remain intact."
    );
    if (!ok) return;
    try {
      const res = await api.post(`/api/personality/inferred/reset?include_baseline=${includeBaseline}`);
      setProfile(res.profile);
      setObservations([]);
      flash(includeBaseline ? "All personality data reset." : "Learned behavioural patterns reset.");
    } catch (err: any) {
      setErrorMsg(err.message || "Reset failed.");
    }
  };

  const modeBadgeColor =
    profile?.feature_flags.effective_mode === "adaptive"
      ? "bg-emerald-500/20 text-emerald-400"
      : profile?.feature_flags.effective_mode === "personalized"
      ? "bg-harmony-500/20 text-harmony-400"
      : profile?.feature_flags.effective_mode === "observation_only"
      ? "bg-amber-500/20 text-amber-300"
      : "glass-pill text-[var(--text-secondary)]";

  return (
    <AppShell>
      <div className="mx-auto w-full max-w-4xl p-4 sm:p-6 space-y-5">
        {/* Header */}
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <h1 className="text-2xl font-bold flex items-center gap-2">
              <Brain className="h-6 w-6 text-harmony-400" /> AI Personality &amp; Adaptation
            </h1>
            <p className="text-xs text-[var(--text-secondary)] mt-1 max-w-2xl">
              Personalize how NIA (Namastey Intelligence Assistant) communicates with you. Your profile stays strictly private to your account
              and is never shared or merged with other participants.
            </p>
          </div>
          {profile && (
            <div className={`rounded-full px-3 py-1 text-xs font-semibold ${modeBadgeColor}`}>
              Engine Mode: {profile.feature_flags.effective_mode.replace(/_/g, " ")}
            </div>
          )}
        </div>

        {/* Non-clinical Disclaimer */}
        <div className="rounded-2xl glass-subtle p-3.5 text-xs text-[var(--text-secondary)] flex items-start gap-2.5">
          <Info className="h-4 w-4 shrink-0 text-harmony-400 mt-0.5" />
          <span>{profile?.disclaimer || "Non-clinical communication preferences only — not a diagnosis or permanent label."}</span>
        </div>

        {statusMsg && (
          <div className="rounded-xl bg-emerald-500/15 border border-emerald-500/30 p-3 text-xs text-emerald-400 flex items-center gap-2">
            <CheckCircle2 className="h-4 w-4" /> {statusMsg}
          </div>
        )}
        {errorMsg && (
          <div className="rounded-xl bg-rose-500/15 border border-rose-500/30 p-3 text-xs text-rose-400">
            {errorMsg}
          </div>
        )}

        {/* Feature flag notice when disabled */}
        {profile && !profile.feature_flags.personality_engine_enabled && (
          <div className="rounded-2xl border border-amber-500/40 bg-amber-500/12 p-3.5 text-xs font-medium text-amber-200">
            The Personality Engine V2 feature flag is currently <strong>disabled</strong> on this server. You can still configure
            your preferences and optional assessment now — they will take effect safely once enabled.
          </div>
        )}

        {/* Tabs */}
        <div className="flex flex-wrap gap-2">
          {[
            { id: "overview", label: "Overview & Preferences", icon: Sliders },
            { id: "assessment", label: "Optional Assessment (16 Qs)", icon: ClipboardList },
            { id: "patterns", label: "Learned Patterns", icon: Sparkles },
            { id: "history", label: "History & Observations", icon: History },
          ].map((t) => {
            const Icon = t.icon;
            return (
              <button
                key={t.id}
                onClick={() => setTab(t.id as Tab)}
                className={`inline-flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-semibold transition ${
                  tab === t.id
                    ? "harmony-cta-gradient"
                    : "glass-panel text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                }`}
              >
                <Icon className="h-3.5 w-3.5" /> {t.label}
              </button>
            );
          })}
        </div>

        {loading || !profile ? (
          <div className="rounded-2xl glass-panel p-8 text-center text-xs text-[var(--text-secondary)]">
            Loading your private preferences...
          </div>
        ) : (
          <>
            {/* TAB 1: OVERVIEW & DECLARED PREFERENCES */}
            {tab === "overview" && (
              <div className="space-y-5">
                {/* Consent Card */}
                <div className="rounded-2xl glass-panel p-5 space-y-3">
                  <div className="flex items-center gap-2 text-sm font-semibold">
                    <ShieldCheck className="h-4 w-4 text-harmony-400" /> Personalization Consent (Opt-In)
                  </div>
                  <label className="flex items-start justify-between gap-4 text-xs cursor-pointer">
                    <div>
                      <div className="font-medium">Allow personalized responses</div>
                      <div className="text-[var(--text-secondary)]">
                        Lets NIA subtly adjust tone, depth, and structure using your preferences.
                      </div>
                    </div>
                    <input
                      type="checkbox"
                      checked={profile.consents.personality_personalization}
                      onChange={(e) => toggleConsent("personality_personalization", e.target.checked)}
                      className="h-4 w-4 mt-0.5 accent-harmony-500"
                    />
                  </label>
                  <label className="flex items-start justify-between gap-4 text-xs cursor-pointer">
                    <div>
                      <div className="font-medium">Allow gradual behavioural learning</div>
                      <div className="text-[var(--text-secondary)]">
                        Learns communication patterns (like concise vs. detailed) gradually from permitted messages.
                      </div>
                    </div>
                    <input
                      type="checkbox"
                      checked={profile.consents.personality_behavioral_learning}
                      onChange={(e) => toggleConsent("personality_behavioral_learning", e.target.checked)}
                      className="h-4 w-4 mt-0.5 accent-harmony-500"
                    />
                  </label>
                </div>

                {/* Baseline 4D Scores */}
                <div className="rounded-2xl glass-panel p-5 space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="text-sm font-semibold">
                      Baseline Preference Dimensions (v{profile.version})
                    </div>
                    <div className="text-xs text-[var(--text-secondary)]">
                      Source: <strong>{profile.baseline.source}</strong> · Confidence:{" "}
                      <strong>{Math.round(profile.baseline.confidence * 100)}%</strong>
                      {profile.baseline.type_label ? (
                        <span className="ml-2 rounded-full bg-harmony-500/20 px-2 py-0.5 text-harmony-400 font-semibold">
                          Preference lean: {profile.baseline.type_label}
                        </span>
                      ) : null}
                    </div>
                  </div>
                  <div className="grid sm:grid-cols-2 gap-3 sm:gap-4 items-stretch">
                    {profile.baseline.dimensions.map((d) => (
                      <div key={d.key} className="flex h-full flex-col justify-between rounded-xl glass-subtle p-3.5 gap-2.5">
                        <div className="flex items-start justify-between gap-2 text-[11px] font-medium leading-tight">
                          <span className="min-w-0 text-left">{d.low_label} ({d.low_letter})</span>
                          <span className="shrink-0 text-harmony-400 font-bold">{d.score}</span>
                          <span className="min-w-0 text-right">{d.high_label} ({d.high_letter})</span>
                        </div>
                        <div className="h-2 w-full rounded-full bg-[var(--bg-elevated)] overflow-hidden">
                          <div
                            className="h-full rounded-full bg-gradient-to-r from-[#f25f64] via-[#db4c8a] to-[#8f5cf6]"
                            style={{ width: `${Math.min(100, Math.max(0, d.score))}%` }}
                          />
                        </div>
                      </div>
                    ))}
                  </div>
                  <button
                    onClick={() => setTab("assessment")}
                    className="inline-flex items-center gap-1.5 rounded-xl glass-subtle px-3 py-1.5 text-xs font-semibold hover:border-harmony-400"
                  >
                    <ClipboardList className="h-3.5 w-3.5 text-harmony-400" />
                    {profile.baseline.assessment_completed_at ? "Retake optional assessment" : "Take optional 16-question assessment"}
                  </button>
                </div>

                {/* Declared Preferences Form */}
                <form onSubmit={saveDeclaredPrefs} className="rounded-2xl glass-panel p-5 space-y-4">
                  <div className="flex items-center justify-between">
                    <div className="text-sm font-semibold">Explicit Communication Preferences</div>
                    <span className="text-[10px] text-harmony-400 font-semibold">Always overrides learned patterns</span>
                  </div>
                  <div className="grid sm:grid-cols-2 gap-4 text-xs">
                    <div className="space-y-1.5 min-w-0">
                      <label className="block font-medium text-[var(--text-secondary)]">Explanation Depth</label>
                      <select
                        value={depth}
                        onChange={(e) => setDepth(e.target.value as any)}
                        className="h-11 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3.5 text-sm outline-none"
                      >
                        <option value="concise">Concise &amp; crisp</option>
                        <option value="balanced">Balanced</option>
                        <option value="detailed">Detailed &amp; nuanced</option>
                      </select>
                    </div>
                    <div className="space-y-1.5 min-w-0">
                      <label className="block font-medium text-[var(--text-secondary)]">Preferred Tone</label>
                      <select
                        value={tone}
                        onChange={(e) => setTone(e.target.value as any)}
                        className="h-11 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3.5 text-sm outline-none"
                      >
                        <option value="warm_empathetic">Warm &amp; empathetic</option>
                        <option value="balanced">Balanced &amp; neutral</option>
                        <option value="direct_analytical">Direct &amp; analytical</option>
                      </select>
                    </div>
                    <div className="space-y-1.5 min-w-0">
                      <label className="block font-medium text-[var(--text-secondary)]">Structure</label>
                      <select
                        value={structure}
                        onChange={(e) => setStructure(e.target.value as any)}
                        className="h-11 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3.5 text-sm outline-none"
                      >
                        <option value="flexible">Flexible &amp; conversational</option>
                        <option value="balanced">Balanced</option>
                        <option value="structured">Structured bullets / steps</option>
                      </select>
                    </div>
                    <div className="space-y-1.5 min-w-0">
                      <label className="block font-medium text-[var(--text-secondary)]">Reasoning Style</label>
                      <select
                        value={reasoning}
                        onChange={(e) => setReasoning(e.target.value as any)}
                        className="h-11 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3.5 text-sm outline-none"
                      >
                        <option value="examples">Concrete examples</option>
                        <option value="balanced">Balanced</option>
                        <option value="conceptual">Big-picture / conceptual</option>
                      </select>
                    </div>
                  </div>
                  <div className="space-y-1.5 text-xs">
                    <label className="block font-medium text-[var(--text-secondary)]">
                      Personal values (comma-separated, optional — user-confirmed only)
                    </label>
                    <input
                      value={valuesInput}
                      onChange={(e) => setValuesInput(e.target.value)}
                      placeholder="e.g., honesty, calm communication, autonomy, fairness"
                      className="h-11 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3.5 text-sm outline-none"
                    />
                  </div>
                  <button
                    type="submit"
                    disabled={saving}
                    className="harmony-cta-gradient inline-flex items-center gap-2 rounded-full px-4 py-2 text-xs font-semibold"
                  >
                    <Save className="h-4 w-4" /> {saving ? "Saving..." : "Save Explicit Preferences"}
                  </button>
                </form>

                {/* Transparency Box */}
                <div className="rounded-2xl glass-subtle p-4 text-xs space-y-1.5">
                  <div className="font-semibold flex items-center gap-1.5 text-harmony-400">
                    <Lock className="h-3.5 w-3.5" /> How personalization affects conversations
                  </div>
                  <p className="text-[var(--text-secondary)] leading-relaxed">
                    In private spaces, NIA adjusts tone, depth, structure, and whether to ask clarifying questions
                    or hold back advice. In shared Bridge rooms, two users&apos; private profiles are <strong>never merged or revealed</strong> —
                    NIA translates only permitted abstract preferences into a balanced, neutral facilitation style.
                  </p>
                </div>
              </div>
            )}

            {/* TAB 2: OPTIONAL 16-QUESTION ASSESSMENT */}
            {tab === "assessment" && assessment && (
              <div className="rounded-2xl glass-panel p-5 space-y-5">
                <div className="flex items-center justify-between">
                  <div>
                    <div className="text-sm font-semibold">Optional Communication Preference Assessment</div>
                    <p className="text-xs text-[var(--text-secondary)]">
                      Answered {Object.keys(answers).length} of {assessment.total_questions} (you can submit partially or skip anytime).
                    </p>
                  </div>
                </div>

                <div className="space-y-4">
                  {assessment.questions.map((q, idx) => (
                    <div key={q.id} className="rounded-xl glass-subtle p-3.5 space-y-2.5">
                      <div className="text-xs font-medium">
                        {idx + 1}. {q.text}
                      </div>
                      <div className="grid grid-cols-5 gap-1.5 items-stretch">
                        {assessment.scale.map((opt) => (
                          <button
                            type="button"
                            key={opt.value}
                            onClick={() => setAnswers((prev) => ({ ...prev, [q.id]: opt.value }))}
                            className={`flex h-full min-w-0 flex-col items-center justify-center rounded-lg py-2 px-1 text-center text-[10px] leading-tight font-medium border transition ${
                              answers[q.id] === opt.value
                                ? "border-harmony-400 bg-harmony-500/20 text-harmony-300"
                                : "border-[var(--border-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                            }`}
                          >
                            <span className="font-bold">{opt.value}</span>
                            <span className="truncate w-full">{opt.label.split(" ")[0]}</span>
                          </button>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>

                <label className="flex items-center gap-2 text-xs cursor-pointer">
                  <input
                    type="checkbox"
                    checked={applySuggested}
                    onChange={(e) => setApplySuggested(e.target.checked)}
                    className="accent-harmony-500"
                  />
                  Also populate my initial explicit preferences from these answers (editable anytime)
                </label>

                <button
                  onClick={submitAssessment}
                  disabled={saving}
                  className="harmony-cta-gradient inline-flex items-center gap-2 rounded-full px-5 py-2.5 text-xs font-semibold"
                >
                  <CheckCircle2 className="h-4 w-4" /> {saving ? "Saving..." : "Save Preference Assessment"}
                </button>
              </div>
            )}

            {/* TAB 3: LEARNED BEHAVIOURAL PATTERNS */}
            {tab === "patterns" && (
              <div className="space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl glass-panel p-4">
                  <div className="text-xs text-[var(--text-secondary)]">
                    Learned patterns are kept strictly separate from your explicit preferences. Override any item to lock your preference.
                  </div>
                  <div className="flex gap-2">
                    <button
                      onClick={() => resetInferred(false)}
                      className="inline-flex items-center gap-1.5 rounded-xl bg-amber-500/15 border border-amber-500/30 px-3 py-1.5 text-xs font-semibold text-amber-300"
                    >
                      <RotateCcw className="h-3.5 w-3.5" /> Reset Inferred
                    </button>
                    <button
                      onClick={() => resetInferred(true)}
                      className="inline-flex items-center gap-1.5 rounded-xl bg-rose-500/15 border border-rose-500/30 px-3 py-1.5 text-xs font-semibold text-rose-400"
                    >
                      Full Reset
                    </button>
                  </div>
                </div>

                <div className="grid sm:grid-cols-2 gap-3 items-stretch">
                  {profile.inferred_behavioral_patterns.map((p) => (
                    <div key={p.key} className="flex h-full flex-col justify-between rounded-2xl glass-panel p-4 gap-2.5">
                      <div className="flex items-center justify-between text-xs">
                        <span className="font-semibold capitalize">{p.key.replace(/_/g, " ")}</span>
                        {p.locked_by_user ? (
                          <span className="inline-flex items-center gap-1 rounded-full bg-brand-500/20 px-2 py-0.5 text-[10px] text-brand-300 font-semibold">
                            <Lock className="h-2.5 w-2.5" /> Locked
                          </span>
                        ) : (
                          <span className="text-[10px] text-[var(--text-secondary)]">
                            {p.evidence_count} obs · {Math.round(p.confidence * 100)}% conf
                          </span>
                        )}
                      </div>
                      <div className="flex justify-between text-[10px] text-[var(--text-secondary)]">
                        <span>{p.low_label}</span>
                        <span className="font-bold text-harmony-400">{overrideDrafts[p.key] ?? Math.round(p.score)}</span>
                        <span>{p.high_label}</span>
                      </div>
                      <input
                        type="range"
                        min={0}
                        max={100}
                        value={overrideDrafts[p.key] ?? Math.round(p.score)}
                        onChange={(e) => setOverrideDrafts((prev) => ({ ...prev, [p.key]: Number(e.target.value) }))}
                        className="w-full accent-harmony-500"
                      />
                      <button
                        onClick={() => applyOverride(p.key)}
                        className="rounded-lg glass-subtle px-2.5 py-1 text-[10px] font-semibold hover:border-harmony-400"
                      >
                        Override &amp; Lock
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* TAB 4: HISTORY & OBSERVATIONS */}
            {tab === "history" && (
              <div className="grid md:grid-cols-2 gap-4">
                <div className="rounded-2xl glass-panel p-4 space-y-2.5">
                  <div className="text-sm font-semibold">Recent Score History</div>
                  {profile.history.length === 0 ? (
                    <p className="text-xs text-[var(--text-secondary)]">No score updates recorded yet.</p>
                  ) : (
                    <div className="space-y-2 max-h-96 scroll-y-touch pr-1">
                      {profile.history.map((h) => (
                        <div key={h.id} className="rounded-xl glass-subtle p-2.5 text-[11px] space-y-0.5">
                          <div className="flex justify-between font-semibold">
                            <span>v{h.profile_version} · {h.dimension_key}</span>
                            <span className="text-harmony-400">{h.old_score} → {h.new_score}</span>
                          </div>
                          <div className="text-[var(--text-secondary)]">
                            {h.source} (α={h.alpha}) — {h.reason}
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                <div className="rounded-2xl glass-panel p-4 space-y-2.5">
                  <div className="text-sm font-semibold">Permitted Observations Log</div>
                  {observations.length === 0 ? (
                    <p className="text-xs text-[var(--text-secondary)]">
                      No behavioural observations yet. Grant learning consent and chat to see signals logged here.
                    </p>
                  ) : (
                    <div className="space-y-2 max-h-96 scroll-y-touch pr-1">
                      {observations.map((o) => (
                        <div key={o.id} className="rounded-xl glass-subtle p-2.5 text-[11px] space-y-0.5">
                          <div className="flex justify-between font-semibold">
                            <span>{o.signal_key} ({o.room_type})</span>
                            <span className="text-brand-300">E={o.evidence_value}</span>
                          </div>
                          <div className="text-[var(--text-secondary)]">
                            {o.source} · conf {Math.round(o.confidence * 100)}% · α={o.alpha_applied} · {o.note}
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            )}
          </>
        )}
      </div>
    </AppShell>
  );
};
