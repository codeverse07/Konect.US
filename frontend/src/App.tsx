import React from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AuthProvider, useAuth } from "./context/AuthContext";
import { ThemeProvider } from "./context/ThemeContext";
import { ToastProvider } from "./context/ToastContext";
import { WebSocketProvider } from "./context/WebSocketContext";
import { AuthPage } from "./pages/AuthPage";
import { AdminAuthPage } from "./pages/AdminAuthPage";
import { OnboardingPage } from "./pages/OnboardingPage";
import { DashboardHome } from "./pages/DashboardHome";
import { SanctuaryPage } from "./pages/SanctuaryPage";
import { BridgePage } from "./pages/BridgePage";
import { DirectMessagesPage } from "./pages/DirectMessagesPage";
import { HarmonyTelemetryPage } from "./pages/HarmonyTelemetryPage";
import { SafetySupportPage } from "./pages/SafetySupportPage";
import { SettingsPage } from "./pages/SettingsPage";
import { PersonalityPage } from "./pages/PersonalityPage";
import { AdminDashboardPage } from "./pages/AdminDashboardPage";

const AppRoutes: React.FC = () => {
  const { user, loading } = useAuth();

  if (loading) {
    return (
      <div className="konect-ambient-bg flex h-[100dvh] items-center justify-center text-sm text-[var(--text-secondary)]">
        Loading Konect.US...
      </div>
    );
  }

  if (!user) {
    return (
      <Routes>
        <Route path="/admin" element={<AdminAuthPage />} />
        <Route path="*" element={<AuthPage />} />
      </Routes>
    );
  }

  // Strictly isolated Admin space: includes Admin dashboard and Harmony telemetry
  if (user.is_admin) {
    return (
      <Routes>
        <Route path="/admin" element={<AdminDashboardPage />} />
        <Route path="/harmony" element={<HarmonyTelemetryPage />} />
        <Route path="*" element={<Navigate to="/admin" replace />} />
      </Routes>
    );
  }

  if (!user.onboarding_completed) {
    return (
      <Routes>
        <Route path="/admin" element={<AdminAuthPage lockedNormalUser />} />
        <Route path="/onboarding" element={<OnboardingPage />} />
        <Route path="*" element={<Navigate to="/onboarding" replace />} />
      </Routes>
    );
  }

  return (
    <Routes>
      <Route path="/" element={<DashboardHome />} />
      <Route path="/sanctuary" element={<SanctuaryPage />} />
      <Route path="/bridge" element={<BridgePage />} />
      <Route path="/messages" element={<DirectMessagesPage />} />
      <Route path="/harmony" element={<Navigate to="/" replace />} />
      <Route path="/personality" element={<PersonalityPage />} />
      <Route path="/admin" element={<AdminAuthPage lockedNormalUser />} />
      <Route path="/safety" element={<SafetySupportPage />} />
      <Route path="/settings" element={<SettingsPage />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
};

export function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <ThemeProvider>
          <ToastProvider>
            <WebSocketProvider>
              <AppRoutes />
            </WebSocketProvider>
          </ToastProvider>
        </ThemeProvider>
      </AuthProvider>
    </BrowserRouter>
  );
}

export default App;
