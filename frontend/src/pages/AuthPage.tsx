import React, { useEffect, useState } from "react";
import { motion } from "framer-motion";
import {
  ArrowRight,
  CheckCircle2,
  HeartHandshake,
  KeyRound,
  Lock,
  Mail,
  MessageCircleHeart,
  Moon,
  Sparkles,
  Sun,
  User as UserIcon,
  Users,
} from "lucide-react";
import { api } from "../lib/api";
import { useAuth } from "../context/AuthContext";
import { useTheme } from "../context/ThemeContext";

type Mode = "login" | "register" | "verify" | "forgot" | "reset";

export const AuthPage: React.FC = () => {
  const { loginWithToken } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const [mode, setMode] = useState<Mode>("login");
  const [email, setEmail] = useState("");
  const [username, setUsername] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [password, setPassword] = useState("");
  const [tokenInput, setTokenInput] = useState("");
  const [previewToken, setPreviewToken] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [needsVerify, setNeedsVerify] = useState(false);
  const [busy, setBusy] = useState(false);
  const [demoEnabled, setDemoEnabled] = useState(false);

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

  const chooseIntent = (nextMode: Mode, postIntent?: "bridge" | "sanctuary") => {
    if (postIntent) sessionStorage.setItem("konect_post_intent", postIntent);
    setError(null);
    setNeedsVerify(false);
    setStatusMsg(null);
    setMode(nextMode);
    document.getElementById("auth-card")?.scrollIntoView({ behavior: "smooth" });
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
    setBusy(true);
    try {
      if (mode === "login") {
        const res = await api.post<any>("/api/auth/login", {
          email_or_username: email.trim(),
          password,
        });
        await loginWithToken(res.access_token);
      } else if (mode === "register") {
        const res = await api.post<any>("/api/auth/register", {
          email: email.trim(),
          username: username.trim(),
          display_name: displayName.trim(),
          password,
        });
        setPreviewToken(res.verification_token_preview || null);
        if (res.verification_token_preview) setTokenInput(res.verification_token_preview);
        setStatusMsg(res.message);
        setMode("verify");
      } else if (mode === "verify") {
        await api.post("/api/auth/verify-email", { token: tokenInput.trim() });
        setStatusMsg("Your email is verified. Sign in below to continue.");
        setPreviewToken(null);
        setMode("login");
      } else if (mode === "forgot") {
        const res = await api.post<any>("/api/auth/forgot-password", { email: email.trim() });
        setPreviewToken(res.reset_token_preview || null);
        if (res.reset_token_preview) setTokenInput(res.reset_token_preview);
        setStatusMsg(res.message);
        setMode("reset");
      } else if (mode === "reset") {
        await api.post("/api/auth/reset-password", { token: tokenInput.trim(), new_password: password });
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

  return (
    <div className="konect-ambient-bg min-h-screen w-full text-[var(--text-primary)]">
      {/* Top Floating Nav */}
      <header className="relative z-10 mx-auto flex max-w-7xl items-center justify-between px-6 py-5">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-2xl bg-gradient-to-br from-brand-500 via-indigo-500 to-harmony-500 text-white shadow-lg shadow-brand-500/25">
            <HeartHandshake className="h-5 w-5" />
          </div>
          <div>
            <span className="text-lg font-bold tracking-tight">Konect.US</span>
            <span className="ml-2 hidden rounded-full glass-subtle px-2.5 py-0.5 text-[11px] font-medium text-harmony-400 sm:inline-block">
              Human-First Conversations
            </span>
          </div>
        </div>

        <div className="flex items-center gap-2.5">
          <button
            onClick={toggleTheme}
            className="rounded-xl glass-subtle p-2 text-[var(--text-secondary)] hover:text-[var(--text-primary)] transition"
            title="Switch theme"
          >
            {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
          </button>
          <button
            onClick={() => chooseIntent("login")}
            className="rounded-xl glass-subtle px-4 py-2 text-xs font-semibold hover:border-brand-400 transition"
          >
            Sign in
          </button>
          <button
            onClick={() => chooseIntent("register", "bridge")}
            className="hidden sm:inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-brand-600 to-harmony-600 px-4 py-2 text-xs font-semibold text-white shadow-lg shadow-brand-500/20 hover:opacity-95 transition"
          >
            Get Started <ArrowRight className="h-3.5 w-3.5" />
          </button>
        </div>
      </header>

      {/* Main Split Content */}
      <main className="relative z-10 mx-auto grid max-w-7xl gap-10 px-6 pb-16 pt-4 lg:grid-cols-12 lg:items-center">
        {/* Left Storytelling & Live Conversation Preview */}
        <div className="lg:col-span-7 space-y-8">
          <motion.div initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} className="space-y-5">
            <div className="inline-flex items-center gap-2 rounded-full glass-subtle px-3.5 py-1.5 text-xs font-medium text-harmony-400">
              <Sparkles className="h-3.5 w-3.5" />
              Conversations with a thoughtful AI companion
            </div>

            <h1 className="font-serif text-4xl sm:text-5xl lg:text-[54px] font-medium leading-[1.08] tracking-tight">
              Better conversations.
              <br />
              <span className="bg-gradient-to-r from-orange-500 via-amber-500 to-brand-600 dark:from-orange-400 dark:via-amber-300 dark:to-orange-500 bg-clip-text text-transparent">
                Deeper understanding.
              </span>
              <br />
              Stronger connections.
            </h1>

            <p className="max-w-xl text-base leading-relaxed text-[var(--text-secondary)]">
              Konect.US is a calm space to talk with someone you care about—or reflect privately on your own. An
              empathetic AI companion joins as a quiet third participant: helping clear up misunderstandings, surface
              common ground, and stay silent when you are flowing naturally.
            </p>

            {/* Primary Clear Entry Actions */}
            <div className="flex flex-wrap gap-3 pt-1">
              <button
                onClick={() => chooseIntent("register", "bridge")}
                className="inline-flex items-center gap-2 rounded-full bg-gradient-to-r from-brand-600 to-orange-500 px-6 py-3 text-sm font-semibold text-white shadow-xl shadow-orange-600/25 hover:scale-[1.01] transition"
              >
                <Users className="h-4 w-4" /> Start a conversation with someone
              </button>
              <button
                onClick={() => chooseIntent("register", "sanctuary")}
                className="inline-flex items-center gap-2 rounded-full glass-panel px-6 py-3 text-sm font-semibold hover:border-brand-400/50 transition"
              >
                <Sparkles className="h-4 w-4 text-accent-brand" /> Explore privately with AI
              </button>
            </div>
          </motion.div>

          {/* Visual Glass Preview of a Real Conversation */}
          <motion.div
            initial={{ opacity: 0, y: 18 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: 0.1 }}
            className="rounded-3xl glass-panel p-5 sm:p-6 space-y-3.5"
          >
            <div className="flex items-center justify-between border-b border-[var(--border-subtle)] pb-3">
              <div className="flex items-center gap-2.5">
                <div className="flex -space-x-2">
                  <div className="h-7 w-7 rounded-full bg-brand-500 ring-2 ring-[var(--bg-surface-solid)] flex items-center justify-center text-[10px] font-bold text-white">
                    A
                  </div>
                  <div className="h-7 w-7 rounded-full bg-rose-500 ring-2 ring-[var(--bg-surface-solid)] flex items-center justify-center text-[10px] font-bold text-white">
                    B
                  </div>
                </div>
                <span className="text-xs font-semibold">Shared Conversation</span>
              </div>
              <span className="inline-flex items-center gap-1.5 rounded-full bg-harmony-500/15 px-2.5 py-0.5 text-[11px] font-medium text-harmony-400">
                <span className="h-1.5 w-1.5 rounded-full bg-harmony-400 animate-pulse" />
                Harmony listening
              </span>
            </div>

            <div className="space-y-2.5 text-xs">
              <div className="flex justify-start">
                <div className="max-w-[82%] rounded-2xl rounded-tl-sm glass-subtle px-3.5 py-2.5">
                  "I feel like whenever we plan the week, my schedule gets decided without asking me."
                </div>
              </div>
              <div className="flex justify-end">
                <div className="max-w-[82%] rounded-2xl rounded-tr-sm bg-brand-600/90 text-white px-3.5 py-2.5">
                  "I wasn't trying to leave you out—I just thought getting it done early would reduce stress."
                </div>
              </div>
              <div className="rounded-2xl bubble-ai px-4 py-3 space-y-1">
                <div className="flex items-center gap-1.5 font-semibold text-accent-brand">
                  <Sparkles className="h-3.5 w-3.5" /> Harmony · Voice & Chat Companion
                </div>
                <p className="text-[var(--text-primary)] leading-relaxed">
                  It sounds like both of you care about making the week feel calmer—one through feeling included, and the
                  other through planning ahead. Would you like to agree on a quick 5-minute check-in before locking plans?
                </p>
              </div>
            </div>
          </motion.div>

          {/* How It Works in Plain Human Words */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            {[
              { step: "1", title: "Start a space", desc: "Talk 1-on-1 with someone or reflect privately first.", icon: MessageCircleHeart },
              { step: "2", title: "Invite easily", desc: "Share a simple invite link or enter their username.", icon: Users },
              { step: "3", title: "Share by choice", desc: "Private thoughts stay private until you approve sharing.", icon: Lock },
              { step: "4", title: "Thoughtful AI", desc: "Helps find common ground—stays quiet when not needed.", icon: Sparkles },
            ].map((item) => {
              const Icon = item.icon;
              return (
                <div key={item.step} className="rounded-2xl glass-subtle p-3.5 space-y-1.5">
                  <div className="flex items-center justify-between">
                    <Icon className="h-4 w-4 text-harmony-400" />
                    <span className="text-[10px] font-bold text-[var(--text-secondary)]">0{item.step}</span>
                  </div>
                  <div className="text-xs font-semibold">{item.title}</div>
                  <p className="text-[11px] leading-snug text-[var(--text-secondary)]">{item.desc}</p>
                </div>
              );
            })}
          </div>
        </div>

        {/* Right Glass Auth Card */}
        <div id="auth-card" className="lg:col-span-5">
          <div className="mx-auto w-full max-w-md rounded-3xl glass-panel p-7 sm:p-8 space-y-6">
            <div>
              <h2 className="text-2xl font-bold tracking-tight">
                {mode === "login" && "Welcome back"}
                {mode === "register" && "Create your space"}
                {mode === "verify" && "Check your email"}
                {mode === "forgot" && "Reset your password"}
                {mode === "reset" && "Choose a new password"}
              </h2>
              <p className="mt-1 text-xs text-[var(--text-secondary)]">
                {mode === "login" && "Sign in to continue your conversations."}
                {mode === "register" && "Takes 20 seconds. Your private reflections stay completely yours."}
                {mode === "verify" && "Enter the verification token sent to your email to activate your account."}
              </p>
            </div>

            {statusMsg && (
              <div className="flex items-start gap-2.5 rounded-2xl border border-emerald-500/30 bg-emerald-500/10 p-3.5 text-xs text-emerald-400">
                <CheckCircle2 className="h-4 w-4 shrink-0 mt-0.5" />
                <div>
                  <p>{statusMsg}</p>
                  {previewToken && (
                    <p className="mt-1 font-mono text-[11px] break-all">
                      Verification token: <strong>{previewToken}</strong>
                    </p>
                  )}
                </div>
              </div>
            )}

            {error && (
              <div className="rounded-2xl border border-rose-500/30 bg-rose-500/10 p-3.5 text-xs text-rose-400 space-y-2.5">
                <p>{error}</p>
                {needsVerify && (
                  <div className="flex flex-wrap gap-2 pt-0.5">
                    <button
                      type="button"
                      onClick={() => {
                        setNeedsVerify(false);
                        setError(null);
                        setMode("verify");
                      }}
                      className="rounded-xl bg-brand-600 px-3 py-1.5 text-[11px] font-semibold text-white hover:opacity-95"
                    >
                      Enter Verification Token
                    </button>
                    <button
                      type="button"
                      onClick={handleResendVerification}
                      disabled={busy}
                      className="rounded-xl glass-subtle px-3 py-1.5 text-[11px] font-semibold text-[var(--text-primary)] hover:border-brand-400"
                    >
                      Resend Verification Email
                    </button>
                  </div>
                )}
              </div>
            )}

            <form onSubmit={handleSubmit} className="space-y-4">
              {(mode === "login" || mode === "register" || mode === "forgot") && (
                <div>
                  <label className="mb-1.5 block text-xs font-medium text-[var(--text-secondary)]">
                    {mode === "login" ? "Email or Username" : "Email Address"}
                  </label>
                  <div className="relative">
                    <Mail className="absolute left-3.5 top-3 h-4 w-4 text-[var(--text-secondary)]" />
                    <input
                      required
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      placeholder={mode === "login" ? "you@example.com or username" : "you@example.com"}
                      className="w-full rounded-xl glass-subtle py-2.5 pl-10 pr-3.5 text-sm outline-none focus:border-brand-400 transition"
                    />
                  </div>
                </div>
              )}

              {mode === "register" && (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div>
                    <label className="mb-1.5 block text-xs font-medium text-[var(--text-secondary)]">Username</label>
                    <input
                      required
                      value={username}
                      onChange={(e) => setUsername(e.target.value)}
                      placeholder="alex_m"
                      className="w-full rounded-xl glass-subtle px-3.5 py-2.5 text-sm outline-none focus:border-brand-400 transition"
                    />
                  </div>
                  <div>
                    <label className="mb-1.5 block text-xs font-medium text-[var(--text-secondary)]">Your Name</label>
                    <div className="relative">
                      <UserIcon className="absolute left-3 top-3 h-4 w-4 text-[var(--text-secondary)]" />
                      <input
                        required
                        value={displayName}
                        onChange={(e) => setDisplayName(e.target.value)}
                        placeholder="Alex"
                        className="w-full rounded-xl glass-subtle py-2.5 pl-9 pr-3 text-sm outline-none focus:border-brand-400 transition"
                      />
                    </div>
                  </div>
                </div>
              )}

              {(mode === "verify" || mode === "reset") && (
                <div>
                  <label className="mb-1.5 block text-xs font-medium text-[var(--text-secondary)]">
                    Verification / Reset Token
                  </label>
                  <div className="relative">
                    <KeyRound className="absolute left-3.5 top-3 h-4 w-4 text-[var(--text-secondary)]" />
                    <input
                      required
                      value={tokenInput}
                      onChange={(e) => setTokenInput(e.target.value)}
                      placeholder="Paste token from email"
                      className="w-full rounded-xl glass-subtle py-2.5 pl-10 pr-3.5 text-sm outline-none focus:border-brand-400 transition"
                    />
                  </div>
                </div>
              )}

              {(mode === "login" || mode === "register" || mode === "reset") && (
                <div>
                  <label className="mb-1.5 block text-xs font-medium text-[var(--text-secondary)]">
                    {mode === "reset" ? "New Password" : "Password"}
                  </label>
                  <div className="relative">
                    <Lock className="absolute left-3.5 top-3 h-4 w-4 text-[var(--text-secondary)]" />
                    <input
                      required
                      type="password"
                      minLength={8}
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      placeholder="At least 8 characters"
                      className="w-full rounded-xl glass-subtle py-2.5 pl-10 pr-3.5 text-sm outline-none focus:border-brand-400 transition"
                    />
                  </div>
                </div>
              )}

              <button
                type="submit"
                disabled={busy}
                className="flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-brand-600 to-harmony-600 py-3 text-sm font-semibold text-white shadow-lg shadow-brand-500/20 hover:opacity-95 disabled:opacity-50 transition"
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

            <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[var(--text-secondary)]">
              {mode === "login" ? (
                <>
                  <button onClick={() => chooseIntent("register")} className="font-medium text-brand-400 hover:underline">
                    New here? Create an account
                  </button>
                  <button onClick={() => setMode("forgot")} className="hover:underline">
                    Forgot password?
                  </button>
                </>
              ) : mode === "verify" ? (
                <>
                  <button
                    type="button"
                    onClick={handleResendVerification}
                    disabled={busy}
                    className="font-medium text-brand-400 hover:underline"
                  >
                    Resend verification token
                  </button>
                  <button type="button" onClick={() => setMode("login")} className="hover:underline">
                    Back to Sign in
                  </button>
                </>
              ) : (
                <button onClick={() => setMode("login")} className="font-medium text-brand-400 hover:underline">
                  Already have an account? Sign in
                </button>
              )}
            </div>

            {mode === "login" && demoEnabled && (
              <div className="border-t border-[var(--border-subtle)] pt-4">
                <div className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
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
                      className="rounded-xl glass-subtle py-2 text-xs font-medium hover:border-brand-400 transition"
                    >
                      {d.name}
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>
        </div>
      </main>
    </div>
  );
};
