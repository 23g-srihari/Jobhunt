import { Box, Typography, Button, alpha, IconButton, Tooltip } from '@mui/material';
import SyncIcon from '@mui/icons-material/Sync';
import TerminalIcon from '@mui/icons-material/Terminal';
import FiberManualRecordIcon from '@mui/icons-material/FiberManualRecord';
import { Activity } from '@/types/job';
import { formatRelativeTime } from '@/utils/format';

export interface TelemetryBarProps {
  isHunting: boolean;
  isToggling?: boolean;
  onToggleHunt: () => void;
  activities: Activity[];
  statusHint?: string | null;
  emailSyncInfo: { enabled: boolean; lastSync: string };
  onSyncEmails: () => void;
  isSyncing?: boolean;
}

const MUTED = '#666666';

function formatLogTime(rawDate: string): string {
  const parsed = new Date(rawDate);
  if (Number.isNaN(parsed.getTime())) return rawDate;
  return parsed.toLocaleTimeString([], {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });
}

export function TelemetryBar({
  isHunting,
  isToggling = false,
  onToggleHunt,
  activities,
  statusHint,
  emailSyncInfo,
  onSyncEmails,
  isSyncing = false,
}: TelemetryBarProps) {
  const recentItems = activities.slice(0, 12);
  const tickerSegments = recentItems.map((act) => ({
    id: act.id,
    time: formatLogTime(act.date),
    text: act.description || act.title,
    color: act.color || '#999999',
  }));

  const totalChars = tickerSegments.reduce(
    (sum, seg) => sum + seg.text.length + seg.time.length + 6,
    0
  );
  const animationDurationSec = Math.max(18, Math.round(totalChars * 0.16));

  return (
    <Box
      sx={{
        width: '100%',
        minWidth: 0,
        minHeight: 48,
        bgcolor: '#0A0A0A',
        border: '1px solid rgba(255,255,255,0.08)',
        borderRadius: 1,
        display: 'flex',
        alignItems: 'center',
        flexWrap: { xs: 'wrap', md: 'nowrap' },
        overflow: 'hidden',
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
          flexShrink: 0,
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
          <Tooltip title={statusHint || 'Autonomous scheduler loop active'} arrow>
            <Typography
              sx={{
                fontSize: '0.65rem',
                fontWeight: 900,
                fontFamily: "'JetBrains Mono', monospace",
                color: '#22C55E',
                cursor: 'default',
              }}
            >
              AGENT_LIVE
            </Typography>
          </Tooltip>
        )}
        <Button
          size="small"
          disabled={isToggling}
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
          {isToggling ? 'WAIT...' : isHunting ? 'ABORT' : 'HUNT'}
        </Button>
      </Box>

      {/* WALL-STREET MOVING TICKER */}
      <Box
        sx={{
          flex: 1,
          minWidth: 140,
          overflow: 'hidden',
          display: 'flex',
          alignItems: 'center',
          gap: 1.5,
          '&:hover .telemetry-marquee-track': {
            animationPlayState: 'paused',
          },
        }}
      >
        <TerminalIcon sx={{ fontSize: 14, color: isHunting ? '#22C55E' : MUTED, flexShrink: 0 }} />
        {tickerSegments.length === 0 ? (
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
            {statusHint ? `> ${statusHint}` : '> STANDBY: WAITING_FOR_TELEMETRY...'}
          </Typography>
        ) : (
          <Box
            sx={{
              flex: 1,
              minWidth: 0,
              overflow: 'hidden',
              maskImage: 'linear-gradient(90deg, transparent 0%, #000 2%, #000 98%, transparent 100%)',
              WebkitMaskImage:
                'linear-gradient(90deg, transparent 0%, #000 2%, #000 98%, transparent 100%)',
            }}
          >
            <Box
              className="telemetry-marquee-track"
              sx={{
                display: 'inline-flex',
                alignItems: 'center',
                whiteSpace: 'nowrap',
                width: 'max-content',
                '@keyframes wallStreetTicker': {
                  '0%': { transform: 'translateX(0%)' },
                  '100%': { transform: 'translateX(-50%)' },
                },
                animation: `wallStreetTicker ${animationDurationSec}s linear infinite`,
              }}
            >
              {[0, 1].map((dupIdx) => (
                <Box
                  key={dupIdx}
                  component="span"
                  aria-hidden={dupIdx === 1}
                  sx={{ display: 'inline-flex', alignItems: 'center', gap: 3, pr: 3 }}
                >
                  {tickerSegments.map((seg) => (
                    <Box
                      key={`${dupIdx}-${seg.id}`}
                      component="span"
                      sx={{
                        display: 'inline-flex',
                        alignItems: 'center',
                        gap: 0.75,
                        fontSize: '0.66rem',
                        fontFamily: "'JetBrains Mono', monospace",
                      }}
                    >
                      <Box
                        component="span"
                        sx={{
                          width: 5,
                          height: 5,
                          borderRadius: '50%',
                          bgcolor: seg.color,
                          flexShrink: 0,
                        }}
                      />
                      <Box component="span" sx={{ color: '#666666' }}>
                        [{seg.time}]
                      </Box>
                      <Box component="span" sx={{ color: '#CCCCCC' }}>
                        {seg.text}
                      </Box>
                    </Box>
                  ))}
                </Box>
              ))}
            </Box>
          </Box>
        )}
      </Box>

      {/* SYNC */}
      {emailSyncInfo.enabled && (
        <Box
          sx={{
            display: 'flex',
            alignItems: 'center',
            gap: 1,
            flexShrink: 0,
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
          <Tooltip title="Sync pipeline telemetry & logs" arrow>
            <IconButton
              size="small"
              disabled={isSyncing}
              onClick={onSyncEmails}
              sx={{ color: MUTED, p: 0.5, '&:hover': { color: '#fff' } }}
            >
              <SyncIcon
                sx={{
                  fontSize: 14,
                  '@keyframes syncSpin': {
                    from: { transform: 'rotate(0deg)' },
                    to: { transform: 'rotate(360deg)' },
                  },
                  animation: isSyncing ? 'syncSpin 1s linear infinite' : 'none',
                }}
              />
            </IconButton>
          </Tooltip>
        </Box>
      )}
    </Box>
  );
}
