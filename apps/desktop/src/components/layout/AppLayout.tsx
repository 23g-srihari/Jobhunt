import { useState } from 'react';
import {
  Box,
  Button,
  Chip,
  Drawer,
  Typography,
  useMediaQuery,
  useTheme,
} from '@mui/material';
import WarningAmberRoundedIcon from '@mui/icons-material/WarningAmberRounded';
import StopCircleOutlinedIcon from '@mui/icons-material/StopCircleOutlined';
import BuildOutlinedIcon from '@mui/icons-material/BuildOutlined';
import { useNavigate } from 'react-router-dom';
import TopBar, { TOPBAR_HEIGHT } from './TopBar';
import Sidebar, { NAV_WIDTH } from './Sidebar';
import { useNotifications } from '@/context/NotificationContext';

export interface AppLayoutProps {
  children: React.ReactNode;
  onRefresh?: () => void;
  isLoading?: boolean;
}

export default function AppLayout({
  children,
  onRefresh,
  isLoading,
}: AppLayoutProps) {
  const theme = useTheme();
  const navigate = useNavigate();
  const isMobile = useMediaQuery(theme.breakpoints.down('md'));
  const [mobileOpen, setMobileOpen] = useState(false);
  const {
    codeRed,
    isCodeRedSubmitting,
    acknowledgeCodeRed,
    stopAndAcknowledgeCodeRed,
  } = useNotifications();

  return (
    <Box
      sx={{
        display: 'flex',
        minHeight: '100vh',
        backgroundColor: '#050505',
        position: 'relative',
      }}
    >
      {/* Whole-Frontend Code Red Blinking Pulse Overlay */}
      {codeRed.active && (
        <Box
          aria-hidden="true"
          sx={{
            position: 'fixed',
            inset: 0,
            pointerEvents: 'none',
            zIndex: (t) => t.zIndex.modal + 20,
            border: '4px solid rgba(239, 68, 68, 0.85)',
            animation: 'codeRedScreenPulse 1.05s infinite ease-in-out',
            '@keyframes codeRedScreenPulse': {
              '0%, 100%': {
                backgroundColor: 'rgba(220, 38, 38, 0.16)',
                boxShadow: 'inset 0 0 90px rgba(239, 68, 68, 0.72)',
                borderColor: 'rgba(239, 68, 68, 0.92)',
              },
              '50%': {
                backgroundColor: 'rgba(220, 38, 38, 0.03)',
                boxShadow: 'inset 0 0 28px rgba(239, 68, 68, 0.2)',
                borderColor: 'rgba(239, 68, 68, 0.25)',
              },
            },
          }}
        />
      )}

      {/* TopBar */}
      <TopBar
        onRefresh={onRefresh}
        isLoading={isLoading}
        onMenuClick={() => setMobileOpen(!mobileOpen)}
        showMenuButton={isMobile}
      />

      {/* Sidebar - Desktop Fixed */}
      {!isMobile && <Sidebar />}

      {/* Sidebar - Mobile Drawer */}
      {isMobile && (
        <Drawer
          variant="temporary"
          open={mobileOpen}
          onClose={() => setMobileOpen(false)}
          ModalProps={{ keepMounted: true }}
          sx={{
            display: { xs: 'block', md: 'none' },
            '& .MuiDrawer-paper': {
              width: NAV_WIDTH,
              boxSizing: 'border-box',
              backgroundColor: '#111111',
            },
          }}
        >
          <Sidebar mobile onClose={() => setMobileOpen(false)} />
        </Drawer>
      )}

      {/* Main Content Area */}
      <Box
        component="main"
        sx={{
          flexGrow: 1,
          width: { md: `calc(100% - ${NAV_WIDTH}px)` },
          ml: { md: `${NAV_WIDTH}px` },
          mt: `${TOPBAR_HEIGHT}px`,
          minHeight: `calc(100vh - ${TOPBAR_HEIGHT}px)`,
          backgroundColor: '#050505',
          p: { xs: 2, sm: 3, md: 4 },
        }}
      >
        {codeRed.active && (
          <Box
            role="alert"
            sx={{
              mb: 3,
              p: 2,
              borderRadius: 2,
              backgroundColor: 'rgba(69, 10, 10, 0.92)',
              border: '1px solid rgba(239, 68, 68, 0.85)',
              boxShadow: '0 0 28px rgba(239, 68, 68, 0.28)',
              display: 'flex',
              flexDirection: { xs: 'column', lg: 'row' },
              alignItems: { xs: 'flex-start', lg: 'center' },
              justifyContent: 'space-between',
              gap: 2,
              animation: 'codeRedBannerBorder 1.05s infinite ease-in-out',
              '@keyframes codeRedBannerBorder': {
                '0%, 100%': { borderColor: 'rgba(239, 68, 68, 0.95)' },
                '50%': { borderColor: 'rgba(248, 113, 113, 0.35)' },
              },
            }}
          >
            <Box sx={{ display: 'flex', alignItems: 'flex-start', gap: 1.5, minWidth: 0 }}>
              <WarningAmberRoundedIcon sx={{ color: '#F87171', fontSize: 28, mt: 0.2, flexShrink: 0 }} />
              <Box sx={{ minWidth: 0 }}>
                <Box sx={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: 1, mb: 0.5 }}>
                  <Typography
                    variant="subtitle2"
                    sx={{
                      fontFamily: "'Chakra Petch', sans-serif",
                      fontWeight: 800,
                      color: '#FECACA',
                      letterSpacing: '0.06em',
                    }}
                  >
                    {codeRed.title || 'CODE RED // SCRAPER FAILURE DETECTED'}
                  </Typography>
                  {codeRed.sources.map((src) => (
                    <Chip
                      key={src}
                      label={src.toUpperCase()}
                      size="small"
                      sx={{
                        height: 20,
                        fontSize: '0.65rem',
                        fontWeight: 800,
                        fontFamily: "'JetBrains Mono', monospace",
                        backgroundColor: 'rgba(239, 68, 68, 0.25)',
                        color: '#FCA5A5',
                        border: '1px solid rgba(248, 113, 113, 0.55)',
                      }}
                    />
                  ))}
                </Box>
                <Typography variant="body2" sx={{ color: '#FEE2E2', fontSize: '0.84rem', lineHeight: 1.45 }}>
                  {codeRed.message ||
                    'External job board scraping failed unexpectedly. Stop active runs or inspect Settings.'}
                </Typography>
              </Box>
            </Box>

            <Box sx={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: 1, flexShrink: 0 }}>
              <Button
                variant="contained"
                size="small"
                disabled={isCodeRedSubmitting}
                startIcon={<StopCircleOutlinedIcon />}
                onClick={() => void stopAndAcknowledgeCodeRed()}
                sx={{
                  backgroundColor: '#EF4444',
                  color: '#FFFFFF',
                  fontWeight: 800,
                  fontFamily: "'JetBrains Mono', monospace",
                  '&:hover': { backgroundColor: '#DC2626' },
                }}
              >
                STOP & ACKNOWLEDGE
              </Button>
              <Button
                variant="outlined"
                size="small"
                disabled={isCodeRedSubmitting}
                startIcon={<BuildOutlinedIcon />}
                onClick={() => navigate('/settings')}
                sx={{
                  borderColor: 'rgba(252, 165, 165, 0.6)',
                  color: '#FEE2E2',
                  fontFamily: "'JetBrains Mono', monospace",
                  '&:hover': {
                    borderColor: '#FCA5A5',
                    backgroundColor: 'rgba(239, 68, 68, 0.16)',
                  },
                }}
              >
                FIX IN SETTINGS
              </Button>
              <Button
                variant="text"
                size="small"
                disabled={isCodeRedSubmitting}
                onClick={() => void acknowledgeCodeRed()}
                sx={{
                  color: '#FCA5A5',
                  fontFamily: "'JetBrains Mono', monospace",
                  '&:hover': { backgroundColor: 'rgba(239, 68, 68, 0.14)' },
                }}
              >
                CLEAR
              </Button>
            </Box>
          </Box>
        )}
        {children}
      </Box>
    </Box>
  );
}
