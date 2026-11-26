import { Box, Typography, Button, alpha, IconButton } from '@mui/material';
import SyncIcon from '@mui/icons-material/Sync';
import TerminalIcon from '@mui/icons-material/Terminal';
import FiberManualRecordIcon from '@mui/icons-material/FiberManualRecord';
import { Activity } from '@/types/job';
import { formatRelativeTime } from '@/utils/format';

export interface TelemetryBarProps {
  isHunting: boolean;
  onToggleHunt: () => void;
  activities: Activity[];
  emailSyncInfo: { enabled: boolean; lastSync: string };
  onSyncEmails: () => void;
}

const MUTED = '#666666';

export function TelemetryBar({
  isHunting,
  onToggleHunt,
  activities,
  emailSyncInfo,
  onSyncEmails,
}: TelemetryBarProps) {
  const latestActivity = activities.length > 0 ? activities[activities.length - 1] : null;
  const formattedTime = latestActivity
    ? (() => {
        const parsed = new Date(latestActivity.date);
        return Number.isNaN(parsed.getTime()) ? latestActivity.date : parsed.toLocaleTimeString();
      })()
    : '';

  return (
    <Box
      sx={{
        width: '100%',
        minHeight: 48,
        bgcolor: '#0A0A0A',
        border: '1px solid rgba(255,255,255,0.08)',
        borderRadius: 1,
        display: 'flex',
        alignItems: 'center',
        flexWrap: { xs: 'wrap', md: 'nowrap' },
        px: 2,
        py: { xs: 1, md: 0 },
        gap: { xs: 1.5, md: 3 },
      }}
    >
      {/* AGENT CONTROL */}
      <Box
        sx={{
          display: 'flex',
          alignItems: 'center',
          gap: 1.5,
          borderRight: { xs: 'none', md: '1px solid rgba(255,255,255,0.1)' },
          pr: { xs: 0, md: 3 },
        }}
      >
        <FiberManualRecordIcon
          sx={{
            fontSize: 10,
            color: isHunting ? '#22C55E' : MUTED,
            '@keyframes telemetryPulse': {
              '0%': { opacity: 0.5, transform: 'scale(1)' },
              '50%': { opacity: 1, transform: 'scale(1.15)' },
              '100%': { opacity: 0.5, transform: 'scale(1)' },
            },
            animation: isHunting ? 'telemetryPulse 2s infinite' : 'none',
          }}
        />
        {isHunting && (
          <Typography
            sx={{
              fontSize: '0.65rem',
              fontWeight: 900,
              fontFamily: "'JetBrains Mono', monospace",
              color: '#22C55E',
            }}
          >
            AGENT_LIVE
          </Typography>
        )}
        <Button
          size="small"
          onClick={onToggleHunt}
          variant="outlined"
          sx={{
            height: 24,
            minWidth: 80,
            fontSize: '0.6rem',
            fontWeight: 900,
            fontFamily: "'JetBrains Mono', monospace",
            borderRadius: 0,
            color: isHunting ? '#EF4444' : '#fff',
            borderColor: isHunting ? alpha('#EF4444', 0.4) : 'rgba(255,255,255,0.2)',
            '&:hover': {
              borderColor: isHunting ? '#EF4444' : '#fff',
              bgcolor: isHunting ? alpha('#EF4444', 0.05) : alpha('#fff', 0.05),
            },
          }}
        >
          {isHunting ? 'ABORT' : 'HUNT'}
        </Button>
      </Box>

      {/* LIVE TICKER */}
      <Box sx={{ flex: 1, minWidth: 160, overflow: 'hidden', display: 'flex', alignItems: 'center', gap: 1.5 }}>
        <TerminalIcon sx={{ fontSize: 14, color: MUTED, flexShrink: 0 }} />
        <Typography
          sx={{
            fontSize: '0.65rem',
            fontFamily: "'JetBrains Mono', monospace",
            color: '#999999',
            whiteSpace: 'nowrap',
            overflow: 'hidden',
            textOverflow: 'ellipsis',
          }}
        >
          {latestActivity
            ? `> [${formattedTime}] ${latestActivity.description || latestActivity.title}`
            : '> STANDBY: WAITING_FOR_DATA...'}
        </Typography>
      </Box>

      {/* SYNC */}
      {emailSyncInfo.enabled && (
        <Box
          sx={{
            display: 'flex',
            alignItems: 'center',
            gap: 1,
            pl: { xs: 0, md: 3 },
            borderLeft: { xs: 'none', md: '1px solid rgba(255,255,255,0.1)' },
          }}
        >
          <Box>
            <Typography sx={{ fontSize: '0.55rem', fontWeight: 900, color: MUTED, lineHeight: 1 }}>
              SYNC
            </Typography>
            <Typography
              sx={{
                fontSize: '0.65rem',
                fontWeight: 900,
                color: '#fff',
                fontFamily: "'JetBrains Mono', monospace",
              }}
            >
              {formatRelativeTime(emailSyncInfo.lastSync)}
            </Typography>
          </Box>
          <IconButton size="small" onClick={onSyncEmails} sx={{ color: MUTED, p: 0.5, '&:hover': { color: '#fff' } }}>
            <SyncIcon sx={{ fontSize: 14 }} />
          </IconButton>
        </Box>
      )}
    </Box>
  );
}
