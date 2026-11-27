import { alpha, Box, Chip, Paper, Typography } from '@mui/material';
import CheckCircleOutlineIcon from '@mui/icons-material/CheckCircleOutline';
import ErrorOutlineIcon from '@mui/icons-material/ErrorOutline';
import WarningAmberIcon from '@mui/icons-material/WarningAmber';
import RadioButtonUncheckedIcon from '@mui/icons-material/RadioButtonUnchecked';
import ChevronRightIcon from '@mui/icons-material/ChevronRight';
import {
  HuntActivityItem,
  HuntPlatformBreakdown,
  HuntSession,
} from '@/services/collectionService';

interface StrategyBreakdownProps {
  session: HuntSession;
  dayActivities: HuntActivityItem[];
  activeBoardSource?: string | null;
  onInspectBoard: (source: string) => void;
}

export type BoardHealthState = 'FAILED' | 'THROTTLED' | 'HEALTHY' | 'IDLE';

export const DEFAULT_PLATFORMS: HuntPlatformBreakdown[] = [
  {
    name: 'LinkedIn',
    source: 'linkedin',
    directive: 'Active target profiles',
    yield: 0,
    qualified: 0,
    top_hits: [],
    rejections: [],
  },
  {
    name: 'Indeed',
    source: 'indeed',
    directive: 'Active target profiles',
    yield: 0,
    qualified: 0,
    top_hits: [],
    rejections: [],
  },
  {
    name: 'Naukri',
    source: 'naukri',
    directive: 'Active target profiles',
    yield: 0,
    qualified: 0,
    top_hits: [],
    rejections: [],
  },
];

export function deriveBoardHealth(
  board: HuntPlatformBreakdown,
  dayActivities: HuntActivityItem[]
): { state: BoardHealthState; message: string | null } {
  const srcKey = board.source.toUpperCase();
  const boardLogs = dayActivities.filter((a) => a.source.toUpperCase() === srcKey);
  const errorLog = boardLogs.find((a) => a.level.toUpperCase() === 'ERROR');
  if (errorLog) {
    return { state: 'FAILED', message: errorLog.message };
  }
  const warnLog = boardLogs.find((a) => {
    const lvl = a.level.toUpperCase();
    return lvl === 'WARNING' || lvl === 'WARN';
  });
  if (warnLog) {
    return { state: 'THROTTLED', message: warnLog.message };
  }
  const latestInfo = boardLogs[0];
  if (board.yield > 0 || latestInfo) {
    return {
      state: 'HEALTHY',
      message: latestInfo ? latestInfo.message : `${board.yield} jobs collected cleanly`,
    };
  }
  return { state: 'IDLE', message: null };
}

export function getHealthVisuals(state: BoardHealthState) {
  switch (state) {
    case 'FAILED':
      return {
        color: '#EF4444',
        label: 'FAILED',
        icon: <ErrorOutlineIcon sx={{ fontSize: 14, color: '#EF4444' }} />,
      };
    case 'THROTTLED':
      return {
        color: '#F59E0B',
        label: 'THROTTLED',
        icon: <WarningAmberIcon sx={{ fontSize: 14, color: '#F59E0B' }} />,
      };
    case 'HEALTHY':
      return {
        color: '#22C55E',
        label: 'OK',
        icon: <CheckCircleOutlineIcon sx={{ fontSize: 14, color: '#22C55E' }} />,
      };
    default:
      return {
        color: '#71717A',
        label: 'IDLE',
        icon: <RadioButtonUncheckedIcon sx={{ fontSize: 13, color: '#71717A' }} />,
      };
  }
}

