import React, { useEffect, useState } from "react";
import { Clock, HeartHandshake, ShieldAlert } from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { api } from "../lib/api";

export const SafetySupportPage: React.FC = () => {
  const [info, setInfo] = useState<any>(null);
  const [reports, setReports] = useState<any[]>([]);
  const [category, setCategory] = useState("human_escalation");
  const [severity, setSeverity] = useState("medium");
  const [description, setDescription] = useState("");
  const [submittedMsg, setSubmittedMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const load = async () => {
    try {
      const [res, rpts] = await Promise.all([api.get("/api/safety/resources"), api.get("/api/safety/reports")]);
      setInfo(res);
      setReports(rpts);
    } catch (err: any) {
      setErrorMsg(err.message || "Could not load safety support information.");
    }
  };

  useEffect(() => {
    load();
  }, []);

  const submitReport = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmittedMsg(null);
    setErrorMsg(null);
    if (description.trim().length < 5) {
      setErrorMsg("Please provide a brief description (at least 5 characters).");
      return;
    }
    try {
      await api.post("/api/safety/reports", { category, severity, description: description.trim(), freeze_session: true });
      setDescription("");
      setSubmittedMsg("Your safety note has been logged for review.");
      load();
    } catch (err: any) {
      setErrorMsg(err.message || "Could not submit your safety report. Please try again.");
    }
  };

  return (
    <AppShell>
      <div className="mx-auto max-w-4xl p-4 sm:p-6 space-y-6">
        {/* India Launch Underway Banner */}
        <div className="rounded-2xl border border-amber-500/40 bg-amber-500/10 p-6 space-y-2.5">
          <div className="flex items-center gap-2.5 text-accent-amber font-bold text-lg">
            <Clock className="h-5 w-5" />
            {info?.headline || "India Help & Safety Support — Launching Soon"}
          </div>
          <p className="text-sm font-semibold text-[var(--text-primary)]">
            We are underway building our dedicated India Help & Safety support center. This feature will launch soon.
          </p>
          <p className="text-xs leading-relaxed text-[var(--text-secondary)]">
            {info?.disclaimer ||
              "Konect.US is a communication platform, not a medical or emergency service. If you ever feel unsafe in a shared conversation, you can pause or end the session immediately."}
          </p>
        </div>

        <div className="grid gap-4 md:grid-cols-2 items-stretch">
          {(info?.resources || []).map((r: any, i: number) => (
            <div key={i} className="flex h-full flex-col rounded-2xl bg-[var(--bg-surface-solid)] border border-[var(--border-subtle)] p-4 space-y-1.5 shadow-sm">
              <div className="flex items-center gap-2 font-bold text-sm text-[var(--text-primary)]">
                <ShieldAlert className="h-4 w-4 shrink-0 text-accent-amber" /> {r.title}
              </div>
              <div className="text-xs font-semibold text-accent-brand">{r.contact}</div>
              <p className="text-xs leading-relaxed text-[var(--text-secondary)]">{r.description}</p>
            </div>
          ))}
        </div>

        {/* Report / Flag Interaction Form */}
        <form onSubmit={submitReport} className="rounded-2xl bg-[var(--bg-surface-solid)] border border-[var(--border-subtle)] p-5 space-y-4 shadow-sm">
          <h2 className="font-bold text-sm flex items-center gap-2 text-[var(--text-primary)]">
            <HeartHandshake className="h-4 w-4 text-accent-rose" /> Flag an Unsafe Interaction or Leave Feedback
          </h2>
          {submittedMsg && (
            <div className="rounded-xl bg-emerald-500/15 p-3 text-xs font-semibold text-emerald-500">{submittedMsg}</div>
          )}
          {errorMsg && (
            <div className="rounded-xl bg-rose-500/15 border border-rose-500/30 p-3 text-xs font-semibold text-rose-400">{errorMsg}</div>
          )}
          <div className="grid sm:grid-cols-2 gap-3">
            <select
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              className="rounded-xl glass-subtle px-3 py-2 text-sm text-[var(--text-primary)]"
            >
              <option value="human_escalation">Request Human Review</option>
              <option value="abuse">Abuse or Threats</option>
              <option value="coercion">Coercion or Pressure</option>
              <option value="harassment">Harassment</option>
              <option value="privacy_concern">Privacy Concern</option>
            </select>
            <select
              value={severity}
              onChange={(e) => setSeverity(e.target.value)}
              className="rounded-xl glass-subtle px-3 py-2 text-sm text-[var(--text-primary)]"
            >
              <option value="low">Low</option>
              <option value="medium">Medium</option>
              <option value="high">High</option>
              <option value="critical">Critical</option>
            </select>
          </div>
          <textarea
            required
            minLength={5}
            maxLength={4000}
            rows={3}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Share details so we can review..."
            className="w-full rounded-xl glass-subtle p-3 text-sm text-[var(--text-primary)] outline-none"
          />
          <button type="submit" className="rounded-xl bg-rose-600 px-4 py-2.5 text-xs font-bold text-white hover:bg-rose-700 transition">
            Submit Report
          </button>
        </form>

        {reports.length > 0 && (
          <div className="space-y-2">
            <h3 className="text-sm font-bold">Your Submitted Reports</h3>
            {reports.map((rep) => (
              <div key={rep.id} className="rounded-xl bg-[var(--bg-surface-solid)] border border-[var(--border-subtle)] p-3 text-xs flex flex-wrap justify-between items-start gap-2">
                <div className="min-w-0 flex-1 break-words">
                  <span className="font-bold capitalize">{rep.category.replace(/_/g, " ")}</span> · {rep.description}
                </div>
                <span className="shrink-0 rounded-full glass-subtle px-2.5 py-0.5 text-[11px] font-bold text-accent-amber capitalize">
                  {rep.status}
                </span>
              </div>
            ))}
          </div>
        )}
      </div>
    </AppShell>
  );
};
