import { useCallback, useEffect, useRef, useState } from "react";

export function useVoiceHarmony() {
  const [listening, setListening] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [autoSpeak, setAutoSpeak] = useState(true);
  const [transcript, setTranscript] = useState("");
  const [supported, setSupported] = useState(true);

  const recognitionRef = useRef<any>(null);

  useEffect(() => {
    const SpeechRec = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (!SpeechRec) {
      setSupported(false);
    }
    return () => {
      try {
        recognitionRef.current?.stop();
        window.speechSynthesis?.cancel();
      } catch {
        // ignore
      }
    };
  }, []);

  const startListening = useCallback((onFinalResult: (text: string) => void) => {
    const SpeechRec = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (!SpeechRec) {
      setSupported(false);
      return false;
    }
    try {
      window.speechSynthesis?.cancel();
      setSpeaking(false);
      const rec = new SpeechRec();
      rec.lang = "en-IN";
      rec.interimResults = true;
      rec.continuous = false;

      let latestFinal = "";
      rec.onresult = (event: any) => {
        let interim = "";
        for (let i = event.resultIndex; i < event.results.length; i++) {
          const piece = event.results[i][0].transcript;
          if (event.results[i].isFinal) {
            latestFinal += piece + " ";
          } else {
            interim += piece;
          }
        }
        setTranscript((latestFinal + interim).trim());
      };

      rec.onerror = () => {
        setListening(false);
      };

      rec.onend = () => {
        setListening(false);
        const clean = latestFinal.trim();
        if (clean) {
          onFinalResult(clean);
        }
      };

      recognitionRef.current = rec;
      setTranscript("");
      setListening(true);
      rec.start();
      return true;
    } catch {
      setListening(false);
      return false;
    }
  }, []);

  const stopListening = useCallback(() => {
    try {
      recognitionRef.current?.stop();
    } catch {
      // ignore
    }
    setListening(false);
  }, []);

  const speakText = useCallback((text: string) => {
    if (!("speechSynthesis" in window) || !text.trim()) return;
    try {
      window.speechSynthesis.cancel();
      const utter = new SpeechSynthesisUtterance(text.replace(/^@harmony\s*/i, ""));
      const voices = window.speechSynthesis.getVoices();
      const preferred =
        voices.find((v) => /en-(IN|GB|US)/i.test(v.lang) && /natural|google|aria|ravi|heera|samantha/i.test(v.name)) ||
        voices.find((v) => v.lang.startsWith("en"));
      if (preferred) utter.voice = preferred;
      utter.rate = 1.0;
      utter.pitch = 1.02;
      utter.onstart = () => setSpeaking(true);
      utter.onend = () => setSpeaking(false);
      utter.onerror = () => setSpeaking(false);
      window.speechSynthesis.speak(utter);
    } catch {
      setSpeaking(false);
    }
  }, []);

  const stopSpeaking = useCallback(() => {
    try {
      window.speechSynthesis?.cancel();
    } catch {
      // ignore
    }
    setSpeaking(false);
  }, []);

  return {
    supported,
    listening,
    speaking,
    autoSpeak,
    setAutoSpeak,
    transcript,
    startListening,
    stopListening,
    speakText,
    stopSpeaking,
  };
}
