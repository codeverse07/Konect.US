import React, { useState } from "react";
import { Link } from "react-router-dom";
import { Brain, Save, Shield, Trash2, User as UserIcon } from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { useAuth } from "../context/AuthContext";
import { api } from "../lib/api";

export const SettingsPage: React.FC = () => {
  const { user, refreshUser, logout } = useAuth();
  const [displayName, setDisplayName] = useState(user?.profile.display_name || "");
  const [bio, setBio] = useState(user?.profile.bio || "");
  const [culturalBg, setCulturalBg] = useState(user?.profile.cultural_background || "");
  const [commStyle, setCommStyle] = useState(user?.profile.communication_style || "reflective");
  const [allowAI, setAllowAI] = useState(user?.preferences.allow_ai_facilitation ?? true);
  const [aiStyle, setAiStyle] = useState(user?.preferences.ai_intervention_style || "balanced");
  const [readReceipts, setReadReceipts] = useState(user?.preferences.allow_read_receipts ?? true);
  const [typingInd, setTypingInd] = useState(user?.preferences.allow_typing_indicators ?? true);
  const [onlineStatus, setOnlineStatus] = useState(user?.preferences.show_online_status ?? true);
  const [savedMsg, setSavedMsg] = useState<string | null>(null);

  const [delPass, setDelPass] = useState("");
  const [delConfirm, setDelConfirm] = useState("");
  const [delErr, setDelErr] = useState<string | null>(null);

  const saveAll = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavedMsg(null);
    await api.patch("/api/users/me/profile", {
      display_name: displayName,
      bio,
      cultural_background: culturalBg,
      communication_style: commStyle,
    });
    await api.patch("/api/users/me/preferences", {
      allow_ai_facilitation: allowAI,
      ai_intervention_style: aiStyle,
      allow_read_receipts: readReceipts,
      allow_typing_indicators: typingInd,
      show_online_status: onlineStatus,
    });
    await api.post("/api/users/me/consents", { scope: "bridge_ai", granted: allowAI });
    await refreshUser();
    setSavedMsg("Profile, privacy preferences, and consent settings saved.");
  };

  const handleDelete = async (e: React.FormEvent) => {
    e.preventDefault();
    setDelErr(null);
    try {
      await api.post("/api/auth/delete-account", { password: delPass, confirmation_text: delConfirm });
      await logout();
    } catch (err: any) {
      setDelErr(err.message || "Could not delete account.");
    }
  };

  return (
    <AppShell>
      <div className="mx-auto max-w-3xl p-6 space-y-6">
        <h1 className="text-2xl font-bold">Profile, Privacy & Consent Settings</h1>

        {savedMsg && <div className="rounded-xl bg-emerald-500/15 p-3 text-xs text-emerald-400">{savedMsg}</div>}

        <form onSubmit={saveAll} className="rounded-2xl glass-panel p-6 space-y-5">
          <div className="flex items-center gap-2 font-semibold text-sm">
            <UserIcon className="h-4 w-4 text-brand-400" /> Public Profile
          </div>
          <div className="grid sm:grid-cols-2 gap-4">
            <div>
              <label className="mb-1 block text-xs text-[var(--text-secondary)]">Display Name</label>
              <input
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs text-[var(--text-secondary)]">Communication Style</label>
              <select
                value={commStyle}
                onChange={(e) => setCommStyle(e.target.value)}
                className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3 py-2 text-sm"
              >
                <option value="reflective">Reflective</option>
                <option value="direct">Direct</option>
                <option value="empathetic">Empathetic</option>
                <option value="analytical">Analytical</option>
              </select>
            </div>
          </div>
          <input
            value={culturalBg}
            onChange={(e) => setCulturalBg(e.target.value)}
            placeholder="Cultural / regional context"
            className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3 py-2 text-sm"
          />
          <textarea
            rows={2}
            value={bio}
            onChange={(e) => setBio(e.target.value)}
            placeholder="Short bio"
            className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-elevated)] p-3 text-sm"
          />

          <div className="border-t border-[var(--border-subtle)] pt-4 space-y-3">
            <div className="flex items-center gap-2 font-semibold text-sm">
              <Shield className="h-4 w-4 text-harmony-400" /> Privacy & AI Controls
            </div>
            {[
              { label: "Allow AI Harmony facilitation in shared Bridge sessions", checked: allowAI, set: setAllowAI },
              { label: "Share read receipts", checked: readReceipts, set: setReadReceipts },
              { label: "Share typing indicators", checked: typingInd, set: setTypingInd },
              { label: "Show online presence", checked: onlineStatus, set: setOnlineStatus },
            ].map((item) => (
              <label key={item.label} className="flex items-center justify-between text-xs cursor-pointer">
                <span>{item.label}</span>
                <input
                  type="checkbox"
                  checked={item.checked}
                  onChange={(e) => item.set(e.target.checked)}
                  className="h-4 w-4 accent-brand-500"
                />
              </label>
            ))}
            <div>
              <label className="mb-1 block text-xs text-[var(--text-secondary)]">AI Pacing Style</label>
              <select
                value={aiStyle}
                onChange={(e) => setAiStyle(e.target.value as any)}
                className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3 py-1.5 text-xs"
              >
                <option value="minimal">Minimal (speak rarely)</option>
                <option value="balanced">Balanced</option>
                <option value="proactive">Proactive</option>
              </select>
            </div>
          </div>

          <button type="submit" className="harmony-cta-gradient inline-flex items-center gap-2 rounded-full px-4 py-2 text-xs font-semibold">
            <Save className="h-4 w-4" /> Save Changes
          </button>
        </form>

        {/* AI Personality & Adaptation V2 Link Card */}
        <div className="rounded-2xl glass-panel p-5 flex flex-wrap items-center justify-between gap-4">
          <div className="space-y-1 max-w-lg">
            <div className="flex items-center gap-2 font-semibold text-sm">
              <Brain className="h-4 w-4 text-harmony-400" /> AI Personality &amp; Adaptation
            </div>
            <p className="text-xs text-[var(--text-secondary)]">
              Take the optional 16-question preference assessment, manage opt-in behavioural learning consent, or override learned patterns.
            </p>
          </div>
          <Link
            to="/personality"
            className="harmony-cta-gradient inline-flex items-center gap-2 rounded-full px-4 py-2 text-xs font-semibold"
          >
            Manage Personalization
          </Link>
        </div>

        {/* Danger Zone */}
        <form onSubmit={handleDelete} className="rounded-2xl border border-rose-500/30 bg-rose-500/5 p-6 space-y-3">
          <div className="flex items-center gap-2 font-semibold text-sm text-rose-400">
            <Trash2 className="h-4 w-4" /> Delete Account Permanently
          </div>
          <p className="text-xs text-[var(--text-secondary)]">
            Permanently deletes your account, Inner Sanctuary history, journals, and private perspectives.
          </p>
          {delErr && <div className="text-xs text-rose-400">{delErr}</div>}
          <div className="grid sm:grid-cols-2 gap-3">
            <input
              required
              type="password"
              value={delPass}
              onChange={(e) => setDelPass(e.target.value)}
              placeholder="Current password"
              className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3 py-2 text-xs"
            />
            <input
              required
              value={delConfirm}
              onChange={(e) => setDelConfirm(e.target.value)}
              placeholder="Type DELETE to confirm"
              className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3 py-2 text-xs"
            />
          </div>
          <button type="submit" className="rounded-xl bg-rose-600 px-4 py-2 text-xs font-semibold text-white">
            Delete Account
          </button>
        </form>
      </div>
    </AppShell>
  );
};
