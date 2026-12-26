import React, { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  KeyRound,
  Lock,
  LogOut,
  Mail,
  Moon,
  ShieldAlert,
  ShieldCheck,
  Sun,
  User as UserIcon,
} from "lucide-react";
import { api } from "../lib/api";
import { KonectLogo } from "../components/common/KonectLogo";
import { useAuth } from "../context/AuthContext";
import { useTheme } from "../context/ThemeContext";

type AdminMode = "login" | "register" | "verify" | "forgot" | "reset";

interface AdminAuthPageProps {
  lockedNormalUser?: boolean;
}

export const AdminAuthPage: React.FC<AdminAuthPageProps> = ({ lockedNormalUser = false }) => {
  const { user, loginWithToken, logout } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const navigate = useNavigate();

  const [mode, setMode] = useState<AdminMode>("login");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [websiteUrl, setWebsiteUrl] = useState("");
  const [tokenInput, setTokenInput] = useState("");
  const [previewToken, setPreviewToken] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    if (params.get("mode") === "register" || params.get("admin_portal") === "1" || params.get("admin_invite") === "1") {
      setMode("register");
    }
    const verifyTok = params.get("admin_verify");
    if (verifyTok) {
      setMode("verify");
      setTokenInput(verifyTok);
      api
        .post<any>("/api/admin/onboard/verify", { token: verifyTok })
        .then((res) => {
          setStatusMsg(res.message || "Email verified! Existing administrators have been notified for approval.");
          setMode("login");
        })
        .catch((err: any) => setError(err.message || "Verification token invalid or expired."));
    }
    const resetTok = params.get("reset");
    if (resetTok) {
      setMode("reset");
      setTokenInput(resetTok);
    }
  }, []);

  const switchMode = (next: AdminMode) => {
    setError(null);
    setStatusMsg(null);
    setPreviewToken(null);
    setMode(next);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setStatusMsg(null);

    const trimmedName = name.trim();
    const trimmedEmail = email.trim();
    const trimmedToken = tokenInput.trim();

    if (mode === "register") {
      if (!trimmedName) {
        setError("Please enter your full name.");
        return;
      }
      if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmedEmail)) {
        setError("Please enter a valid email address.");
        return;
      }
      if (password.length < 8) {
        setError("Password must be at least 8 characters.");
        return;
      }
    } else if (mode === "verify" || mode === "reset") {
      if (trimmedToken.length < 8) {
        setError("Please enter a valid verification token (at least 8 characters).");
        return;
      }
      if (mode === "reset" && password.length < 8) {
        setError("New password must be at least 8 characters.");
        return;
      }
    }

    setBusy(true);
    try {
      if (mode === "login") {
        const res = await api.post<any>("/api/admin/login", {
          email: trimmedEmail,
          password,
        });
        await loginWithToken(res.access_token);
      } else if (mode === "register") {
        const res = await api.post<any>("/api/admin/onboard/register", {
          name: trimmedName,
          email: trimmedEmail,
          password,
          website_url: websiteUrl,
        });
        setPreviewToken(res.verification_token_preview || null);
        if (res.verification_token_preview) setTokenInput(res.verification_token_preview);
        setStatusMsg(res.message || "Verification token sent. Verify your email to notify administrators.");
        setMode("verify");
      } else if (mode === "verify") {
        const res = await api.post<any>("/api/admin/onboard/verify", { token: trimmedToken });
        setStatusMsg(res.message || "Email verified. Existing administrators have been notified to approve or cancel onboarding.");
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
        setStatusMsg("Password updated. You can now sign in to the Admin Console.");
        setPreviewToken(null);
        setPassword("");
        setMode("login");
      }
    } catch (err: any) {
      setError(err.message || "Could not complete request.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="konect-ambient-bg flex h-full w-full flex-col scroll-y-touch safe-bottom text-[var(--text-primary)]">
      <header className="safe-top relative z-10 mx-auto flex w-full max-w-5xl shrink-0 items-center justify-between px-4 sm:px-6 pb-4">
        <div className="flex items-center gap-3">
          <KonectLogo size="md" />
          <div>
            <span className="text-base sm:text-lg font-bold tracking-tight">Konect.US Admin Portal</span>
            <span className="ml-2 hidden rounded-full border border-orange-500/35 bg-orange-500/10 px-2.5 py-0.5 text-[10px] font-bold text-accent-brand sm:inline-block">
              Strictly Isolated
            </span>
          </div>
        </div>
        <button
          onClick={toggleTheme}
          className="rounded-xl glass-subtle p-2 text-[var(--text-secondary)] hover:text-[var(--text-primary)] transition"
          title="Switch theme"
        >
          {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
        </button>
      </header>

      <main className="relative z-10 flex grow shrink-0 items-center justify-center px-4 pb-12 pt-2">
        {lockedNormalUser ? (
          <div className="w-full max-w-md rounded-3xl glass-panel p-7 sm:p-8 space-y-5 text-center border border-rose-500/30">
            <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-rose-500/15 border border-rose-500/30 text-accent-rose">
              <ShieldAlert className="h-7 w-7" />
            </div>
            <div className="space-y-2">
              <h1 className="text-xl font-bold">Administrator Portal Locked</h1>
              <p className="text-xs leading-relaxed text-[var(--text-secondary)]">
                You are currently signed in with a standard user account (<strong>{user?.email}</strong>).
                Standard user accounts cannot access <code className="font-mono">/admin</code>.
              </p>
            </div>
            <div className="flex flex-col gap-2.5 pt-2">
              <button
                onClick={async () => {
                  await logout();
                }}
                className="flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-orange-500 to-brand-600 py-3 text-xs font-bold text-white shadow-lg"
              >
                <LogOut className="h-4 w-4" /> Sign Out & Switch to Admin Login
              </button>
              <button
                onClick={() => navigate("/")}
                className="flex w-full items-center justify-center gap-2 rounded-xl glass-subtle py-2.5 text-xs font-semibold hover:border-brand-400 transition"
              >
                <ArrowLeft className="h-3.5 w-3.5" /> Return to Konect.US
              </button>
            </div>
          </div>
        ) : (
          <div className="w-full max-w-md rounded-3xl glass-panel p-7 sm:p-8 space-y-6 border border-orange-500/20">
            {/* Mode Switcher */}
            <div className="grid grid-cols-2 gap-1.5 rounded-2xl glass-subtle p-1">
              <button
                type="button"
                onClick={() => switchMode("login")}
                className={`rounded-xl py-2 text-xs font-semibold transition ${
                  mode === "login"
                    ? "bg-gradient-to-r from-orange-500 to-brand-600 text-white shadow"
                    : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                }`}
              >
                Admin Sign In
              </button>
              <button
                type="button"
                onClick={() => switchMode("register")}
                className={`rounded-xl py-2 text-xs font-semibold transition ${
                  mode === "register" || mode === "verify"
                    ? "bg-gradient-to-r from-orange-500 to-brand-600 text-white shadow"
                    : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                }`}
              >
                Admin Onboarding
              </button>
            </div>

            <div>
              <h1 className="text-2xl font-bold tracking-tight">
                {mode === "login" && "Administrator Sign In"}
                {mode === "register" && "Administrator Registration"}
                {mode === "verify" && "Verify Admin Email"}
                {mode === "forgot" && "Reset Admin Password"}
                {mode === "reset" && "Set New Admin Password"}
              </h1>
              <p className="mt-1 text-xs leading-relaxed text-[var(--text-secondary)]">
                {mode === "login" && "Authorized Administrators only. Standard user accounts are strictly locked out."}
                {mode === "register" && "Enter Name, Email, and Password. After email verification, existing administrators review to Approve or Cancel."}
                {mode === "verify" && "Verify your email token to notify existing administrators for onboarding approval."}
                {mode === "forgot" && "Enter your administrator email to receive a verification reset token."}
                {mode === "reset" && "Paste the email verification token and choose a new password."}
              </p>
            </div>

            {statusMsg && (
              <div className="flex items-start gap-2.5 rounded-2xl border border-emerald-500/30 bg-emerald-500/10 p-3.5 text-xs text-accent-emerald">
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
              <div className="rounded-2xl border border-rose-500/30 bg-rose-500/10 p-3.5 text-xs text-accent-rose">
                {error}
              </div>
            )}

            <form onSubmit={handleSubmit} className="space-y-4">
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
              {mode === "register" && (
                <div>
                  <label className="mb-1.5 block text-xs font-medium text-[var(--text-secondary)]">Full Name</label>
                  <div className="relative">
                    <UserIcon className="absolute left-3.5 top-3 h-4 w-4 text-[var(--text-secondary)]" />
                    <input
                      required
                      maxLength={120}
                      value={name}
                      onChange={(e) => setName(e.target.value)}
                      placeholder="Full Name"
                      className="w-full rounded-xl glass-subtle py-2.5 pl-10 pr-3.5 text-sm outline-none focus:border-orange-400 transition"
                    />
                  </div>
                </div>
              )}

              {(mode === "login" || mode === "register" || mode === "forgot") && (
                <div>
                  <label className="mb-1.5 block text-xs font-medium text-[var(--text-secondary)]">
                    Administrator Email
                  </label>
                  <div className="relative">
                    <Mail className="absolute left-3.5 top-3 h-4 w-4 text-[var(--text-secondary)]" />
                    <input
                      required
                      type="email"
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      placeholder="admin@example.com"
                      className="w-full rounded-xl glass-subtle py-2.5 pl-10 pr-3.5 text-sm outline-none focus:border-orange-400 transition"
                    />
                  </div>
                </div>
              )}

              {(mode === "verify" || mode === "reset") && (
                <div>
                  <label className="mb-1.5 block text-xs font-medium text-[var(--text-secondary)]">
                    Verification Token
                  </label>
                  <div className="relative">
                    <KeyRound className="absolute left-3.5 top-3 h-4 w-4 text-[var(--text-secondary)]" />
                    <input
                      required
                      value={tokenInput}
                      onChange={(e) => setTokenInput(e.target.value)}
                      placeholder="Paste token from your email"
                      className="w-full rounded-xl glass-subtle py-2.5 pl-10 pr-3.5 text-sm outline-none focus:border-orange-400 transition"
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
                      minLength={mode === "login" ? 1 : 8}
                      maxLength={128}
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      placeholder={mode === "login" ? "Password" : "At least 8 characters"}
                      className="w-full rounded-xl glass-subtle py-2.5 pl-10 pr-3.5 text-sm outline-none focus:border-orange-400 transition"
                    />
                  </div>
                </div>
              )}

              <button
                type="submit"
                disabled={busy}
                className="flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-orange-500 to-brand-600 py-3 text-sm font-semibold text-white shadow-lg shadow-orange-500/20 hover:opacity-95 disabled:opacity-50 transition"
              >
                {busy
                  ? "Please wait..."
                  : mode === "login"
                  ? "Sign In to Admin Console"
                  : mode === "register"
                  ? "Register & Send Verification Token"
                  : mode === "verify"
                  ? "Verify Email & Notify Admins"
                  : mode === "forgot"
                  ? "Send Reset Token"
                  : "Verify Token & Update Password"}
                <ArrowRight className="h-4 w-4" />
              </button>
            </form>

            <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[var(--text-secondary)]">
              {mode === "login" ? (
                <>
                  <button type="button" onClick={() => switchMode("verify")} className="hover:underline">
                    Have a verification token?
                  </button>
                  <button type="button" onClick={() => switchMode("forgot")} className="hover:underline">
                    Forgot password?
                  </button>
                </>
              ) : (
                <button type="button" onClick={() => switchMode("login")} className="font-medium text-accent-brand hover:underline">
                  ← Back to Admin Sign In
                </button>
              )}
            </div>
          </div>
        )}
      </main>
    </div>
  );
};
