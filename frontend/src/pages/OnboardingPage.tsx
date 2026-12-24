import React, { useState } from "react";
import { useNavigate } from "react-router-dom";
import { motion } from "framer-motion";
import { ArrowRight, Check, Lock, Sparkles, Users } from "lucide-react";
import { KonectLogo } from "../components/common/KonectLogo";
import { api } from "../lib/api";
import { useAuth } from "../context/AuthContext";

const AVATAR_COLORS = ["#6366f1", "#0ea5e9", "#14b8a6", "#ec4899", "#f59e0b", "#8b5cf6"];

export const OnboardingPage: React.FC = () => {
  const { user, refreshUser } = useAuth();
  const navigate = useNavigate();

  const [step, setStep] = useState<1 | 2>(1);
  const [displayName, setDisplayName] = useState(user?.profile.display_name || "");
  const [commStyle, setCommStyle] = useState(user?.profile.communication_style || "reflective");
  const [avatarColor, setAvatarColor] = useState(user?.profile.avatar_color || "#6366f1");
  const [allowAI, setAllowAI] = useState(user?.preferences.allow_ai_facilitation ?? true);
  const [aiStyle, setAiStyle] = useState<"minimal" | "balanced" | "proactive">(
    user?.preferences.ai_intervention_style || "balanced"
  );
  const [saving, setSaving] = useState(false);

  const handleFinish = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      await api.patch("/api/users/me/profile", {
        display_name: displayName.trim() || user?.username,
        communication_style: commStyle,
        avatar_color: avatarColor,
        onboarding_completed: true,
      });
      await api.patch("/api/users/me/preferences", {
        allow_ai_facilitation: allowAI,
        ai_intervention_style: aiStyle,
      });
      await api.post("/api/users/me/consents", { scope: "bridge_ai", granted: allowAI });
      await refreshUser();

      const pendingJoin = sessionStorage.getItem("konect_pending_join");
      if (pendingJoin) {
        sessionStorage.removeItem("konect_pending_join");
        try {
          const joined = await api.post<any>(`/api/bridge/join/${encodeURIComponent(pendingJoin)}`);
          navigate(`/bridge?session=${joined.id}`);
          return;
        } catch {
          // fallback to home
        }
      }

      const intent = sessionStorage.getItem("konect_post_intent");
      sessionStorage.removeItem("konect_post_intent");
      if (intent === "sanctuary") navigate("/sanctuary");
      else if (intent === "bridge") navigate("/bridge");
      else if (intent === "personality") navigate("/personality");
      else navigate("/");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="konect-ambient-bg min-h-screen flex items-center justify-center p-6 text-[var(--text-primary)]">
      <motion.form
        initial={{ opacity: 0, y: 12 }}
        animate={{ opacity: 1, y: 0 }}
        onSubmit={handleFinish}
        className="relative z-10 w-full max-w-lg rounded-3xl glass-panel p-7 sm:p-9 space-y-6"
      >
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <KonectLogo size="sm" />
            <span className="inline-flex items-center gap-1.5 rounded-full glass-subtle px-3 py-1 text-xs font-medium text-accent-harmony">
              <Sparkles className="h-3.5 w-3.5" /> Step {step} of 2
            </span>
          </div>
          <div className="flex gap-1.5">
            <span className={`h-1.5 w-8 rounded-full ${step === 1 ? "bg-brand-500" : "bg-harmony-500"}`} />
            <span className={`h-1.5 w-8 rounded-full ${step === 2 ? "bg-brand-500" : "bg-[var(--border-subtle)]"}`} />
          </div>
        </div>

        {step === 1 ? (
          <div className="space-y-5">
            <div>
              <h1 className="font-serif text-3xl font-medium">How should people see you?</h1>
              <p className="mt-1 text-xs text-[var(--text-secondary)]">
                Pick a display name, color, and communication pace. You can change these anytime.
              </p>
            </div>

            <div>
              <label className="mb-1.5 block text-xs font-medium text-[var(--text-secondary)]">Display Name</label>
              <input
                required
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                className="w-full rounded-xl glass-subtle px-3.5 py-2.5 text-sm outline-none focus:border-brand-400"
              />
            </div>

            <div>
              <label className="mb-2 block text-xs font-medium text-[var(--text-secondary)]">Your Color</label>
              <div className="flex gap-3">
                {AVATAR_COLORS.map((c) => (
                  <button
                    type="button"
                    key={c}
                    onClick={() => setAvatarColor(c)}
                    className="flex h-9 w-9 items-center justify-center rounded-full text-white transition hover:scale-110 shadow-md"
                    style={{ backgroundColor: c }}
                  >
                    {avatarColor === c && <Check className="h-4 w-4" />}
                  </button>
                ))}
              </div>
            </div>

            <div>
              <label className="mb-2 block text-xs font-medium text-[var(--text-secondary)]">
                Your natural conversation style
              </label>
              <div className="grid grid-cols-2 gap-2.5">
                {[
                  { id: "reflective", label: "Thoughtful & calm" },
                  { id: "direct", label: "Clear & direct" },
                  { id: "empathetic", label: "Feelings-first" },
                  { id: "analytical", label: "Practical & structured" },
                ].map((opt) => (
                  <button
                    type="button"
                    key={opt.id}
                    onClick={() => setCommStyle(opt.id)}
                    className={`rounded-xl p-3 text-left text-xs font-medium border transition ${
                      commStyle === opt.id
                        ? "border-brand-500 bg-brand-500/15 text-accent-brand"
                        : "border-[var(--border-subtle)] glass-subtle text-[var(--text-secondary)]"
                    }`}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
            </div>

            <button
              type="button"
              onClick={() => setStep(2)}
              className="flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-brand-600 to-harmony-600 py-3 text-sm font-semibold text-white shadow-lg"
            >
              Next <ArrowRight className="h-4 w-4" />
            </button>
          </div>
        ) : (
          <div className="space-y-5">
            <div>
              <h1 className="font-serif text-3xl font-medium">How Harmony joins your chats</h1>
              <p className="mt-1 text-xs text-[var(--text-secondary)]">
                Harmony never dominates the room. It helps keep talks flowing, clear up misunderstandings, and spot common ground.
              </p>
            </div>

            <div className="rounded-2xl glass-subtle p-4 space-y-2.5 text-xs">
              <div className="flex items-center gap-2 font-semibold text-harmony-400">
                <Lock className="h-4 w-4" /> Your privacy, in plain language
              </div>
              <p className="text-[var(--text-secondary)] leading-relaxed">
                Private reflections and thoughts you prepare before a shared talk stay <strong>100% private to you</strong> unless you explicitly tap to share them.
              </p>
            </div>

            <div className="space-y-2.5">
              <label className="flex items-center justify-between rounded-2xl glass-subtle p-3.5 text-xs cursor-pointer">
                <span className="flex items-center gap-2.5 font-medium">
                  <Users className="h-4 w-4 text-brand-400" />
                  Let Harmony gently help in shared conversations
                </span>
                <input
                  type="checkbox"
                  checked={allowAI}
                  onChange={(e) => setAllowAI(e.target.checked)}
                  className="h-4 w-4 accent-harmony-500"
                />
              </label>

              {allowAI && (
                <div className="grid grid-cols-3 gap-2 pt-1">
                  {[
                    { id: "minimal", label: "Quiet", sub: "Rarely chimes in" },
                    { id: "balanced", label: "Balanced", sub: "Only when useful" },
                    { id: "proactive", label: "Active", sub: "Offers prompts" },
                  ].map((s) => (
                    <button
                      type="button"
                      key={s.id}
                      onClick={() => setAiStyle(s.id as any)}
                      className={`rounded-xl p-2.5 text-left border transition ${
                        aiStyle === s.id
                          ? "border-harmony-400 bg-harmony-500/15"
                          : "border-[var(--border-subtle)] glass-subtle"
                      }`}
                    >
                      <div className="text-xs font-semibold">{s.label}</div>
                      <div className="text-[10px] text-[var(--text-secondary)]">{s.sub}</div>
                    </button>
                  ))}
                </div>
              )}
            </div>

            <div className="flex items-center justify-between text-[11px] text-[var(--text-secondary)] pt-1">
              <span>Want Harmony to adapt to your communication preferences?</span>
              <button
                type="button"
                onClick={() => {
                  sessionStorage.setItem("konect_post_intent", "personality");
                }}
                className="font-semibold text-harmony-400 hover:underline"
              >
                Optional setup after onboarding
              </button>
            </div>

            <div className="flex gap-2.5">
              <button
                type="button"
                onClick={() => setStep(1)}
                className="rounded-xl glass-subtle px-4 py-3 text-xs font-semibold"
              >
                Back
              </button>
              <button
                type="submit"
                disabled={saving}
                className="flex flex-1 items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-brand-600 to-harmony-600 py-3 text-sm font-semibold text-white shadow-lg"
              >
                {saving ? "Setting up..." : "Enter Konect.US"}
                <ArrowRight className="h-4 w-4" />
              </button>
            </div>
          </div>
        )}
      </motion.form>
    </div>
  );
};
