import { Box, Typography, Button, alpha, IconButton, Tooltip } from '@mui/material';
import SyncIcon from '@mui/icons-material/Sync';
import TerminalIcon from '@mui/icons-material/Terminal';
import FiberManualRecordIcon from '@mui/icons-material/FiberManualRecord';
import { PipelineMode, PipelinePhase, SchedulerControlResponse } from '@/services/collectionService';
import { Activity } from '@/types/job';
import { formatRelativeTime } from '@/utils/format';

export interface TelemetryBarProps {
  isHunting: boolean;
  isRunning?: boolean;
  isStopping?: boolean;
  isToggling?: boolean;
  canStart?: boolean;
  isBootstrapComplete?: boolean;
  activePhase?: PipelinePhase;
  activeMode?: PipelineMode;
  schedulerStatus?: SchedulerControlResponse | null;
  onToggleHunt: () => void;
  onStartBootstrap?: () => void;
  activities: Activity[];
  statusHint?: string | null;
  emailSyncInfo: { enabled: boolean; lastSync: string };
  onSyncEmails: () => void;
  isSyncing?: boolean;
}

const MUTED = '#666666';
const ACCENT = '#FF4D00';
const SUCCESS = '#22C55E';
const WARN = '#F59E0B';

function formatLogTime(rawDate: string): string {
  const parsed = new Date(rawDate);
  if (Number.isNaN(parsed.getTime())) return rawDate;
  return parsed.toLocaleTimeString([], {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });
}

function formatSlotCountdown(schedulerStatus?: SchedulerControlResponse | null): string {
  if (!schedulerStatus) return 'ACTIVE';
  const action = schedulerStatus.current_action;
  if (action === 'WAITING_BLACKOUT_END') {
    const mins = Math.max(1, Math.round((schedulerStatus.wait_seconds || 0) / 60));
    return `QUIET HOURS (${mins}M)`;
  }
  if (schedulerStatus.next_slot) {
    const slotClock = schedulerStatus.next_slot.includes(':')
      ? schedulerStatus.next_slot.split(':').slice(-2).join(':')
      : schedulerStatus.next_slot;
    const mins = Math.max(0, Math.round((schedulerStatus.wait_seconds || 0) / 60));
    return mins > 0 ? `NEXT ${slotClock} (${mins}M)` : `SLOT ${slotClock}`;
  }
  return 'ACTIVE';
}

export function TelemetryBar({
  isHunting,
  isRunning = false,
  isStopping = false,
  isToggling = false,
  canStart = true,
  isBootstrapComplete = false,
  activePhase = 'IDLE',
  activeMode = 'NONE',
  schedulerStatus = null,
  onToggleHunt,
  onStartBootstrap,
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

  const isActiveOrBusy = isHunting || isRunning;
  const isBootstrapBusy = isRunning && activeMode === 'BOOTSTRAP';

  let dotColor = MUTED;
  let modeBadgeText = 'SETUP REQUIRED';
  let modeBadgeColor = MUTED;

  if (!canStart) {
    dotColor = WARN;
    modeBadgeText = 'SETUP REQUIRED';
    modeBadgeColor = WARN;
  } else if (isStopping) {
    dotColor = '#EF4444';
    modeBadgeText = 'STOPPING...';
    modeBadgeColor = '#EF4444';
  } else if (isBootstrapBusy) {
    dotColor = ACCENT;
    modeBadgeText = `BOOTSTRAP · ${activePhase.replace('_', ' ')}`;
    modeBadgeColor = ACCENT;
  } else if (isRunning) {
    dotColor = SUCCESS;
    modeBadgeText = `INCREMENTAL · ${activePhase.replace('_', ' ')}`;
    modeBadgeColor = SUCCESS;
  } else if (isHunting) {
    dotColor = SUCCESS;
    modeBadgeText = `INCREMENTAL · ${formatSlotCountdown(schedulerStatus)}`;
    modeBadgeColor = SUCCESS;
  } else if (isBootstrapComplete) {
    dotColor = SUCCESS;
    modeBadgeText = 'BOOTSTRAP DONE';
    modeBadgeColor = SUCCESS;
  } else {
    dotColor = WARN;
    modeBadgeText = 'BOOTSTRAP READY';
    modeBadgeColor = WARN;
  }

  let buttonLabel = 'START INCREMENTAL';
  let buttonColor = SUCCESS;
  let buttonHandler = onToggleHunt;
  let buttonDisabled = isToggling || isStopping;

  if (isActiveOrBusy) {
    buttonLabel = isStopping ? 'STOPPING...' : isBootstrapBusy ? 'STOP' : 'STOP';
    buttonColor = '#EF4444';
    buttonHandler = onToggleHunt;
  } else if (!canStart) {
    buttonLabel = 'SETUP';
    buttonColor = MUTED;
    buttonDisabled = true;
  } else if (!isBootstrapComplete && onStartBootstrap) {
    buttonLabel = isToggling ? 'WAIT...' : 'BOOTSTRAP';
    buttonColor = ACCENT;
    buttonHandler = onStartBootstrap;
  } else {
    buttonLabel = isToggling ? 'WAIT...' : 'START';
    buttonColor = '#FFFFFF';
    buttonHandler = onToggleHunt;
  }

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
          gap: 1.25,
          flexShrink: 0,
          borderRight: { xs: 'none', md: '1px solid rgba(255,255,255,0.1)' },
          pr: { xs: 0, md: 2.5 },
        }}
      >
        <FiberManualRecordIcon
          sx={{
            fontSize: 10,
            color: dotColor,
            '@keyframes telemetryPulse': {
              '0%': { opacity: 0.5, transform: 'scale(1)' },
              '50%': { opacity: 1, transform: 'scale(1.15)' },
              '100%': { opacity: 0.5, transform: 'scale(1)' },
            },
            animation: isActiveOrBusy && !isStopping ? 'telemetryPulse 2s infinite' : 'none',
          }}
        />
        <Tooltip title={statusHint || 'Orchestrator pipeline state'} arrow>
          <Typography
            sx={{
              fontSize: '0.64rem',
              fontWeight: 900,
              fontFamily: "'JetBrains Mono', monospace",
              color: modeBadgeColor,
              letterSpacing: '0.03em',
              cursor: 'default',
              whiteSpace: 'nowrap',
            }}
          >
            {modeBadgeText}
          </Typography>
        </Tooltip>
        <Button
          size="small"
          disabled={buttonDisabled}
          onClick={buttonHandler}
          variant="outlined"
          sx={{
            height: 24,
            minWidth: 74,
            fontSize: '0.6rem',
            fontWeight: 900,
            fontFamily: "'JetBrains Mono', monospace",
            borderRadius: 0,
            color: buttonColor,
            borderColor: alpha(buttonColor, 0.45),
            '&:hover': {
              borderColor: buttonColor,
              bgcolor: alpha(buttonColor, 0.08),
            },
          }}
        >
          {buttonLabel}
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
        <TerminalIcon sx={{ fontSize: 14, color: isActiveOrBusy ? dotColor : MUTED, flexShrink: 0 }} />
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
