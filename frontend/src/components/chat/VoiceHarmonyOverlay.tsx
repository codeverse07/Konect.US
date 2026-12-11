import React from "react";
import { motion } from "framer-motion";
import { Mic, MicOff, PhoneOff, Sparkles, Volume2, VolumeX } from "lucide-react";

export const HarmonyWorkingAnimation: React.FC<{ label?: string }> = ({
  label = "Harmony is thinking...",
}) => {
  const bars = [0.4, 0.85, 0.6, 1.0, 0.55, 0.9, 0.45];
  return (
    <motion.div
      initial={{ opacity: 0, y: 8, scale: 0.97 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      exit={{ opacity: 0, y: 6, scale: 0.97 }}
      className="mx-auto max-w-sm rounded-3xl bubble-ai px-5 py-3.5 shadow-xl overflow-hidden relative"
    >
      <div className="ai-shimmer-line absolute inset-x-0 top-0 h-[2px]" />
      <div className="flex items-center gap-3.5">
        <div className="relative flex h-9 w-9 shrink-0 items-center justify-center">
          <motion.span
            animate={{ scale: [1, 1.45, 1], opacity: [0.6, 0.15, 0.6] }}
            transition={{ duration: 1.8, repeat: Infinity, ease: "easeInOut" }}
            className="absolute inset-0 rounded-full bg-orange-500/40"
          />
          <motion.span
            animate={{ rotate: 360 }}
            transition={{ duration: 4, repeat: Infinity, ease: "linear" }}
            className="flex h-8 w-8 items-center justify-center rounded-full bg-gradient-to-br from-brand-500 to-amber-500 text-white shadow-md"
          >
            <Sparkles className="h-4 w-4" />
          </motion.span>
        </div>

        <div className="flex-1 min-w-0">
          <div className="text-xs font-bold text-accent-brand">{label}</div>
          <div className="mt-1.5 flex items-center gap-1 h-4">
            {bars.map((amp, i) => (
              <motion.span
                key={i}
                animate={{ height: ["4px", `${Math.round(amp * 16)}px`, "4px"] }}
                transition={{
                  duration: 0.85,
                  repeat: Infinity,
                  delay: i * 0.09,
                  ease: "easeInOut",
                }}
                className="w-1 rounded-full bg-gradient-to-t from-orange-600 to-amber-400"
              />
            ))}
          </div>
        </div>
      </div>
    </motion.div>
  );
};

interface VoiceHarmonyOverlayProps {
  open: boolean;
  listening: boolean;
  thinking: boolean;
  speaking: boolean;
  autoSpeak: boolean;
  supported: boolean;
  transcript: string;
  lastAiReply: string;
  onToggleListen: () => void;
  onToggleAutoSpeak: () => void;
  onStopSpeaking: () => void;
  onClose: () => void;
}

export const VoiceHarmonyOverlay: React.FC<VoiceHarmonyOverlayProps> = ({
  open,
  listening,
  thinking,
  speaking,
  autoSpeak,
  supported,
  transcript,
  lastAiReply,
  onToggleListen,
  onToggleAutoSpeak,
  onStopSpeaking,
  onClose,
}) => {
  if (!open) return null;

  const statusText = thinking
    ? "Harmony is working..."
    : speaking
    ? "Harmony is speaking"
    : listening
    ? "Listening to your voice..."
    : "Tap the mic to speak with Harmony";

  const activePulse = listening || thinking || speaking;

  return (
    <motion.div
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 p-4 backdrop-blur-xl"
    >
      <motion.div
        initial={{ scale: 0.94, y: 16 }}
        animate={{ scale: 1, y: 0 }}
        className="relative w-full max-w-md rounded-[32px] glass-surface-strong p-7 text-center space-y-6 overflow-hidden"
      >
        <div className="ai-shimmer-line absolute inset-x-0 top-0 h-[2px]" />

        <div className="flex items-center justify-between text-xs font-semibold text-[var(--text-secondary)]">
          <span className="inline-flex items-center gap-1.5 rounded-full glass-pill px-3 py-1 text-accent-brand">
            <Sparkles className="h-3.5 w-3.5" /> Harmony Voice Connection
          </span>
          <button
            onClick={onToggleAutoSpeak}
            className="inline-flex items-center gap-1 rounded-full glass-pill px-3 py-1 hover:border-brand-400 transition"
            title="Toggle automatic voice reply"
          >
            {autoSpeak ? <Volume2 className="h-3.5 w-3.5 text-accent-brand" /> : <VolumeX className="h-3.5 w-3.5" />}
            {autoSpeak ? "Voice On" : "Muted"}
          </button>
        </div>

        {/* Breathing Animated Orange Voice Orb */}
        <div className="relative mx-auto flex h-44 w-44 items-center justify-center">
          {activePulse && (
            <>
              <motion.div
                animate={{ scale: [1, 1.38, 1], opacity: [0.45, 0.08, 0.45] }}
                transition={{ duration: 2.2, repeat: Infinity, ease: "easeInOut" }}
                className="absolute inset-0 rounded-full bg-gradient-to-tr from-orange-600/45 to-amber-400/35 blur-md"
              />
              <motion.div
                animate={{ scale: [1.05, 1.24, 1.05], rotate: [0, 180, 360] }}
                transition={{ duration: 6, repeat: Infinity, ease: "linear" }}
                className="absolute inset-4 rounded-full border border-orange-400/45"
              />
            </>
          )}

          <motion.div
            animate={
              thinking
                ? { scale: [1, 1.08, 0.96, 1], rotate: [0, 10, -10, 0] }
                : listening || speaking
                ? { scale: [1, 1.07, 1] }
                : { scale: 1 }
            }
            transition={{ duration: 1.5, repeat: activePulse ? Infinity : 0, ease: "easeInOut" }}
            className="relative flex h-28 w-28 items-center justify-center rounded-full bg-gradient-to-br from-orange-500 via-brand-600 to-amber-500 text-white shadow-2xl shadow-orange-600/50"
          >
            <div className="flex items-center gap-1 h-8">
              {[0.5, 0.95, 0.65, 1.0, 0.7].map((amp, i) => (
                <motion.span
                  key={i}
                  animate={
                    activePulse
                      ? { height: ["6px", `${Math.round(amp * 28)}px`, "6px"] }
                      : { height: "8px" }
                  }
                  transition={{ duration: 0.7, repeat: Infinity, delay: i * 0.1 }}
                  className="w-1.5 rounded-full bg-white/95"
                />
              ))}
            </div>
          </motion.div>
        </div>

        <div className="space-y-2">
          <div className="text-base font-bold text-[var(--text-primary)]">{statusText}</div>
          {!supported && (
            <p className="text-xs text-accent-rose">
              Voice recognition is not supported in this browser (try Chrome or Edge). Text & voice playback still work.
            </p>
          )}
          {transcript && (
            <div className="rounded-2xl glass-subtle p-3 text-xs italic text-[var(--text-primary)]">
              "{transcript}"
            </div>
          )}
          {lastAiReply && !listening && (
            <div className="max-h-28 overflow-y-auto rounded-2xl glass-subtle p-3 text-xs leading-relaxed text-[var(--text-secondary)]">
              {lastAiReply}
            </div>
          )}
        </div>

        <div className="flex items-center justify-center gap-4 pt-1">
          {speaking && (
            <button
              onClick={onStopSpeaking}
              className="flex h-12 w-12 items-center justify-center rounded-full glass-pill text-[var(--text-primary)] hover:border-brand-400 transition"
              title="Stop speaking"
            >
              <VolumeX className="h-5 w-5" />
            </button>
          )}

          <button
            onClick={onToggleListen}
            disabled={!supported || thinking}
            className={`flex h-14 w-14 items-center justify-center rounded-full text-white shadow-xl transition disabled:opacity-40 ${
              listening
                ? "bg-amber-600 ring-4 ring-amber-400/30"
                : "bg-gradient-to-r from-brand-600 to-orange-500 hover:scale-105"
            }`}
            title={listening ? "Stop listening" : "Speak"}
          >
            {listening ? <MicOff className="h-6 w-6" /> : <Mic className="h-6 w-6" />}
          </button>

          <button
            onClick={onClose}
            className="flex h-12 w-12 items-center justify-center rounded-full bg-rose-600 text-white shadow-lg hover:bg-rose-700 transition"
            title="End Voice Connection"
          >
            <PhoneOff className="h-5 w-5" />
          </button>
        </div>
      </motion.div>
    </motion.div>
  );
};