export function StrategyBreakdown({
  session,
  dayActivities,
  activeBoardSource = null,
  onInspectBoard,
}: StrategyBreakdownProps) {
  const platforms =
    session.platforms && session.platforms.length > 0 ? session.platforms : DEFAULT_PLATFORMS;

  return (
    <Box sx={{ minWidth: 0 }}>
      <Box
        sx={{
          display: 'grid',
          gridTemplateColumns: { xs: '1fr', md: 'repeat(3, minmax(0, 1fr))' },
          gap: 1.5,
          alignItems: 'stretch',
        }}
      >
        {platforms.map((board) => {
          const { state, message } = deriveBoardHealth(board, dayActivities);
          const visuals = getHealthVisuals(state);
          const isSelected = activeBoardSource === board.source;
          const failedCount = board.rejections.filter((r) => r.status === 'FAILED').length;
          const footerText = message || 'No board activity recorded';

          return (
            <Paper
              key={board.source}
              onClick={() => onInspectBoard(board.source)}
              sx={{
                p: 1.75,
                height: '100%',
                minWidth: 0,
                display: 'flex',
                flexDirection: 'column',
                justifyContent: 'space-between',
                cursor: 'pointer',
                backgroundColor: isSelected ? alpha(visuals.color, 0.06) : '#0B0B0B',
                border: '1px solid',
                borderColor: isSelected
                  ? alpha(visuals.color, 0.65)
                  : state === 'FAILED' || state === 'THROTTLED'
                    ? alpha(visuals.color, 0.35)
                    : 'rgba(255,255,255,0.07)',
                borderRadius: 1.5,
                transition: 'all 0.15s ease',
                '&:hover': {
                  borderColor: alpha(visuals.color, 0.55),
                  backgroundColor: alpha(visuals.color, 0.04),
                },
              }}
            >
              <Box>
                <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', mb: 1 }}>
                  <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, minWidth: 0 }}>
                    {visuals.icon}
                    <Typography
                      noWrap
                      sx={{
                        fontFamily: "'JetBrains Mono', monospace",
                        fontWeight: 800,
                        fontSize: '0.8rem',
                        color: '#FFFFFF',
                      }}
                    >
                      {board.name}
                    </Typography>
                  </Box>

                  <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5, flexShrink: 0 }}>
                    <Chip
                      size="small"
                      label={visuals.label}
                      sx={{
                        height: 18,
                        fontSize: '0.56rem',
                        fontFamily: "'JetBrains Mono', monospace",
                        fontWeight: 800,
                        bgcolor: alpha(visuals.color, 0.14),
                        color: visuals.color,
                        borderRadius: 0.75,
                      }}
                    />
                    <ChevronRightIcon
                      sx={{
                        fontSize: 16,
                        color: isSelected ? visuals.color : 'text.disabled',
                      }}
                    />
                  </Box>
                </Box>

                <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 1 }}>
                  <Typography
                    variant="caption"
                    noWrap
                    sx={{
                      fontFamily: "'JetBrains Mono', monospace",
                      fontSize: '0.68rem',
                      color: 'text.secondary',
                    }}
                  >
                    {board.yield} scanned ·{' '}
                    <Box
                      component="span"
                      sx={{ color: board.qualified > 0 ? '#22C55E' : 'text.secondary', fontWeight: 700 }}
                    >
                      {board.qualified} matched
                    </Box>
                  </Typography>
                  {failedCount > 0 && (
                    <Typography
                      variant="caption"
                      sx={{
                        fontFamily: "'JetBrains Mono', monospace",
                        fontSize: '0.62rem',
                        color: '#F59E0B',
                        fontWeight: 700,
                        flexShrink: 0,
                      }}
                    >
                      {failedCount} fetch failed
                    </Typography>
                  )}
                </Box>
              </Box>

              <Typography
                variant="caption"
                noWrap
                title={footerText}
                sx={{
                  display: 'block',
                  mt: 0.9,
                  pt: 0.8,
                  borderTop: '1px solid rgba(255,255,255,0.05)',
                  fontFamily: "'JetBrains Mono', monospace",
                  fontSize: '0.63rem',
                  color:
                    state === 'FAILED'
                      ? '#FCA5A5'
                      : state === 'THROTTLED'
                        ? '#FDE68A'
                        : 'text.disabled',
                }}
              >
                {footerText}
              </Typography>
            </Paper>
          );
        })}
      </Box>
    </Box>
  );
}
