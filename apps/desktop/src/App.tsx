import { Routes, Route, Navigate } from 'react-router-dom';
import { ThemeProvider, CssBaseline, Box, CircularProgress } from '@mui/material';
import { darkTheme } from '@/theme/darkTheme';
import DashboardPage from '@/pages/DashboardPage';
import JobsPage from '@/pages/JobsPage';
import JobDescriptionPage from '@/pages/JobDescriptionPage';
import ProfilePage from '@/pages/ProfilePage';
import HuntLogsPage from '@/pages/HuntLogsPage';
import SettingsPage from '@/pages/SettingsPage';
import { AuthProvider, useAuth } from '@/context/AuthContext';
import { UserProfileProvider } from '@/context/UserProfileContext';
import PinLockScreen from '@/components/auth/PinLockScreen';

function AppContent() {
  const { isUnlocked, isConfigured, isLoading, unlock, refreshStatus } = useAuth();

  if (isLoading) {
    return (
      <Box
        sx={{
          minHeight: '100vh',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          backgroundColor: '#0A0A0A',
        }}
      >
        <CircularProgress color="primary" />
      </Box>
    );
  }

  // If the app is locked or PIN is not configured yet, show the PIN Lock Screen
  if (!isUnlocked || isConfigured === false) {
    return (
      <PinLockScreen
        isConfigured={Boolean(isConfigured)}
        onUnlocked={unlock}
        onConfigured={refreshStatus}
      />
    );
  }

  return (
    <Routes>
      <Route path="/" element={<Navigate to="/dashboard" replace />} />
      <Route path="/dashboard" element={<DashboardPage />} />
      <Route path="/jobs" element={<JobsPage />} />
      <Route path="/job-description" element={<JobDescriptionPage />} />
      <Route path="/profile" element={<ProfilePage />} />
      <Route path="/hunt-logs" element={<HuntLogsPage />} />
      <Route path="/settings" element={<SettingsPage />} />
      <Route path="*" element={<Navigate to="/dashboard" replace />} />
    </Routes>
  );
}

export default function App() {
  return (
    <ThemeProvider theme={darkTheme}>
      <CssBaseline />
      <AuthProvider>
        <UserProfileProvider>
          <AppContent />
        </UserProfileProvider>
      </AuthProvider>
    </ThemeProvider>
  );
}
