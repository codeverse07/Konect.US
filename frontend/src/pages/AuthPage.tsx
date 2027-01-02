import React, { useEffect, useState } from "react";
import { motion } from "framer-motion";
import {
  ArrowRight,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Eye,
  EyeOff,
  KeyRound,
  Lock,
  Mail,
  Moon,
  Play,
  ShieldCheck,
  Sparkles,
  Sun,
  User as UserIcon,
} from "lucide-react";
import { KonectLogo } from "../components/common/KonectLogo";
import { api } from "../lib/api";
import { useAuth } from "../context/AuthContext";
import { useTheme } from "../context/ThemeContext";

type Mode = "login" | "register" | "verify" | "forgot" | "reset";

const PREVIEW_SLIDES = [
  {
    title: "Shared Conversation",
    badge: "Mediation",
    avatars: [
      { label: "A", bg: "linear-gradient(135deg,#ff7e6b,#f25f64)" },
      { label: "B", bg: "linear-gradient(135deg,#a855f7,#7c3aed)" },
    ],
    userName: "Alex",
    userMsg: "I feel like my opinion gets ignored when we make plans.",
    aiMsg: "You're both trying to make things better, just in different ways. What would feeling included look like for you?",
  },
  {
    title: "Private Sanctuary",
    badge: "Reflection",
    avatars: [
      { label: "M", bg: "linear-gradient(135deg,#f472b6,#db4c8a)" },
      { label: "H", bg: "linear-gradient(135deg,#8b5cf6,#6366f1)" },
    ],
    userName: "Maya",
    userMsg: "Work has pulled my attention away from dinner all week.",
    aiMsg: "Half-being in two places drains you fast. One 45-minute phone-free window often resets the sharpest edge.",
  },
  {
    title: "Direct Messages",
    badge: "Optional AI",
    avatars: [
      { label: "S", bg: "linear-gradient(135deg,#f25f64,#db4c8a)" },
      { label: "H", bg: "linear-gradient(135deg,#2563eb,#0ea5e9)" },
    ],
    userName: "Harsh",
    userMsg: "Want to keep Sunday completely unscheduled and easy?",
    aiMsg: "Sounds like you're aligned — AI stays quiet until invited, so your chat flows naturally.",
  },
];

