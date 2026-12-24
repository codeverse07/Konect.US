import { useCallback, useEffect, useRef, useState } from "react";

export type VoiceLang = "en-IN" | "en-US" | "en-GB" | "hi-IN";

export const VOICE_LANG_OPTIONS: { code: VoiceLang; label: string }[] = [
  { code: "en-IN", label: "EN-IN" },
  { code: "en-US", label: "EN-US" },
  { code: "en-GB", label: "EN-GB" },
  { code: "hi-IN", label: "HI-IN" },
];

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
        message: "No microphone was detected or it is busy in another app. Connect a mic or type your command below.",
        fatal: true,
      };
    case "network":
      return {
        message: "Browser speech service could not be reached (network/DNS/firewall or browser policy). Try Chrome/Edge, or type below to keep talking with Harmony.",
        fatal: true,
      };
    case "no-speech":
      return {
        message: "Didn't catch anything — tap the mic and speak clearly.",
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

export function useVoiceHarmony() {
  const [listening, setListening] = useState(false);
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
  const sessionIdRef = useRef(0);
  const langRef = useRef<VoiceLang>(lang);
  const speakTimerRef = useRef<number | undefined>(undefined);
  const speakStartTimerRef = useRef<number | undefined>(undefined);
  const voicesLoadedRef = useRef(false);

  useEffect(() => {
    langRef.current = lang;
    localStorage.setItem("konect_voice_lang", lang);
  }, [lang]);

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
      voicesLoadedRef.current = true;
    };
    if (synth) {
      if (synth.getVoices().length > 0) voicesLoadedRef.current = true;
      synth.addEventListener?.("voiceschanged", handleVoicesChanged);
    }

    return () => {
      sessionIdRef.current += 1;
      window.clearTimeout(speakTimerRef.current);
      window.clearTimeout(speakStartTimerRef.current);
      const old = recognitionRef.current;
      if (old) {
        old.onresult = null;
        old.onerror = null;
        old.onend = null;
        old.onstart = null;
        try {
          old.abort();
        } catch {
          // ignore
        }
        recognitionRef.current = null;
      }
      try {
        synth?.removeEventListener?.("voiceschanged", handleVoicesChanged);
        synth?.cancel();
      } catch {
        // ignore
      }
      utterRef.current = null;
    };
  }, []);

  const clearVoiceError = useCallback(() => {
    setVoiceError(null);
    setFatalError(false);
  }, []);

  const resetTranscript = useCallback(() => {
    transcriptRef.current = "";
    setTranscript("");
  }, []);

  const primeAudio = useCallback(() => {
    try {
      window.speechSynthesis?.getVoices();
      window.speechSynthesis?.resume?.();
    } catch {
      // ignore
    }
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

      // Invalidate any prior recognition callbacks so old onend can NEVER kill the new session!
      const mySession = ++sessionIdRef.current;
      detachActiveRecognition(true);

      // Stop any active TTS so Harmony never listens to its own voice
      window.clearTimeout(speakTimerRef.current);
      window.clearTimeout(speakStartTimerRef.current);
      utterRef.current = null;
      try {
        window.speechSynthesis?.cancel();
      } catch {
        // ignore
      }
      setSpeaking(false);
      setVoiceError(null);
      setFatalError(false);
      transcriptRef.current = "";
      setTranscript("");

      try {
        const rec = new SpeechRec();
        rec.lang = langRef.current;
        rec.interimResults = true;
        rec.continuous = false;
        rec.maxAlternatives = 1;

        let latestFinal = "";
        let latestInterim = "";
        let emitted = false;
        let sawError = false;

        const emitResult = (raw: string) => {
          if (emitted || sessionIdRef.current !== mySession) return;
          const clean = raw.trim();
          if (!clean) return;
          emitted = true;
          transcriptRef.current = clean;
          setTranscript(clean);
          onFinalResult(clean);
        };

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
          latestFinal = finalized;
          latestInterim = interim;
          const combined = (finalized + (interim ? " " + interim : "")).trim();
          transcriptRef.current = combined;
          setTranscript(combined);
        };

        rec.onerror = (event: any) => {
          if (sessionIdRef.current !== mySession) return;
          const code = String(event?.error || "unknown");
          setListening(false);
          const fallback = (latestFinal || latestInterim || transcriptRef.current).trim();

          // Mobile browsers often emit benign 'no-speech' or 'aborted' AFTER capturing valid interim speech.
          if ((code === "no-speech" || code === "aborted") && fallback) {
            emitResult(fallback);
            return;
          }

          const { message, fatal } = formatSpeechError(code);
          if (message) {
            sawError = true;
            setVoiceError(message);
            setFatalError(fatal);
          }
        };

        rec.onend = () => {
          if (sessionIdRef.current !== mySession) return;
          recognitionRef.current = null;
          setListening(false);
          const clean = (latestFinal || latestInterim || transcriptRef.current).trim();
          if (clean) {
            emitResult(clean);
          } else if (!sawError) {
            // Closed cleanly with no captured audio (quiet room)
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
        return false;
      }
    },
    [detachActiveRecognition]
  );

  const stopListening = useCallback(
    (discard = false) => {
      if (discard) {
        sessionIdRef.current += 1;
        detachActiveRecognition(true);
      } else {
        // Keep current sessionId alive briefly so onend emits the final spoken transcript!
        const active = recognitionRef.current;
        if (active) {
          try {
            active.stop();
          } catch {
            detachActiveRecognition(true);
          }
        }
      }
      setListening(false);
    },
    [detachActiveRecognition]
  );

  const speakText = useCallback((text: string, onDone?: () => void) => {
    const clean = text
      .replace(/^@harmony\s*/i, "")
      .replace(/[*_`#>]+/g, "")
      .trim();

    window.clearTimeout(speakTimerRef.current);
    window.clearTimeout(speakStartTimerRef.current);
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
      window.clearTimeout(speakTimerRef.current);
      window.clearTimeout(speakStartTimerRef.current);
      utterRef.current = null;
      setSpeaking(false);
      onDone?.();
    };

    try {
      const synth = window.speechSynthesis;
      synth.cancel();
      synth.resume?.();

      // Tiny 45ms settle after cancel() prevents Chromium from silently dropping the next utterance!
      speakStartTimerRef.current = window.setTimeout(() => {
        try {
          const utter = new SpeechSynthesisUtterance(clean);
          const voices = synth.getVoices();
          const preferred =
            voices.find((v) => v.lang.toLowerCase() === langRef.current.toLowerCase()) ||
            voices.find((v) => /en-(IN|GB|US)/i.test(v.lang) && /natural|google|aria|ravi|heera|samantha/i.test(v.name)) ||
            voices.find((v) => v.lang.startsWith(langRef.current.slice(0, 2))) ||
            voices.find((v) => v.lang.startsWith("en"));
          if (preferred) {
            utter.voice = preferred;
            utter.lang = preferred.lang;
          } else {
            utter.lang = langRef.current;
          }
          utter.rate = 1.0;
          utter.pitch = 1.0;
          utter.onstart = () => setSpeaking(true);
          utter.onend = finishOnce;
          utter.onerror = finishOnce;

          // Keep strong reference so V8 GC cannot prematurely drop onend!
          utterRef.current = utter;
          setSpeaking(true);

          // Safety fallback timer in case Chromium drops onend on longer replies
          const wordCount = clean.split(/\s+/).length;
          const maxMs = Math.min(45000, Math.max(5000, wordCount * 650 + 2500));
          speakTimerRef.current = window.setTimeout(finishOnce, maxMs);

          synth.speak(utter);
          synth.resume?.();
        } catch {
          finishOnce();
        }
      }, 45);
    } catch {
      finishOnce();
    }
  }, []);

  const stopSpeaking = useCallback(() => {
    window.clearTimeout(speakTimerRef.current);
    window.clearTimeout(speakStartTimerRef.current);
    utterRef.current = null;
    try {
      window.speechSynthesis?.cancel();
    } catch {
      // ignore
    }
    setSpeaking(false);
  }, []);

  const stopAll = useCallback(() => {
    sessionIdRef.current += 1;
    detachActiveRecognition(true);
    stopSpeaking();
    transcriptRef.current = "";
    setTranscript("");
    setListening(false);
    setVoiceError(null);
    setFatalError(false);
  }, [detachActiveRecognition, stopSpeaking]);

  return {
    supported,
    listening,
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
