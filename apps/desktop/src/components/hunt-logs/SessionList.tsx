import { useRef } from 'react';
import {
  alpha,
  Box,
  Button,
  Chip,
  IconButton,
  Tooltip,
  Typography,
  useTheme,
} from '@mui/material';
import HistoryIcon from '@mui/icons-material/History';
import PauseCircleOutlineIcon from '@mui/icons-material/PauseCircleOutline';
import ChevronLeftIcon from '@mui/icons-material/ChevronLeft';
import ChevronRightIcon from '@mui/icons-material/ChevronRight';
import CompareArrowsIcon from '@mui/icons-material/CompareArrows';
import CloseIcon from '@mui/icons-material/Close';
import dayjs from 'dayjs';
import { HuntSession, HuntStorageStats } from '@/services/collectionService';

interface SessionListProps {
  sessions: HuntSession[];
  selectedIds: string[];
  onToggleSession: (id: string) => void;
  onClearComparison: () => void;
  liveConnected: boolean;
  isPaused: boolean;
  onOpenArchive: () => void;
  storageStats: HuntStorageStats | null;
}

function formatCompactBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function formatDayPillLabel(dateId: string): string {
  const today = dayjs().format('YYYY-MM-DD');
  const yesterday = dayjs().subtract(1, 'day').format('YYYY-MM-DD');
  const parsed = dayjs(dateId);
  const shortDate = parsed.isValid() ? parsed.format('DD MMM') : dateId;
  if (dateId === today) return `Today · ${shortDate}`;
  if (dateId === yesterday) return `Yesterday · ${shortDate}`;
  return shortDate;
}

function getStatusDotColor(status: string): string {
  if (status === 'HALTED') return '#EF4444';
  if (status === 'ACTIVE') return '#FF4D00';
  return '#22C55E';
}

