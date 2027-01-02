import { useCallback, useEffect, useRef, useState } from "react";

export type VoiceLang = "en-IN" | "en-US" | "en-GB" | "hi-IN";

export const VOICE_LANG_OPTIONS: { code: VoiceLang; label: string }[] = [
  { code: "en-IN", label: "EN-IN" },
  { code: "en-US", label: "EN-US" },
  { code: "en-GB", label: "EN-GB" },
  { code: "hi-IN", label: "HI-IN" },
];

// Give users plenty of breathing room mid-thought instead of cutting them off on short pauses.
const SILENCE_SUBMIT_MS = 3200;
const NO_SPEECH_IDLE_MS = 20000;
const TTS_START_WATCHDOG_MS = 1800;

function formatSpeechError(code: string): { message: string; fatal: boolean } {
  switch (code) {
    case "not-allowed":
    case "service-not-allowed":
      return {
        message: "Microphone access was blocked. Allow microphone permission in your browser site settings and tap the mic again.",
        fatal: true,
      };
    case "audio-capture":
      return {
        message: "No microphone was detected or it is busy in another app. Connect a mic or type your message below.",
        fatal: true,
      };
    case "network":
      return {
        message: "Browser speech service could not be reached right now. Try Chrome/Edge, or type below to keep talking with NIA.",
        fatal: true,
      };
    case "no-speech":
      return {
        message: "Didn't catch anything yet — tap the mic whenever you're ready.",
        fatal: false,
      };
    case "language-not-supported":
      return {
        message: "Selected speech language isn't supported in this browser. Switch language at the top-left.",
        fatal: true,
      };
    case "aborted":
      return { message: "", fatal: false };
    default:
      return {
        message: `Voice input hit an issue (${code || "unknown"}). Tap the mic to retry or type below.`,
        fatal: false,
      };
  }
}

