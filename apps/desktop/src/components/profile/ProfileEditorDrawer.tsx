import React from 'react';
import {
  Box,
  Drawer,
  Typography,
  IconButton,
  CircularProgress,
  useTheme,
} from '@mui/material';
import CloseIcon from '@mui/icons-material/Close';
import TerminalIcon from '@mui/icons-material/Terminal';
import CheckCircleIcon from '@mui/icons-material/CheckCircle';
import { alpha } from '@mui/material/styles';

interface ProfileEditorDrawerProps {
  open: boolean;
  onClose: () => void;
  title: string;
  section?: string;
  children: React.ReactNode;
  isSaving?: boolean;
}

export default function ProfileEditorDrawer({
  open,
  onClose,
  title,
  children,
  isSaving,
}: ProfileEditorDrawerProps) {
  const theme = useTheme();

  return (
    <Drawer
      anchor="right"
      open={open}
      onClose={onClose}
      sx={{
        zIndex: (theme) => theme.zIndex.modal + 100,
      }}
      slotProps={{
        backdrop: {
          sx: { backdropFilter: 'blur(8px)', backgroundColor: 'rgba(0,0,0,0.8)' },
        },
        paper: {
          sx: {
            width: { xs: '100%', sm: 520 },
            backgroundColor: '#111111',
            borderLeft: `1px solid ${theme.palette.divider}`,
            display: 'flex',
            flexDirection: 'column',
            backgroundImage: `radial-gradient(circle at top right, ${alpha(
              theme.palette.primary.main,
              0.05
            )}, transparent 400px)`,
          },
        },
      }}
    >
      {/* Header */}
      <Box
        sx={{
          p: 2.5,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          borderBottom: `1px solid ${theme.palette.divider}`,
          backgroundColor: alpha(theme.palette.background.paper, 0.5),
        }}
      >
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
          <Box
            sx={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              width: 32,
              height: 32,
              borderRadius: 1,
              backgroundColor: alpha(theme.palette.primary.main, 0.1),
              color: 'primary.main',
              border: `1px solid ${alpha(theme.palette.primary.main, 0.3)}`,
            }}
          >
            <TerminalIcon sx={{ fontSize: 16 }} />
          </Box>
          <Typography
            variant="h6"
            sx={{
              fontSize: '1.05rem',
              fontWeight: 700,
              color: 'text.primary',
              fontFamily: "'Chakra Petch', sans-serif",
              letterSpacing: '0.03em',
            }}
          >
            {title}
          </Typography>
        </Box>

        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
          {isSaving ? (
            <Box
              sx={{
                display: 'flex',
                alignItems: 'center',
                gap: 0.8,
                px: 1.5,
                py: 0.5,
                borderRadius: 1,
                backgroundColor: alpha(theme.palette.primary.main, 0.1),
                border: `1px solid ${alpha(theme.palette.primary.main, 0.3)}`,
              }}
            >
              <CircularProgress size={12} color="primary" />
              <Typography
                variant="caption"
                sx={{
                  color: 'primary.main',
                  fontFamily: "'JetBrains Mono', monospace",
                  fontWeight: 700,
                  fontSize: '0.65rem',
                }}
              >
                SYNCING
              </Typography>
            </Box>
          ) : (
            <Box
              sx={{
                display: 'flex',
                alignItems: 'center',
                gap: 0.8,
                px: 1.5,
                py: 0.5,
                borderRadius: 1,
                backgroundColor: alpha('#10B981', 0.1),
                border: '1px solid rgba(16, 185, 129, 0.3)',
              }}
            >
              <CheckCircleIcon sx={{ fontSize: 13, color: '#34D399' }} />
              <Typography
                variant="caption"
                sx={{
                  color: '#34D399',
                  fontFamily: "'JetBrains Mono', monospace",
                  fontWeight: 700,
                  fontSize: '0.65rem',
                }}
              >
                SAVED
              </Typography>
            </Box>
          )}

          <IconButton
            size="small"
            onClick={onClose}
            sx={{
              color: 'text.secondary',
              '&:hover': { color: 'text.primary', backgroundColor: 'rgba(255,255,255,0.05)' },
            }}
          >
            <CloseIcon sx={{ fontSize: 18 }} />
          </IconButton>
        </Box>
      </Box>

      {/* Body Content */}
      <Box
        sx={{
          p: 3,
          flex: 1,
          overflowY: 'auto',
          '&::-webkit-scrollbar': { width: 6 },
          '&::-webkit-scrollbar-thumb': {
            backgroundColor: 'rgba(255,255,255,0.1)',
            borderRadius: 3,
          },
        }}
      >
        {children}
      </Box>
    </Drawer>
  );
}