export function SessionList({
  sessions,
  selectedIds,
  onToggleSession,
  onClearComparison,
  liveConnected,
  isPaused,
  onOpenArchive,
  storageStats,
}: SessionListProps) {
  const theme = useTheme();
  const scrollRef = useRef<HTMLDivElement>(null);
  const isComparing = selectedIds.length === 2;

  const slide = (direction: 'left' | 'right') => {
    if (!scrollRef.current) return;
    scrollRef.current.scrollBy({
      left: direction === 'left' ? -240 : 240,
      behavior: 'smooth',
    });
  };

  return (
    <Box sx={{ mb: 2 }}>
      {/* Row 1: Compact Console Header */}
      <Box
        sx={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          flexWrap: 'wrap',
          gap: 1.5,
          mb: 1.5,
        }}
      >
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.25, flexWrap: 'wrap' }}>
          <Typography
            sx={{
              fontFamily: "'Chakra Petch', sans-serif",
              fontWeight: 700,
              fontSize: '1.1rem',
              letterSpacing: '0.08em',
              color: '#FFFFFF',
            }}
          >
            HUNT LOGS
          </Typography>

          <Chip
            size="small"
            label={isPaused ? 'STREAM PAUSED' : liveConnected ? 'LIVE STREAM' : 'SQLITE OFFLINE'}
            icon={
              isPaused ? (
                <PauseCircleOutlineIcon sx={{ fontSize: '13px !important', color: '#F59E0B !important' }} />
              ) : (
                <Box
                  sx={{
                    width: 6,
                    height: 6,
                    borderRadius: '50%',
                    ml: '7px !important',
                    backgroundColor: liveConnected ? '#22C55E' : '#71717A',
                    boxShadow: liveConnected ? '0 0 8px #22C55E' : 'none',
                  }}
                />
              )
            }
            sx={{
              height: 22,
              fontSize: '0.62rem',
              fontFamily: "'JetBrains Mono', monospace",
              fontWeight: 800,
              borderRadius: 0.75,
              bgcolor: isPaused
                ? alpha('#F59E0B', 0.14)
                : alpha(liveConnected ? '#22C55E' : '#71717A', 0.12),
              color: isPaused ? '#F59E0B' : liveConnected ? '#22C55E' : '#A1A1AA',
              border: `1px solid ${alpha(
                isPaused ? '#F59E0B' : liveConnected ? '#22C55E' : '#71717A',
                0.3
              )}`,
            }}
          />

          {isComparing && (
            <Chip
              size="small"
              icon={<CompareArrowsIcon sx={{ fontSize: '13px !important', color: '#FF4D00 !important' }} />}
              label="COMPARING 2 DAYS"
              onDelete={onClearComparison}
              deleteIcon={<CloseIcon sx={{ fontSize: '13px !important' }} />}
              sx={{
                height: 22,
                fontSize: '0.6rem',
                fontFamily: "'JetBrains Mono', monospace",
                fontWeight: 800,
                borderRadius: 0.75,
                bgcolor: alpha(theme.palette.primary.main, 0.14),
                color: 'primary.main',
                border: `1px solid ${alpha(theme.palette.primary.main, 0.35)}`,
              }}
            />
          )}
        </Box>

        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
          {storageStats && (
            <Typography
              variant="caption"
              sx={{
                display: { xs: 'none', sm: 'block' },
                fontFamily: "'JetBrains Mono', monospace",
                fontSize: '0.64rem',
                color: 'text.secondary',
                mr: 0.5,
              }}
            >
              SQLite {formatCompactBytes(storageStats.db_size_bytes)} · {storageStats.retention_days}d retention
            </Typography>
          )}
          <Button
            size="small"
            variant="outlined"
            startIcon={<HistoryIcon sx={{ fontSize: 15 }} />}
            onClick={onOpenArchive}
            sx={{
              height: 30,
              px: 1.5,
              fontSize: '0.68rem',
              fontFamily: "'JetBrains Mono', monospace",
              fontWeight: 700,
              color: 'text.secondary',
              borderColor: alpha('#fff', 0.12),
              '&:hover': {
                borderColor: 'primary.main',
                color: 'primary.main',
                backgroundColor: alpha(theme.palette.primary.main, 0.06),
              },
            }}
          >
            Archive & Storage
          </Button>
        </Box>
      </Box>

      {/* Row 2: Day Pills with Left / Right Slide Arrows */}
      {sessions.length > 0 && (
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75 }}>
          <Tooltip title="Previous days">
            <span>
              <IconButton
                size="small"
                onClick={() => slide('left')}
                disabled={sessions.length <= 1}
                sx={{
                  width: 28,
                  height: 28,
                  borderRadius: 1,
                  border: '1px solid rgba(255,255,255,0.1)',
                  backgroundColor: '#0A0A0A',
                  color: 'primary.main',
                  '&:hover': {
                    borderColor: 'primary.main',
                    backgroundColor: alpha(theme.palette.primary.main, 0.12),
                  },
                  '&.Mui-disabled': {
                    color: 'text.disabled',
                    borderColor: 'rgba(255,255,255,0.04)',
                  },
                }}
              >
                <ChevronLeftIcon sx={{ fontSize: 17 }} />
              </IconButton>
            </span>
          </Tooltip>

          <Box
            ref={scrollRef}
            sx={{
              flex: 1,
              display: 'flex',
              alignItems: 'center',
              gap: 1,
              overflowX: 'auto',
              py: 0.25,
              scrollbarWidth: 'none',
              msOverflowStyle: 'none',
              '&::-webkit-scrollbar': { display: 'none' },
              '& > *': { flexShrink: 0 },
            }}
          >
            {sessions.map((s) => {
              const idx = selectedIds.indexOf(s.id);
              const isSelected = idx !== -1;
              const isHalted = s.status === 'HALTED';
              const dotColor = getStatusDotColor(s.status);
              const slotPrefix = isComparing && isSelected ? `[${idx === 0 ? 'A' : 'B'}] ` : '';
              const summaryHint = isHalted
                ? 'Halted'
                : s.matches_found > 0
                  ? `${s.matches_found} hits`
                  : `${s.jobs_scanned} jobs`;

              return (
                <Chip
                  key={s.id}
                  size="small"
                  onClick={() => onToggleSession(s.id)}
                  icon={
                    <Box
                      sx={{
                        width: 6,
                        height: 6,
                        borderRadius: '50%',
                        ml: '8px !important',
                        backgroundColor: dotColor,
                      }}
                    />
                  }
                  label={`${slotPrefix}${formatDayPillLabel(s.id)} · ${summaryHint}`}
                  sx={{
                    height: 28,
                    cursor: 'pointer',
                    fontFamily: "'JetBrains Mono', monospace",
                    fontSize: '0.66rem',
                    fontWeight: isSelected ? 800 : 600,
                    borderRadius: 1,
                    bgcolor: isSelected
                      ? alpha(theme.palette.primary.main, 0.16)
                      : isHalted
                        ? alpha('#EF4444', 0.05)
                        : alpha('#fff', 0.025),
                    color: isSelected ? '#FFFFFF' : isHalted ? '#FCA5A5' : 'text.secondary',
                    border: '1px solid',
                    borderColor: isSelected
                      ? alpha(theme.palette.primary.main, 0.55)
                      : isHalted
                        ? alpha('#EF4444', 0.35)
                        : alpha('#fff', 0.08),
                    '&:hover': {
                      borderColor: alpha(theme.palette.primary.main, 0.45),
                      color: '#FFFFFF',
                    },
                  }}
                />
              );
            })}
          </Box>

          <Tooltip title="Next days">
            <span>
              <IconButton
                size="small"
                onClick={() => slide('right')}
                disabled={sessions.length <= 1}
                sx={{
                  width: 28,
                  height: 28,
                  borderRadius: 1,
                  border: '1px solid rgba(255,255,255,0.1)',
                  backgroundColor: '#0A0A0A',
                  color: 'primary.main',
                  '&:hover': {
                    borderColor: 'primary.main',
                    backgroundColor: alpha(theme.palette.primary.main, 0.12),
                  },
                  '&.Mui-disabled': {
                    color: 'text.disabled',
                    borderColor: 'rgba(255,255,255,0.04)',
                  },
                }}
              >
                <ChevronRightIcon sx={{ fontSize: 17 }} />
              </IconButton>
            </span>
          </Tooltip>
        </Box>
      )}
    </Box>
  );
}