function formatForSpeech(raw: string): string {
  let clean = (raw || "")
    .replace(/^@(nia|harmony)\s*/i, "")
    .replace(/https?:\/\/\S+/gi, "")
    .replace(/[*_`#>~|]+/g, " ")
    .replace(/^\s*[-•]\s+/gm, "")
    .replace(/\s+/g, " ")
    .trim();
  try {
    clean = clean.replace(/\p{Extended_Pictographic}/gu, "");
  } catch {
    // Older JS engines without Unicode property escapes
  }
  return clean.replace(/\s+/g, " ").trim();
}

function pickNaturalVoice(voices: SpeechSynthesisVoice[], targetLang: VoiceLang): SpeechSynthesisVoice | undefined {
  if (!voices.length) return undefined;
  const targetLower = targetLang.toLowerCase();
  const baseLang = targetLower.slice(0, 2);

  const scoreVoice = (v: SpeechSynthesisVoice): number => {
    const name = v.name.toLowerCase();
    const lang = (v.lang || "").toLowerCase();
    let score = 0;

    if (lang === targetLower) score += 40;
    else if (lang.startsWith(baseLang)) score += 22;
    else if (baseLang === "en" && lang.startsWith("en")) score += 16;
    else return -100;

    // Prefer expressive neural / natural / warm human voices over flat legacy SAPI voices
    if (/natural|neural|online \(natural\)/i.test(name)) score += 45;
    if (/neerja|aria|jenny|sonia|natasha|libby|emma|ava|samantha|karen|moira|rishi|daniel/i.test(name)) score += 30;
    if (/google/i.test(name)) score += 18;
    // Prefer local voices when comparable so localhost doesn't stall on remote synthesis streams
    if (v.localService) score += 14;
    if (/female|woman/i.test(name)) score += 6;
    // Deprioritize robotic legacy desktop voices
    if (/ravi|heera|david|mark|espeak|festival|compact/i.test(name)) score -= 12;

    return score;
  };

  let best: SpeechSynthesisVoice | undefined;
  let bestScore = -999;
  for (const v of voices) {
    const s = scoreVoice(v);
    if (s > bestScore) {
      bestScore = s;
      best = v;
    }
  }
  return bestScore > 0 ? best : voices.find((v) => v.lang.toLowerCase().startsWith("en"));
}

export function useVoiceHarmony() {
  const [listening, setListening] = useState(false);
  const [waitingToSubmit, setWaitingToSubmit] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [autoSpeak, setAutoSpeak] = useState(true);
  const [transcript, setTranscript] = useState("");
  const [supported, setSupported] = useState(true);
  const [voiceError, setVoiceError] = useState<string | null>(null);
  const [fatalError, setFatalError] = useState(false);
  const [lang, setLang] = useState<VoiceLang>(() => {
    const saved = localStorage.getItem("konect_voice_lang") as VoiceLang | null;
    if (saved && VOICE_LANG_OPTIONS.some((o) => o.code === saved)) return saved;
    return "en-IN";
  });

  const recognitionRef = useRef<any>(null);
  const utterRef = useRef<SpeechSynthesisUtterance | null>(null);
  const transcriptRef = useRef("");
  const onFinalCallbackRef = useRef<((text: string) => void) | null>(null);
  const sessionIdRef = useRef(0);
  const manualStopRef = useRef(false);
  const emittedRef = useRef(false);
  const langRef = useRef<VoiceLang>(lang);
  const silenceTimerRef = useRef<number | undefined>(undefined);
  const idleTimerRef = useRef<number | undefined>(undefined);
  const speakTimerRef = useRef<number | undefined>(undefined);
  const speakStartTimerRef = useRef<number | undefined>(undefined);
  const speakWatchdogRef = useRef<number | undefined>(undefined);
  const restartTimerRef = useRef<number | undefined>(undefined);

  useEffect(() => {
    langRef.current = lang;
    localStorage.setItem("konect_voice_lang", lang);
  }, [lang]);

  const clearListenTimers = useCallback(() => {
    window.clearTimeout(silenceTimerRef.current);
    window.clearTimeout(idleTimerRef.current);
    window.clearTimeout(restartTimerRef.current);
  }, []);

  const clearSpeakTimers = useCallback(() => {
    window.clearTimeout(speakTimerRef.current);
    window.clearTimeout(speakStartTimerRef.current);
    window.clearTimeout(speakWatchdogRef.current);
  }, []);

  const detachActiveRecognition = useCallback((discard: boolean) => {
    const old = recognitionRef.current;
    recognitionRef.current = null;
    if (!old) return;
    old.onresult = null;
    old.onerror = null;
    old.onend = null;
    old.onstart = null;
    try {
      if (discard) old.abort();
      else old.stop();
    } catch {
      // ignore
    }
  }, []);

  useEffect(() => {
    const SpeechRec = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (!SpeechRec || (typeof window !== "undefined" && !window.isSecureContext)) {
      setSupported(false);
      if (typeof window !== "undefined" && !window.isSecureContext) {
        setVoiceError("Microphone requires HTTPS or localhost. Open via https:// or http://localhost, or type below.");
        setFatalError(true);
      }
    }

    const synth = typeof window !== "undefined" ? window.speechSynthesis : undefined;
    const handleVoicesChanged = () => {
      // Trigger voice list warm-up cleanly
      synth?.getVoices();
    };
    if (synth) {
      synth.getVoices();
      synth.addEventListener?.("voiceschanged", handleVoicesChanged);
    }

    return () => {
      sessionIdRef.current += 1;
      manualStopRef.current = true;
      clearListenTimers();
      clearSpeakTimers();
      detachActiveRecognition(true);
      try {
        synth?.removeEventListener?.("voiceschanged", handleVoicesChanged);
        synth?.cancel();
      } catch {
        // ignore
      }
      utterRef.current = null;
    };
  }, [clearListenTimers, clearSpeakTimers, detachActiveRecognition]);

  const clearVoiceError = useCallback(() => {
    setVoiceError(null);
    setFatalError(false);
  }, []);

  const resetTranscript = useCallback(() => {
    transcriptRef.current = "";
    setTranscript("");
    setWaitingToSubmit(false);
  }, []);

  const primeAudio = useCallback(() => {
    try {
      window.speechSynthesis?.getVoices();
      window.speechSynthesis?.resume?.();
    } catch {
      // ignore
    }
  }, []);

  const commitCurrentTurn = useCallback(
    (mySession: number) => {
      if (emittedRef.current || sessionIdRef.current !== mySession) return;
      const clean = transcriptRef.current.trim();
      clearListenTimers();
      manualStopRef.current = true;
      setWaitingToSubmit(false);
      setListening(false);
      detachActiveRecognition(true);
      if (!clean) return;
      emittedRef.current = true;
      const cb = onFinalCallbackRef.current;
      onFinalCallbackRef.current = null;
      cb?.(clean);
    },
    [clearListenTimers, detachActiveRecognition]
  );

  const startListening = useCallback(
    (onFinalResult: (text: string) => void): boolean => {
      if (typeof window !== "undefined" && !window.isSecureContext) {
        setSupported(false);
        setVoiceError("Microphone requires HTTPS or localhost. Open via https:// or http://localhost, or type below.");
        setFatalError(true);
        return false;
      }

      const SpeechRec = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
      if (!SpeechRec) {
        setSupported(false);
        setVoiceError("Speech recognition isn't supported in this browser. Try Chrome or Edge, or type below.");
        setFatalError(true);
        return false;
      }

      // Invalidate prior recognition callbacks so old onend can never kill the new turn.
      const mySession = ++sessionIdRef.current;
      manualStopRef.current = false;
      emittedRef.current = false;
      onFinalCallbackRef.current = onFinalResult;
      clearListenTimers();
      detachActiveRecognition(true);

      // Stop any active TTS immediately so NIA never listens to its own voice.
      clearSpeakTimers();
      utterRef.current = null;
      try {
        window.speechSynthesis?.cancel();
      } catch {
        // ignore
      }
      setSpeaking(false);
      setVoiceError(null);
      setFatalError(false);
      setWaitingToSubmit(false);
      transcriptRef.current = "";
      setTranscript("");

      let priorFinalText = "";
      let fatalSeen = false;
      let startedAt = Date.now();
      let restartCount = 0;

      const scheduleSilenceSubmit = () => {
        window.clearTimeout(silenceTimerRef.current);
        window.clearTimeout(idleTimerRef.current);
        setWaitingToSubmit(true);
        silenceTimerRef.current = window.setTimeout(() => {
          commitCurrentTurn(mySession);
        }, SILENCE_SUBMIT_MS);
      };

      const scheduleIdleStop = () => {
        window.clearTimeout(idleTimerRef.current);
        idleTimerRef.current = window.setTimeout(() => {
          if (sessionIdRef.current !== mySession || emittedRef.current) return;
          if (transcriptRef.current.trim()) {
            commitCurrentTurn(mySession);
          } else {
            manualStopRef.current = true;
            clearListenTimers();
            detachActiveRecognition(true);
            setListening(false);
            setWaitingToSubmit(false);
          }
        }, NO_SPEECH_IDLE_MS);
      };

      const launchRecognizer = (): boolean => {
        if (sessionIdRef.current !== mySession || manualStopRef.current || emittedRef.current) return false;
        try {
          const rec = new SpeechRec();
          rec.lang = langRef.current;
          rec.interimResults = true;
          rec.continuous = true;
          rec.maxAlternatives = 1;

          let sessionFinal = "";
          let sessionInterim = "";
          let sawError = false;

          rec.onstart = () => {
            if (sessionIdRef.current !== mySession) return;
            setListening(true);
            setVoiceError(null);
          };

          rec.onresult = (event: any) => {
            if (sessionIdRef.current !== mySession) return;
            let interim = "";
            let finalized = "";
            for (let i = 0; i < event.results.length; i++) {
              const res = event.results[i];
              const piece = (res?.[0]?.transcript || "").trim();
              if (!piece) continue;
              if (res.isFinal) {
                finalized += (finalized ? " " : "") + piece;
              } else {
                interim += (interim ? " " : "") + piece;
              }
            }
            sessionFinal = finalized;
            sessionInterim = interim;
            const combined = [priorFinalText, finalized, interim]
              .filter(Boolean)
              .join(" ")
              .replace(/\s+/g, " ")
              .trim();
            if (combined && combined !== transcriptRef.current) {
              transcriptRef.current = combined;
              setTranscript(combined);
              scheduleSilenceSubmit();
            }
          };

          rec.onerror = (event: any) => {
            if (sessionIdRef.current !== mySession) return;
            const code = String(event?.error || "unknown");

            // Benign pause/abort events while user already spoke: keep accumulating & let silence timer decide!
            if ((code === "no-speech" || code === "aborted") && transcriptRef.current.trim()) {
              return;
            }
            // Quiet room before user says anything: allow gentle continuation until idle timeout
            if (code === "no-speech" && Date.now() - startedAt < NO_SPEECH_IDLE_MS - 1500) {
              return;
            }

            const { message, fatal } = formatSpeechError(code);
            if (message) {
              sawError = true;
              if (fatal) {
                fatalSeen = true;
                manualStopRef.current = true;
                clearListenTimers();
                setListening(false);
                setWaitingToSubmit(false);
              }
              setVoiceError(message);
              setFatalError(fatal);
            }
          };

          rec.onend = () => {
            if (sessionIdRef.current !== mySession) return;
            recognitionRef.current = null;

            const merged = [priorFinalText, sessionFinal, sessionInterim]
              .filter(Boolean)
              .join(" ")
              .replace(/\s+/g, " ")
              .trim();
            if (merged) {
              priorFinalText = merged;
              transcriptRef.current = merged;
              setTranscript(merged);
            }

            if (manualStopRef.current || fatalSeen || emittedRef.current) {
              setListening(false);
              if (!emittedRef.current && !fatalSeen && transcriptRef.current.trim()) {
                commitCurrentTurn(mySession);
              }
              return;
            }

            // Mobile Chrome often closes SpeechRecognition internally after a few seconds —
            // keep the user's turn alive seamlessly so short pauses never cut them off!
            if (restartCount < 8 && Date.now() - startedAt < 90000) {
              restartCount += 1;
              restartTimerRef.current = window.setTimeout(() => {
                if (sessionIdRef.current !== mySession || manualStopRef.current || emittedRef.current) return;
                launchRecognizer();
              }, 120);
              return;
            }

            setListening(false);
            if (transcriptRef.current.trim()) {
              commitCurrentTurn(mySession);
            } else if (!sawError) {
              setVoiceError(null);
            }
          };

          recognitionRef.current = rec;
          setListening(true);
          rec.start();
          return true;
        } catch (err: any) {
          recognitionRef.current = null;
          setListening(false);
          const msg = err?.name === "NotAllowedError"
            ? "Microphone permission was denied. Allow mic access in browser settings."
            : "Could not start microphone. Tap the mic to retry or type below.";
          setVoiceError(msg);
          setFatalError(err?.name === "NotAllowedError");
          fatalSeen = true;
          clearListenTimers();
          return false;
        }
      };

      const ok = launchRecognizer();
      if (ok) scheduleIdleStop();
      return ok;
    },
    [clearListenTimers, clearSpeakTimers, commitCurrentTurn, detachActiveRecognition]
  );

  const stopListening = useCallback(
    (discard = false) => {
      clearListenTimers();
      manualStopRef.current = true;
      setWaitingToSubmit(false);
      if (discard) {
        sessionIdRef.current += 1;
        onFinalCallbackRef.current = null;
        detachActiveRecognition(true);
        setListening(false);
      } else {
        // Explicit user "I'm done" — immediately submit accumulated speech without waiting for silence timer!
        if (transcriptRef.current.trim()) {
          commitCurrentTurn(sessionIdRef.current);
        } else {
          detachActiveRecognition(true);
          setListening(false);
        }
      }
    },
    [clearListenTimers, commitCurrentTurn, detachActiveRecognition]
  );

  const speakText = useCallback(
    (text: string, onDone?: () => void) => {
      const clean = formatForSpeech(text);
      clearSpeakTimers();
      utterRef.current = null;

      if (typeof window === "undefined" || !("speechSynthesis" in window) || !clean) {
        setSpeaking(false);
        onDone?.();
        return;
      }

      let finished = false;
      const finishOnce = () => {
        if (finished) return;
        finished = true;
        clearSpeakTimers();
        utterRef.current = null;
        setSpeaking(false);
        onDone?.();
      };

      try {
        const synth = window.speechSynthesis;
        synth.cancel();
        synth.resume?.();

        // Short 40ms settle after cancel() prevents Chromium from silently dropping the next utterance.
        speakStartTimerRef.current = window.setTimeout(() => {
          try {
            const utter = new SpeechSynthesisUtterance(clean);
            const preferred = pickNaturalVoice(synth.getVoices(), langRef.current);
            if (preferred) {
              utter.voice = preferred;
              utter.lang = preferred.lang;
            } else {
              utter.lang = langRef.current;
            }
            // Slightly relaxed, warmer human prosody
            utter.rate = 0.98;
            utter.pitch = 1.03;

            let started = false;
            utter.onstart = () => {
              started = true;
              window.clearTimeout(speakWatchdogRef.current);
              setSpeaking(true);
            };
            utter.onend = finishOnce;
            utter.onerror = finishOnce;

            // Keep strong reference so GC cannot prematurely drop onend.
            utterRef.current = utter;
            setSpeaking(true);

            // If localhost autoplay policy or a stalled remote voice never fires onstart, recover swiftly.
            speakWatchdogRef.current = window.setTimeout(() => {
              if (!started) {
                try {
                  synth.cancel();
                } catch {
                  // ignore
                }
                finishOnce();
              }
            }, TTS_START_WATCHDOG_MS);

            // Safety cap if onend is dropped on longer replies
            const wordCount = clean.split(/\s+/).length;
            const maxMs = Math.min(30000, Math.max(4000, wordCount * 550 + 2000));
            speakTimerRef.current = window.setTimeout(finishOnce, maxMs);

            synth.speak(utter);
            synth.resume?.();
          } catch {
            finishOnce();
          }
        }, 40);
      } catch {
        finishOnce();
      }
    },
    [clearSpeakTimers]
  );

  const stopSpeaking = useCallback(() => {
    clearSpeakTimers();
    utterRef.current = null;
    try {
      window.speechSynthesis?.cancel();
    } catch {
      // ignore
    }
    setSpeaking(false);
  }, [clearSpeakTimers]);

  const stopAll = useCallback(() => {
    sessionIdRef.current += 1;
    manualStopRef.current = true;
    onFinalCallbackRef.current = null;
    clearListenTimers();
    detachActiveRecognition(true);
    stopSpeaking();
    transcriptRef.current = "";
    setTranscript("");
    setWaitingToSubmit(false);
    setListening(false);
    setVoiceError(null);
    setFatalError(false);
  }, [clearListenTimers, detachActiveRecognition, stopSpeaking]);

  return {
    supported,
    listening,
    waitingToSubmit,
    speaking,
    autoSpeak,
    setAutoSpeak,
    transcript,
    voiceError,
    fatalError,
    lang,
    setLang,
    clearVoiceError,
    resetTranscript,
    primeAudio,
    startListening,
    stopListening,
    speakText,
    stopSpeaking,
    stopAll,
  };
}