export const AuthPage: React.FC = () => {
  const { loginWithToken } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const [mode, setMode] = useState<Mode>("login");
  const [email, setEmail] = useState("");
  const [username, setUsername] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [password, setPassword] = useState("");
  const [websiteUrl, setWebsiteUrl] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [rememberMe, setRememberMe] = useState(true);
  const [tokenInput, setTokenInput] = useState("");
  const [previewToken, setPreviewToken] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [needsVerify, setNeedsVerify] = useState(false);
  const [busy, setBusy] = useState(false);
  const [demoEnabled, setDemoEnabled] = useState(false);
  const [slideIdx, setSlideIdx] = useState(0);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const joinCode = params.get("join");
    if (joinCode) {
      sessionStorage.setItem("konect_pending_join", joinCode);
    }
    const verifyTok = params.get("verify");
    if (verifyTok) {
      setMode("verify");
      setTokenInput(verifyTok);
      api
        .post("/api/auth/verify-email", { token: verifyTok })
        .then(() => {
          setStatusMsg("Your email is verified! Sign in below to continue.");
          setMode("login");
        })
        .catch((err) => setError(err.message || "Verification link expired or invalid."));
    }
    const resetTok = params.get("reset");
    if (resetTok) {
      setMode("reset");
      setTokenInput(resetTok);
    }
    api
      .get<any>("/api/health")
      .then((h) => setDemoEnabled(!!h?.demo_accounts_enabled))
      .catch(() => {});
  }, []);

  useEffect(() => {
    const id = window.setInterval(() => setSlideIdx((i) => (i + 1) % PREVIEW_SLIDES.length), 6500);
    return () => window.clearInterval(id);
  }, []);

  const chooseIntent = (nextMode: Mode, postIntent?: "bridge" | "sanctuary") => {
    if (postIntent) sessionStorage.setItem("konect_post_intent", postIntent);
    setError(null);
    setNeedsVerify(false);
    setStatusMsg(null);
    setMode(nextMode);
    document.getElementById("auth-card")?.scrollIntoView({ behavior: "smooth", block: "center" });
  };

  const handleResendVerification = async () => {
    if (!email.trim()) {
      setError("Enter your email or username above, then click Resend.");
      return;
    }
    setError(null);
    setStatusMsg(null);
    setBusy(true);
    try {
      const res = await api.post<any>("/api/auth/resend-verification", {
        email_or_username: email.trim(),
      });
      setNeedsVerify(false);
      setPreviewToken(res.verification_token_preview || null);
      if (res.verification_token_preview) setTokenInput(res.verification_token_preview);
      setStatusMsg(res.message || "Verification email sent. Paste your token below.");
      setMode("verify");
    } catch (err: any) {
      setError(err.message || "Could not resend verification email.");
    } finally {
      setBusy(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNeedsVerify(false);
    setStatusMsg(null);

    const trimmedEmail = email.trim();
    const trimmedUsername = username.trim();
    const trimmedDisplayName = displayName.trim();
    const trimmedToken = tokenInput.trim();

    if (mode === "register") {
      if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmedEmail)) {
        setError("Please enter a valid email address.");
        return;
      }
      if (trimmedUsername.length < 3) {
        setError("Username must be at least 3 characters.");
        return;
      }
      if (trimmedUsername.length > 40) {
        setError("Username must be at most 40 characters.");
        return;
      }
      if (!/^[a-zA-Z0-9_.-]+$/.test(trimmedUsername)) {
        setError("Username can only contain letters, numbers, dots (.), hyphens (-), and underscores (_).");
        return;
      }
      if (!trimmedDisplayName) {
        setError("Please enter your name.");
        return;
      }
      if (password.length < 8) {
        setError("Password must be at least 8 characters.");
        return;
      }
    } else if (mode === "login") {
      if (trimmedEmail.length < 2) {
        setError("Please enter your email or username.");
        return;
      }
      if (!password) {
        setError("Please enter your password.");
        return;
      }
    } else if (mode === "forgot") {
      if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmedEmail)) {
        setError("Please enter a valid email address.");
        return;
      }
    } else if (mode === "verify") {
      if (trimmedToken.length < 8) {
        setError("Please enter a valid verification token (at least 8 characters).");
        return;
      }
    } else if (mode === "reset") {
      if (trimmedToken.length < 8) {
        setError("Please enter a valid reset token (at least 8 characters).");
        return;
      }
      if (password.length < 8) {
        setError("New password must be at least 8 characters.");
        return;
      }
    }

    setBusy(true);
    try {
      if (mode === "login") {
        const res = await api.post<any>("/api/auth/login", {
          email_or_username: trimmedEmail,
          password,
        });
        if (rememberMe) localStorage.setItem("konect_last_email", trimmedEmail);
        await loginWithToken(res.access_token);
      } else if (mode === "register") {
        const res = await api.post<any>("/api/auth/register", {
          email: trimmedEmail,
          username: trimmedUsername,
          display_name: trimmedDisplayName,
          password,
          website_url: websiteUrl,
        });
        setPreviewToken(res.verification_token_preview || null);
        if (res.verification_token_preview) setTokenInput(res.verification_token_preview);
        setStatusMsg(res.message);
        setMode("verify");
      } else if (mode === "verify") {
        await api.post("/api/auth/verify-email", { token: trimmedToken });
        setStatusMsg("Your email is verified. Sign in below to continue.");
        setPreviewToken(null);
        setMode("login");
      } else if (mode === "forgot") {
        const res = await api.post<any>("/api/auth/forgot-password", { email: trimmedEmail });
        setPreviewToken(res.reset_token_preview || null);
        if (res.reset_token_preview) setTokenInput(res.reset_token_preview);
        setStatusMsg(res.message);
        setMode("reset");
      } else if (mode === "reset") {
        await api.post("/api/auth/reset-password", { token: trimmedToken, new_password: password });
        setStatusMsg("Password updated. You can now sign in.");
        setPreviewToken(null);
        setPassword("");
        setMode("login");
      }
    } catch (err: any) {
      const msg = err.message || "Could not complete request.";
      setError(msg);
      if (msg.toLowerCase().includes("verification required")) {
        setNeedsVerify(true);
      }
    } finally {
      setBusy(false);
    }
  };

  const quickLoginDemo = async (demoEmail: string, demoPass: string) => {
    setError(null);
    setBusy(true);
    try {
      const res = await api.post<any>("/api/auth/login", {
        email_or_username: demoEmail,
        password: demoPass,
      });
      await loginWithToken(res.access_token);
    } catch (err: any) {
      setError(err.message || "Demo sign-in failed.");
    } finally {
      setBusy(false);
    }
  };

  const slide = PREVIEW_SLIDES[slideIdx];
  const isDark = theme === "dark";

  return (
    <div
      className="relative flex h-full w-full flex-col scroll-y-touch safe-bottom text-[var(--text-primary)]"
      style={{
        background: isDark
          ? "linear-gradient(135deg, #09070f 0%, #160d24 52%, #220e1e 100%)"
          : "linear-gradient(135deg, #fde7e9 0%, #f5e6f8 48%, #dfd1fc 100%)",
      }}
    >
      {/* Live Drifting Vibrant Aurora Glows + Animated Glass Ribbon & Floating Spheres */}
      <div aria-hidden="true" className="pointer-events-none fixed inset-0 overflow-hidden">
        {/* Drifting Coral / Pink / Lavender Aurora Waves */}
        <div
          className="animate-aurora-a absolute -top-28 -left-24 h-[520px] w-[520px] rounded-full"
          style={{
            background: isDark
              ? "radial-gradient(circle, rgba(255,108,118,0.34) 0%, rgba(219,76,138,0.16) 45%, rgba(0,0,0,0) 74%)"
              : "radial-gradient(circle, rgba(255,112,118,0.52) 0%, rgba(255,160,175,0.28) 46%, rgba(255,255,255,0) 74%)",
          }}
        />
        <div
          className="animate-aurora-b absolute -bottom-32 right-[10%] h-[620px] w-[620px] rounded-full"
          style={{
            background: isDark
              ? "radial-gradient(circle, rgba(168,85,247,0.36) 0%, rgba(219,76,138,0.18) 46%, rgba(0,0,0,0) 74%)"
              : "radial-gradient(circle, rgba(168,85,247,0.46) 0%, rgba(244,114,182,0.28) 46%, rgba(255,255,255,0) 74%)",
          }}
        />

        {/* Animated Sculptural Ribbon Ring */}
        <svg
          viewBox="0 0 900 900"
          className="animate-ribbon-sway absolute -right-28 top-1/2 w-[740px] h-[740px] lg:w-[920px] lg:h-[920px] opacity-30 lg:opacity-95"
        >
          <defs>
            <linearGradient id="ribbonMain" x1="0%" y1="0%" x2="100%" y2="100%">
              <stop offset="0%" stopColor={isDark ? "#c084fc" : "#9333ea"} stopOpacity={isDark ? "0.62" : "0.56"} />
              <stop offset="48%" stopColor={isDark ? "#f472b6" : "#ec4899"} stopOpacity={isDark ? "0.56" : "0.52"} />
              <stop offset="100%" stopColor={isDark ? "#ff8a65" : "#f97316"} stopOpacity={isDark ? "0.64" : "0.62"} />
            </linearGradient>
            <linearGradient id="ribbonEdge" x1="100%" y1="0%" x2="0%" y2="100%">
              <stop offset="0%" stopColor="#ffffff" stopOpacity={isDark ? "0.48" : "0.90"} />
              <stop offset="50%" stopColor="#ffd6e0" stopOpacity="0.30" />
              <stop offset="100%" stopColor="#8b5cf6" stopOpacity={isDark ? "0.55" : "0.45"} />
            </linearGradient>
            <radialGradient id="glassSphere" cx="32%" cy="28%" r="72%">
              <stop offset="0%" stopColor="#ffffff" stopOpacity={isDark ? "0.75" : "0.96"} />
              <stop offset="30%" stopColor={isDark ? "#d8b4fe" : "#c4b5fd"} stopOpacity={isDark ? "0.35" : "0.58"} />
              <stop offset="72%" stopColor={isDark ? "#f472b6" : "#f9a8d4"} stopOpacity={isDark ? "0.24" : "0.38"} />
              <stop offset="100%" stopColor={isDark ? "#6d28d9" : "#a855f7"} stopOpacity={isDark ? "0.48" : "0.42"} />
            </radialGradient>
          </defs>

          <path
            d="M 520 70 C 780 90, 880 340, 820 600 C 770 810, 560 880, 390 800 C 260 740, 220 580, 310 470"
            fill="none"
            stroke="url(#ribbonEdge)"
            strokeWidth="62"
            strokeLinecap="round"
            opacity="0.52"
          />

          <path
            d="M 270 590 C 170 430, 320 260, 480 280 C 660 300, 680 540, 530 620 C 390 695, 290 600, 355 470 C 420 340, 610 385, 650 540"
            fill="none"
            stroke="url(#ribbonMain)"
            strokeWidth="48"
            strokeLinecap="round"
          />
          <path
            d="M 270 590 C 170 430, 320 260, 480 280 C 660 300, 680 540, 530 620 C 390 695, 290 600, 355 470 C 420 340, 610 385, 650 540"
            fill="none"
            stroke="url(#ribbonEdge)"
            strokeWidth="5"
            strokeLinecap="round"
            opacity="0.9"
          />
        </svg>

        {/* Independently Bobbing Glass Spheres */}
        <svg viewBox="0 0 900 900" className="animate-bubble-1 absolute -right-28 top-1/2 -translate-y-1/2 w-[740px] h-[740px] lg:w-[920px] lg:h-[920px] opacity-35 lg:opacity-95">
          <circle cx="290" cy="235" r="84" fill="url(#glassSphere)" stroke="rgba(255,255,255,0.75)" strokeWidth="1.6" />
          <ellipse cx="260" cy="204" rx="23" ry="12" fill="rgba(255,255,255,0.68)" transform="rotate(-28 260 204)" />
          <circle cx="388" cy="792" r="26" fill="url(#glassSphere)" stroke="rgba(255,255,255,0.65)" strokeWidth="1.2" />
        </svg>

        <svg viewBox="0 0 900 900" className="animate-bubble-2 absolute -right-28 top-1/2 -translate-y-1/2 w-[740px] h-[740px] lg:w-[920px] lg:h-[920px] opacity-35 lg:opacity-95">
          <circle cx="152" cy="542" r="48" fill="url(#glassSphere)" stroke="rgba(255,255,255,0.72)" strokeWidth="1.4" />
          <ellipse cx="137" cy="524" rx="13" ry="7" fill="rgba(255,255,255,0.68)" transform="rotate(-28 137 524)" />
        </svg>
      </div>

      {/* Minimal Top Bar (Logo Left + Theme/Auth Buttons Right — NO extra nav links!) */}
      <header className="safe-top relative z-20 mx-auto flex w-full max-w-[1320px] shrink-0 items-center justify-between gap-2 px-4 sm:px-8 pb-3">
        <button
          type="button"
          onClick={() => chooseIntent("login")}
          className="flex items-center gap-2.5 shrink-0"
        >
          <KonectLogo size="md" roundedFull />
          <span className="text-[19px] font-bold tracking-tight text-[var(--text-primary)]">Konect.US</span>
        </button>

        <div className="flex items-center gap-2 shrink-0">
          <button
            type="button"
            onClick={toggleTheme}
            className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full glass-pill text-[var(--text-primary)]"
            title="Switch light / dark theme"
          >
            {isDark ? <Sun className="h-4 w-4 text-amber-300" /> : <Moon className="h-4 w-4" />}
          </button>
          <button
            type="button"
            onClick={() => chooseIntent("login")}
            className="shrink-0 whitespace-nowrap rounded-full glass-pill px-4 py-2 text-[12.5px] font-semibold"
          >
            Sign In
          </button>
          <button
            type="button"
            onClick={() => chooseIntent("register", "bridge")}
            className="hidden sm:inline-flex shrink-0 whitespace-nowrap items-center gap-1.5 rounded-full harmony-cta-gradient px-5 py-2 text-[12.5px] font-semibold"
          >
            Get Started <ArrowRight className="h-3.5 w-3.5" />
          </button>
        </div>
      </header>

      {/* Main Split Hero + Glass Auth Card */}
      <main className="relative z-10 mx-auto grid w-full max-w-[1320px] grow shrink-0 items-center gap-8 sm:gap-10 px-4 sm:px-8 py-6 lg:grid-cols-12 lg:gap-8">
        {/* Left Storytelling Column */}
        <div className="lg:col-span-7 min-w-0 space-y-6">
          <motion.div initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} className="space-y-5">
            <div className="inline-flex items-center gap-2 rounded-full glass-pill px-3.5 py-1.5 text-[10.5px] font-bold uppercase tracking-[0.12em] text-[var(--text-secondary)]">
              <span className="h-2 w-2 rounded-full bg-gradient-to-r from-[#ff7a6b] to-[#a855f7]" />
              Human-First Conversations
            </div>

            <h1 className="font-serif text-[42px] sm:text-[54px] lg:text-[64px] font-medium leading-[1.03] tracking-[-0.025em] text-[var(--text-primary)]">
              Better conversations.
              <br />
              <span className="bg-gradient-to-r from-[#ff5e52] via-[#db4c8a] to-[#7c3aed] bg-clip-text text-transparent">
                Deeper understanding.
              </span>
              <br />
              Stronger connections.
            </h1>

            <p className="max-w-md text-[15.5px] leading-[1.55] text-[var(--text-secondary)]">
              Konect.US is a private space to talk, reflect and grow — with NIA (Namastey Intelligence Assistant) by your side.
            </p>

            <div className="flex flex-wrap items-center gap-3 pt-1">
              <button
                type="button"
                onClick={() => chooseIntent("register", "bridge")}
                className="harmony-cta-gradient inline-flex items-center gap-2 rounded-full px-6 py-3 text-[13.5px] font-semibold"
              >
                Start a conversation <ArrowRight className="h-4 w-4" />
              </button>
              <button
                type="button"
                onClick={() => chooseIntent("register", "sanctuary")}
                className="glass-pill inline-flex items-center gap-2.5 rounded-full px-5 py-3 text-[13.5px] font-semibold"
              >
                <span className="flex h-5 w-5 items-center justify-center rounded-full border border-[var(--border-strong)]">
                  <Play className="h-2.5 w-2.5 fill-current ml-0.5" />
                </span>
                Explore privately
              </button>
            </div>
          </motion.div>

          {/* Interactive Mini Glass Preview Carousel */}
          <motion.div
            initial={{ opacity: 0, y: 16 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: 0.08 }}
            className="max-w-[440px] rounded-[24px] glass-panel p-4 sm:p-5 space-y-3"
          >
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2.5">
                <div className="flex -space-x-1">
                  {slide.avatars.map((a) => (
                    <div
                      key={a.label}
                      className="flex h-6 w-6 items-center justify-center rounded-full text-[10px] font-bold text-white ring-2 ring-white/80 dark:ring-[#191524]"
                      style={{ background: a.bg }}
                    >
                      {a.label}
                    </div>
                  ))}
                </div>
                <span className="text-[12.5px] font-semibold text-[var(--text-primary)]">{slide.title}</span>
              </div>
              <span className="inline-flex items-center gap-1.5 text-[11px] font-semibold text-emerald-500">
                <span className="h-2 w-2 rounded-full bg-emerald-500 animate-pulse" /> Live
              </span>
            </div>

            <div className="space-y-2.5 text-[12px]">
              <div className="flex items-start gap-2.5">
                <div className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-sky-500 to-blue-600 text-[10px] font-bold text-white mt-0.5">
                  {slide.userName[0]}
                </div>
                <div className="min-w-0">
                  <div className="font-semibold text-[var(--text-primary)] leading-tight">{slide.userName}</div>
                  <p className="text-[var(--text-secondary)] leading-snug mt-0.5">{slide.userMsg}</p>
                </div>
              </div>

              <div className="flex items-start gap-2.5">
                <div className="harmony-orb-mini mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full">
                  <Sparkles className="h-3 w-3 text-white" />
                </div>
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5">
                    <span className="font-semibold text-[var(--text-primary)]">NIA</span>
                    <span className="rounded-full bg-violet-500/15 px-2 py-0.5 text-[9.5px] font-semibold text-accent-harmony">
                      {slide.badge}
                    </span>
                  </div>
                  <p className="text-[var(--text-secondary)] leading-snug mt-0.5">{slide.aiMsg}</p>
                </div>
              </div>
            </div>

            <div className="flex items-center justify-between pt-1">
              <button
                type="button"
                onClick={() => setSlideIdx((i) => (i - 1 + PREVIEW_SLIDES.length) % PREVIEW_SLIDES.length)}
                className="flex h-6 w-6 items-center justify-center rounded-full hover:bg-black/5 dark:hover:bg-white/10 text-[var(--text-muted)] hover:text-[var(--text-primary)] transition"
                title="Previous preview"
              >
                <ChevronLeft className="h-3.5 w-3.5" />
              </button>
              <div className="flex items-center gap-1.5">
                {PREVIEW_SLIDES.map((_, i) => (
                  <button
                    key={i}
                    type="button"
                    onClick={() => setSlideIdx(i)}
                    className={`h-1.5 rounded-full transition-all ${
                      i === slideIdx
                        ? "w-4 bg-gradient-to-r from-[#ff7a6b] to-[#8f5cf6]"
                        : "w-1.5 bg-[var(--text-muted)]/35"
                    }`}
                    title={`Slide ${i + 1}`}
                  />
                ))}
              </div>
              <button
                type="button"
                onClick={() => setSlideIdx((i) => (i + 1) % PREVIEW_SLIDES.length)}
                className="flex h-6 w-6 items-center justify-center rounded-full hover:bg-black/5 dark:hover:bg-white/10 text-[var(--text-muted)] hover:text-[var(--text-primary)] transition"
                title="Next preview"
              >
                <ChevronRight className="h-3.5 w-3.5" />
              </button>
            </div>
          </motion.div>
        </div>

        {/* Right Floating Frosted Glass Auth Card */}
        <div id="auth-card" className="lg:col-span-5 min-w-0 flex justify-center lg:justify-end">
          <motion.div
            initial={{ opacity: 0, y: 18, scale: 0.985 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            transition={{ duration: 0.45, ease: [0.22, 1, 0.36, 1] }}
            className="w-full max-w-[400px] rounded-[28px] glass-modal p-7 sm:p-8 space-y-5"
          >
            <div>
              <h2 className="text-[26px] font-bold tracking-[-0.02em] text-[var(--text-primary)] leading-tight">
                {mode === "login" && "Welcome back"}
                {mode === "register" && "Create your space"}
                {mode === "verify" && "Check your email"}
                {mode === "forgot" && "Reset your password"}
                {mode === "reset" && "New password"}
              </h2>
              <p className="mt-1 text-[12.5px] text-[var(--text-secondary)]">
                {mode === "login" && "Sign in to continue your conversations."}
                {mode === "register" && "Takes 20 seconds. Your private space stays completely yours."}
                {mode === "verify" && "Enter the verification token sent to your email."}
                {mode === "forgot" && "We'll send a secure reset link to your email."}
                {mode === "reset" && "Choose a strong new password."}
              </p>
            </div>

            {statusMsg && (
              <div className="flex items-start gap-2.5 rounded-2xl border border-emerald-500/30 bg-emerald-500/12 p-3 text-xs text-emerald-400">
                <CheckCircle2 className="h-4 w-4 shrink-0 mt-0.5" />
                <div>
                  <p>{statusMsg}</p>
                  {previewToken && (
                    <p className="mt-1 font-mono text-[11px] break-all">
                      Token: <strong>{previewToken}</strong>
                    </p>
                  )}
                </div>
              </div>
            )}

            {error && (
              <div className="rounded-2xl border border-rose-500/30 bg-rose-500/12 p-3 text-xs text-rose-400 space-y-2">
                <p>{error}</p>
                {needsVerify && (
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      onClick={() => {
                        setNeedsVerify(false);
                        setError(null);
                        setMode("verify");
                      }}
                      className="harmony-cta-gradient rounded-full px-3 py-1 text-[11px] font-semibold"
                    >
                      Enter Token
                    </button>
                    <button
                      type="button"
                      onClick={handleResendVerification}
                      disabled={busy}
                      className="glass-pill rounded-full px-3 py-1 text-[11px] font-semibold"
                    >
                      Resend Email
                    </button>
                  </div>
                )}
              </div>
            )}

            <form onSubmit={handleSubmit} className="space-y-3.5">
              {mode === "register" && (
                <input
                  type="text"
                  name="website_url"
                  value={websiteUrl}
                  onChange={(e) => setWebsiteUrl(e.target.value)}
                  tabIndex={-1}
                  autoComplete="off"
                  aria-hidden="true"
                  className="sr-only"
                />
              )}
              {(mode === "login" || mode === "register" || mode === "forgot") && (
                <div className="relative">
                  <Mail className="absolute left-3.5 top-3.5 h-4 w-4 text-[var(--text-muted)]" />
                  <input
                    required
                    type={mode === "login" ? "text" : "email"}
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder={mode === "login" ? "Email or Username" : "Email Address"}
                    className="w-full rounded-2xl glass-subtle py-3 pl-10 pr-4 text-[13.5px] outline-none focus:ring-2 focus:ring-[#db4c8a]/35 transition"
                  />
                </div>
              )}

              {mode === "register" && (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                  <input
                    required
                    minLength={3}
                    maxLength={40}
                    pattern="[a-zA-Z0-9_.\-]+"
                    title="3 to 40 characters: letters, numbers, dots (.), hyphens (-), or underscores (_)"
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                    placeholder="Username"
                    className="h-[46px] w-full rounded-2xl glass-subtle px-3.5 text-[13.5px] outline-none focus:ring-2 focus:ring-[#db4c8a]/35 transition"
                  />
                  <div className="relative">
                    <UserIcon className="absolute left-3.5 top-3.5 h-4 w-4 text-[var(--text-muted)]" />
                    <input
                      required
                      maxLength={120}
                      value={displayName}
                      onChange={(e) => setDisplayName(e.target.value)}
                      placeholder="Your name"
                      className="h-[46px] w-full rounded-2xl glass-subtle pl-10 pr-3.5 text-[13.5px] outline-none focus:ring-2 focus:ring-[#db4c8a]/35 transition"
                    />
                  </div>
                </div>
              )}

              {(mode === "verify" || mode === "reset") && (
                <div className="relative">
                  <KeyRound className="absolute left-3.5 top-3.5 h-4 w-4 text-[var(--text-muted)]" />
                  <input
                    required
                    value={tokenInput}
                    onChange={(e) => setTokenInput(e.target.value)}
                    placeholder="Paste token from email"
                    className="w-full rounded-2xl glass-subtle py-3 pl-10 pr-4 text-[13.5px] outline-none focus:ring-2 focus:ring-[#db4c8a]/35 transition"
                  />
                </div>
              )}

              {(mode === "login" || mode === "register" || mode === "reset") && (
                <div className="relative">
                  <Lock className="absolute left-3.5 top-3.5 h-4 w-4 text-[var(--text-muted)]" />
                  <input
                    required
                    type={showPassword ? "text" : "password"}
                    minLength={mode === "login" ? 1 : 8}
                    maxLength={128}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder={mode === "reset" ? "New Password" : "Password"}
                    className="w-full rounded-2xl glass-subtle py-3 pl-10 pr-10 text-[13.5px] outline-none focus:ring-2 focus:ring-[#db4c8a]/35 transition"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((v) => !v)}
                    className="absolute right-3.5 top-3.5 text-[var(--text-muted)] hover:text-[var(--text-primary)] transition"
                    title={showPassword ? "Hide password" : "Show password"}
                  >
                    {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                  </button>
                </div>
              )}

              <button
                type="submit"
                disabled={busy}
                className="harmony-cta-gradient flex w-full items-center justify-center gap-2 rounded-full py-3 text-[14px] font-semibold disabled:opacity-50 mt-1"
              >
                {busy
                  ? "Please wait..."
                  : mode === "login"
                  ? "Sign In"
                  : mode === "register"
                  ? "Create Account"
                  : mode === "verify"
                  ? "Verify & Continue"
                  : "Continue"}
                <ArrowRight className="h-4 w-4" />
              </button>
            </form>

            {mode === "login" ? (
              <div className="flex items-center justify-between text-[12px] text-[var(--text-secondary)]">
                <label className="inline-flex items-center gap-2 cursor-pointer select-none">
                  <input
                    type="checkbox"
                    checked={rememberMe}
                    onChange={(e) => setRememberMe(e.target.checked)}
                    className="h-3.5 w-3.5 rounded accent-[#db4c8a]"
                  />
                  Remember me
                </label>
                <button type="button" onClick={() => setMode("forgot")} className="font-medium hover:text-[var(--text-primary)] hover:underline">
                  Forgot password?
                </button>
              </div>
            ) : mode === "verify" ? (
              <div className="flex items-center justify-between text-[12px] text-[var(--text-secondary)]">
                <button
                  type="button"
                  onClick={handleResendVerification}
                  disabled={busy}
                  className="font-semibold text-accent-brand hover:underline"
                >
                  Resend token
                </button>
                <button type="button" onClick={() => setMode("login")} className="hover:underline">
                  Back to Sign in
                </button>
              </div>
            ) : (
              <div className="text-center text-[12px]">
                <button type="button" onClick={() => setMode("login")} className="font-semibold text-accent-brand hover:underline">
                  Already have an account? Sign in
                </button>
              </div>
            )}

            {mode === "login" && (
              <div className="space-y-3 pt-1">
                <div className="flex items-center gap-3 text-[11px] text-[var(--text-muted)]">
                  <span className="h-px flex-1 bg-[var(--border-subtle)]" />
                  <span>or</span>
                  <span className="h-px flex-1 bg-[var(--border-subtle)]" />
                </div>

                {demoEnabled ? (
                  <div className="space-y-2">
                    <div className="text-[11.5px] font-semibold text-[var(--text-primary)]">
                      Demo Quick Sign-In
                    </div>
                    <div className="grid grid-cols-3 gap-2">
                      {[
                        { name: "Maya", e: "maya@konect.us", p: "MayaDemo123!" },
                        { name: "Arjun", e: "arjun@konect.us", p: "ArjunDemo123!" },
                        { name: "Elena", e: "elena@konect.us", p: "ElenaDemo123!" },
                      ].map((d) => (
                        <button
                          key={d.name}
                          type="button"
                          onClick={() => quickLoginDemo(d.e, d.p)}
                          className="glass-pill rounded-full py-2 text-[12px] font-semibold"
                        >
                          {d.name}
                        </button>
                      ))}
                    </div>
                  </div>
                ) : (
                  <button
                    type="button"
                    onClick={() => chooseIntent("register")}
                    className="glass-pill w-full rounded-full py-2.5 text-[12.5px] font-semibold"
                  >
                    New here? Create an account
                  </button>
                )}
              </div>
            )}
          </motion.div>
        </div>
      </main>

      {/* Minimal Bottom Footer Bar */}
      <footer className="relative z-10 mx-auto flex w-full max-w-[1320px] shrink-0 flex-wrap items-center justify-between gap-3 px-4 sm:px-8 pb-5 pt-2 text-[11.5px] text-[var(--text-secondary)]">
        <div className="inline-flex items-center gap-2 font-medium">
          <ShieldCheck className="h-4 w-4 text-[var(--text-primary)]" />
          <span>Your privacy. Our priority.</span>
        </div>

        <div className="inline-flex items-center gap-3 font-medium">
          <span>Connect · Understand · Grow</span>
          <svg viewBox="0 0 42 18" className="h-4 w-9" aria-hidden="true">
            <defs>
              <linearGradient id="pulseLine" x1="0%" y1="0%" x2="100%" y2="0%">
                <stop offset="0%" stopColor="#ff7a6b" />
                <stop offset="50%" stopColor="#db4c8a" />
                <stop offset="100%" stopColor="#8f5cf6" />
              </linearGradient>
            </defs>
            <path
              d="M1 9 H11 L15 3 L19 15 L23 6 L26 11 L30 9 H41"
              fill="none"
              stroke="url(#pulseLine)"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
        </div>
      </footer>
    </div>
  );
};
