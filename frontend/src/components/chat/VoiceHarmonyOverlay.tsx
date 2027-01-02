import React, { useState } from "react";
import { createPortal } from "react-dom";
import { motion } from "framer-motion";
import { AlertCircle, Keyboard, Mic, MicOff, Pause, Play, Send, Volume2, VolumeX, X } from "lucide-react";
import { VOICE_LANG_OPTIONS, VoiceLang } from "../../lib/useVoiceHarmony";

/** Sleek modern inline thinking indicator matching Screen 3 ("NIA is working...") */
export const HarmonyWorkingAnimation: React.FC<{ label?: string }> = ({
  label = "NIA is thinking...",
}) => {
  return (
    <motion.div
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, y: 4 }}
      className="flex items-center gap-2.5 px-1 py-1.5"
    >
      <div className="relative flex h-6 w-6 shrink-0 items-center justify-center">
        <span className="orb-ring-pulse absolute inset-0 rounded-full bg-gradient-to-tr from-[#f25f64] to-[#a78bfa]" />
        <span className="harmony-orb-mini relative h-5 w-5 rounded-full" />
      </div>
      <div className="flex items-center gap-2 text-[13px] font-medium text-[var(--text-secondary)]">
        <span>{label}</span>
        <span className="inline-flex gap-0.5">
          {[0, 1, 2].map((i) => (
            <motion.span
              key={i}
              animate={{ opacity: [0.3, 1, 0.3], y: [0, -2, 0] }}
              transition={{ duration: 1.0, repeat: Infinity, delay: i * 0.16 }}
              className="h-1 w-1 rounded-full bg-[#db4c8a]"
            />
          ))}
        </span>
      </div>
    </motion.div>
  );
};

interface VoiceHarmonyOverlayProps {
  open: boolean;
  listening: boolean;
  waitingToSubmit?: boolean;
  thinking: boolean;
  speaking: boolean;
  autoSpeak: boolean;
  supported: boolean;
  paused?: boolean;
  transcript: string;
  voiceError?: string | null;
  lang: VoiceLang;
  lastAiReply: string;
  onChangeLang: (lang: VoiceLang) => void;
  onToggleListen: () => void;
  onTogglePause: () => void;
  onToggleAutoSpeak: () => void;
  onSendTranscript: () => void;
  onSendTypedCommand: (text: string) => void;
  onClose: () => void;
}

/**
 * Screen 2 — Full-Screen Voice / Listening Interface
 * Uses desktop coral / pink / lavender palette (exact layout of the middle reference phone!).
 * Includes language selector, explicit error feedback, and keyboard fallback if mic is blocked.
 */
