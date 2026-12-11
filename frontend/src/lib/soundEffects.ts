/**
 * Lightweight Web Audio API synthesizer for pleasant, non-intrusive
 * notification chimes across invites, messages, AI responses, reactions, and state changes.
 */

export type NotificationSoundKind = "message" | "ai" | "invite" | "reaction" | "change" | "sent";

const SOUND_PREF_KEY = "konect_sound_enabled";

let sharedCtx: AudioContext | null = null;
let unlocked = false;

export function isSoundEnabled(): boolean {
  const raw = localStorage.getItem(SOUND_PREF_KEY);
  return raw !== "false";
}

export function setSoundEnabled(enabled: boolean): void {
  localStorage.setItem(SOUND_PREF_KEY, enabled ? "true" : "false");
}

function getAudioContext(): AudioContext | null {
  if (typeof window === "undefined") return null;
  const Ctx = window.AudioContext || (window as any).webkitAudioContext;
  if (!Ctx) return null;
  if (!sharedCtx) {
    sharedCtx = new Ctx();
  }
  if (sharedCtx.state === "suspended") {
    sharedCtx.resume().catch(() => {});
  }
  return sharedCtx;
}

export function installAudioUnlock(): () => void {
  if (typeof window === "undefined" || unlocked) return () => {};
  const unlock = () => {
    const ctx = getAudioContext();
    if (ctx && ctx.state === "suspended") {
      ctx.resume().catch(() => {});
    }
    unlocked = true;
  };
  window.addEventListener("pointerdown", unlock, { passive: true });
  window.addEventListener("keydown", unlock, { passive: true });
  return () => {
    window.removeEventListener("pointerdown", unlock);
    window.removeEventListener("keydown", unlock);
  };
}

function playTone(
  ctx: AudioContext,
  freq: number,
  startOffsetSec: number,
  durationSec: number,
  volume = 0.08,
  type: OscillatorType = "sine"
) {
  const now = ctx.currentTime + startOffsetSec;
  const osc = ctx.createOscillator();
  const gain = ctx.createGain();
  osc.type = type;
  osc.frequency.setValueAtTime(freq, now);

  gain.gain.setValueAtTime(0.0001, now);
  gain.gain.exponentialRampToValueAtTime(volume, now + 0.018);
  gain.gain.exponentialRampToValueAtTime(0.0001, now + durationSec);

  osc.connect(gain);
  gain.connect(ctx.destination);
  osc.start(now);
  osc.stop(now + durationSec + 0.02);
}

export function playNotificationSound(kind: NotificationSoundKind, force = false): void {
  if (!force && !isSoundEnabled()) return;
  const ctx = getAudioContext();
  if (!ctx) return;

  try {
    if (kind === "message") {
      // Warm two-note marimba chime (C5 -> E5)
      playTone(ctx, 523.25, 0, 0.16, 0.09, "sine");
      playTone(ctx, 659.25, 0.09, 0.22, 0.085, "sine");
    } else if (kind === "ai") {
      // Serene harmonic shimmer (E5 -> G#5 -> B5)
      playTone(ctx, 659.25, 0, 0.18, 0.06, "triangle");
      playTone(ctx, 830.61, 0.08, 0.2, 0.055, "sine");
      playTone(ctx, 987.77, 0.16, 0.28, 0.05, "sine");
    } else if (kind === "invite") {
      // Welcoming 3-note chord chime (D5 -> F#5 -> A5)
      playTone(ctx, 587.33, 0, 0.2, 0.09, "sine");
      playTone(ctx, 739.99, 0.1, 0.22, 0.085, "sine");
      playTone(ctx, 880.0, 0.2, 0.34, 0.09, "sine");
    } else if (kind === "reaction") {
      // Soft droplet tap (A5)
      playTone(ctx, 880.0, 0, 0.11, 0.06, "sine");
    } else if (kind === "change") {
      // Calm status transition chime (G5 -> D5)
      playTone(ctx, 783.99, 0, 0.14, 0.07, "sine");
      playTone(ctx, 587.33, 0.11, 0.22, 0.065, "sine");
    } else if (kind === "sent") {
      // Subtle crisp pop
      playTone(ctx, 440.0, 0, 0.07, 0.035, "sine");
    }
  } catch {
    // ignore audio playback blocks
  }
}
