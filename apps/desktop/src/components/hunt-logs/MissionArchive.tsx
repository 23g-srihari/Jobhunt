import { useState } from 'react';
import {
  alpha,
  Box,
  Button,
  Chip,
  Divider,
  Drawer,
  IconButton,
  Paper,
  Typography,
  useTheme,
} from '@mui/material';
import CloseIcon from '@mui/icons-material/Close';
import EventIcon from '@mui/icons-material/Event';
import ChevronLeftIcon from '@mui/icons-material/ChevronLeft';
import ChevronRightIcon from '@mui/icons-material/ChevronRight';
import CleaningServicesIcon from '@mui/icons-material/CleaningServices';
import dayjs from 'dayjs';
import { HuntSession, HuntStorageStats } from '@/services/collectionService';

interface MissionArchiveProps {
  open: boolean;
  onClose: () => void;
  sessions: HuntSession[];
  selectedIds: string[];
  onSelectSession: (id: string) => void;
  storageStats?: HuntStorageStats | null;
  onPurgeStorage?: () => void;
  purging?: boolean;
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function MissionArchive({
  open,
  onClose,
  sessions,
  selectedIds,
  onSelectSession,
  storageStats,
  onPurgeStorage,
  purging = false,
}: MissionArchiveProps) {
  const theme = useTheme();
  const [currentMonth, setCurrentMonth] = useState(dayjs());

  const startOfMonth = currentMonth.startOf('month');
  const daysInMonth = currentMonth.daysInMonth();
  const startDay = startOfMonth.day();

  const days: Array<number | null> = [];
  for (let i = 0; i < startDay; i++) {
    days.push(null);
  }
  for (let i = 1; i <= daysInMonth; i++) {
    days.push(i);
  }

  const getSessionsForDay = (day: number) => {
    const date = currentMonth.date(day).format('YYYY-MM-DD');
    return sessions.filter((s) => s.id === date || dayjs(s.start_time).format('YYYY-MM-DD') === date);
  };

  return (
    <Drawer
      anchor="right"
      open={open}
      onClose={onClose}
      slotProps={{
        paper: {
          sx: {
            width: { xs: '100%', sm: 450 },
            backgroundColor: '#050505',
            borderLeft: '1px solid #161616',
            p: 0,
          },
        },
      }}
    >
      <Box
        sx={{
          p: 3,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          borderBottom: `1px solid ${theme.palette.divider}`,
        }}
      >
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
          <EventIcon sx={{ color: 'primary.main' }} />
          <Typography variant="h6" sx={{ fontWeight: 900, fontSize: '1rem', letterSpacing: '0.05em' }}>
            MISSION_TIMELINE
          </Typography>
        </Box>
        <IconButton onClick={onClose} size="small">
          <CloseIcon />
        </IconButton>
      </Box>

      <Box sx={{ p: 3 }}>
        <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', mb: 3 }}>
          <Typography
            variant="body2"
            sx={{ fontWeight: 800, fontFamily: "'JetBrains Mono', monospace" }}
          >
            {currentMonth.format('MMMM YYYY').toUpperCase()}
          </Typography>
          <Box sx={{ display: 'flex', gap: 1 }}>
            <IconButton
              size="small"
              onClick={() => setCurrentMonth((prev) => prev.subtract(1, 'month'))}
            >
              <ChevronLeftIcon fontSize="small" />
            </IconButton>
            <IconButton
              size="small"
              onClick={() => setCurrentMonth((prev) => prev.add(1, 'month'))}
            >
              <ChevronRightIcon fontSize="small" />
            </IconButton>
          </Box>
        </Box>

        <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(7, 1fr)', gap: 0.5 }}>
          {['S', 'M', 'T', 'W', 'T', 'F', 'S'].map((d, i) => (
            <Typography
              key={i}
              variant="caption"
              sx={{
                textAlign: 'center',
                display: 'block',
                fontWeight: 900,
                color: 'text.disabled',
                pb: 1,
              }}
            >
              {d}
            </Typography>
          ))}
          {days.map((day, i) => {
            const daySessions = day ? getSessionsForDay(day) : [];
            const hasSessions = daySessions.length > 0;
            const isSelectedDay = daySessions.some((s) => selectedIds.includes(s.id));
            const isToday = day ? currentMonth.date(day).isSame(dayjs(), 'day') : false;

            return (
              <Box
                key={i}
                onClick={() => {
                  if (hasSessions && daySessions[0]) {
                    onSelectSession(daySessions[0].id);
                    onClose();
                  }
                }}
                sx={{
                  height: 50,
                  display: 'flex',
                  flexDirection: 'column',
                  alignItems: 'center',
                  justifyContent: 'center',
                  borderRadius: 1,
                  border: '1px solid',
                  borderColor: isSelectedDay
                    ? 'primary.main'
                    : isToday
                      ? alpha(theme.palette.primary.main, 0.4)
                      : 'transparent',
                  cursor: hasSessions ? 'pointer' : 'default',
                  backgroundColor: isSelectedDay
                    ? alpha(theme.palette.primary.main, 0.22)
                    : hasSessions
                      ? alpha(theme.palette.primary.main, 0.1)
                      : 'transparent',
                  transition: '0.2s',
                  '&:hover': hasSessions
                    ? {
                        backgroundColor: alpha(theme.palette.primary.main, 0.22),
                        borderColor: 'primary.main',
                      }
                    : {},
                }}
              >
                <Typography
                  variant="caption"
                  sx={{
                    fontWeight: 800,
                    color: hasSessions ? 'primary.main' : day ? 'text.secondary' : 'transparent',
                    opacity: day ? 1 : 0,
                  }}
                >
                  {day}
                </Typography>
                {hasSessions && (
                  <Box
                    sx={{
                      width: 4,
                      height: 4,
                      borderRadius: '50%',
                      backgroundColor: 'primary.main',
                      mt: 0.5,
                    }}
                  />
                )}
              </Box>
            );
          })}
        </Box>

        <Divider sx={{ my: 4, borderColor: '#1a1a1a' }} />

        <Typography
          variant="caption"
          sx={{ color: 'text.disabled', fontWeight: 800, display: 'block', mb: 2, letterSpacing: '0.1em' }}
        >
          RECENT_OPERATIONS ({sessions.length})
        </Typography>

        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
          {sessions.length === 0 ? (
            <Typography
              variant="caption"
              sx={{ color: 'text.disabled', fontFamily: "'JetBrains Mono', monospace" }}
            >
              No archived operations found in SQLite.
            </Typography>
          ) : (
            sessions.slice(0, 5).map((s) => {
              const isSelected = selectedIds.includes(s.id);
              const parsed = dayjs(s.id).isValid() ? dayjs(s.id) : dayjs(s.start_time);
              const yieldPct = s.jobs_scanned
                ? Math.round((s.matches_found / s.jobs_scanned) * 100)
                : 0;
              return (
                <Paper
                  key={s.id}
                  onClick={() => {
                    onSelectSession(s.id);
                    onClose();
                  }}
                  sx={{
                    p: 2,
                    backgroundColor: isSelected
                      ? alpha(theme.palette.primary.main, 0.08)
                      : alpha('#fff', 0.02),
                    border: '1px solid',
                    borderColor: isSelected ? 'primary.main' : theme.palette.divider,
                    cursor: 'pointer',
                    '&:hover': {
                      borderColor: 'primary.main',
                      backgroundColor: alpha(theme.palette.primary.main, 0.05),
                    },
                  }}
                >
                  <Box sx={{ display: 'flex', justifyContent: 'space-between', mb: 1, gap: 1 }}>
                    <Typography
                      variant="caption"
                      sx={{ fontWeight: 800, fontFamily: "'JetBrains Mono', monospace" }}
                    >
                      {parsed.format('DD MMM YYYY').toUpperCase()}
                    </Typography>
                    <Chip
                      label={s.status}
                      size="small"
                      sx={{ height: 16, fontSize: '0.52rem', fontWeight: 900, borderRadius: 0.5 }}
                    />
                  </Box>
                  <Typography variant="body2" sx={{ fontWeight: 800, mb: 0.5 }}>
                    {s.matches_found} Prime Matches ({yieldPct}% Yield)
                  </Typography>
                  <Typography variant="caption" sx={{ color: 'text.secondary', fontSize: '0.65rem' }}>
                    {s.jobs_scanned} Scanned · {s.jobs_enriched} Enriched · {s.location || 'Global Search'}
                  </Typography>
                </Paper>
              );
            })
          )}
        </Box>

        <Box
          sx={{
            mt: 4,
            p: 2,
            backgroundColor: alpha('#EF4444', 0.05),
            borderRadius: 1,
            border: '1px solid',
            borderColor: alpha('#EF4444', 0.14),
          }}
        >
          <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 0.75, gap: 1 }}>
            <Typography variant="caption" sx={{ color: '#EF4444', fontWeight: 800 }}>
              DATA_RETENTION_POLICY
            </Typography>
            {storageStats && (
              <Chip
                size="small"
                label={`${formatBytes(storageStats.db_size_bytes)} · ${storageStats.retention_days}D MAX`}
                sx={{
                  height: 18,
                  fontSize: '0.55rem',
                  fontFamily: "'JetBrains Mono', monospace",
                  fontWeight: 800,
                  bgcolor: alpha('#fff', 0.06),
                  color: 'text.secondary',
                }}
              />
            )}
          </Box>
          <Typography variant="caption" sx={{ color: 'text.secondary', fontSize: '0.65rem', display: 'block' }}>
            Mission records and logs older than 20 days are automatically purged on boot and before each sweep.
          </Typography>
          {storageStats && (
            <Typography
              variant="caption"
              sx={{
                color: 'text.disabled',
                fontSize: '0.6rem',
                fontFamily: "'JetBrains Mono', monospace",
                display: 'block',
                mt: 0.75,
              }}
            >
              SQLite: {storageStats.raw_jobs_count} jobs · {storageStats.approved_jobs_count} matches ·{' '}
              {storageStats.logs_count} logs
            </Typography>
          )}
          {onPurgeStorage && (
            <Button
              size="small"
              variant="outlined"
              disabled={purging}
              startIcon={<CleaningServicesIcon sx={{ fontSize: 14 }} />}
              onClick={onPurgeStorage}
              sx={{
                mt: 1.5,
                height: 28,
                fontSize: '0.62rem',
                fontFamily: "'JetBrains Mono', monospace",
                fontWeight: 800,
                color: '#EF4444',
                borderColor: alpha('#EF4444', 0.35),
                '&:hover': {
                  borderColor: '#EF4444',
                  backgroundColor: alpha('#EF4444', 0.08),
                },
              }}
            >
              {purging ? 'COMPACTING...' : 'PURGE >20D & COMPACT'}
            </Button>
          )}
        </Box>
      </Box>
    </Drawer>
  );
}
