import { Routes, Route, Navigate } from 'react-router-dom';
import { ThemeProvider, CssBaseline, Box, CircularProgress, Typography, Button } from '@mui/material';
import { darkTheme } from '@/theme/darkTheme';
import DashboardPage from '@/pages/DashboardPage';
import JobsPage from '@/pages/JobsPage';
import JobDescriptionPage from '@/pages/JobDescriptionPage';
import ProfilePage from '@/pages/ProfilePage';
import HuntLogsPage from '@/pages/HuntLogsPage';
import SettingsPage from '@/pages/SettingsPage';
import { AuthProvider, useAuth } from '@/context/AuthContext';
import { UserProfileProvider } from '@/context/UserProfileContext';
import { NotificationProvider } from '@/context/NotificationContext';
import PinLockScreen from '@/components/auth/PinLockScreen';

function EngineConnectionScreen({
  message,
  isRetrying,
  onRetry,
}: {
  message: string;
  isRetrying: boolean;
  onRetry: () => Promise<void>;
}) {
  return (
    <Box
      sx={{
        minHeight: '100vh',
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'center',
        backgroundColor: '#0A0A0A',
        px: 2,
      }}
    >
      <Box
        sx={{
          maxWidth: 420,
          width: '100%',
          p: { xs: 4, sm: 5 },
          borderRadius: 2,
          backgroundColor: 'rgba(15, 15, 15, 0.92)',
          border: '1px solid rgba(255, 255, 255, 0.08)',
          textAlign: 'center',
        }}
      >
        <Typography
          variant="h5"
          sx={{
            fontFamily: "'Chakra Petch', sans-serif",
            fontWeight: 800,
            fontSize: '1.25rem',
            letterSpacing: '0.06em',
            color: '#FFFFFF',
            mb: 1.5,
          }}
        >
          ENGINE OFFLINE
        </Typography>
        <Typography variant="body2" sx={{ color: 'text.secondary', mb: 3, lineHeight: 1.6 }}>
          {message}
        </Typography>
        <Button
          variant="contained"
          onClick={() => void onRetry()}
          disabled={isRetrying}
          sx={{
            fontFamily: "'JetBrains Mono', monospace",
            fontWeight: 700,
            px: 3,
            py: 1,
          }}
        >
          {isRetrying ? 'RECONNECTING...' : 'RETRY CONNECTION'}
        </Button>
      </Box>
    </Box>
  );
}

function AppContent() {
  const { isUnlocked, isConfigured, isLoading, isRetrying, connectionError, unlock, refreshStatus } = useAuth();

  if (isLoading) {
    return (
      <Box
        sx={{
          minHeight: '100vh',
          display: 'flex',
          flexDirection: 'column',
          gap: 2,
          alignItems: 'center',
          justifyContent: 'center',
          backgroundColor: '#0A0A0A',
        }}
      >
        <CircularProgress color="primary" />
        <Typography
          variant="caption"
          sx={{ fontFamily: "'JetBrains Mono', monospace", color: 'text.secondary', letterSpacing: '0.08em' }}
        >
          CONNECTING TO JOBHUNT ENGINE...
        </Typography>
      </Box>
    );
  }

  if (connectionError) {
    return (
      <EngineConnectionScreen
        message={connectionError}
        isRetrying={isRetrying}
        onRetry={refreshStatus}
      />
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
          <NotificationProvider>
            <AppContent />
          </NotificationProvider>
        </UserProfileProvider>
      </AuthProvider>
    </ThemeProvider>
  );
}