export const VoiceHarmonyOverlay: React.FC<VoiceHarmonyOverlayProps> = ({
  open,
  listening,
  waitingToSubmit = false,
  thinking,
  speaking,
  autoSpeak,
  supported,
  paused = false,
  transcript,
  voiceError,
  lang,
  lastAiReply,
  onChangeLang,
  onToggleListen,
  onTogglePause,
  onToggleAutoSpeak,
  onSendTranscript,
  onSendTypedCommand,
  onClose,
}) => {
  const [showTypeBox, setShowTypeBox] = useState(false);
  const [typedDraft, setTypedDraft] = useState("");

  if (!open) return null;

  const statusText = thinking
    ? "NIA is thinking..."
    : speaking
    ? "NIA is speaking..."
    : listening && waitingToSubmit
    ? "Take your time — sending after you pause (or tap Send)"
    : listening
    ? "NIA is listening — speak freely..."
    : paused
    ? "Paused — tap Play or Mic to continue"
    : "Welcome to NIA · Namastey Intelligence Assistant";

  const activePulse = listening || thinking || speaking;

  const rawText = (transcript || (!listening && lastAiReply ? lastAiReply : "")).trim();
  const words = rawText ? rawText.split(/\s+/) : [];
  const leadCount = Math.min(words.length, Math.max(4, Math.ceil(words.length * 0.55)));
  const leadText = words.slice(0, leadCount).join(" ");
  const tailText = words.slice(leadCount).join(" ");

  const handleTypedSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const clean = typedDraft.trim();
    if (!clean || thinking) return;
    setTypedDraft("");
    onSendTypedCommand(clean);
  };

  const overlay = (
    <motion.div
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
      transition={{ duration: 0.2 }}
      className="fixed inset-0 z-[80] flex flex-col justify-between mobile-chat-aura px-5 pt-[max(1.75rem,env(safe-area-inset-top))] pb-[max(1.75rem,env(safe-area-inset-bottom))] md:py-10 scroll-y-touch"
    >
      {/* Top Bar: Language Pill | Centered "✕ Close chat" | Mute + Type Toggle */}
      <div className="relative flex items-center justify-between w-full max-w-2xl mx-auto gap-2">
        <select
          aria-label="Voice language"
          value={lang}
          onChange={(e) => onChangeLang(e.target.value as VoiceLang)}
          className="rounded-full glass-pill px-3 py-1.5 text-[11.5px] font-semibold outline-none cursor-pointer"
        >
          {VOICE_LANG_OPTIONS.map((opt) => (
            <option key={opt.code} value={opt.code}>
              {opt.label}
            </option>
          ))}
        </select>

        <button
          type="button"
          onClick={onClose}
          className="inline-flex items-center gap-1.5 rounded-full glass-pill px-4 py-1.5 text-[13px] font-medium text-[var(--text-primary)] backdrop-blur-md hover:scale-[1.02] transition"
        >
          <X className="h-3.5 w-3.5" /> Close chat
        </button>

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setShowTypeBox((v) => !v)}
            className={`flex h-9 w-9 items-center justify-center rounded-full glass-pill backdrop-blur-md transition ${
              showTypeBox ? "text-accent-brand border-[#db4c8a]/40" : "text-[var(--text-primary)]"
            }`}
            title="Type a command inside voice mode"
          >
            <Keyboard className="h-4 w-4" />
          </button>
          <button
            type="button"
            onClick={onToggleAutoSpeak}
            className="flex h-9 w-9 items-center justify-center rounded-full glass-pill backdrop-blur-md text-[var(--text-primary)] hover:scale-105 transition"
            title={autoSpeak ? "Mute NIA voice reply" : "Unmute NIA voice reply"}
          >
            {autoSpeak ? <Volume2 className="h-4 w-4 text-accent-brand" /> : <VolumeX className="h-4 w-4" />}
          </button>
        </div>
      </div>

      {/* Center Stage: Luminous 3D Coral-Pink-Lavender Orb + Live Transcript + Error Feedback */}
      <div className="flex flex-col items-center justify-center flex-1 min-h-0 max-w-md mx-auto w-full text-center gap-5 my-3">
        <div className="relative flex h-52 w-52 sm:h-60 sm:w-60 items-center justify-center">
          {activePulse && (
            <>
              <span className="orb-ring-pulse absolute inset-2 rounded-full border border-[#ff7aa2]/45" />
              <span
                className="orb-ring-pulse absolute inset-6 rounded-full border border-[#a78bfa]/40"
                style={{ animationDelay: "0.75s" }}
              />
            </>
          )}
          <motion.div
            animate={
              thinking
                ? { scale: [1, 1.07, 0.97, 1], rotate: [0, 8, -8, 0] }
                : listening || speaking
                ? { scale: [1, 1.055, 1] }
                : { scale: 1 }
            }
            transition={{ duration: 2.0, repeat: activePulse ? Infinity : 0, ease: "easeInOut" }}
            onClick={() => {
              if (supported && !thinking) onToggleListen();
            }}
            className={`harmony-orb-3d orb-breathe relative h-40 w-40 sm:h-48 sm:w-48 rounded-full ${
              supported && !thinking ? "cursor-pointer" : ""
            }`}
            title={listening ? "Tap to stop listening" : "Tap to speak"}
          />
        </div>

        <div className="space-y-3 w-full px-2">
          <div className="text-[13px] font-medium tracking-wide text-[var(--text-muted)]">
            {statusText}
          </div>

          {voiceError && (
            <div className="mx-auto flex max-w-sm items-start gap-2 rounded-2xl border border-rose-500/35 bg-rose-500/12 px-3.5 py-2.5 text-left text-xs text-rose-400">
              <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
              <span>{voiceError}</span>
            </div>
          )}

          {!supported && !voiceError && (
            <p className="rounded-2xl glass-subtle px-4 py-2 text-xs text-accent-rose">
              Voice recognition isn&apos;t supported in this browser — try Chrome or Edge, or type below.
            </p>
          )}

          {rawText ? (
            <p className="text-[19px] sm:text-[21px] font-medium leading-[1.38] tracking-[-0.015em] max-h-32 overflow-y-auto no-scrollbar">
              <span className="text-[var(--text-primary)]">{leadText}</span>
              {tailText && <span className="text-[var(--text-muted)]"> {tailText}</span>}
            </p>
          ) : (
            <div className="space-y-1">
              <p className="text-[20px] font-semibold tracking-tight text-[var(--text-primary)]">
                Welcome to NIA
              </p>
              <p className="text-[12px] font-medium uppercase tracking-wider text-accent-brand">
                Namastey Intelligence Assistant
              </p>
              <p className="text-[14.5px] leading-[1.45] text-[var(--text-secondary)] pt-1">
                Go ahead whenever you&apos;re ready — take your time, I&apos;ll wait for you to finish.
              </p>
            </div>
          )}
        </div>
      </div>

      {/* Optional Keyboard Fallback Input (auto-shown if mic unsupported or user clicks keyboard icon) */}
      <div className="w-full max-w-md mx-auto space-y-4 safe-bottom">
        {(showTypeBox || !supported || !!voiceError) && (
          <form
            onSubmit={handleTypedSubmit}
            className="flex items-center gap-2 rounded-full glass-surface-strong px-3.5 py-1.5"
          >
            <input
              value={typedDraft}
              onChange={(e) => setTypedDraft(e.target.value)}
              disabled={thinking}
              placeholder="Or type a message to talk aloud..."
              className="flex-1 bg-transparent py-1.5 text-[13.5px] text-[var(--text-primary)] placeholder:text-[var(--text-muted)] outline-none"
            />
            <button
              type="submit"
              disabled={thinking || !typedDraft.trim()}
              className="harmony-cta-gradient flex h-8 w-8 shrink-0 items-center justify-center rounded-full disabled:opacity-40"
              title="Send"
            >
              <Send className="h-3.5 w-3.5" />
            </button>
          </form>
        )}

        {/* Bottom Controls: Play/Pause | Glowing Center Mic CTA | Send Arrow */}
        <div className="flex items-center justify-center gap-6">
          <button
            type="button"
            onClick={onTogglePause}
            className="flex h-12 w-12 items-center justify-center rounded-full glass-pill backdrop-blur-md text-[var(--text-primary)] hover:scale-105 transition"
            title={listening || speaking ? "Pause voice conversation" : "Resume listening"}
          >
            {listening || speaking ? <Pause className="h-4 w-4" /> : <Play className="h-4 w-4 ml-0.5" />}
          </button>

          <div className="relative flex h-20 w-20 items-center justify-center">
            {listening && (
              <span className="orb-ring-pulse absolute inset-0 rounded-full bg-gradient-to-tr from-[#f25f64]/50 to-[#a78bfa]/40" />
            )}
            <button
              type="button"
              onClick={onToggleListen}
              disabled={!supported || thinking}
              className="harmony-cta-gradient relative flex h-16 w-16 items-center justify-center rounded-full disabled:opacity-45"
              title={listening ? "Stop & send" : "Start speaking"}
            >
              {listening ? <MicOff className="h-6 w-6" /> : <Mic className="h-6 w-6" />}
            </button>
          </div>

          <button
            type="button"
            onClick={() => {
              if (transcript.trim()) onSendTranscript();
              else onClose();
            }}
            className="flex h-12 w-12 items-center justify-center rounded-full glass-pill backdrop-blur-md text-[var(--text-primary)] hover:scale-105 transition"
            title={transcript.trim() ? "Send spoken text now" : "Close voice & view chat"}
          >
            <Send className="h-4 w-4" />
          </button>
        </div>
      </div>
    </motion.div>
  );

  return typeof document !== "undefined" ? createPortal(overlay, document.body) : overlay;
};
